"""El ratón 3D (SpaceMouse y parecidos) por la vía estándar de Windows, «Raw Input»: sin programa ni paquete del fabricante.

Windows entrega los informes del aparato (página 1, uso 8: «controlador de varios ejes») a una ventana invisible nuestra; `read` los entiende y `Hub` mueve el visor que se
tiene delante con `nav.fly`: la pieza hace lo que hace la mano. Informe 1 = empujar (tres enteros de 16 bits); en los modelos nuevos trae también el giro; 2 = girar; 3 = botones.

NO se ha probado con un aparato de verdad, solo con uno simulado. Lo que ninguna fuente aclara es hacia dónde es positivo cada eje: se toma x a la derecha, y hacia quien
mira, z hacia abajo; si en alguno va al revés, Ajustes › Entrada lo cambia. Con el programa del fabricante abierto pueden sumarse sus propias órdenes.
"""
from __future__ import annotations

import atexit
import ctypes
import struct
import sys
import time
import weakref

import numpy as np
from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import QApplication

VENDORS = (0x046D, 0x256F)                             # Logitech (los antiguos) y 3Dconnexion
RANGE = 350.0                                          # a tope
DEAD = 0.05                                            # por debajo, quieto
LOST = 1.0                                             # segundos sin noticias: se ha desenchufado
SPEEDS = {"slow": 0.5, "": 1.0, "fast": 2.0}
BUTTONS = {0: "views.menu", 1: "nav.fit"}              # los dos que tienen todos los modelos


def _q():
    from render3d import nav as NV
    return NV._q()


def speed() -> str:
    k = _q().value("nav3d/space_speed", "", str)
    return k if k in SPEEDS else ""


def set_speed(k: str) -> None:
    _q().setValue("nav3d/space_speed", k if k in SPEEDS else "")


def inverted() -> bool:
    return _q().value("nav3d/space_invert", "", str) == "1"


def set_inverted(on: bool) -> None:
    _q().setValue("nav3d/space_invert", "1" if on else "")


def read(data: bytes) -> dict:
    """Un informe → {«move», «spin»} en −1…1 por eje de la vista (derecha, arriba, hacia quien mira) o {«keys»} (un bit por botón). Lo que no se entiende, {}."""
    if len(data) < 2:
        return {}
    if data[0] == 3:
        return {"keys": int.from_bytes(data[1:5], "little")}
    out = {}
    if data[0] in (1, 2) and len(data) >= 7:
        out["move" if data[0] == 1 else "spin"] = _axes(data, 1)
    if data[0] == 1 and len(data) >= 13:
        out["spin"] = _axes(data, 7)
    return out


def _axes(data: bytes, at: int) -> np.ndarray:
    x, y, z = struct.unpack_from("<3h", data, at)
    v = np.clip(np.array([x, -z, y], float) / RANGE, -1, 1)
    return np.where(np.abs(v) < DEAD, 0.0, v)


