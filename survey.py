"""Encuesta de Studio (S6): varias fotos a la vez, cada una con su revelado, para elegir entre parecidas (como el modo
«Encuesta» N de Lightroom).

`grid(n, w, h, aspect)` (sin Qt) reparte `n` celdas en el área para que las fotos se vean lo más grandes posible.
`SurveyGrid` las pinta: nombre, estrellas y bandera; clic = la activa (las teclas 0–5, P, X y U de Studio la valoran),
× en la esquina = sacarla de la encuesta, doble clic = abrirla sola. Las imágenes las manda la ventana (`set_image`)
cuando las revela en un hilo; mientras, la miniatura de la tira.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

import theme as T

GAP = 8
HEAD = 22                # franja de abajo con el nombre y las estrellas
CLOSE = 18


def grid(n: int, w: float, h: float, aspect: float = 1.5, gap: float = GAP) -> tuple[int, int]:
    """(columnas, filas) que dan la celda en la que una foto de proporción `aspect` (ancho/alto) se ve mayor."""
    if n <= 0:
        return 0, 0
    best, best_area = (1, n), -1.0
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        cw = (w - gap * (cols + 1)) / cols
        ch = (h - gap * (rows + 1)) / rows - HEAD
        if cw <= 0 or ch <= 0:
            continue
        iw = min(cw, ch * aspect)
        area = iw * (iw / aspect)
        if area > best_area + 1e-6:
            best, best_area = (cols, rows), area
    return best


def cells(n: int, w: float, h: float, aspect: float = 1.5, gap: float = GAP) -> list[tuple[float, float, float, float]]:
    """Rectángulos (x, y, ancho, alto) de cada celda, de izquierda a derecha y de arriba abajo; la última fila,
    centrada."""
    cols, rows = grid(n, w, h, aspect, gap)
    if not cols:
        return []
    cw = (w - gap * (cols + 1)) / cols
    ch = (h - gap * (rows + 1)) / rows
    out = []
    for i in range(n):
        r, c = divmod(i, cols)
        in_row = min(cols, n - r * cols)
        off = (cols - in_row) * (cw + gap) / 2
        out.append((gap + off + c * (cw + gap), gap + r * (ch + gap), cw, ch))
    return out


class SurveyGrid(QWidget):
    picked = Signal(object)      # clave de la celda que pasa a ser la activa
    removed = Signal(object)     # clave que se saca de la encuesta
    opened = Signal(object)      # doble clic: abrir esa sola
    closed = Signal()            # Esc

    def __init__(self, parent=None):
        super().__init__(parent)
        self.keys: list = []
        self.names: dict = {}
        self.images: dict = {}       # clave -> QPixmap
        self.meta: dict = {}         # clave -> (estrellas, bandera)
        self.active = None
        self.setMouseTracking(True)
        self.setMinimumSize(200, 150)
        self._hover = None

    # ---------------------------------------------------------- datos
    def set_items(self, items: list[tuple]):
        """[(clave, nombre)] en orden."""
        self.keys = [k for k, _ in items]
        self.names = dict(items)
        self.images = {k: v for k, v in self.images.items() if k in self.names}
        if self.active not in self.names:
            self.active = self.keys[0] if self.keys else None
        self.update()

    def set_image(self, key, pm):
        if key in self.names:
            self.images[key] = pm
            self.update()

    def set_meta(self, key, rating: int, flag: int):
        self.meta[key] = (int(rating or 0), int(flag or 0))
        self.update()

    def remove(self, key):
        if key in self.names:
            self.set_items([(k, self.names[k]) for k in self.keys if k != key])
            self.removed.emit(key)
            if self.active is not None:
                self.picked.emit(self.active)

    # ---------------------------------------------------------- geometría
    def _aspect(self) -> float:
        a = [pm.width() / max(pm.height(), 1) for pm in self.images.values() if pm is not None and not pm.isNull()]
        return sum(a) / len(a) if a else 1.5

    def rects(self) -> list[QRectF]:
        return [QRectF(*c) for c in cells(len(self.keys), self.width(), self.height(), self._aspect())]

    def _close_rect(self, r: QRectF) -> QRectF:
        return QRectF(r.right() - CLOSE - 4, r.top() + 4, CLOSE, CLOSE)

    def key_at(self, pos) -> tuple:
        """(clave, ¿en el ×?) bajo `pos`."""
        for k, r in zip(self.keys, self.rects()):
            if r.contains(pos):
                return k, self._close_rect(r).contains(pos)
        return None, False

    # ---------------------------------------------------------- pintar
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(T.BG))
        f = QFont(p.font())
        f.setPointSizeF(9)
        p.setFont(f)
        for k, r in zip(self.keys, self.rects()):
            img_r = QRectF(r.left(), r.top(), r.width(), r.height() - HEAD)
            pm = self.images.get(k)
            if pm is not None and not pm.isNull():
                s = min(img_r.width() / pm.width(), img_r.height() / pm.height())
                tw, th = pm.width() * s, pm.height() * s
                tr = QRectF(img_r.center().x() - tw / 2, img_r.center().y() - th / 2, tw, th)
                p.drawPixmap(tr, pm, QRectF(pm.rect()))
            else:
                p.setPen(QColor(T.MUTED))
                p.drawText(img_r, Qt.AlignCenter, "Revelando…")
            if k == self.active:
                p.setPen(QPen(QColor(self.property("mcTone") or T.ACCENT), 2))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 6, 6)
            stars, flag = self.meta.get(k, (0, 0))
            p.setPen(QColor(T.TEXT if k == self.active else T.MUTED))
            label = self.names.get(k, "")
            mark = {1: "  ⚑", -1: "  ✕"}.get(flag, "")
            p.drawText(QRectF(r.left() + 6, r.bottom() - HEAD, r.width() - 12, HEAD), Qt.AlignVCenter | Qt.AlignLeft,
                       label + mark)
            p.setPen(QColor(T.WARN))
            p.drawText(QRectF(r.left() + 6, r.bottom() - HEAD, r.width() - 12, HEAD), Qt.AlignVCenter | Qt.AlignRight,
                       "★" * stars + "☆" * (5 - stars) if stars else "")
            if k == self._hover:
                cr = self._close_rect(r)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 170))
                p.drawEllipse(cr)
                p.setPen(QPen(QColor(T.WHITE), 1.6))
                c, d = cr.center(), CLOSE * 0.22
                p.drawLine(QPointF(c.x() - d, c.y() - d), QPointF(c.x() + d, c.y() + d))
                p.drawLine(QPointF(c.x() - d, c.y() + d), QPointF(c.x() + d, c.y() - d))
        if not self.keys:
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "No queda ninguna foto en la encuesta")
        p.end()

    # ---------------------------------------------------------- ratón
    def mouseMoveEvent(self, e):
        k, _ = self.key_at(e.position())
        if k != self._hover:
            self._hover = k
            self.update()

    def leaveEvent(self, _e):
        self._hover = None
        self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        k, close = self.key_at(e.position())
        if k is None:
            return
        if close:
            self.remove(k)
            return
        self.active = k
        self.update()
        self.picked.emit(k)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.closed.emit()
            return
        super().keyPressEvent(e)

    def mouseDoubleClickEvent(self, e):
        k, close = self.key_at(e.position())
        if k is not None and not close:
            self.opened.emit(k)
