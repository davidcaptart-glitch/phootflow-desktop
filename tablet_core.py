"""La tablet como pantalla y lápiz de PhootFlow, la parte sin Qt (D-388, D-416; la ventana, en `tablet_ui`).

- `Link` = el servidor: una página (`assets/tablet/tablet.html`) y un WebSocket propio, sin librerías. Escucha solo en este PC (por cable,
  con `adb reverse`) o solo en la dirección de la red privada (wifi de casa). Apagado hasta que se pide; al cerrar no queda nada.
- **Emparejar**: la clave del código vale una vez y `TOKEN_LIFE`; la tablet enseña un número y en el PC se acepta. Una sola tablet. Al
  aceptarla recibe otra clave, que solo vive en memoria, para volver sola si se corta. Se miran `Host` y `Origin`.
- `Stream` = la imagen: compara con la anterior por cuadros de `TILE`, manda en JPEG solo lo que cambia y espera a que la tablet lo pinte
  (`MOST` en camino). Si tarda, baja la calidad; con la imagen quieta, repasa a buena calidad lo que salió peor.
- `Adb` = el cable: solo si adb ya está en el PC, y solo al pedirlo. No descarga ni instala nada.

Por wifi va sin cifrar (`http`): se dice en la ventana y no se ofrece en redes públicas.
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
import shutil
import socket
import statistics
import struct
import subprocess
import threading
import time
from collections import deque

from scan.receive import is_home

PORT = 2191
TOKEN_LIFE = 600.0                       # s que vale el código sin usar
ASK_LIFE = 120.0                         # s que la tablet espera a que la aceptes
QUIET = 6.0                              # s sin saber nada de la tablet = se ha ido
MOST_MSG = 1 << 16
BAD = 20                                 # intentos con mala clave antes de cerrar
TILE = 64
MOST = 2                                 # imágenes en camino a la vez
LEVELS = ((88, 1.0), (75, 1.0), (60, 1.0), (50, .7), (42, .5))    # calidad del JPEG y tamaño
FINE = 94
CALM = .22                               # s con la imagen quieta para repasarla
PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "tablet", "tablet.html")
_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


# ---------------------------------------------------------------------- WebSocket
class Closed(Exception):
    pass


class Sock:
    """Un WebSocket del lado del servidor: mensajes cortos de texto que llegan, texto y binario que salen."""

    def __init__(self, conn, rfile):
        self.conn, self.r, self.lk, self.open = conn, rfile, threading.Lock(), True

    def _read(self, n: int) -> bytes:
        b = self.r.read(n)
        if b is None or len(b) < n:
            raise Closed
        return b

    def recv(self) -> str:
        """El siguiente mensaje de texto; `Closed` si se va o no cumple el protocolo; `TimeoutError` si calla."""
        while True:
            a, b = self._read(2)
            op, n = a & 15, b & 127
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            if not a & 0x80 or not b & 0x80 or n > MOST_MSG:       # partido, sin máscara o enorme: no es nuestra página
                raise Closed
            mask = self._read(4)
            d = self._read(n)
            d = (int.from_bytes(d, "big") ^ int.from_bytes((mask * (n // 4 + 1))[:n], "big")).to_bytes(n, "big")
            if op == 8:
                raise Closed
            if op == 9:
                self._send(10, d[:125])
            elif op == 1:
                try:
                    return d.decode("utf-8")
                except UnicodeDecodeError:
                    raise Closed from None

    def _send(self, op: int, d: bytes) -> None:
        n = len(d)
        h = bytes([0x80 | op]) + (bytes([n]) if n < 126 else struct.pack(">BH", 126, n) if n < 65536 else struct.pack(">BQ", 127, n))
        try:
            with self.lk:
                self.conn.sendall(h + d)
        except OSError:
            self.close()
            raise Closed from None

    def text(self, **kw) -> None:
        self._send(1, json.dumps(kw, ensure_ascii=False).encode("utf-8"))

    def binary(self, d: bytes) -> None:
        self._send(2, d)

    def close(self) -> None:
        self.open = False
        try:
            self.conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def accept_key(k: str) -> str:
    return base64.b64encode(hashlib.sha1((k + _GUID).encode()).digest()).decode()


# ---------------------------------------------------------------------- imagen
def changed(a, b):
    """Qué cuadros de `TILE` cambian entre dos imágenes BGRA iguales de tamaño: matriz de sí o no."""
    import numpy as np
    h, w = a.shape[:2]
    d = a.view(np.uint32)[..., 0] != b.view(np.uint32)[..., 0]
    ys, xs = np.arange(0, h, TILE), np.arange(0, w, TILE)
    return np.logical_or.reduceat(np.logical_or.reduceat(d, ys, 0), xs, 1)


def rects(m) -> list[tuple[int, int, int, int]]:
    """Los cuadros marcados, juntos en pocos rectángulos (x, y, ancho, alto en cuadros)."""
    out, live = [], {}
    for y, row in enumerate(m):
        runs, x, n = [], 0, len(row)
        while x < n:
            if row[x]:
                a = x
                while x < n and row[x]:
                    x += 1
                runs.append((a, x - a))
            else:
                x += 1
        now = {}
        for r in runs:
            i = live.get(r)
            if i is None:
                now[r] = len(out)
                out.append([r[0], y, r[1], 1])
            else:
                out[i][3] += 1
                now[r] = i
        live = now
    return [tuple(r) for r in out]


class Stream:
    """Manda imágenes a la tablet desde su hilo. `offer(imagen BGRA, eco)` no espera; `ready()` = le cabe otra."""

    def __init__(self, sock: Sock, size=(0, 0), on_ready=None, now=time.monotonic):
        self.sock, self.size, self.on_ready, self.now = sock, size, on_ready or (lambda: None), now
        self.cv = threading.Condition()
        self.next = None
        self.last = None                                    # lo que ya tiene la tablet
        self.poor = None                                    # cuadros que salieron con poca calidad
        self.way: dict[int, float] = {}                     # en camino: número -> cuándo salió
        self.n = 0
        self.level = 0
        self.lat: deque = deque(maxlen=30)                  # ms del lápiz a verlo pintado
        self.trip: deque = deque(maxlen=30)                 # ms de una imagen: salir, llegar, pintarse y volver
        self.done: deque = deque(maxlen=240)                # cuándo se pintó cada una
        self.bytes = 0
        self._calm = self._judged = now()
        self.running = True
        self.t = threading.Thread(target=self._loop, name="tablet-imagen", daemon=True)
        self.t.start()

    def ready(self) -> bool:
        with self.cv:
            return self.running and self.next is None and len(self.way) < MOST

    def offer(self, image, echo: int = 0) -> None:
        with self.cv:
            self.next = (image, echo)
            self.cv.notify_all()

    def ack(self, n: int, lat=None) -> None:
        t = self.now()
        with self.cv:
            was = self.way.pop(n, None)
            if was is None:
                return
            self.trip.append((t - was) * 1000)
            self.done.append(t)
            if isinstance(lat, (int, float)) and 0 <= lat < 10000:
                self.lat.append(float(lat))
            self._judge(t)
            self.cv.notify_all()
        self.on_ready()

    def _judge(self, t: float) -> None:
        """La calidad sigue al retraso de la conexión: baja en cuanto se nota y sube despacio."""
        if len(self.trip) < 4 or t - self._judged < .4:
            return
        ms = statistics.median(list(self.trip)[-6:])
        if ms > 90 and self.level < len(LEVELS) - 1:
            self.level, self._judged = self.level + 1, t
        elif ms < 45 and self.level and t - self._judged > 3:
            self.level, self._judged = self.level - 1, t

    def fps(self) -> float:
        t = self.now()
        with self.cv:
            return float(sum(1 for x in self.done if t - x < 1))

    def latency(self) -> float | None:
        with self.cv:
            return statistics.median(self.lat) if self.lat else None

    def stop(self) -> None:
        with self.cv:
            self.running = False
            self.cv.notify_all()

    def _loop(self) -> None:
        try:
            while True:
                with self.cv:
                    while self.running and (self.next is None or len(self.way) >= MOST):
                        if self.next is None and not self.way and self.poor is not None and self.poor.any() and self.now() - self._calm >= CALM:
                            break
                        self.cv.wait(.08)
                    if not self.running:
                        return
                    job, self.next = self.next, None
                self._work(*job) if job else self._refine()
                if job:
                    self.on_ready()
        except Closed:
            pass
        finally:
            self.running = False

    def _fit(self, im):
        """Nunca más píxeles de los que tiene la tablet."""
        import cv2
        h, w = im.shape[:2]
        k = min(1.0, self.size[0] / w, self.size[1] / h) if all(self.size) else 1.0
        return im if k > .97 else cv2.resize(im, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)

    def _work(self, im, echo: int) -> None:
        import numpy as np
        im = np.ascontiguousarray(self._fit(im))
        if self.last is None or self.last.shape != im.shape:
            m = np.ones((-(-im.shape[0] // TILE), -(-im.shape[1] // TILE)), bool)
            self.poor = np.zeros_like(m)
        else:
            m = changed(im, self.last)
        self.last = im
        if not m.any():
            if echo:
                self._send([], echo, 0, 1.0)
            return
        self._calm = self.now()
        q, k = LEVELS[self.level]
        self.poor |= m
        self._send(rects(m), echo, q, k)

    def _refine(self) -> None:
        import numpy as np
        ij = np.argwhere(self.poor)[:120]                   # a trozos: si llega algo nuevo, pasa delante
        m = np.zeros_like(self.poor)
        m[ij[:, 0], ij[:, 1]] = True
        self.poor &= ~m
        self._send(rects(m), 0, FINE, 1.0)

    def _send(self, rs, echo: int, q: int, k: float) -> None:
        import cv2
        im = self.last
        H, W = im.shape[:2]
        head, body = [], []
        for x, y, w, h in rs:
            x, y, w, h = x * TILE, y * TILE, w * TILE, h * TILE
            w, h = min(w, W - x), min(h, H - y)
            a = cv2.cvtColor(im[y:y + h, x:x + w], cv2.COLOR_BGRA2BGR)
            if k < 1:
                a = cv2.resize(a, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
            opt = [cv2.IMWRITE_JPEG_QUALITY, q]
            if q >= FINE:
                opt += [cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444]
            j = cv2.imencode(".jpg", a, opt)[1].tobytes()
            head.append(struct.pack("<HHHHI", x, y, w, h, len(j)))
            body.append(j)
        self.n += 1
        d = struct.pack("<IIHHHH", self.n, echo & 0xffffffff, W, H, len(rs), 0) + b"".join(head) + b"".join(body)
        with self.cv:
            self.way[self.n] = self.now()
            self.bytes += len(d)
        self.sock.binary(d)


# ---------------------------------------------------------------------- servidor
class _Server(http.server.ThreadingHTTPServer):
    daemon_threads, allow_reuse_address = True, False
    owner: "Link"

    def handle_error(self, _request, _address):
        pass


class Link:
    """`on(qué, dato)` llega desde otros hilos: «ask» (número y nombre), «in» (tablet dentro), «msg» (dict), «out», «closed» (motivo)."""

    def __init__(self, on, address: str = "127.0.0.1", port: int = PORT, now=time.monotonic):
        if not is_home(address):
            raise ValueError("solo una red privada")
        self.on, self.address, self.now = on, address, now
        self.lk = threading.Lock()
        self.token, self.key = secrets.token_urlsafe(18), ""
        self.born, self.used, self.bad, self.closed = now(), False, 0, False
        self.asking: dict | None = None
        self.sock: Sock | None = None
        self.stream: Stream | None = None
        self.name = ""
        for p in ([port, 0] if port else [0]):
            try:
                self.srv = _Server((address, p), _Handler)
                break
            except OSError:
                if not p:
                    raise
        self.srv.owner = self
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": .2}, name="tablet", daemon=True).start()

    def url(self) -> str:
        return f"http://{'localhost' if self.address == '127.0.0.1' else self.address}:{self.port}/t/{self.token}"

    def fresh(self) -> bool:
        return not self.used and self.now() - self.born < TOKEN_LIFE

    def hosts(self) -> tuple:
        return (f"{self.address}:{self.port}",) + ((f"localhost:{self.port}",) if self.address == "127.0.0.1" else ())

    def answer(self, ok: bool) -> None:
        """Lo que se decide en el PC sobre la tablet que espera."""
        with self.lk:
            a = self.asking
        if a:
            a["ok"] = bool(ok)
            a["ev"].set()

    def again(self) -> None:
        """Otro código (el de antes se usó o caducó)."""
        with self.lk:
            self.token, self.born, self.used = secrets.token_urlsafe(18), self.now(), False

    def close(self, why: str = "") -> None:
        with self.lk:
            if self.closed:
                return
            self.closed, self.key = True, ""
            s, st = self.sock, self.stream
        self.answer(False)
        if st:
            st.stop()
        if s:
            try:
                s.text(t="bye")
                s.open = False
                s.conn.shutdown(socket.SHUT_WR)             # que le llegue la despedida; su hilo termina de cerrar
            except (Closed, OSError):
                pass
        threading.Thread(target=lambda: (self.srv.shutdown(), self.srv.server_close()), daemon=True).start()
        self.on("closed", why)

    # -------------------------------------------------------------- una conexión, en su hilo
    def serve(self, sock: Sock) -> None:
        sock.conn.settimeout(10)
        try:
            hi = json.loads(sock.recv())
            given = str(hi.get("k") or "")
            size = tuple(max(0, min(8192, int(hi.get(c) or 0))) for c in ("w", "h"))
            name = re.sub(r"[^\w .\-()]", "", str(hi.get("n") or ""))[:40] or "Tablet"
        except (ValueError, TypeError, AttributeError, OverflowError, TimeoutError, OSError):
            return
        back = bool(self.key) and hmac.compare_digest(given.encode(), self.key.encode())
        if not back and not self._pair(sock, given, name):
            return
        st = Stream(sock, size, lambda: self.on("ready", None))
        with self.lk:
            if self.closed:
                st.stop()
                return
            old, self.sock = self.sock, sock
            old_st, self.stream = self.stream, st
        if old_st:
            old_st.stop()
        if old:
            old.close()
        self.on("in", self.name)
        sock.conn.settimeout(QUIET)
        try:
            while True:
                m = json.loads(sock.recv())
                if not isinstance(m, dict):
                    return
                t = m.get("t")
                if t == "ping":
                    sock.text(t="pong", c=m.get("c"))
                elif t == "ack":
                    if isinstance(m.get("f"), int):
                        st.ack(m["f"], m.get("lat"))
                elif t == "size":
                    st.size = tuple(max(0, min(8192, int(m.get(c) or 0))) for c in ("w", "h"))
                    st.last = None
                    self.on("all", None)
                else:
                    self.on("msg", m)
        except (Closed, TimeoutError, OSError, ValueError, TypeError):
            pass
        finally:
            st.stop()
            sock.close()
            with self.lk:
                mine = self.sock is sock
                if mine:
                    self.sock = self.stream = None
            if mine and not self.closed:
                self.on("out", None)

    def _pair(self, sock: Sock, given: str, name: str) -> bool:
        with self.lk:
            good = self.fresh() and hmac.compare_digest(given.encode(), self.token.encode())
            if good:
                self.used = True                            # un solo uso, se acepte o no
                ask = self.asking = {"ev": threading.Event(), "ok": False}
            else:
                self.bad += 1
                many = self.bad >= BAD
        if not good:
            sock.text(t="no", why="old")
            if many:
                self.close("bad")
            return False
        n = f"{secrets.randbelow(9000) + 1000}"
        sock.text(t="wait", n=n)
        self.on("ask", (n, name))
        ask["ev"].wait(ASK_LIFE)
        with self.lk:
            self.asking = None
            ok = ask["ok"] and not self.closed
            if ok:
                self.key, self.name = secrets.token_urlsafe(32), name
        if not ok:
            sock.text(t="no", why="said")
            self.on("refused", None)
            return False
        sock.text(t="ok", k=self.key)
        return True


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version, server_version, sys_version = "HTTP/1.1", "PhootFlow", ""
    timeout = 15

    def log_message(self, *_a):                             # la clave va en la dirección: nunca a un registro
        pass

    def _send(self, code: int, body: bytes = b"") -> None:
        self.send_response(code)
        for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                     ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Connection", "close"),
                     ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src blob: data:; "
                                                 "connect-src 'self' ws://" + self.server.owner.hosts()[-1])):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_GET(self):  # noqa: N802
        o = self.server.owner
        host = self.headers.get("Host") or ""
        if o.closed or host not in o.hosts():
            return self._send(404)
        if self.path == "/ws":
            k = self.headers.get("Sec-WebSocket-Key") or ""
            if (self.headers.get("Upgrade") or "").lower() != "websocket" or not k or self.headers.get("Origin") != "http://" + host:
                return self._send(400)
            self.send_response(101)
            for a, b in (("Upgrade", "websocket"), ("Connection", "Upgrade"), ("Sec-WebSocket-Accept", accept_key(k))):
                self.send_header(a, b)
            self.end_headers()
            self.wfile.flush()
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.close_connection = True
            s = Sock(self.connection, self.rfile)
            try:
                o.serve(s)
            except Closed:
                pass
            finally:
                s.close()
            return None
        if self.path.startswith("/t/") and hmac.compare_digest(self.path[3:].encode(), o.token.encode()):
            with open(PAGE, "rb") as f:                     # también con la clave ya usada: recargar la página no la empareja
                return self._send(200, f.read())
        return self._send(404)


# ---------------------------------------------------------------------- cable
def find_adb() -> str:
    """El adb que ya haya en el PC, o vacío. Nunca se descarga."""
    at = [os.environ.get(v, "") for v in ("ANDROID_HOME", "ANDROID_SDK_ROOT")]
    at.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk"))
    for d in at:
        p = os.path.join(d, "platform-tools", "adb.exe" if os.name == "nt" else "adb")
        if d and os.path.isfile(p):
            return p
    return shutil.which("adb") or ""


class Adb:
    """`connect(puerto, dirección)` -> «ok», «none» (no hay tablet), «allow» (falta permitirlo en ella), «many» o «error»."""

    def __init__(self, exe: str = "", run=subprocess.run, running=None):
        self.exe, self.run = exe or find_adb(), run
        self._running = running or self._listening
        self.ours, self.port, self.serial = False, 0, ""

    @staticmethod
    def _listening() -> bool:
        try:
            socket.create_connection(("127.0.0.1", 5037), .3).close()
            return True
        except OSError:
            return False

    def _do(self, *a) -> str:
        r = self.run([self.exe, *a], capture_output=True, timeout=20, creationflags=0x08000000 if os.name == "nt" else 0)
        if r.returncode:
            raise OSError((r.stderr or b"").decode("utf-8", "replace")[:200])
        return r.stdout.decode("utf-8", "replace")

    def connect(self, port: int, url: str) -> str:
        try:
            self.ours = self.ours or not self._running()
            rows = [ln.split() for ln in self._do("devices").splitlines()[1:] if ln.strip() and not ln.startswith("*")]
            rows = [r for r in rows if len(r) > 1 and not r[0].startswith("emulator-")]
            good = [r[0] for r in rows if r[1] == "device"]
            if not good:
                return "allow" if any(r[1] in ("unauthorized", "authorizing") for r in rows) else "none"
            if len(good) > 1:
                return "many"
            self.serial, self.port = good[0], port
            self._do("-s", self.serial, "reverse", f"tcp:{port}", f"tcp:{port}")
            try:
                self._do("-s", self.serial, "shell", "am", "start", "-a", "android.intent.action.VIEW", "-p", "com.android.chrome", "-d", url)
            except (OSError, subprocess.SubprocessError):
                pass                                        # se abre a mano con el código
            return "ok"
        except (OSError, subprocess.SubprocessError):
            return "error"

    def close(self) -> None:
        """Quita lo que se puso; el programa de adb solo se para si lo arrancamos nosotros."""
        try:
            if self.port:
                self._do("-s", self.serial, "reverse", "--remove", f"tcp:{self.port}")
        except (OSError, subprocess.SubprocessError):
            pass
        self.port = 0
        if self.ours:
            self.ours = False
            try:
                self._do("kill-server")
            except (OSError, subprocess.SubprocessError):
                pass
