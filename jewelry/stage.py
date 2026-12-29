"""El visor 3D de Joyería, sobre el común `render3d.viewer.SceneViewer` (Qt): el anillo con la luz «Joyería», la piedra que refracta su metal, los avisos
numerados encima y `go_to` para ir a uno.

- `marks` = [(texto, color, punto en los ejes del anillo)]; un texto largo va en una píldora. Un clic avisa con `marked(i)`.
- `picture(escena, tamaño)` = la misma vista en pequeño, para las tarjetas de «Una joya, tres medidas».
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

import theme as T
from render3d import gizmo as GZ
from render3d import gl as RG
from render3d import scene as SC
from render3d.viewer import SceneViewer
from render3d.views import ViewCamera

from . import look as L
from . import ui_kit as U

YAW, PITCH = 28.0, 22.0
MARK = 13
EXPOSURE = -0.85                   # la vista en vivo no tiene las sombras suaves de la foto: sin bajarla, el oro sale pálido


def ground(sc: dict) -> dict:
    """El fondo del visor es el de la ventana: oscuro de noche y un gris claro de día, liso y sin orilla que se note (D-534). Las fotos llevan el suyo."""
    sc["env"]["bg"] = T.BG
    return sc


class Bleed(QWidget):
    """El hueco del visor. Con algo flotando encima (`set_air`), el visor llega a los bordes y la joya queda en el centro de lo que se ve."""

    def __init__(self, low: int = 240):
        super().__init__()
        self.stage, self.air = None, (0, 0, 0, 0)
        self.setMinimumSize(200, low)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def put(self, stage: "Stage") -> None:
        if stage.parentWidget() is not self:
            stage.setParent(self)
        self.stage = stage
        self._lay()
        stage.show()
        stage.lower()

    def set_air(self, left: int, top: int, right: int, bottom: int) -> None:
        if (left, top, right, bottom) != self.air:
            self.air = (left, top, right, bottom)
            self._lay()

    def _lay(self) -> None:
        st = self.stage
        if st is None or st.parentWidget() is not self or self.width() < 2:
            return
        (l, t, r, b), w, h = self.air, self.width(), self.height()
        half = lambda a, z, n: max((a + n - z) / 2, n - (a + n - z) / 2)  # noqa: E731 — del centro libre al borde más lejano
        cx, cy, hw, hh = (l + w - r) / 2, (t + h - b) / 2, half(l, r, w), half(t, b, h)
        st.free = (max(80, w - l - r), max(80, h - t - b))
        st.setGeometry(round(cx - hw), round(cy - hh), round(2 * hw), round(2 * hh))
        st.fit()

    def resizeEvent(self, _e) -> None:
        self._lay()


class Stage(SceneViewer):
    marked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cube = False
        self.r.opts.update(grid=False, edges=False, select="", exposure=EXPOSURE)
        self.marks: list[tuple] = []
        self.caption = ""
        self.free: tuple | None = None                         # (ancho, alto) de lo que se ve, si hay algo encima (`Bleed`)
        self._first = True
        self._spin = QTimer(self, interval=33, timeout=self._turn)
        self.setAccessibleName("El anillo en 3D: arrastra para girarlo y usa la rueda para acercarte")

    # ------------------------------------------------------------------ escena
    def show_ring(self, sc: dict, refit: bool = False) -> None:
        self.set_scene(ground(sc), refit=False)
        if refit or self._first:
            self._first = False
            self.home()

    def _sync(self) -> None:
        dirty = self._dirty
        super()._sync()
        if dirty:                                              # la piedra ve el metal que la sujeta, y él a ella
            self.r.look_around()

    @property
    def cam(self):
        return self.layout3d.cams[self.layout3d.main]

    def home(self) -> None:
        """La vista de siempre, con el anillo entero."""
        self.cam.yaw, self.cam.pitch = YAW, PITCH
        self.fit()

    def _fit_views(self, only=None) -> None:
        super()._fit_views(only)
        if self.free and self.width() > 1:
            w, h = self.free
            self.cam.fit(self.bbox(), w / h)
            self.cam.dist *= self.height() / h
        self.cam.dist *= 0.92

    def go_to(self, point) -> None:
        """De cerca y por el lado desde el que se ve."""
        c, q = self.cam, L.up(point)
        self._fit = False
        self._fit_views()
        out = q.copy()
        if np.hypot(out[0], out[2]) > 1e-3:
            c.yaw = float(np.degrees(np.arctan2(out[0], out[2]))) + 14.0
        c.pitch = 14.0
        c.target = q
        c.dist *= 0.3
        self.update()

    def spin(self, on: bool) -> None:
        self._spin.start() if on else self._spin.stop()

    def spinning(self) -> bool:
        return self._spin.isActive()

    def _turn(self) -> None:
        if self.isVisible():
            self.cam.yaw += 1.0
            self.update()

    def hideEvent(self, e) -> None:
        self._spin.stop()
        super().hideEvent(e)

    def picture(self, sc: dict, w: int, h: int, yaw: float = YAW, pitch: float = PITCH, cam=None, light: float = 0.0) -> QImage:
        """Una imagen de otra escena con este mismo pintor; nula si aún no hay tarjeta gráfica."""
        if not self.r.ok:
            return QImage()
        if cam is None:
            cam = ViewCamera()
            cam.yaw, cam.pitch = yaw, pitch
            cam.fit(SC.bbox(sc), w / max(h, 1))
            cam.dist *= 0.95
        was = self.r.opts["exposure"]
        self.r.opts["exposure"] = EXPOSURE + light
        self.makeCurrent()
        try:
            self.r.set_scene(sc)
            self.r.look_around()
            return RG.render_to_image(lambda fbo: self.r.draw([(cam, (0, 0, w, h), None)], w, h, fbo), w, h)
        finally:
            self.doneCurrent()
            self.r.opts["exposure"] = was
            self._dirty = self._sel_dirty = True
            self.update()

    # ------------------------------------------------------------------ ratón
    def _spots(self) -> list:
        if not self.marks:
            return []
        xy, ok = GZ.project(self.cam, self.width(), self.height(), L.up(np.array([m[2] for m in self.marks], float)))
        return [(i, q) for i, (q, on) in enumerate(zip(xy, ok)) if on]

    def _box(self, i: int, xy) -> QRectF:
        text = self.marks[i][0]
        w = 2 * MARK if len(text) < 3 else 20 + 8 * len(text)
        return QRectF(xy[0] - w / 2, xy[1] - MARK, w, 2 * MARK)

    def mark_at(self, x: float, y: float) -> int | None:
        return next((i for i, q in reversed(self._spots()) if self._box(i, q).adjusted(-3, -3, 3, 3).contains(x, y)), None)

    def mousePressEvent(self, e) -> None:
        self._spin.stop()
        if e.button() == Qt.LeftButton and (i := self.mark_at(e.position().x(), e.position().y())) is not None:
            self.marked.emit(i)
            return
        super().mousePressEvent(e)

    def _click(self, x: float, y: float, add: bool) -> None:
        """Aquí no se elige nada: se mira."""

    def mouseDoubleClickEvent(self, e) -> None:
        self.home()

    # ------------------------------------------------------------------ encima
    def paint_over(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(p.font())
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        for i, q in self._spots():
            text, color, _at = self.marks[i]
            r = self._box(i, q)
            p.setPen(QPen(QColor(T.WHITE), 2) if len(text) < 3 else Qt.NoPen)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(*q), MARK, MARK) if len(text) < 3 else p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor(U.ink_on(color)))
            p.drawText(r, Qt.AlignCenter, text)
        if self.caption:
            f.setBold(False)
            f.setPixelSize(12)
            p.setFont(f)
            w, h = self.free or (self.width(), self.height())
            r = QRectF((self.width() - w) / 2 + 12, (self.height() + h) / 2 - 36, p.fontMetrics().horizontalAdvance(self.caption) + 18, 24)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.CHROME))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(r, Qt.AlignCenter, self.caption)
