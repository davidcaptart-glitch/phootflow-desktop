"""La IA en el propio equipo (D-259): `llama-server` de llama.cpp con un modelo GGUF, por su formato de OpenAI.

PhootFlow lo arranca y lo para (`LlamaServer`):
- solo escucha en 127.0.0.1, en un puerto libre, con una clave al azar en cada arranque que pasa por un archivo
  temporal (no por la línea de órdenes, que cualquiera ve) y se borra en cuanto el servidor está listo;
- sin Llama Chat (`--no-webui`) y sin red (`--offline`);
- se cierra al salir de PhootFlow y, tras `IDLE_SECONDS` sin uso, para liberar la tarjeta.

`Local` es el conector: coste 0, sin clave, `destination()` = nadie. Dice lo que sabe hacer: ver imágenes si tiene
el proyector multimodal (`mmproj`), y herramientas siempre (lo hace la plantilla del modelo con `--jinja`). Es un
modelo pequeño (`small = True`): el bucle le da solo las herramientas del paso, instrucciones cortas, comprueba los
parámetros con el esquema antes de ejecutar y revisa cada resultado con `graphics.doc.check` (errand.py).

Dónde están el programa y el modelo: `PHOOTFLOW_IA_LOCAL` (carpeta con `llama/bin/llama-server.exe` y `modelos/`) o
`%APPDATA%\\PhootFlow\\ia\\local` (donde los dejará la descarga cuando exista). Nada se descarga desde aquí.
"""
from __future__ import annotations

import atexit
import json
import os
import secrets
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request

from ai_system import providers as PV

ENV = "PHOOTFLOW_IA_LOCAL"
MODEL = "qwen3.5-9b"                              # el nombre que le damos aquí; el archivo es `MODEL_FILE`
MODEL_FILE = "Qwen3.5-9B-Q6_K.gguf"
MMPROJ_FILE = "mmproj-BF16.gguf"
CONTEXT = 32768
IDLE_SECONDS = 300
READY_TIMEOUT = 180
TIMEOUT = 600
STOPS = {"stop": PV.END, "tool_calls": PV.TOOLS, "length": PV.LENGTH}


def home(cfg_dir: str = "") -> str:
    env = os.environ.get(ENV, "")
    if env:
        return env
    from storage import home
    base = cfg_dir or home.data(fallback="")
    return os.path.join(base, "ia", "local")


def files(cfg_dir: str = "") -> dict:
    h = home(cfg_dir)
    return {"exe": os.path.join(h, "llama", "bin", "llama-server.exe" if os.name == "nt" else "llama-server"),
            "model": os.path.join(h, "modelos", MODEL_FILE),
            "mmproj": os.path.join(h, "modelos", MMPROJ_FILE)}


def installed(cfg_dir: str = "") -> bool:
    f = files(cfg_dir)
    return os.path.isfile(f["exe"]) and os.path.isfile(f["model"])


