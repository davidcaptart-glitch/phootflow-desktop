"""Puente de agentes en PhootFlow (A2, D-225), sin Qt: la tubería con nombre a la que se conecta el relevo MCP.

- Solo existe con el interruptor encendido (Ajustes › IA y modelos); apagado por defecto.
- Cada arranque: nombre de tubería y secreto de 256 bits nuevos en `<cfg>/ia/puente.json` (en la carpeta del usuario);
  `stop` («Cortar ya») corta la conexión y borra el archivo.
- Límite de esta fase: el secreto protege de otras cuentas y de otros equipos, **no de otro programa de la misma
  cuenta** (puede leer `%APPDATA%`). La barrera de verdad es la aprobación en PhootFlow (tarjeta y clic) y que ningún
  agente pueda borrar, enviar ni compartir. Más en `docs/ai_system/agentes_externos.md` §7.
- Saludo con prueba mutua: PhootFlow manda un nonce, el relevo responde con HMAC(secreto, cliente|nonces) y PhootFlow
  le demuestra lo mismo; nadie sin el secreto pasa, y el relevo sabe que habla con este PhootFlow.
- Un cliente a la vez; mensajes JSON de como mucho `pipes.MAX_MESSAGE`, con profundidad limitada; como mucho
  `CALLS_PER_MIN` llamadas por minuto. Cualquier cosa rara corta esa conexión y el puente sigue esperando.
- `handle(op, datos) -> dict` lo da quien lo usa: en la ventana pasa al hilo de la interfaz (`bridge_qt`) y llega a
  `agent_gate.AgentGate`. Aquí no hay herramientas ni motor.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time

from ai_system import pipes as PP

VERSION = 1
HANDSHAKE_S = 5.0
CALLS_PER_MIN = 60
MAX_DEPTH = 32
OPS = ("list", "call")


def info_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "ia", "puente.json")


def proof(secret: bytes, who: str, server_nonce: str, client_nonce: str) -> str:
    return hmac.new(secret, f"{who}|{server_nonce}|{client_nonce}".encode(), hashlib.sha256).hexdigest()


def depth(o, limit: int = MAX_DEPTH) -> int:
    """Profundidad de un JSON ya leído (sin recursión: uno de 100 000 niveles no tumba nada)."""
    stack, best = [(o, 1)], 0
    while stack:
        x, d = stack.pop()
        best = max(best, d)
        if best > limit:
            return best
        if isinstance(x, dict):
            stack.extend((v, d + 1) for v in x.values())
        elif isinstance(x, list):
            stack.extend((v, d + 1) for v in x)
    return best


def loads(raw: bytes, limit: int = MAX_DEPTH):
    """JSON con límites: ValueError si está roto, es demasiado profundo o no es UTF-8."""
    try:
        o = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, RecursionError, ValueError) as e:
        raise ValueError(f"JSON no válido: {type(e).__name__}") from None
    if depth(o, limit) > limit:
        raise ValueError("JSON demasiado profundo")
    return o


def dumps(o) -> bytes:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Bridge:
    def __init__(self, cfg_dir: str, handle, on_state=None, audit=None, clock=time.time):
        """`handle(op, datos) -> dict`; `on_state(dict)` al conectar o desconectar (desde el hilo del puente);
        `audit(evento, datos)`: solo hechos (nombre del cliente, motivo)."""
        self.cfg_dir = cfg_dir
        self.handle = handle
        self.on_state = on_state
        self.audit = audit
        self.clock = clock
        self.name = ""
        self._secret = b""
        self._cancel = None
        self._server = None
        self._thread = None
        self._calls: list[float] = []
        self.stopping = threading.Event()        # quien espera en `handle` (la interfaz) lo mira para no colgarse
        self.state = {"running": False, "connected": False, "client": "", "since": 0.0}

    # ------------------------------------------------------------------ encender y apagar
    def start(self) -> None:
        if self._thread is not None:
            return
        self._cancel = PP.new_event()
        for _ in range(5):                       # nombre ocupado (casi imposible): otro aleatorio
            name = PP.random_name()
            try:
                self._server = PP.Server(name, self._cancel)
                break
            except PP.PipeError:
                continue
        else:
            raise PP.PipeError(0, "no se pudo crear la tubería")
        self.name = name
        self.stopping.clear()
        self._secret = os.urandom(32)
        self._write_info()
        self.state.update(running=True, connected=False, client="")
        self._thread = threading.Thread(target=self._loop, name="puente-ia", daemon=True)
        self._thread.start()
        self._event("bridge_on")

    def stop(self) -> None:
        """«Cortar ya»: corta lo conectado, cierra la tubería y borra el secreto."""
        if self._thread is None:
            return
        self.stopping.set()
        PP.set_event(self._cancel)
        self._thread.join(5)
        self._thread = None
        if self._server:
            self._server.disconnect()
            self._server.close()
            self._server = None
        PP.close_handle(self._cancel)
        self._cancel = None
        self._remove_info()
        self._secret = b""
        was = self.state.get("connected")
        self.state.update(running=False, connected=False, client="")
        self._event("bridge_off")
        if was:
            self._notify()

    @property
    def running(self) -> bool:
        return self._thread is not None

    def _write_info(self) -> None:
        p = info_path(self.cfg_dir)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"v": VERSION, "pipe": self.name, "secret": self._secret.hex(), "pid": os.getpid(),
                       "started": self.clock()}, f)
        os.replace(tmp, p)

    def _remove_info(self) -> None:
        p = info_path(self.cfg_dir)
        try:
            with open(p, encoding="utf-8") as f:
                mine = json.load(f).get("pipe") == self.name
        except (OSError, ValueError):
            mine = False
        if mine:
            try:
                os.remove(p)
            except OSError:
                pass

    # ------------------------------------------------------------------ el hilo
    def _event(self, event: str, **data) -> None:
        if self.audit:
            try:
                self.audit(event, data)
            except Exception:                    # noqa: BLE001 — la auditoría nunca para el puente
                pass

    def _notify(self) -> None:
        if self.on_state:
            try:
                self.on_state(dict(self.state))
            except Exception:                    # noqa: BLE001
                pass

    def _loop(self) -> None:
        s = self._server
        while True:
            try:
                s.accept(None)
            except PP.Cancelled:
                return
            except PP.PipeError:
                time.sleep(0.2)
                continue
            try:
                client = self._handshake(s)
            except PP.Cancelled:
                s.disconnect()
                return
            except (PP.PipeError, ValueError) as e:
                self._event("agent_refused", why=str(e)[:80])
                s.disconnect()
                continue
            self._calls.clear()
            self.state.update(connected=True, client=client, since=self.clock())
            self._event("agent_connected", client=client)
            self._notify()
            try:
                self._serve(s)
            except PP.Cancelled:
                s.disconnect()
                return
            except (PP.PipeError, ValueError):
                pass
            finally:
                if self.state.get("connected"):
                    self.state.update(connected=False, client="")
                    self._event("agent_disconnected", client=client)
                    self._notify()
            s.disconnect()

    def _handshake(self, s) -> str:
        sn = os.urandom(16).hex()
        s.write(dumps({"t": "challenge", "v": VERSION, "nonce": sn}), HANDSHAKE_S)
        m = loads(s.read(HANDSHAKE_S, limit=4096))
        if not isinstance(m, dict) or m.get("t") != "hello":
            raise ValueError("saludo no válido")
        cn = m.get("nonce")
        if not isinstance(cn, str) or len(cn) != 32:
            raise ValueError("saludo no válido")
        if not hmac.compare_digest(str(m.get("proof", "")), proof(self._secret, "client", sn, cn)):
            raise ValueError("secreto incorrecto")
        s.write(dumps({"t": "welcome", "proof": proof(self._secret, "server", sn, cn)}), HANDSHAKE_S)
        name = str(m.get("client") or "Programa sin nombre")
        return "".join(ch for ch in name if ch.isprintable())[:60]

    def _serve(self, s) -> None:
        while True:
            m = loads(s.read(None))
            if not isinstance(m, dict) or m.get("op") not in OPS or not isinstance(m.get("id"), int):
                raise ValueError("petición no válida")
            now = self.clock()
            if m["op"] == "call":
                self._calls[:] = [t for t in self._calls if now - t < 60]
                if len(self._calls) >= CALLS_PER_MIN:
                    s.write(dumps({"id": m["id"], "error": "rate", "text": "Demasiadas llamadas: espera un minuto."}))
                    continue
                self._calls.append(now)
            try:
                out = self.handle(m["op"], {k: m[k] for k in ("name", "arguments") if k in m})
            except Exception as e:               # noqa: BLE001 — un fallo de PhootFlow no tumba el puente
                out = {"error": "internal", "text": f"PhootFlow no pudo hacerlo ({type(e).__name__})."}
            s.write(dumps({"id": m["id"], **out}))
