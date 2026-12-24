"""Las fotos que manda el móvil a este PC por la red del local (sin Qt, sin internet; D-346): la app PhootFlow Cámara, o cualquier móvil
desde su navegador (la tarjeta en un lector por cable, y se eligen los archivos).

    r = Receiver(sesion.inbox(), {"token": …, "key": …}, done); r.start(); r.url      # lo que va en el QR
    r.stop()

- La app cifra cada trozo con la clave del QR, que va detrás de «#» y nunca viaja (AES-256-GCM, `scan.crypt`). El navegador no puede cifrar
  sin HTTPS: la página lo dice antes de enviar.
- Trozo a trozo y desde donde se quedó: con mala Wi-Fi, o con la app cerrada a mitad, no se empieza de cero. Cada foto se comprueba entera
  (SHA-256) y solo entonces aparece en la bandeja.
- `done` recuerda las que ya llegaron (por nombre, tamaño y fecha): volver a elegir la tarjeta entera solo manda las nuevas.
- Solo recibe: no enseña ni deja bajar nada. Contrato en `PhootFlow Capture Live/docs/CONTRATO.md`.
"""
from __future__ import annotations

import base64
import hmac
import http.server
import json
import os
import re
import secrets
import shutil
import threading
import time

from scan import crypt as X
from scan.receive import is_home, lan_address

from . import ftp as F
from . import ingest as G
from . import watch as W

PORT = 2180
CHUNK = 4 << 20                                             # lo más grande que se acepta de una vez
MOST_JSON = 4 << 20
STRIKES, BLOCK = 20, 60.0
PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "live", "recibir.html")
ID = re.compile(r"[A-Za-z0-9_-]{16,64}")


class PhoneError(Exception):
    def __init__(self, status: int, code: str, **more):
        super().__init__(code)
        self.status, self.body = status, dict(more, error=code)


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def new_keys() -> dict:
    return {"token": secrets.token_urlsafe(18), "key": b64(X.new_key())}


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads, allow_reuse_address = True, False
    request_queue_size = 32
    owner: "Receiver"

    def handle_error(self, _request, _address):
        pass


