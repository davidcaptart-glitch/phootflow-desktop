"""Los estilos de TATTOO STUDIO con su trazo (Qt). La rejilla de dibujos en grande es la común, `workspaces.wall`."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

import theme as T
from workspaces.wall import NOTE, PIC, SIDE, TAG, Wall  # noqa: F401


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
