"""Los dibujos de TATTOO STUDIO en grande: hojas de papel que llenan el sitio que haya, con su medida real debajo (Qt).

`Wall` es la rejilla de Diseños y del Panel: reparte el hueco para que el dibujo se vea lo más grande posible y, si hay muchos, se desplaza.
`StyleRow` pinta cada estilo con su trazo a su grosor y sus tintas."""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QListWidget, QStyle, QStyledItemDelegate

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


class StyleRow(QStyledItemDelegate):
    """Un estilo: su nombre, su trazo y de dónde sale; a la derecha, la línea a su grosor y sus tintas."""

    def __init__(self, parent, color: str):
        super().__init__(parent)
        self.color = color

    def sizeHint(self, _o, _i) -> QSize:
        return QSize(200, 58)

    def paint(self, p: QPainter, o, i) -> None:
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(o.rect).adjusted(2, 2, -2, -2)
        on, over = bool(o.state & QStyle.State_Selected), bool(o.state & QStyle.State_MouseOver)
        if on or over:
            p.setPen(QPen(QColor(self.color), 1.5) if on else Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_3))
            p.drawRoundedRect(r, 8, 8)
        w, inks = i.data(PIC) or (0.3, ())
        art = QRectF(r.right() - 112, r.top() + 8, 102, r.height() - 16)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.WHITE))
        p.drawRoundedRect(art, 5, 5)
        y = art.top() + 13
        p.setPen(QPen(QColor(T.INK), max(0.8, min(w * 96 / 25.4, 12)), Qt.SolidLine, Qt.RoundCap))      # a su tamaño en una pantalla corriente
        p.drawLine(QPointF(art.left() + 10, y), QPointF(art.right() - 10, y))
        for n, c in enumerate(inks[:7]):
            p.setPen(QPen(QColor(T.MUTED), 0.8))
            p.setBrush(QColor(c))
            p.drawEllipse(QPointF(art.left() + 12 + n * 13, art.bottom() - 9), 4.5, 4.5)
        f = QFont(o.font)
        f.setBold(True)
        room = int(art.left() - r.left() - 24)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(r.left() + 12, r.top() + 7, room, 20), Qt.AlignVCenter, QFontMetrics(f).elidedText(i.data(Qt.DisplayRole), Qt.ElideRight, room))
        p.setFont(o.font)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(r.left() + 12, r.top() + 28, room, 19), Qt.AlignVCenter, QFontMetrics(o.font).elidedText(i.data(NOTE) or "", Qt.ElideRight, room))
        p.restore()