class Receiver:
    def __init__(self, inbox: str, keys: dict, done=None, title: str = "", on_event=None, address: str = "", port: int = PORT,
                 min_free: int = 1 << 30, now=time.monotonic):
        """`done` = dónde se recuerda lo recibido: objeto con `get(id)` y `put(id, sha)`."""
        self.inbox, self.token, self.title = inbox, keys["token"], title
        self.key = base64.urlsafe_b64decode(keys["key"] + "=")
        self.done, self.on_event = done or _Memory(), on_event or (lambda _k, _d: None)
        self.address, self.port, self.min_free, self.now = address or lan_address(), port, min_free, now
        self.phones: dict[str, dict] = {}                   # móvil -> {name, photos, at, left, refused, app}
        self.lk = threading.Lock()
        self.files: dict[str, threading.Lock] = {}          # un trozo de cada foto a la vez
        self.bad: dict[str, tuple[int, float]] = {}
        self.srv = None

    def start(self) -> None:
        if not is_home(self.address):
            raise OSError("Este PC no está en una red privada")
        self.srv = _Server((self.address, self.port), _Handler)
        self.srv.owner, self.port = self, self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True, name="directo-movil").start()

    def stop(self) -> None:
        s, self.srv = self.srv, None
        if s is not None:
            s.shutdown()
            s.server_close()

    @property
    def url(self) -> str:
        return f"http://{self.address}:{self.port}/{self.token}#k={b64(self.key)}"

    # -------------------------------------------------------------- quién llama
    def strike(self, ip: str) -> None:
        with self.lk:
            n, _t = self.bad.get(ip, (0, 0.0))
            self.bad[ip] = (n + 1, self.now() + BLOCK)

    def blocked(self, ip: str) -> bool:
        with self.lk:
            n, until = self.bad.get(ip, (0, 0.0))
            if n >= STRIKES and self.now() >= until:
                self.bad.pop(ip)
                return False
            return n >= STRIKES

    def _tell(self, kind: str, phone: str, **d) -> None:
        with self.lk:
            p = self.phones.setdefault(phone, {"name": "", "photos": 0, "at": 0.0, "left": 0, "refused": 0, "app": False})
            if kind == "hello":
                p["name"] = d["name"]
            elif kind == "list":
                p["left"], p["refused"] = d["left"], d["refused"]
            elif kind == "photo":
                p["photos"] += 1
                p["left"] = max(0, p["left"] - 1)
            p["at"] = time.time()
        try:
            self.on_event(kind, dict(d, phone=phone))
        except Exception:                                   # la ventana no puede cortar el envío
            pass

    # -------------------------------------------------------------- órdenes
    def _dir(self, phone: str) -> str:
        return os.path.join(self.inbox, "movil " + phone[:16])

    def _part(self, phone: str, fid: str) -> str:
        return os.path.join(self._dir(phone), f".{fid}{G.PART}")

    def _have(self, phone: str, fid: str) -> int:
        if self.done.get(fid):
            return -1
        try:
            return os.path.getsize(self._part(phone, fid))
        except OSError:
            return 0

    def hello(self, phone: str, d: dict) -> dict:
        self._tell("hello", phone, name=str(d.get("device") or "")[:40])
        return {"app": "PhootFlow", "title": self.title}

    def list(self, phone: str, d: dict) -> dict:
        """Cuánto hay de cada una: −1 = ya llegó entera."""
        have, no = {}, []
        for f in (d.get("files") if isinstance(d.get("files"), list) else [])[:20000]:
            fid = str(f.get("id")) if isinstance(f, dict) else ""
            if not ID.fullmatch(fid):
                raise PhoneError(400, "id")
            if not W.is_photo(F._clean(str(f.get("name") or ""))):
                no.append(fid)
            else:
                have[fid] = self._have(phone, fid)
        self._tell("list", phone, left=sum(n >= 0 for n in have.values()), refused=len(no))
        return {"have": have, "refused": no}

    def chunk(self, phone: str, fid: str, offset: int, b: bytes) -> dict:
        with self._one(fid):
            have = self._have(phone, fid)
            if have == -1 or offset != have:
                return {"next": have}                       # no es un fallo: el móvil sigue desde ahí
            try:
                if shutil.disk_usage(self.inbox).free < self.min_free:
                    raise PhoneError(507, "full")
                os.makedirs(self._dir(phone), exist_ok=True)
                if offset + len(b) > F.MOST:
                    raise PhoneError(413, "too_big")
                with open(self._part(phone, fid), "ab") as f:
                    f.write(b)
            except OSError as e:
                raise PhoneError(507 if e.errno == 28 or getattr(e, "winerror", 0) in (39, 112) else 500, "disk") from None
            return {"next": offset + len(b)}

    def finish(self, phone: str, fid: str, d: dict) -> dict:
        name = F._clean(str(d.get("name") or ""))
        sha = str(d.get("sha256") or "")
        if not W.is_photo(name):
            raise PhoneError(422, "not_a_photo")
        with self._one(fid):
            if self.done.get(fid):
                return {"ok": True}
            part = self._part(phone, fid)
            if not os.path.exists(part):
                raise PhoneError(409, "missing", next=0)
            if G.sha_file(part) != sha:
                os.remove(part)                             # se cambió o se cortó por el camino: de nuevo
                raise PhoneError(422, "changed", next=0)
            with open(part, "r+b") as f:
                os.fsync(f.fileno())
            folder = self._dir(phone)
            if os.path.exists(os.path.join(folder, name)):  # otra con ese nombre aún sin pasar (dos tarjetas)
                folder = os.path.join(folder, fid[:16])
                os.makedirs(folder, exist_ok=True)
            t = d.get("mtime")
            if isinstance(t, (int, float)) and 0 < t < 4e12:
                os.utime(part, (t / 1000, t / 1000))
            size = os.path.getsize(part)
            os.replace(part, os.path.join(folder, name))
            self.done.put(fid, sha)
        with self.lk:
            self.files.pop(fid, None)
        self._tell("photo", phone, name=name, size=size)
        return {"ok": True}

    def _one(self, fid: str) -> threading.Lock:
        with self.lk:
            return self.files.setdefault(fid, threading.Lock())


