"""Recibir las fotos del móvil por la red de casa (sin Qt, sin internet). El PC enseña un QR; el móvil lo lee y envía.

    r = Receiver(on_event=…); r.start(); r.url        # lo que va en el QR
    r.arrival()                                       # package.Arrival con lo que ha llegado hasta ahora
    r.stop()

- Solo recibe, solo mientras la ventana está abierta y solo `MINUTES` minutos; el código es nuevo cada vez y vale para un envío. A los `STRIKES`
  códigos equivocados se cierra.
- Desde la app todo va cifrado con la clave del QR, que va detrás de «#» y nunca viaja por la red. La página para cualquier móvil no puede cifrar (el
  navegador no le deja sin HTTPS): sirve solo para un objeto, y lo dice.
- Cada foto llega con su SHA-256 y se comprueba; al reintentar, solo se envía lo que falta. Las fotos esperan en memoria: nada toca el disco hasta que
  quien llama guarda el escaneo, y un rostro o un cuerpo se guarda cifrado.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import socket
import threading
import time

from scan import crypt as X
from scan import package as PK
from scan import photo as PH
from scan.cameras import ScanError

MINUTES, STRIKES = 30, 20
MOST_ALL = 3_000_000_000                     # todo lo que se guarda en memoria
PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "scan", "pagina.html")


def lan_address() -> str:
    """La dirección de este PC en la red de casa: la de la salida por defecto (no se envía nada)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def is_home(ip: str) -> bool:
    """Una red privada: nunca se escucha en una dirección de internet."""
    a = [int(x) for x in ip.split(".")] if re.fullmatch(r"(\d{1,3}\.){3}\d{1,3}", ip) else [0]
    return a[0] in (10, 127) or a[:2] == [192, 168] or (a[0] == 172 and len(a) > 1 and 16 <= a[1] <= 31)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads, allow_reuse_address = True, False
    request_queue_size = 16
    owner: "Receiver"

    def handle_error(self, _request, _address):                                              # un móvil que se va a mitad no es un error nuestro
        pass


class Receiver:
    def __init__(self, on_event=None, kinds=("object",), address: str = "", port: int = 0, minutes: float = MINUTES, now=time.monotonic):
        self.on_event, self.kinds, self.now = on_event or (lambda _k, _d: None), tuple(kinds), now
        self.key, self.token, self.pair = X.new_key(), secrets.token_urlsafe(18), secrets.token_hex(8)
        self.until = now() + minutes * 60
        self.address, self.port = address or lan_address(), port
        self.info: dict | None = None
        self.sealed = False                                                                  # si ha llegado cifrado desde la app
        self.photos: dict[str, bytes] = {}
        self.why: dict[str, str] = {}
        self.done, self.strikes, self.size = False, 0, 0
        self.lock, self.srv = threading.RLock(), None

    # ------------------------------------------------------------------ para la ventana
    def start(self) -> None:
        if not is_home(self.address):
            raise ScanError("Este PC no está en una red de casa. Conéctalo a la misma Wi-Fi que el móvil, o pasa las fotos con un archivo.")
        try:
            self.srv = _Server((self.address, self.port), _Handler)
        except OSError:
            raise ScanError("No se ha podido abrir la recepción en este PC. Pasa las fotos con un archivo.") from None
        self.srv.owner, self.port = self, self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True, name="escaneo-recibir").start()

    def stop(self) -> None:
        s, self.srv = self.srv, None
        if s is not None:
            s.shutdown()
            s.server_close()

    @property
    def url(self) -> str:
        return f"http://{self.address}:{self.port}/{self.token}#k={_b64(self.key)}&p={self.pair}"

    @property
    def left(self) -> float:
        return max(0.0, self.until - self.now())

    def qr(self, side: int = 8):
        """El QR en un `ndarray` de grises, con su margen."""
        import cv2
        import numpy as np
        a = cv2.QRCodeEncoder.create().encode(self.url)
        a = np.pad(a, max(0, 4 - int(np.argmax((a < 128).any(1)))), constant_values=255)
        return np.kron(a, np.ones((side, side), np.uint8))

    def arrival(self) -> PK.Arrival | None:
        with self.lock:
            if self.info is None:
                return None
            bad = [{"file": r["file"], "why": self.why.get(r["file"], "no ha llegado")} for r in self.info["photos"] if r["file"] not in self.photos]
            return PK.Arrival(self.info, dict(self.photos), bad)

    # ------------------------------------------------------------------ lo que llega
    def _tell(self, kind: str) -> None:
        a = self.arrival()
        self.on_event(kind, {"have": len(a.photos) if a else 0, "of": a.expected if a else 0, "text": a.text() if a else ""})

    def open(self, name: str, body: bytes) -> bytes:
        try:
            return X.unseal(self.key, body, name.encode())
        except X.CryptError:
            raise ScanError("ha llegado cambiada o cortada") from None

    def begin(self, body: bytes, sealed: bool) -> list[str]:
        """La lista de fotos. Devuelve las que faltan por enviar."""
        try:
            d = json.loads((self.open("scan.json", body) if sealed else body).decode("utf-8"))
        except ValueError:
            raise ScanError("Este escaneo está dañado. Vuelve a enviarlo.") from None
        info = PK.clean_info(d)
        if info["kind"] not in self.kinds:
            raise ScanError(f"En el PC no se está esperando un escaneo de «{PK.KINDS[info['kind']]}».")
        if info["kind"] in PK.PRIVATE and not sealed:
            raise ScanError("Un rostro o un cuerpo solo se envían desde la app, cifrados.")
        with self.lock:
            if self.done:
                raise ScanError("Este código ya se ha usado. Pide otro en el PC.")
            if self.info is not None and (self.info["id"] != info["id"] or self.info["kind"] != info["kind"]):
                raise ScanError("Este código ya lo está usando otro envío. Pide otro en el PC.")
            want = {r["file"]: r["sha256"] for r in info["photos"]}
            old = {r["file"]: r["sha256"] for r in self.info["photos"]} if self.info else {}
            self.photos = {n: b for n, b in self.photos.items() if want.get(n) == old.get(n)}
            self.info, self.sealed = info, sealed
            missing = [n for n in want if n not in self.photos]
        self._tell("begin")
        return missing

    def photo(self, name: str, body: bytes) -> None:
        with self.lock:
            row = next((r for r in (self.info or {"photos": []})["photos"] if r["file"] == name), None)
            if row is None or self.done:
                raise ScanError("Esa foto no se espera.")
            sealed = self.sealed
        try:
            b = PK.check(row, self.open(name, body) if sealed else body)
        except ScanError as e:
            with self.lock:
                self.why[name] = str(e)
            self._tell("bad")
            raise
        with self.lock:
            size = self.size + len(b) - len(self.photos.get(name, b""))
            if size > MOST_ALL:
                raise ScanError("Son demasiadas fotos para un envío.")
            self.size, self.photos[name] = size, b
            self.why.pop(name, None)
        self._tell("photo")

    def finish(self) -> dict:
        a = self.arrival()
        if a is None or not a.photos:
            raise ScanError("No ha llegado ninguna foto.")
        if not a.bad:                                                                        # a medias, el móvil puede seguir enviando
            with self.lock:
                again, self.done = self.done, True
            if not again:
                self._tell("done")
        return {"have": len(a.photos), "of": a.expected, "missing": [b["file"] for b in a.bad], "text": a.text()}


