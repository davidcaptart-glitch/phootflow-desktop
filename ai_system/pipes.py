"""Tuberías con nombre de Windows para el puente de agentes (A2), con ctypes y sin dependencias (sin Qt).

Servidor (lo crea PhootFlow): DACL **protegida con un solo permiso, para la cuenta de Windows actual**
(`D:P(A;;GA;;;<SID>)`); las demás cuentas, la red y los procesos de integridad baja no la abren (la etiqueta de
integridad por defecto es media: no se escribe hacia arriba). `PIPE_REJECT_REMOTE_CLIENTS` (nada desde otro equipo),
`FILE_FLAG_FIRST_PIPE_INSTANCE` (si el nombre ya existe no nos unimos a la tubería de otro) y una sola instancia.
Cliente: `SECURITY_IDENTIFICATION` (el servidor no puede actuar como nosotros más allá de saber quién somos).

Todo con E/S solapada: cada espera tiene plazo y se corta con `cancel` (el evento de parar) sin hilos colgados.
Mensajes en modo mensaje, de como mucho `MAX_MESSAGE` bytes: uno mayor corta la conexión.
"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes as W

MAX_MESSAGE = 1 << 20          # 1 MB por mensaje
PREFIX = "\\\\.\\pipe\\"

if sys.platform == "win32":
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
else:                                                       # Mac: `pipes_unix`, al final
    k32 = adv = None

INVALID_HANDLE = W.HANDLE(-1).value
PIPE_ACCESS_DUPLEX = 0x3
FILE_FLAG_OVERLAPPED = 0x40000000
FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
PIPE_TYPE_MESSAGE = 0x4
PIPE_READMODE_MESSAGE = 0x2
PIPE_REJECT_REMOTE_CLIENTS = 0x8
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
SECURITY_SQOS_PRESENT = 0x00100000
SECURITY_IDENTIFICATION = 0x00010000
ERROR_IO_PENDING = 997
ERROR_PIPE_CONNECTED = 535
ERROR_MORE_DATA = 234
ERROR_PIPE_BUSY = 231
ERROR_FILE_NOT_FOUND = 2
ERROR_ACCESS_DENIED = 5
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 0x102
INFINITE = 0xFFFFFFFF


class PipeError(OSError):
    pass


class Busy(PipeError):
    """Ya hay otro cliente conectado."""


class NotThere(PipeError):
    """No hay ninguna tubería con ese nombre (PhootFlow cerrado o sin el puente)."""


class Closed(PipeError):
    """El otro lado cerró."""


class Timeout(PipeError):
    pass


class Cancelled(PipeError):
    pass


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p),
                ("Offset", W.DWORD), ("OffsetHigh", W.DWORD), ("hEvent", W.HANDLE)]


class _SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("nLength", W.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p), ("bInheritHandle", W.BOOL)]


if k32 is not None:
    k32.CreateNamedPipeW.restype = W.HANDLE
    k32.CreateNamedPipeW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD, ctypes.c_void_p]
    k32.CreateFileW.restype = W.HANDLE
    k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
    k32.CreateEventW.restype = W.HANDLE
    k32.CreateEventW.argtypes = [ctypes.c_void_p, W.BOOL, W.BOOL, W.LPCWSTR]
    k32.ConnectNamedPipe.argtypes = [W.HANDLE, ctypes.c_void_p]
    k32.DisconnectNamedPipe.argtypes = [W.HANDLE]
    k32.ReadFile.argtypes = [W.HANDLE, ctypes.c_void_p, W.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    k32.WriteFile.argtypes = [W.HANDLE, ctypes.c_void_p, W.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    k32.GetOverlappedResult.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.POINTER(W.DWORD), W.BOOL]
    k32.CancelIoEx.argtypes = [W.HANDLE, ctypes.c_void_p]
    k32.WaitForMultipleObjects.argtypes = [W.DWORD, ctypes.POINTER(W.HANDLE), W.BOOL, W.DWORD]
    k32.WaitForMultipleObjects.restype = W.DWORD
    k32.SetEvent.argtypes = [W.HANDLE]
    k32.ResetEvent.argtypes = [W.HANDLE]
    k32.CloseHandle.argtypes = [W.HANDLE]
    k32.SetNamedPipeHandleState.argtypes = [W.HANDLE, ctypes.POINTER(W.DWORD), ctypes.c_void_p, ctypes.c_void_p]
    k32.GetCurrentProcess.restype = W.HANDLE
    k32.LocalFree.argtypes = [ctypes.c_void_p]
    k32.GetNamedPipeServerProcessId.argtypes = [W.HANDLE, ctypes.POINTER(W.ULONG)]
    k32.GetNamedPipeClientProcessId.argtypes = [W.HANDLE, ctypes.POINTER(W.ULONG)]
    adv.OpenProcessToken.argtypes = [W.HANDLE, W.DWORD, ctypes.POINTER(W.HANDLE)]
    adv.GetTokenInformation.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD)]
    adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(W.LPWSTR)]
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        W.LPCWSTR, W.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(W.ULONG)]
    adv.GetSecurityInfo.argtypes = [W.HANDLE, ctypes.c_int, W.DWORD, ctypes.c_void_p, ctypes.c_void_p,
                                    ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        ctypes.c_void_p, W.DWORD, W.DWORD, ctypes.POINTER(W.LPWSTR), ctypes.POINTER(W.ULONG)]


def _err(what: str, code: int | None = None) -> PipeError:
    code = ctypes.get_last_error() if code is None else code
    cls = {ERROR_PIPE_BUSY: Busy, ERROR_FILE_NOT_FOUND: NotThere}.get(code, PipeError)
    return cls(code, f"{what}: {ctypes.FormatError(code).strip()}")


def current_sid() -> str:
    """El SID de la cuenta de Windows que ejecuta este proceso (S-1-5-21-…)."""
    tok = W.HANDLE()
    if not adv.OpenProcessToken(k32.GetCurrentProcess(), 0x8, ctypes.byref(tok)):     # TOKEN_QUERY
        raise _err("OpenProcessToken")
    try:
        need = W.DWORD()
        adv.GetTokenInformation(tok, 1, None, 0, ctypes.byref(need))                   # TokenUser
        buf = ctypes.create_string_buffer(need.value)
        if not adv.GetTokenInformation(tok, 1, buf, need, ctypes.byref(need)):
            raise _err("GetTokenInformation")
        psid = ctypes.c_void_p.from_buffer(buf).value                                  # TOKEN_USER.User.Sid
        s = W.LPWSTR()
        if not adv.ConvertSidToStringSidW(psid, ctypes.byref(s)):
            raise _err("ConvertSidToStringSid")
        try:
            return s.value
        finally:
            k32.LocalFree(s)
    finally:
        k32.CloseHandle(tok)


def owner_only_sddl(sid: str | None = None) -> str:
    """DACL protegida (sin herencia) con un solo permiso: la cuenta actual."""
    return f"D:P(A;;GA;;;{sid or current_sid()})"


def dacl_of(handle) -> str:
    """La DACL de un objeto en SDDL (para las pruebas: lo que de verdad tiene la tubería)."""
    pdacl, psd = ctypes.c_void_p(), ctypes.c_void_p()
    r = adv.GetSecurityInfo(handle, 6, 4, None, None, ctypes.byref(pdacl), None, ctypes.byref(psd))  # KERNEL, DACL
    if r:
        raise _err("GetSecurityInfo", r)
    try:
        s = W.LPWSTR()
        if not adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(psd, 1, 4, ctypes.byref(s), None):
            raise _err("ConvertSecurityDescriptorToString")
        try:
            return s.value
        finally:
            k32.LocalFree(s)
    finally:
        k32.LocalFree(psd)


class _Handle:
    """Un extremo de la tubería con E/S solapada."""
    def __init__(self, h, cancel=None):
        self.h = h
        self.cancel = cancel                       # HANDLE de evento: al ponerse, toda espera termina en Cancelled
        self.ev = k32.CreateEventW(None, True, False, None)
        if not self.ev:
            raise _err("CreateEvent")

    def _wait(self, ov, timeout: float | None) -> int:
        """Espera una operación solapada; devuelve los bytes. Plazo y cancelación cortan la operación."""
        handles = [self.ev] + ([self.cancel] if self.cancel else [])
        arr = (W.HANDLE * len(handles))(*handles)
        ms = INFINITE if timeout is None else max(0, int(timeout * 1000))
        r = k32.WaitForMultipleObjects(len(handles), arr, False, ms)
        n = W.DWORD()
        if r != WAIT_OBJECT_0:
            k32.CancelIoEx(self.h, ctypes.byref(ov))
            k32.GetOverlappedResult(self.h, ctypes.byref(ov), ctypes.byref(n), True)
            raise Timeout(0, "plazo agotado") if r == WAIT_TIMEOUT else Cancelled(0, "cancelado")
        if not k32.GetOverlappedResult(self.h, ctypes.byref(ov), ctypes.byref(n), False):
            raise _io_error(ctypes.get_last_error(), n.value)
        return n.value

    def read(self, timeout: float | None = None, limit: int = MAX_MESSAGE) -> bytes:
        """Un mensaje entero. Más de `limit` bytes = PipeError (quien llama corta la conexión)."""
        buf = ctypes.create_string_buffer(limit + 1)
        ov = _OVERLAPPED(hEvent=self.ev)
        k32.ResetEvent(self.ev)
        n = W.DWORD()
        if k32.ReadFile(self.h, buf, limit + 1, ctypes.byref(n), ctypes.byref(ov)):
            got = n.value
        else:
            e = ctypes.get_last_error()
            if e == ERROR_IO_PENDING:
                try:
                    got = self._wait(ov, timeout)
                except _More:
                    raise PipeError(ERROR_MORE_DATA, "mensaje demasiado grande") from None
            elif e == ERROR_MORE_DATA:
                raise PipeError(e, "mensaje demasiado grande")
            else:
                raise _io_error(e, 0)
        if got > limit:
            raise PipeError(ERROR_MORE_DATA, "mensaje demasiado grande")
        return buf.raw[:got]

    def write(self, data: bytes, timeout: float | None = 30) -> None:
        if len(data) > MAX_MESSAGE:
            raise PipeError(ERROR_MORE_DATA, "mensaje demasiado grande")
        ov = _OVERLAPPED(hEvent=self.ev)
        k32.ResetEvent(self.ev)
        n = W.DWORD()
        if not k32.WriteFile(self.h, data, len(data), ctypes.byref(n), ctypes.byref(ov)):
            e = ctypes.get_last_error()
            if e != ERROR_IO_PENDING:
                raise _io_error(e, 0)
            self._wait(ov, timeout)

    def close(self) -> None:
        if self.h:
            k32.CloseHandle(self.h)
            self.h = None
        if self.ev:
            k32.CloseHandle(self.ev)
            self.ev = None


class _More(PipeError):
    pass


def _io_error(code: int, n: int) -> PipeError:
    if code == ERROR_MORE_DATA:
        return _More(code, "mensaje demasiado grande")
    if code in (109, 232, 233):           # BROKEN_PIPE, NO_DATA, PIPE_NOT_CONNECTED
        return Closed(code, "el otro lado cerró")
    return _err("E/S", code)


class Server(_Handle):
    """La tubería de PhootFlow: una instancia, solo la cuenta actual, sin clientes remotos."""
    def __init__(self, name: str, cancel=None, sddl: str | None = None):
        if not name.startswith(PREFIX):
            name = PREFIX + name
        self.name = name
        sd, size = ctypes.c_void_p(), W.ULONG()
        if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl or owner_only_sddl(), 1,
                                                                         ctypes.byref(sd), ctypes.byref(size)):
            raise _err("SDDL")
        try:
            sa = _SECURITY_ATTRIBUTES(ctypes.sizeof(_SECURITY_ATTRIBUTES), sd, False)
            h = k32.CreateNamedPipeW(name, PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
                                     PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_REJECT_REMOTE_CLIENTS,
                                     1, MAX_MESSAGE, MAX_MESSAGE, 0, ctypes.byref(sa))
        finally:
            k32.LocalFree(sd)
        if h == INVALID_HANDLE or not h:
            raise _err("CreateNamedPipe")
        super().__init__(h, cancel)

    def accept(self, timeout: float | None = None) -> None:
        ov = _OVERLAPPED(hEvent=self.ev)
        k32.ResetEvent(self.ev)
        if k32.ConnectNamedPipe(self.h, ctypes.byref(ov)):
            return
        e = ctypes.get_last_error()
        if e == ERROR_PIPE_CONNECTED:
            return
        if e != ERROR_IO_PENDING:
            raise _err("ConnectNamedPipe", e)
        self._wait(ov, timeout)

    def disconnect(self) -> None:
        if self.h:
            k32.DisconnectNamedPipe(self.h)

    def client_pid(self) -> int:
        pid = W.ULONG()
        return pid.value if k32.GetNamedPipeClientProcessId(self.h, ctypes.byref(pid)) else 0


class Client(_Handle):
    """El extremo del relevo. `NotThere` si PhootFlow no tiene el puente; `Busy` si ya hay otro conectado."""
    def __init__(self, name: str, cancel=None):
        if not name.startswith(PREFIX):
            name = PREFIX + name
        h = k32.CreateFileW(name, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING,
                            FILE_FLAG_OVERLAPPED | SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, None)
        if h == INVALID_HANDLE or not h:
            raise _err("CreateFile")
        mode = W.DWORD(PIPE_READMODE_MESSAGE)
        if not k32.SetNamedPipeHandleState(h, ctypes.byref(mode), None, None):
            e = ctypes.get_last_error()
            k32.CloseHandle(h)
            raise _err("SetNamedPipeHandleState", e)
        super().__init__(h, cancel)

    def server_pid(self) -> int:
        pid = W.ULONG()
        return pid.value if k32.GetNamedPipeServerProcessId(self.h, ctypes.byref(pid)) else 0


def new_event():
    """Un evento manual para cancelar esperas (`set_event` lo pone)."""
    h = k32.CreateEventW(None, True, False, None)
    if not h:
        raise _err("CreateEvent")
    return h


def set_event(h) -> None:
    k32.SetEvent(h)


def close_handle(h) -> None:
    if h:
        k32.CloseHandle(h)


def random_name() -> str:
    return PREFIX + "PhootFlow-IA-" + os.urandom(12).hex()


if k32 is None:                      # Mac: lo mismo con zócalos locales
    from ai_system.pipes_unix import (Client, Server, close_handle, current_sid, new_event,  # noqa: E402,F401,F811
                                      random_name, set_event)
