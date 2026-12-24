"""De los eventos de Qt a `draw.input.Sample`: el único sitio del motor que sabe de Qt.

Vale para cualquier tableta o lápiz que Windows entregue a Qt (Windows Ink o WinTab): Wacom, XP-Pen, Huion,
Gaomon, Veikk, Surface Pen… Qt da la presión ya en 0..1. Aquí se lee lo que el dispositivo declara
(`QPointingDevice.capabilities()`), se registra en su perfil lo que de verdad llega y se pasa por la curva del
perfil. Nada depende de la marca.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent
from PySide6.QtGui import QInputDevice, QPointingDevice

from draw import input as DI

_CAP_MAP = (("pressure", "Pressure"), ("tilt", "XTilt"), ("rotation", "Rotation"),
            ("tangential", "TangentialPressure"))


def device_info(dev) -> tuple[str, str, str, set]:
    """(uid, nombre, tipo, capacidades declaradas) de un QPointingDevice (o None = ratón)."""
    if dev is None:
        return "mouse", "Ratón", "mouse", set()
    caps = set()
    try:
        c = dev.capabilities()
        for name, flag in _CAP_MAP:
            f = getattr(QInputDevice.Capability, flag, None)
            if f is not None and c & f:
                caps.add(name)
    except Exception:  # noqa: BLE001 — un driver raro no debe impedir dibujar
        pass
    kind = "mouse"
    try:
        t = dev.type()
        if t in (QInputDevice.DeviceType.Stylus, QInputDevice.DeviceType.Airbrush, QInputDevice.DeviceType.Puck):
            kind = "pen"
        elif t in (QInputDevice.DeviceType.TouchScreen, QInputDevice.DeviceType.TouchPad):
            kind = "touch"
    except Exception:  # noqa: BLE001
        pass
    name = ""
    try:
        name = dev.name() or ""
    except Exception:  # noqa: BLE001
        pass
    uid = ""
    try:
        u = dev.uniqueId()
        if u.isValid():
            uid = f"{name}#{u.numericId()}"
    except Exception:  # noqa: BLE001
        pass
    return uid or name or kind, name or ("Lápiz" if kind == "pen" else "Ratón"), kind, caps


def is_eraser(e) -> bool:
    """¿El evento viene de la punta trasera (borrador) del lápiz?"""
    try:
        return e.pointerType() == QPointingDevice.PointerType.Eraser
    except Exception:  # noqa: BLE001
        return False


def buttons_mask(e) -> int:
    """Botones del lápiz además de la punta: bit 0 = botón 1 (Qt.RightButton), bit 1 = botón 2 (MiddleButton)."""
    from PySide6.QtCore import Qt
    b = e.buttons()
    return (1 if b & Qt.RightButton else 0) | (2 if b & Qt.MiddleButton else 0)


class TabletInput:
    """Convierte eventos de un widget en muestras, con un perfil por dispositivo (`DeviceStore`)."""

    def __init__(self, store: DI.DeviceStore | None = None):
        self.store = store
        self._cache: dict = {}

    def profile(self, dev) -> DI.DeviceProfile:
        # no `id(dev)`: PySide hace un envoltorio nuevo en cada evento y ese número se repite entre dispositivos
        key = None if dev is None else (dev.systemId(), dev.name(), dev.pointerType())
        p = self._cache.get(key)
        if p is None:
            uid, name, kind, caps = device_info(dev)
            if self.store is not None:
                new = uid not in self.store.profiles
                p = self.store.get(uid, name, kind, caps)
                if new and kind == "pen":
                    self.store.remember(p)
            else:
                p = DI.DeviceProfile(uid, name, kind, caps)
            self._cache[key] = p
        return p

    def from_tablet(self, e, x: float, y: float, t: float = 0.0) -> DI.Sample:
        """Muestra de un QTabletEvent ya pasado a coordenadas del lienzo (x, y)."""
        if e.type() == QEvent.TabletPress and self.store is not None and self.store.changed():
            self.store, self._cache = DI.DeviceStore(os.path.dirname(os.path.dirname(self.store.path))), {}    # se tocó en Ajustes
        prof = self.profile(e.pointingDevice())
        raw = float(e.pressure())
        tx, ty = float(e.xTilt()), float(e.yTilt())
        rot = float(e.rotation())
        tan = float(e.tangentialPressure())
        prof.observe(raw, tx, ty, rot, tan)
        return prof.sample(x, y, raw, tx, ty, rot, t, tip_eraser=is_eraser(e), buttons=buttons_mask(e))

    def pressure(self, e) -> float:
        """La presión con la curva y el umbral de Ajustes; si el aparato no dice que la mida, la que llega."""
        s = self.from_tablet(e, 0.0, 0.0)
        return s.p if "pressure" in self.profile(e.pointingDevice()).declared else float(e.pressure())

    def from_mouse(self, x: float, y: float, t: float = 0.0) -> DI.Sample:
        return DI.MOUSE.sample(x, y, 1.0, t=t)

    def report(self) -> list[dict]:
        return [p.report() for p in self._cache.values()]