class _Memory(dict):
    put = dict.__setitem__


class StoreDone:
    """`done` en `directo.json` del evento."""

    def __init__(self, store):
        self.store = store

    def get(self, fid: str):
        return self.store.get("phone_done", fid)

    def put(self, fid: str, sha: str) -> None:
        self.store.put("phone_done", fid, sha[:16])
        try:
            self.store.flush()
        except OSError:
            pass


class _Handler(http.server.BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version, timeout = "PhootFlow", "", "HTTP/1.1", 60

    def log_message(self, *_a):
        pass

    def _send(self, code: int, body: bytes, kind: str = "application/json; charset=utf-8", shut: bool = False) -> None:
        self.send_response(code)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
                     ("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'self'")):
            self.send_header(k, v)
        if shut:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _path(self) -> list[str] | None:
        r, ip = self.server.owner, self.client_address[0]
        parts = self.path.split("?")[0].strip("/").split("/")
        good = self.headers.get("Host", "").strip() == f"{r.address}:{r.port}" and hmac.compare_digest(parts[0].encode(), r.token.encode())
        if good and not r.blocked(ip):
            return parts[1:]
        if not good and parts[0] not in ("", "favicon.ico"):
            r.strike(ip)
        self._send(404, b'{"error": "code"}', shut=True)
        return None

    def do_GET(self):  # noqa: N802
        if self._path() == []:
            with open(PAGE, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif not self.close_connection:
            self._send(404, b"{}")

    def do_POST(self):  # noqa: N802
        p = self._path()
        if p is None:
            return
        r, phone = self.server.owner, self.headers.get("X-Movil", "")
        sealed, name = self.headers.get("X-Sealed") == "1", "/".join(p)
        try:
            n = int(self.headers.get("Content-Length") or -1)
        except ValueError:
            n = -1
        if not ID.fullmatch(phone) or not 0 <= n <= max(CHUNK, MOST_JSON) + 64:
            return self._send(400, b'{"error": "request"}', shut=True)
        b = self.rfile.read(n)
        if len(b) != n:
            self.close_connection = True
            return
        try:
            if sealed:
                try:
                    b = X.unseal(r.key, b, f"{phone}/{name}".encode())
                except X.CryptError:
                    raise PhoneError(422, "key") from None
            out, code = self._do(r, phone, p, b), 200
            if phone in r.phones:
                r.phones[phone]["app"] = sealed
        except PhoneError as e:
            out, code = e.body, e.status
        data = json.dumps(out, ensure_ascii=False).encode()
        if sealed:                                          # la respuesta también: así el móvil sabe que es este PC
            data = X.seal(r.key, data, f"r/{phone}/{name}".encode())
        self._send(code, data, "application/octet-stream" if sealed else "application/json; charset=utf-8")
    do_PUT = do_POST

    @staticmethod
    def _do(r: Receiver, phone: str, p: list[str], b: bytes) -> dict:
        if len(p) == 3 and p[0] == "foto" and ID.fullmatch(p[1]) and p[2].isdigit() and len(p[2]) < 12:
            return r.chunk(phone, p[1], int(p[2]), b)
        try:
            d = json.loads(b.decode("utf-8") or "{}")
        except ValueError:
            d = None
        if not isinstance(d, dict):
            raise PhoneError(400, "json")
        if p == ["hola"]:
            return r.hello(phone, d)
        if p == ["lista"]:
            return r.list(phone, d)
        if len(p) == 2 and p[0] == "fin" and ID.fullmatch(p[1]):
            return r.finish(phone, p[1], d)
        raise PhoneError(404, "path")