class Hub(QObject):
    """Un solo receptor para todo PhootFlow. `feed` es la entrada, también la del aparato simulado de las pruebas."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.viewers = weakref.WeakSet()
        self.move, self.spin, self.keys = np.zeros(3), np.zeros(3), 0
        self.at = self.last = 0.0
        self.k, self.sign = 1.0, 1.0
        self.port = None
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)

    def target(self):
        """El visor que se tiene delante: en la ventana activa y a la vista; si hay varios, el que tiene el teclado o el más grande."""
        top = QApplication.activeWindow()
        seen = [v for v in self.viewers if top is not None and v.isVisible() and v.window() is top]
        return max(seen, key=lambda v: (v.hasFocus(), v.width() * v.height()), default=None)

    def feed(self, data: bytes) -> None:
        got = read(data)
        if not got:
            return
        self.at = time.monotonic()
        if "keys" in got:
            new, self.keys = got["keys"] & ~self.keys, got["keys"]
            v = self.target() if new else None
            for bit, aid in BUTTONS.items():
                if v is not None and new >> bit & 1:
                    from actions import bind as AB
                    AB.run(f"{v.env}.{aid}", external=False)
            return
        self.move, self.spin = got.get("move", self.move), got.get("spin", self.spin)
        if not self.timer.isActive() and self.busy():
            self.k, self.sign, self.last = SPEEDS[speed()], -1.0 if inverted() else 1.0, self.at
            self.timer.start()

    def busy(self) -> bool:
        return bool(np.any(self.move) or np.any(self.spin))

    def tick(self) -> None:
        now = time.monotonic()
        dt, self.last = min(0.05, now - self.last), now
        if now - self.at > LOST:
            self.move, self.spin = np.zeros(3), np.zeros(3)
        if not self.busy():
            self.timer.stop()
            return
        v = self.target()
        if v is None or QApplication.mouseButtons() & Qt.LeftButton:      # a mitad de un trazo, la vista no se mueve
            return
        from render3d import nav as NV
        k = self.k * self.sign
        NV.fly(v, self.move * np.abs(self.move) * k, self.spin * np.abs(self.spin) * k, dt)      # al cuadrado: fino al empezar

    def close(self) -> None:
        self.timer.stop()
        if self.port is not None:
            self.port.close()
            self.port = None


_hub: Hub | None = None


def add(v) -> None:
    """Apunta un visor; con el primero se empieza a escuchar. Si Windows no deja, no pasa nada: queda el ratón."""
    global _hub
    if _hub is None:
        _hub = Hub(QApplication.instance())
        if sys.platform == "win32":
            try:
                _hub.port = Port(_hub.feed)
            except Exception:  # noqa: BLE001 — sin ratón 3D se trabaja igual
                _hub.port = None
        QApplication.instance().aboutToQuit.connect(_bye)
        atexit.register(_bye)
    _hub.viewers.add(v)


def _bye() -> None:
    try:
        if _hub is not None:
            _hub.close()
    except RuntimeError:                               # Qt ya se ha llevado el receptor
        pass


if sys.platform == "win32":
    from ctypes import wintypes as W

    _u = ctypes.WinDLL("user32", use_last_error=True)
    _k = ctypes.WinDLL("kernel32", use_last_error=True)
    WM_INPUT, RID_INPUT, RIDI_DEVICEINFO, RIDEV_INPUTSINK, RIDEV_REMOVE = 0xFF, 0x10000003, 0x2000000B, 0x100, 0x1
    LRESULT = ctypes.c_ssize_t
    PROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

    class _Class(ctypes.Structure):
        _fields_ = [("style", W.UINT), ("proc", PROC), ("a", ctypes.c_int), ("b", ctypes.c_int), ("inst", W.HINSTANCE), ("icon", W.HANDLE),
                    ("cursor", W.HANDLE), ("brush", W.HANDLE), ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]

    class _Device(ctypes.Structure):
        _fields_ = [("page", W.USHORT), ("usage", W.USHORT), ("flags", W.DWORD), ("hwnd", W.HWND)]

    class _Header(ctypes.Structure):
        _fields_ = [("type", W.DWORD), ("size", W.DWORD), ("device", W.HANDLE), ("wparam", W.WPARAM)]

    _k.GetModuleHandleW.restype, _k.GetModuleHandleW.argtypes = W.HMODULE, [W.LPCWSTR]
    _u.RegisterClassW.restype, _u.RegisterClassW.argtypes = W.ATOM, [ctypes.POINTER(_Class)]
    _u.UnregisterClassW.argtypes = [W.LPCWSTR, W.HINSTANCE]
    _u.CreateWindowExW.restype = W.HWND
    _u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, *[ctypes.c_int] * 4, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
    _u.DestroyWindow.argtypes = [W.HWND]
    _u.DefWindowProcW.restype, _u.DefWindowProcW.argtypes = LRESULT, [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    _u.RegisterRawInputDevices.restype, _u.RegisterRawInputDevices.argtypes = W.BOOL, [ctypes.POINTER(_Device), W.UINT, W.UINT]
    _u.GetRawInputData.restype, _u.GetRawInputData.argtypes = W.UINT, [W.HANDLE, W.UINT, W.LPVOID, ctypes.POINTER(W.UINT), W.UINT]
    _u.GetRawInputDeviceInfoW.restype, _u.GetRawInputDeviceInfoW.argtypes = W.UINT, [W.HANDLE, W.UINT, W.LPVOID, ctypes.POINTER(W.UINT)]

    def reports(raw: bytes) -> list[bytes]:
        """Los informes que trae un RAWINPUT de tipo HID."""
        n = ctypes.sizeof(_Header)
        if len(raw) < n + 8 or struct.unpack_from("<I", raw)[0] != 2:
            return []
        size, count = struct.unpack_from("<II", raw, n)
        return [raw[n + 8 + i * size:n + 8 + (i + 1) * size] for i in range(min(count, 64)) if size and n + 8 + (i + 1) * size <= len(raw)]

    class Port:
        """La ventana invisible que recibe los informes. No toca los mensajes de las demás ventanas."""
        NAME = "PhootFlowRaton3D"

        def __init__(self, feed):
            self.feed, self.vendors = feed, {}
            self.proc = PROC(self._proc)               # Windows guarda el puntero: tiene que vivir lo que la ventana
            self.inst = _k.GetModuleHandleW(None)
            c = _Class(proc=self.proc, inst=self.inst, name=self.NAME)
            if not _u.RegisterClassW(ctypes.byref(c)):
                raise ctypes.WinError(ctypes.get_last_error())
            self.hwnd = _u.CreateWindowExW(0, self.NAME, None, 0, 0, 0, 0, 0, W.HWND(-3), None, self.inst, None)      # −3: solo mensajes
            if not self.hwnd or not self._listen(RIDEV_INPUTSINK, self.hwnd):
                e = ctypes.WinError(ctypes.get_last_error())
                self.close()
                raise e

        @staticmethod
        def _listen(flags: int, hwnd) -> bool:
            d = _Device(1, 8, flags, hwnd)
            return bool(_u.RegisterRawInputDevices(ctypes.byref(d), 1, ctypes.sizeof(d)))

        def _proc(self, hwnd, msg, wp, lp):
            if msg == WM_INPUT:
                try:
                    self._take(lp)
                except Exception:  # noqa: BLE001 — un informe raro no puede tumbar la ventana
                    pass
            return _u.DefWindowProcW(hwnd, msg, wp, lp)

        def _take(self, handle) -> None:
            n = W.UINT(0)
            _u.GetRawInputData(handle, RID_INPUT, None, ctypes.byref(n), ctypes.sizeof(_Header))
            if not 0 < n.value <= 4096:
                return
            buf = ctypes.create_string_buffer(n.value)
            if _u.GetRawInputData(handle, RID_INPUT, buf, ctypes.byref(n), ctypes.sizeof(_Header)) != n.value:
                return
            if self.vendor(_Header.from_buffer(buf).device) in VENDORS:
                for r in reports(buf.raw):
                    self.feed(r)

        def vendor(self, device) -> int:
            if device not in self.vendors:
                info = (W.DWORD * 8)(32)                # RID_DEVICE_INFO: tamaño, tipo, fabricante…
                n = W.UINT(32)
                ok = _u.GetRawInputDeviceInfoW(device, RIDI_DEVICEINFO, info, ctypes.byref(n))
                self.vendors[device] = info[2] if ok not in (0, 0xFFFFFFFF) and info[1] == 2 else 0
            return self.vendors[device]

        def close(self) -> None:
            if self.hwnd:
                self._listen(RIDEV_REMOVE, None)
                _u.DestroyWindow(self.hwnd)
                self.hwnd = None
            _u.UnregisterClassW(self.NAME, self.inst)
