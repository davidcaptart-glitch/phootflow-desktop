"""El mismo puente que `ai_system.pipes`, con zócalos locales (Mac; sin Qt). Misma interfaz: el puente y el relevo no notan la diferencia.

El zócalo vive en una carpeta de la persona (0700, comprobada) y además se mira de qué cuenta es quien está al otro lado: ni otra cuenta
ni la red entran. Un solo cliente: al entrar uno se quita el zócalo y queda una marca «.on»; quien llega después recibe `Busy`.
Cada mensaje va con su tamaño delante (4 bytes) y no pasa de `MAX_MESSAGE`.
"""
from __future__ import annotations

import hashlib
import os
import selectors
import socket
import stat
import struct
import sys
import tempfile
import time

from ai_system.pipes import MAX_MESSAGE, Busy, Cancelled, Closed, NotThere, PipeError, Timeout


def current_sid() -> str:
    return str(os.getuid())


def random_name() -> str:
    return "PhootFlow-IA-" + os.urandom(12).hex()


def _place(name: str) -> str:
    """La ruta del zócalo. Corta: el sistema no admite más de 104 letras."""
    d = os.path.join(tempfile.gettempdir(), f"pf-{os.getuid()}")
    try:
        os.mkdir(d, 0o700)
    except FileExistsError:
        pass
    st = os.lstat(d)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise PipeError(0, "la carpeta del puente no es solo de esta cuenta")
    return os.path.join(d, hashlib.sha256(name.encode()).hexdigest()[:16])


def _peer(s: socket.socket) -> tuple[int, int]:
    """(cuenta, proceso) de quien está al otro lado, dicho por el sistema."""
    if sys.platform == "darwin":
        uid = struct.unpack("=Ii", s.getsockopt(0, 1, 76)[:8])[1]              # LOCAL_PEERCRED: xucred {version, uid, …}
        return uid, struct.unpack("=i", s.getsockopt(0, 2, 4))[0]              # LOCAL_PEERPID
    pid, uid, _gid = struct.unpack("=iii", s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return uid, pid


class _End:
    """Un extremo: cada espera tiene plazo y se corta con el evento de `cancel`."""
    def __init__(self, s, cancel=None):
        self.s, self.cancel, self._buf = s, cancel, b""

    @property
    def h(self):
        return self.s

    def _wait(self, s, what: int, end: float | None) -> None:
        with selectors.DefaultSelector() as sel:
            sel.register(s, what)
            if self.cancel is not None:
                sel.register(self.cancel[0], selectors.EVENT_READ, "cancel")
            got = sel.select(None if end is None else max(0.0, end - time.monotonic()))
        if any(k.data == "cancel" for k, _ in got):
            raise Cancelled(0, "cancelado")
        if not got:
            raise Timeout(0, "plazo agotado")

    def _need(self, n: int, end: float | None) -> None:
        while len(self._buf) < n:
            self._wait(self.s, selectors.EVENT_READ, end)
            try:
                b = self.s.recv(min(1 << 16, n - len(self._buf)))
            except BlockingIOError:
                continue
            except OSError as e:
                raise Closed(e.errno, "el otro lado cerró") from None
            if not b:
                raise Closed(0, "el otro lado cerró")
            self._buf += b

    def read(self, timeout: float | None = None, limit: int = MAX_MESSAGE) -> bytes:
        if self.s is None:
            raise Closed(0, "cerrado")
        end = None if timeout is None else time.monotonic() + timeout
        self._need(4, end)
        n = int.from_bytes(self._buf[:4], "big")
        if n > min(limit, MAX_MESSAGE):
            raise PipeError(0, "mensaje demasiado grande")
        self._need(4 + n, end)
        out, self._buf = self._buf[4:], b""
        return out

    def write(self, data: bytes, timeout: float | None = 30) -> None:
        if len(data) > MAX_MESSAGE:
            raise PipeError(0, "mensaje demasiado grande")
        if self.s is None:
            raise Closed(0, "cerrado")
        end = None if timeout is None else time.monotonic() + timeout
        left = memoryview(len(data).to_bytes(4, "big") + data)
        while left:
            self._wait(self.s, selectors.EVENT_WRITE, end)
            try:
                left = left[self.s.send(left):]
            except BlockingIOError:
                continue
            except OSError as e:
                raise Closed(e.errno, "el otro lado cerró") from None

    def _drop(self) -> None:
        s, self.s, self._buf = self.s, None, b""
        if s is not None:
            s.close()

    close = _drop


class Server(_End):
    def __init__(self, name: str, cancel=None):
        super().__init__(None, cancel)
        self.name, self.path, self._door = name, _place(name), None
        self.mark = self.path + ".on"
        if os.path.lexists(self.path) or os.path.lexists(self.mark):
            raise PipeError(0, "ese nombre ya lo usa otro")
        self._listen()

    def _listen(self) -> None:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.bind(self.path)
            s.listen(1)
            s.setblocking(False)
        except OSError as e:
            s.close()
            raise PipeError(e.errno, f"no se puede abrir el puente: {e.strerror}") from None
        self._door = s

    def _shut(self) -> None:
        if self._door is not None:
            self._door.close()
            self._door = None
            _gone(self.path)

    def accept(self, timeout: float | None = None) -> None:
        end = None if timeout is None else time.monotonic() + timeout
        while True:
            if self._door is None:
                raise Closed(0, "cerrado")
            self._wait(self._door, selectors.EVENT_READ, end)
            try:
                s, _ = self._door.accept()
            except OSError:
                continue
            try:
                mine = _peer(s)[0] == os.getuid()
            except OSError:
                mine = False
            if not mine:
                s.close()
                continue
            s.setblocking(False)
            os.close(os.open(self.mark, os.O_CREAT | os.O_WRONLY, 0o600))       # primero la marca: nunca hay un hueco sin una de las dos
            self._shut()
            self.s = s
            return

    def disconnect(self) -> None:
        self._drop()
        if self._door is None:
            self._listen()
        _gone(self.mark)

    def client_pid(self) -> int:
        return _peer(self.s)[1] if self.s is not None else 0

    def close(self) -> None:
        self._drop()
        self._shut()
        _gone(self.mark)


class Client(_End):
    def __init__(self, name: str, cancel=None):
        path = _place(name)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.connect(path)
            if _peer(s)[0] != os.getuid():
                raise PipeError(0, "el puente es de otra cuenta")
        except PipeError:
            s.close()
            raise
        except OSError as e:
            s.close()
            raise (Busy if os.path.lexists(path + ".on") else NotThere)(e.errno or 0, "no hay puente libre") from None
        s.setblocking(False)
        super().__init__(s, cancel)

    def server_pid(self) -> int:
        return _peer(self.s)[1] if self.s is not None else 0


def _gone(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def new_event():
    return socket.socketpair()


def set_event(h) -> None:
    try:
        h[1].send(b"x")
    except OSError:
        pass


def close_handle(h) -> None:
    for s in h or ():
        s.close()
