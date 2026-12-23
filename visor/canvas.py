"""La imagen: encajada, al 100 % o a cualquier zoom, con su mini-mapa cuando no cabe."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

import theme as T

STEP = 1.25
MAX_ZOOM = 32.0
MARGIN = 24
MAP = 150


class Canvas(QWidget):
    zoomed = Signal()
    doubled = Signal()
    wantDetail = Signal(object, int)           # (x, y, ancho, alto) en 0..1 y píxeles del lado mayor

    def __init__(self, parent=None):
        super().__init__(parent)
        self.levels, self.full, self.vector = [], (0, 0), False
        self.zoom, self.center = None, QPointF(.5, .5)        # zoom None = encajada; centro en 0..1 de la foto
        self._patch, self._drag, self._map_drag = None, None, False
        self.setMouseTracking(True)
        self.setAccessibleName("Imagen")
        self._later = QTimer(self, singleShot=True, interval=160, timeout=self._ask_detail)
        t = QPixmap(16, 16)
        t.fill(QColor(T.SURFACE_2))
        p = QPainter(t)
        p.fillRect(0, 0, 8, 8, QColor(T.SURFACE_3))
        p.fillRect(8, 8, 8, 8, QColor(T.SURFACE_3))
        p.end()
        self._checks = t

    # ------------------------------------------------------------------ contenido
    def set_image(self, levels, full, vector=False, keep=False):
        """`keep` = la misma foto, ahora completa: no se mueve nada de lo que estás mirando."""
        self.levels, self.full, self.vector, self._patch = levels, full, vector, None
        if not keep:
            self.zoom, self.center = None, QPointF(.5, .5)
        self._changed()

    def clear(self):
        self.levels, self.full, self._patch = [], (0, 0), None
        self.update()

    def set_patch(self, img, box):
        self._patch = (img, QRectF(*box))
        self.update()

    # ------------------------------------------------------------------ zoom (1 = un píxel de la foto en uno de la pantalla)
    def fit_zoom(self) -> float:
        w, h = self.full
        if not w or not h:
            return 1.0
        d = self.devicePixelRatioF()
        k = min(max(1, self.width() - 2 * MARGIN) * d / w, max(1, self.height() - 2 * MARGIN) * d / h)
        return k if self.vector else min(1.0, k)

    def scale(self) -> float:
        return self.fit_zoom() if self.zoom is None else self.zoom

    def set_zoom(self, z, at: QPointF | None = None):
        """`at` = el punto de la ventana que no se mueve."""
        if not self.levels:
            return
        if z is None:
            self.zoom, self.center = None, QPointF(.5, .5)
            return self._changed()
        r = self.rect_of()
        at = at or QPointF(self.width() / 2, self.height() / 2)
        u, v = (at.x() - r.x()) / r.width(), (at.y() - r.y()) / r.height()
        self.zoom = max(min(self.fit_zoom(), .05), min(MAX_ZOOM, z))
        k = self.zoom / self.devicePixelRatioF()
        w, h = self.full[0] * k, self.full[1] * k
        self.center = QPointF(u - (at.x() - self.width() / 2) / w, v - (at.y() - self.height() / 2) / h)
        self._changed()

    def step(self, n: int, at=None):
        self.set_zoom(self.scale() * STEP ** n, at)

    def rect_of(self) -> QRectF:
        k = self.scale() / self.devicePixelRatioF()
        w, h = max(1e-6, self.full[0] * k), max(1e-6, self.full[1] * k)
        return QRectF(self.width() / 2 - self.center.x() * w, self.height() / 2 - self.center.y() * h, w, h)

    def seen(self) -> QRectF:
        """Lo que se ve de la foto, en 0..1."""
        r = self.rect_of()
        s = r.intersected(QRectF(self.rect()))
        return QRectF((s.x() - r.x()) / r.width(), (s.y() - r.y()) / r.height(), s.width() / r.width(), s.height() / r.height())

    def spills(self) -> bool:
        r = self.rect_of()
        return bool(self.levels) and (r.width() > self.width() + 1 or r.height() > self.height() + 1)

    def _changed(self):
        k = self.scale() / self.devicePixelRatioF()
        fit = []
        for c, side, room in ((self.center.x(), self.full[0] * k, self.width()), (self.center.y(), self.full[1] * k, self.height())):
            half = room / 2 / max(side, 1e-6)
            fit.append(.5 if half >= .5 else min(1 - half, max(half, c)))
        self.center = QPointF(*fit)
        if self.vector and self.levels:
            self._later.start()
        self.update()
        self.zoomed.emit()

    def _ask_detail(self):
        if not (self.vector and self.levels):
            return
        s, d = self.seen(), self.devicePixelRatioF()
        r = self.rect_of()
        if max(r.width(), r.height()) * d <= max(self.levels[0].width(), self.levels[0].height()) or s.isEmpty():
            return
        self.wantDetail.emit((s.x(), s.y(), s.width(), s.height()), round(max(s.width() * r.width(), s.height() * r.height()) * d))

    # ------------------------------------------------------------------ pintar
    def map_rect(self) -> QRectF:
        w, h = self.full
        k = MAP / max(w, h, 1)
        return QRectF(self.width() - w * k - 16, 16, w * k, h * k)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.BG))
        if not self.levels:
            return
        r, d = self.rect_of(), self.devicePixelRatioF()
        img = next((a for a in reversed(self.levels) if a.width() >= r.width() * d), self.levels[0])
        if img.hasAlphaChannel():
            p.drawTiledPixmap(r.intersected(QRectF(self.rect())), self._checks)
        p.setRenderHint(QPainter.SmoothPixmapTransform, r.width() * d < 3 * img.width() or self.vector)
        s = self.seen()
        p.drawImage(QRectF(r.x() + s.x() * r.width(), r.y() + s.y() * r.height(), s.width() * r.width(), s.height() * r.height()), img,
                    QRectF(s.x() * img.width(), s.y() * img.height(), s.width() * img.width(), s.height() * img.height()))
        if self._patch:
            a, b = self._patch
            at = QRectF(r.x() + b.x() * r.width(), r.y() + b.y() * r.height(), b.width() * r.width(), b.height() * r.height())
            if a.width() >= at.width() * d * .99:                # si no, el dibujo entero ya se ve mejor
                p.save()
                p.setClipRect(at)
                p.fillRect(at, QColor(T.BG))
                p.drawTiledPixmap(at, self._checks)
                p.drawImage(at, a)
                p.restore()
        if self.spills():
            m = self.map_rect()
            p.fillRect(m.adjusted(-3, -3, 3, 3), QColor(T.SURFACE))
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(m, self.levels[-1])
            p.setPen(QColor(T.ACCENT))
            p.drawRect(QRectF(m.x() + s.x() * m.width(), m.y() + s.y() * m.height(), s.width() * m.width(), s.height() * m.height()))

    # ------------------------------------------------------------------ ratón
    def resizeEvent(self, _e):
        self._changed()

    def wheelEvent(self, e):
        n = e.angleDelta().y() / 120
        if n:
            self.set_zoom(self.scale() * STEP ** n, e.position())

    def _go_map(self, pos):
        m = self.map_rect()
        self.center = QPointF((pos.x() - m.x()) / m.width(), (pos.y() - m.y()) / m.height())
        self._changed()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or not self.spills():
            return e.ignore()
        if self.map_rect().contains(e.position()):
            self._map_drag = True
            return self._go_map(e.position())
        self._drag = (e.position(), QPointF(self.center))
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._map_drag:
            self._go_map(e.position())
        elif self._drag:
            at, c = self._drag
            r, m = self.rect_of(), e.position() - at
            self.center = QPointF(c.x() - m.x() / r.width(), c.y() - m.y() / r.height())
            self._changed()
        else:
            self.setCursor(Qt.OpenHandCursor if self.spills() and not self.map_rect().contains(e.position()) else Qt.ArrowCursor)

    def mouseReleaseEvent(self, _e):
        self._drag, self._map_drag = None, False
        self.unsetCursor()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.set_zoom(1.0 if self.zoom is None and self.fit_zoom() < 1 else None, e.position())
            self.doubled.emit()