def free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class LlamaServer:
    """Un `llama-server` de PhootFlow. `ensure()` lo arranca si no está; `stop()` lo para. Seguro entre hilos."""

    def __init__(self, cfg_dir: str = "", ctx: int = CONTEXT, idle: float = IDLE_SECONDS, log_dir: str = ""):
        self.cfg = cfg_dir
        self.ctx = ctx
        self.idle = idle
        self.log_dir = log_dir or os.path.join(cfg_dir or tempfile.gettempdir(), "ia", "local")
        self.proc: subprocess.Popen | None = None
        self.port = 0
        self.key = ""
        self.vision = False
        self.started = 0.0
        self._lock = threading.RLock()
        self._last = 0.0
        self._timer: threading.Timer | None = None
        self.extra: list[str] = []          # argumentos de más para llama-server (p. ej. --lora del examen)
        atexit.register(self.stop)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def ensure(self) -> None:
        with self._lock:
            self._last = time.time()
            if self.running():
                self._arm()
                return
            self._start()
            self._arm()

    def _start(self) -> None:
        f = files(self.cfg)
        if not os.path.isfile(f["exe"]) or not os.path.isfile(f["model"]):
            raise PV.ProviderError(PV.UNKNOWN, "la IA del equipo no está instalada")
        self.port = free_port()
        self.key = secrets.token_urlsafe(32)
        self.vision = os.path.isfile(f["mmproj"])
        os.makedirs(self.log_dir, exist_ok=True)
        fd, keyfile = tempfile.mkstemp(prefix="pf-llama-", suffix=".key")
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write(self.key + "\n")
        args = [f["exe"], "-m", f["model"], "--host", "127.0.0.1", "--port", str(self.port),
                "--api-key-file", keyfile, "-c", str(self.ctx), "-ngl", "999", "--jinja", "--no-webui",
                "--offline", "-np", "1", "--log-file", os.path.join(self.log_dir, "servidor.log")]
        if self.vision:
            args += ["--mmproj", f["mmproj"]]
        args += list(self.extra)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, creationflags=flags)
            self._wait_ready()
        except Exception:
            self.stop()
            raise
        finally:
            try:
                os.remove(keyfile)
            except OSError:
                pass
        self.started = time.time()

    def _wait_ready(self) -> None:
        end = time.time() + READY_TIMEOUT
        while time.time() < end:
            if self.proc is None or self.proc.poll() is not None:
                raise PV.ProviderError(PV.SERVER, "la IA del equipo no ha arrancado")
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=2) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.5)
        raise PV.ProviderError(PV.SERVER, "la IA del equipo tarda demasiado en arrancar")

    def _arm(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        if self.idle and self.idle > 0:
            self._timer = threading.Timer(self.idle, self._idle_check)
            self._timer.daemon = True
            self._timer.start()

    def _idle_check(self) -> None:
        with self._lock:
            if time.time() - self._last >= self.idle - 0.5:
                self.stop()
            else:
                self._arm()

    def touch(self) -> None:
        self._last = time.time()

    def stop(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            p, self.proc = self.proc, None
            self.key = ""
            if p is not None and p.poll() is None:
                p.terminate()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()

    def memory_mb(self) -> float:
        """Memoria del proceso (conjunto de trabajo), para la batería; 0 si no se puede leer."""
        if not self.running():
            return 0.0
        if os.name != "nt":                       # en Mac, la de ahora: el sistema no dice el máximo de otro proceso
            try:
                return int(subprocess.run(["ps", "-o", "rss=", "-p", str(self.proc.pid)], capture_output=True, timeout=5).stdout) / 1024
            except (OSError, ValueError, subprocess.SubprocessError):
                return 0.0
        try:
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            h = ctypes.windll.kernel32.OpenProcess(0x0410, False, self.proc.pid)
            m = PMC()
            m.cb = ctypes.sizeof(m)
            ok = ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(m), m.cb)
            ctypes.windll.kernel32.CloseHandle(h)
            return m.PeakWorkingSetSize / 2 ** 20 if ok else 0.0
        except Exception:  # noqa: BLE001
            return 0.0


def _http(url: str, body: dict, headers: dict, timeout: float):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except ValueError:
            return e.code, {}


class Local(PV.Provider):
    id = "local"
    name = "IA en tu equipo"
    default_model = MODEL
    local = True
    needs_key = False
    small = True                   # modelo pequeño: el bucle lo lleva paso a paso
    tools = True

    def __init__(self, server: LlamaServer | None = None, cfg_dir: str = "", transport=None, grammar=None):
        self.server = server or LlamaServer(cfg_dir)
        self.transport = transport or _http
        self.models = {MODEL: PV.Price(0.0, 0.0, 0.0, 0.0, "en tu equipo")}
        # Llamadas obligadas por el esquema (tool_grammar.py). Por defecto con el servidor de verdad; con un transporte
        # de pruebas, solo si se pide.
        self.grammar = (transport is None) if grammar is None else bool(grammar)
        self.grammar_used = 0                       # turnos generados con la gramática (para la batería)
        self.grammar_fallbacks = 0                  # turnos en que no se pudo y fue por el camino de siempre

    @property
    def vision(self) -> bool:      # solo si está el proyector de imágenes
        return os.path.isfile(files(self.server.cfg)["mmproj"])

    def destination(self) -> str:
        return "nadie: se queda en tu equipo"

    # ------------------------------------------------------------------ traducir (formato de OpenAI)
    @staticmethod
    def _image(img: PV.Image) -> dict:
        import base64
        return {"type": "image_url",
                "image_url": {"url": "data:image/png;base64," + base64.b64encode(img.png).decode("ascii")}}

    def messages(self, req: PV.Request) -> list:
        out = [{"role": "system", "content": req.system}] if req.system else []
        for m in req.messages:
            if m.role == PV.ASSISTANT:
                text = "".join(p.text for p in m.parts if isinstance(p, PV.Text))
                calls = [{"id": p.id, "type": "function",
                          "function": {"name": p.name, "arguments": json.dumps(p.args, ensure_ascii=False)}}
                         for p in m.parts if isinstance(p, PV.Call)]
                msg = {"role": "assistant", "content": text}
                if calls:
                    msg["tool_calls"] = calls
                out.append(msg)
                continue
            later, content = [], []
            for p in m.parts:
                if isinstance(p, PV.Result):
                    out.append({"role": "tool", "tool_call_id": p.call_id, "content": p.text or "(sin texto)"})
                    if p.image is not None and self.vision:
                        later.append(self._image(p.image))
                elif isinstance(p, PV.Text):
                    content.append({"type": "text", "text": p.text})
                elif isinstance(p, PV.Image) and self.vision:
                    content.append(self._image(p))
            if later:                                   # las imágenes de una herramienta van como mensaje aparte
                content = [{"type": "text", "text": "Imagen que devuelve la herramienta:"}] + later + content
            if content:
                out.append({"role": "user", "content": content})
        return out

    def body(self, req: PV.Request) -> dict:
        b = {"model": req.model, "messages": self.messages(req), "max_tokens": int(req.max_output),
             "temperature": 0.6, "chat_template_kwargs": {"enable_thinking": False}}
        if req.tools:
            b["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                            "parameters": t.schema}} for t in req.tools]
            b["tool_choice"] = "required" if self.small else "auto"   # sin texto suelto: pregunta con ask_person
        return b

    def send(self, req: PV.Request, cancel=None) -> PV.Turn:
        if cancel is not None and cancel():
            raise PV.ProviderError(PV.NETWORK, "cancelado")
        self.server.ensure()
        headers = {"content-type": "application/json", "authorization": "Bearer " + self.server.key}
        if self._grammar_ok(req):
            try:
                t = self._send_grammar(req, headers)
            except PV.ProviderError:
                t = None
            if t is not None:
                self.grammar_used += 1
                return t
            self.grammar_fallbacks += 1
        try:
            status, p = self.transport(self.server.url + "/v1/chat/completions", self.body(req), headers, TIMEOUT)
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise PV.ProviderError(PV.SERVER, type(e).__name__)
        finally:
            self.server.touch()
        if not 200 <= status < 300:
            err = (p or {}).get("error") or {}
            raise PV.ProviderError(PV.SERVER if status >= 500 else PV.UNKNOWN,
                                   str(err.get("type") or err.get("message") or f"HTTP {status}")[:120], status=status)
        ch = ((p or {}).get("choices") or [{}])[0]
        msg = ch.get("message") or {}
        calls = []
        for i, c in enumerate(msg.get("tool_calls") or []):
            fn = c.get("function") or {}
            raw = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
                if not isinstance(args, dict):
                    raise ValueError
            except (ValueError, TypeError):
                args = {"__invalid_json__": str(raw)[:500]}
            calls.append(PV.Call(c.get("id") or f"l{int(time.time() * 1000)}_{i}", fn.get("name", ""), args))
        stop = PV.TOOLS if calls else STOPS.get(ch.get("finish_reason", ""), PV.OTHER)
        u = (p or {}).get("usage") or {}
        usage = PV.Usage(int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0), 0, 0)
        return PV.Turn(text=msg.get("content") or "", calls=calls, stop=stop, usage=usage, model=req.model)

    # ------------------------------------------------------------------ con la gramática (tool_grammar.py)
    def _grammar_ok(self, req: PV.Request) -> bool:
        if not (self.grammar and self.small and req.tools):
            return False
        for m in req.messages:            # con imágenes, el camino de siempre (/completion no lleva el proyector)
            for p in m.parts:
                if isinstance(p, PV.Image) or getattr(p, "image", None) is not None:
                    return False
        return True

    def _send_grammar(self, req: PV.Request, headers: dict) -> PV.Turn | None:
        from ai_system import tool_grammar as TG
        b = self.body(req)
        try:
            status, p = self.transport(self.server.url + "/apply-template",
                                       {"messages": b["messages"], "tools": b["tools"],
                                        "chat_template_kwargs": b["chat_template_kwargs"]}, headers, TIMEOUT)
            prompt = (p or {}).get("prompt") if 200 <= status < 300 else None
            if not isinstance(prompt, str) or not prompt:
                return None
            status, p = self.transport(self.server.url + "/completion",
                                       {"prompt": prompt, "grammar": TG.grammar(req.tools),
                                        "n_predict": int(req.max_output), "temperature": b["temperature"],
                                        "cache_prompt": True}, headers, TIMEOUT)
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise PV.ProviderError(PV.SERVER, type(e).__name__)
        finally:
            self.server.touch()
        if not 200 <= status < 300 or not isinstance((p or {}).get("content"), str):
            return None
        text, found = TG.parse(p["content"], req.tools)
        stamp = int(time.time() * 1000)
        calls = [PV.Call(f"g{stamp}_{i}", name, args) for i, (name, args) in enumerate(found)]
        stop = PV.TOOLS if calls else (PV.LENGTH if p.get("stop_type") == "limit" else PV.OTHER)
        usage = PV.Usage(int(p.get("tokens_evaluated") or 0), int(p.get("tokens_predicted") or 0), 0, 0)
        return PV.Turn(text=text, calls=calls, stop=stop, usage=usage, model=req.model)
