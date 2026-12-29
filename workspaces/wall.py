"""Lo que se está haciendo, en grande, en los espacios (Qt): `Wall` es una rejilla de hojas que llenan el sitio que haya, con su nombre y su
medida debajo (los dibujos de Tatuaje, los trabajos de DTF, las caras de un vehículo); `Picture`, una sola imagen que ocupa su hueco."""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QLabel, QListWidget, QSizePolicy, QStyle, QStyledItemDelegate

import theme as T

NOTE, PIC, TAG = Qt.UserRole + 1, Qt.UserRole + 2, Qt.UserRole + 3      # segunda línea · dibujo en grande · a la derecha
SIDE = 720                                                              # px del dibujo guardado para verlo en grande
LOW = 230                                                               # lo menos que mide una hoja; con más dibujos, se desplaza
FOOT = 58                                                               # nombre y medida


class _Sheet(QStyledItemDelegate):
    def __init__(self, parent, color: str):
        super().__init__(parent)
        self.color = color

    def paint(self, p: QPainter, o, i) -> None:
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(o.rect).adjusted(7, 7, -7, -7)
        on, over = bool(o.state & QStyle.State_Selected), bool(o.state & QStyle.State_MouseOver)
        p.setPen(QPen(QColor(self.color if on else T.EDGE if over else T.LINE), 2 if on else 1))
        p.setBrush(QColor(T.SURFACE_3 if on else T.SURFACE_2))
        p.drawRoundedRect(r, 10, 10)
        paper = r.adjusted(8, 8, -8, -FOOT)
        pic = i.data(PIC)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.WHITE) if isinstance(pic, QPixmap) and not pic.isNull() else QColor(T.SURFACE))
        p.drawRoundedRect(paper, 6, 6)
        if isinstance(pic, QPixmap) and not pic.isNull():
            room = paper.adjusted(10, 10, -10, -10)
            k = min(room.width() / pic.width(), room.height() / pic.height())
            w, h = pic.width() * k, pic.height() * k
            p.drawPixmap(QRectF(room.center().x() - w / 2, room.center().y() - h / 2, w, h), pic, QRectF(pic.rect()))
        else:
            i.data(Qt.DecorationRole).paint(p, QRectF(paper.center().x() - 32, paper.center().y() - 32, 64, 64).toRect())
        f = QFont(o.font)
        f.setBold(True)
        line = QRectF(r.left() + 14, paper.bottom() + 8, r.width() - 28, 21)
        tag = i.data(TAG) or ""
        small = QFontMetrics(o.font)
        tw = small.horizontalAdvance(tag) if tag else 0
        if tw and line.width() - tw > 90:
            p.setFont(o.font)
            p.setPen(QColor(T.MUTED))
            p.drawText(line, Qt.AlignRight | Qt.AlignVCenter, tag)
            line.setWidth(line.width() - tw - 10)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(line, Qt.AlignLeft | Qt.AlignVCenter, QFontMetrics(f).elidedText(i.data(Qt.DisplayRole), Qt.ElideRight, int(line.width())))
        p.setFont(o.font)
        p.setPen(QColor(T.TEXT))
        low = QRectF(r.left() + 14, line.bottom(), r.width() - 28, 20)
        p.drawText(low, Qt.AlignLeft | Qt.AlignVCenter, small.elidedText(i.data(NOTE) or "", Qt.ElideRight, int(low.width())))
        p.restore()

    def sizeHint(self, _o, _i) -> QSize:
        return self.parent().gridSize()


class Wall(QListWidget):
    """Hojas que llenan el hueco: cuantos menos dibujos, más grandes."""

    def __init__(self, color: str):
        super().__init__()
        self.setObjectName("grid")
        self.setViewMode(QListWidget.IconMode)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.setMouseTracking(True)
        self.setMinimumHeight(200)
        self.setSpacing(0)
        self.setItemDelegate(_Sheet(self, color))
        self.model().rowsInserted.connect(self.lay)
        self.model().modelReset.connect(self.lay)

    def lay(self, *_a) -> None:
        w, h, n = self.width() - 8, self.height() - 8, max(1, self.count())
        best = None
        for cols in range(1, max(1, w // LOW) + 1):
            rows = math.ceil(n / cols)
            side = min(w // cols, h // rows - FOOT)
            if best is None or side > best[0]:
                best = (side, cols, rows)
        side, cols, rows = best
        low = min(LOW, h - FOOT)                                        # en una pantalla baja, las hojas también
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if side < low else Qt.ScrollBarAlwaysOff)
        if side < low:                                                  # no caben todas a buen tamaño: se desplaza
            w -= 14
            cols = max(1, w // (LOW + 30))
            cell = QSize(w // cols, w // cols + FOOT)
        else:
            cell = QSize(w // cols, h // rows)
        if cell != self.gridSize():
            self.setGridSize(cell)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.lay()

    def changeEvent(self, e) -> None:
        super().changeEvent(e)
        if e.type() == QEvent.StyleChange:
            self.viewport().update()


class Picture(QLabel):
    """Una imagen que ocupa el sitio que haya, entera y sin deformarse."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(160)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def minimumSizeHint(self) -> QSize:
        return QSize(120, 160)

    def sizeHint(self) -> QSize:
        return QSize(400, 240)

    def paintEvent(self, e) -> None:
        pm = self.pixmap()
        if pm.isNull():
            super().paintEvent(e)
            return
        k = min(self.width() / pm.width(), self.height() / pm.height())
        w, h = pm.width() * k, pm.height() * k
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), pm, QRectF(pm.rect()))
        p.end()