class _Handler(http.server.BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version, timeout = "PhootFlow", "", "HTTP/1.1", 30

    def log_message(self, *_a):                                                              # ni direcciones ni códigos en ningún registro
        pass

    def _send(self, code: int, body: bytes, kind: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("Referrer-Policy", "no-referrer"), ("Access-Control-Allow-Origin", "*"), ("X-Frame-Options", "DENY"),
                     ("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src 'self'")):
            self.send_header(k, v)
        if code >= 400:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, **d) -> None:
        self._send(code, json.dumps(d, ensure_ascii=False).encode())

    def _ours(self) -> list[str] | None:
        """El camino tras el código, si el código es el bueno y no ha caducado."""
        r = self.server.owner
        host = (self.headers.get("Host") or "").strip()
        parts = self.path.split("?")[0].strip("/").split("/")
        if host != f"{r.address}:{r.port}" or r.left <= 0 or r.strikes >= STRIKES or not hmac.compare_digest(parts[0].encode(), r.token.encode()):
            if r.left > 0 and host:
                r.strikes += parts[0] not in ("", "favicon.ico", r.token)
            self._json(404 if r.left > 0 else 410, error="Este código no vale o ha caducado. Pide otro en el PC.")
            return None
        return parts[1:]

    def do_OPTIONS(self):  # noqa: N802
        self.send_response(204)
        for k, v in (("Access-Control-Allow-Origin", "*"), ("Access-Control-Allow-Methods", "GET, PUT, POST"), ("Access-Control-Allow-Headers", "content-type, x-sealed"),
                     ("Access-Control-Allow-Private-Network", "true"), ("Access-Control-Allow-Local-Network", "true"), ("Access-Control-Max-Age", "600"), ("Content-Length", "0")):
            self.send_header(k, v)
        self.end_headers()

    def do_GET(self):  # noqa: N802
        p = self._ours()
        if p is None:
            return
        if p == []:
            with open(PAGE, "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if p == ["hola"]:
            return self._json(200, app="PhootFlow", kinds=list(self.server.owner.kinds))
        self._json(404, error="No existe.")

    def _body(self, most: int) -> bytes | None:
        try:
            n = int(self.headers.get("Content-Length") or -1)
        except ValueError:
            n = -1
        if not 0 <= n <= most:
            self._json(413 if n > most else 411, error="Es demasiado grande.")
            return None
        b = self.rfile.read(n)
        if len(b) != n:
            self.close_connection = True
            return None
        return b

    def _put(self) -> None:
        p = self._ours()
        if p is None:
            return
        r, name = self.server.owner, "/".join(p)
        b = self._body(PK.MOST_JSON if name in ("lista", "fin") else PH.MOST_BYTES + 64)
        if b is None:
            return
        try:
            if name == "lista":
                return self._json(200, missing=r.begin(b, self.headers.get("X-Sealed") == "1"))
            if name == "fin":
                return self._json(200, **r.finish())
            if PK.NAME.fullmatch(name):
                r.photo(name, b)
                return self._json(200, ok=True)
            self._json(404, error="No existe.")
        except ScanError as e:
            self._json(422, error=str(e))

    do_PUT = do_POST = _put


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()
