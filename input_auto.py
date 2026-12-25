"""Modo de entrada automático: sabe si se está usando el ratón, el lápiz o el dedo y lo dice (`detected`).

Un filtro de eventos de la aplicación mira el aparato de cada evento (`QPointerEvent.pointingDevice().type()`):
- tableta (punta, borrador, aerógrafo; también al acercar el lápiz sin tocar) → «pen»;
- pantalla táctil → «touch» (el panel táctil del portátil no cuenta: es un ratón);
- ratón de verdad → «mouse», pero solo tras moverlo `MOUSE_PX` píxeles de seguido (histéresis: un roce o el ratón
  que Windows y Qt fabrican desde el dedo o el lápiz no deshacen el modo táctil). Esos ratones fabricados se
  ignoran: `QMouseEvent.source()` distinto de `MouseEventNotSynthesized` o un aparato que no es un ratón.

El cambio nunca llega a mitad de un trazo o de un arrastre: se guarda y se aplica al soltar. Sin Qt de ventanas:
solo QtCore/QtGui, y se prueba con eventos sintéticos."""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QInputDevice, QPointingDevice

MOUSE_PX = 12          # recorrido real del ratón (px de pantalla) para volver a «mouse» desde lápiz o táctil
REMOTE = "PhootFlow Tablet"   # el lápiz que llega de la tablet (`tablet_ui`): no cambia el modo, porque rehacer el estilo de toda
#                               la ventana la para varios segundos en mitad del primer trazo; «Lápiz» sigue a mano

_TABLET = {QEvent.TabletPress, QEvent.TabletMove, QEvent.TabletRelease, QEvent.TabletEnterProximity}
_TOUCH = {QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd, QEvent.TouchCancel}
_MOUSE = {QEvent.MouseMove, QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick}
_PEN_TYPES = {QPointingDevice.PointerType.Pen, QPointingDevice.PointerType.Eraser,
              getattr(QPointingDevice.PointerType, "Cursor", None)}
_STYLUS = {QInputDevice.DeviceType.Stylus, getattr(QInputDevice.DeviceType, "Airbrush", None)}


def device_kind(e) -> str:
    """«pen», «touch», «mouse» o «» (no sirve para decidir) del aparato de un evento de puntero."""
    try:
        dev = e.pointingDevice()
    except AttributeError:
        return ""
    if dev is None:
        return ""
    t = dev.type()
    if t in _STYLUS or dev.pointerType() in (QPointingDevice.PointerType.Pen, QPointingDevice.PointerType.Eraser):
        return "pen"
    if t == QInputDevice.DeviceType.TouchScreen:
        return "touch"
    if t in (QInputDevice.DeviceType.Mouse, QInputDevice.DeviceType.TouchPad):
        return "mouse"
    return ""


def real_mouse(e) -> bool:
    """Un evento de ratón que viene de un ratón (o del panel táctil), no fabricado desde el dedo o el lápiz."""
    try:
        if e.source() != Qt.MouseEventSource.MouseEventNotSynthesized:
            return False
    except AttributeError:
        return False
    return device_kind(e) == "mouse"


class AutoInput(QObject):
    """Filtro de eventos de la aplicación. `enabled` = el usuario eligió «Automático»; `active` = lo detectado."""

    detected = Signal(str)

    def __init__(self, active: str = "mouse", parent: QObject | None = None):
        super().__init__(parent)
        self.enabled = True
        self.active = active if active in ("mouse", "pen", "touch") else "mouse"
        self.pending = ""
        self._busy = set()        # lo que está pulsado ahora: «mouse», «pen», «touch»
        self._last = None         # (x, y) del último movimiento real del ratón
        self._travel = 0.0
        self._seen = None         # (tipo, marca de tiempo, x, y): el mismo evento pasa por varios destinatarios

    # -- lo que decide -------------------------------------------------------------------------------------
    def propose(self, kind: str) -> None:
        if not kind or kind == self.active:
            self.pending = ""
            return
        if self._busy:            # a mitad de un trazo o arrastre: al soltar
            self.pending = kind
            return
        self._set(kind)

    def _set(self, kind: str) -> None:
        self.pending = ""
        self.active = kind
        self._travel = 0.0
        self._last = None
        if self.enabled:
            QTimer.singleShot(0, lambda k=kind: self.detected.emit(k) if self.active == k else None)

    def _release(self, kind: str) -> None:
        self._busy.discard(kind)
        if not self._busy and self.pending:
            self._set(self.pending)

    # -- el filtro -----------------------------------------------------------------------------------------
    def eventFilter(self, obj, e) -> bool:   # noqa: N802 (Qt)
        if not self.enabled:
            return False
        t = e.type()
        if t not in _TABLET and t not in _TOUCH and t not in _MOUSE:
            return False
        if e.device() is not None and e.device().name() == REMOTE:
            return False
        try:
            p = e.globalPosition() if t not in _TOUCH else None
            key = (t, e.timestamp(), (round(p.x(), 1), round(p.y(), 1)) if p is not None else None)
        except Exception:
            key = None
        if key is not None and key == self._seen:
            return False          # ya visto en otro destinatario (los eventos suben de hijo a padre)
        self._seen = key
        if t in _TABLET or t in _TOUCH:
            self._travel, self._last = 0.0, None   # el ratón vuelve a contar desde cero
        if t in _TABLET:
            if t == QEvent.TabletPress:
                self._busy.add("pen")
            self.propose("pen")
            if t == QEvent.TabletRelease:
                self._release("pen")
            return False
        if t in _TOUCH:
            if device_kind(e) != "touch":
                return False
            if t == QEvent.TouchBegin:
                self._busy.add("touch")
            self.propose("touch")
            if t in (QEvent.TouchEnd, QEvent.TouchCancel):
                self._release("touch")
            return False
        # ratón
        real = real_mouse(e)
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            self._busy.add("mouse")
            return False
        if t == QEvent.MouseButtonRelease:
            self._release("mouse")
            return False
        if not real:
            return False
        if self.active == "mouse":
            self.pending = ""
            return False
        gp = e.globalPosition()
        if self._last is not None:
            self._travel += math.hypot(gp.x() - self._last[0], gp.y() - self._last[1])
        self._last = (gp.x(), gp.y())
        if self._travel >= MOUSE_PX:
            self.propose("mouse")
        return False
