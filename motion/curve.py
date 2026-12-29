"""La curva de un movimiento, para verla y tirar de ella: abajo a la izquierda sale, arriba a la derecha llega. Los dos puntos azules la doblan."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

import motion.moves as MV
import shell_inside as IN
import theme as T

LO, HI = -0.35, 1.35            # lo que se ve por debajo de la salida y por encima de la llegada
GRAB = 14


class Curve(QWidget):
    changed = Signal(object, bool)             # (curva, ¿ya está?)

    def __init__(self):
        super().__init__()
        self.ease, self.drag, self.p = "smooth", None, None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip("Tira de los puntos azules. Doble clic: suave. Con el teclado: flechas, y Mayús para el otro punto")
        self.set(self.ease)

    def sizeHint(self):
        return QSize(200, 124)

    def set(self, ease) -> None:
        self.ease = ease
        self.setAccessibleName(f"Curva, {MV.EASE_NAMES.get(ease, 'a tu gusto') if isinstance(ease, str) else 'a tu gusto'}")
        self.update()

    def at(self, x: float, y: float) -> QPointF:
        return QPointF(14 + (self.width() - 28) * x, 8 + (self.height() - 16) * (HI - y) / (HI - LO))

    def _back(self, p) -> tuple[float, float]:
        return (p.x() - 14) / max(1, self.width() - 28), HI - (p.y() - 8) * (HI - LO) / max(1, self.height() - 16)

    def _near(self, p) -> int | None:
        h = MV.handles(self.ease)
        d = [math.hypot(p.x() - q.x(), p.y() - q.y()) for q in (self._spot(h[0], h[1]), self._spot(h[2], h[3]))]
        i = 0 if d[0] <= d[1] else 1
        return i if d[i] <= GRAB else None

    def _spot(self, x: float, y: float) -> QPointF:
        q = self.at(x, y)
        return QPointF(q.x(), min(self.height() - 7.0, max(7.0, q.y())))

    def _put(self, i: int, x: float, y: float, final: bool) -> None:
        h = list(MV.handles(self.ease))
        h[2 * i:2 * i + 2] = [min(1.0, max(0.0, x)), min(HI, max(LO, y))]
        self.set([round(v, 4) for v in h])
        self.changed.emit(self.ease, final)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.drag = self._near(e.position())

    def mouseMoveEvent(self, e):
        self.p = e.position()
        if self.drag is None:
            self.setCursor(Qt.OpenHandCursor if self._near(self.p) is not None else Qt.ArrowCursor)
            self.update()
        else:
            self._put(self.drag, *self._back(self.p), False)

    def mouseReleaseEvent(self, e):
        if self.drag is not None:
            i, self.drag = self.drag, None
            self._put(i, *MV.handles(self.ease)[2 * i:2 * i + 2], True)

    def mouseDoubleClickEvent(self, _e):
        self.drag = None
        self.set("smooth")
        self.changed.emit("smooth", True)

    def leaveEvent(self, _e):
        self.p = None
        self.update()

    def keyPressEvent(self, e):
        d = {Qt.Key_Left: (-.05, 0), Qt.Key_Right: (.05, 0), Qt.Key_Up: (0, .05), Qt.Key_Down: (0, -.05)}.get(e.key())
        if d is None:
            return super().keyPressEvent(e)
        i = 1 if e.modifiers() & Qt.ShiftModifier else 0
        x, y = MV.handles(self.ease)[2 * i:2 * i + 2]
        self._put(i, x + d[0], y + d[1], True)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        tone = QColor(IN.tone_of(self) if self.isEnabled() else T.MUTED)
        p.setPen(QPen(QColor(T.TEXT_STRONG), 2) if self.hasFocus() else Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 9, 9)
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1, Qt.DashLine))
        for y in (0, 1):
            p.drawLine(self.at(0, y), self.at(1, y))
        x1, y1, x2, y2 = MV.handles(self.ease)
        a, b = self.at(0, 0), self.at(1, 1)
        path = QPainterPath(a)
        path.cubicTo(self.at(x1, y1), self.at(x2, y2), b)
        p.setBrush(Qt.NoBrush)
        p.setClipRect(self.rect().adjusted(3, 3, -3, -3))
        p.setPen(QPen(tone, 3, Qt.SolidLine, Qt.RoundCap))
        p.drawPath(path)
        p.setClipping(False)
        near = self.drag if self.drag is not None else self._near(self.p) if self.p is not None else None
        for i, (end, q) in enumerate(((a, self._spot(x1, y1)), (b, self._spot(x2, y2)))):
            p.setPen(QPen(QColor(T.TEXT_SOFT), 1))
            p.drawLine(end, q)
            p.setPen(QPen(QColor(T.CHROME), 1.5))
            p.setBrush(QColor(T.WHITE))
            p.drawEllipse(end, 5, 5)
            p.setBrush(QColor(T.WHITE) if near == i else tone)
            p.drawEllipse(q, 7 if near == i else 6, 7 if near == i else 6)
        p.end()
