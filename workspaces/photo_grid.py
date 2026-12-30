"""Las fotos de un espacio, en grande (Qt).

`PhotoGrid` es una lista de siempre (`QListWidget`) cuyas fotos llenan el sitio que haya: con pocas, grandes; con muchas, varias por fila y se
desplaza. Dos líneas debajo de cada una (el texto del elemento). Solo pide la foto de las que se ven, así que vale con miles.
`Look` enseña una foto grande o el antes y el después; `Ask`, lo que hay que hacer cuando no hay nada que enseñar."""
from __future__ import annotations

import math

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QLabel, QListWidget, QSizePolicy, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget

import icons as I
import shell_inside_old as OLD
import theme as T
import workspaces.view_kit as VK
from workspaces.strip_icons import FitLabel

FOOT = 46                       # las dos líneas de debajo
SHAPE = 1.12                    # alto entre ancho del hueco de la foto: caben bien las verticales y las apaisadas


class _Photo(QStyledItemDelegate):
    def sizeHint(self, _o, _i) -> QSize:
        return self.parent().gridSize()

    def paint(self, p: QPainter, o, i) -> None:
        lst = self.parent()
        on, over = bool(o.state & QStyle.State_Selected), bool(o.state & QStyle.State_MouseOver)
        here = lst.hasFocus() and lst.currentIndex() == i
        r = QRectF(o.rect).adjusted(5, 5, -5, -5)
        tone = QColor(OLD.tone(lst))
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.setBrush(QColor(T.SURFACE_3 if on or over else T.SURFACE_2))
        p.setPen(QPen(tone, 2) if on else QPen(tone, 1, Qt.DashLine) if here else QPen(QColor(T.LINE), 1))
        p.drawRoundedRect(r, 10, 10)
        tint = i.data(Qt.BackgroundRole)                                # la etiqueta de color de la foto
        if tint is not None and tint.color().alpha():
            p.setPen(Qt.NoPen)
            p.setBrush(tint)
            p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 9, 9)
        room = r.adjusted(8, 8, -8, -FOOT)
        icon = i.data(Qt.DecorationRole)
        if isinstance(icon, QIcon) and not icon.isNull():
            big = max(icon.availableSizes(), key=lambda z: z.width() * z.height(), default=QSize(64, 64))
            pm = icon.pixmap(big, 1.0)
            k = min(room.width() / max(1, pm.width()), room.height() / max(1, pm.height()))
            if big.width() <= 64:                                       # aún sin miniatura: su dibujo, sin agrandar
                k = min(1.0, k)
            w, h = pm.width() * k, pm.height() * k
            p.setOpacity(.45 if i.data(FADED) else 1)
            p.drawPixmap(QRectF(room.center().x() - w / 2, room.center().y() - h / 2, w, h), pm, QRectF(pm.rect()))
            p.setOpacity(1)
        name, _, low = (i.data(Qt.DisplayRole) or "").partition("\n")
        f = QFont(o.font)
        f.setBold(True)
        line = QRectF(r.left() + 8, room.bottom() + 5, r.width() - 16, 18)
        for font, color, text in ((f, T.TEXT_STRONG, name), (o.font, T.MUTED, low)):
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(line, Qt.AlignCenter, QFontMetrics(font).elidedText(text, Qt.ElideRight, int(line.width())))
            line.translate(0, 18)
        p.restore()


FADED = Qt.UserRole + 40        # apartada: más tenue


class PhotoGrid(QListWidget):
    def __init__(self, low: int = 170, top: int = 460, many: bool = True, shape: float = SHAPE):
        """`low` = lo menos que mide de ancho cada foto; `top` = lo más; `many` = se pueden elegir varias; `shape` = alto entre ancho."""
        super().__init__()
        self.low, self.top, self.shape = low, top, shape
        self.setObjectName("list")
        self.setViewMode(QListWidget.IconMode)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setSpacing(0)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection if many else QAbstractItemView.SingleSelection)
        self.setItemDelegate(_Photo(self))
        self.setMinimumSize(low + 24, 200)
        self.setGridSize(QSize(low, int(low * shape) + FOOT))
        for sig in (self.model().rowsInserted, self.model().rowsRemoved, self.model().modelReset):
            sig.connect(self.lay)

    def lay(self, *_a) -> None:
        """El reparto en que las fotos salen más grandes sin desplazarse; si así quedan pequeñas, varias por fila y con la rueda."""
        n, w, h = max(1, self.count()), self.width() - 8, self.height() - 8
        best = 0
        for cols in range(1, max(1, w // self.low) + 1):
            tall = h // math.ceil(n / cols)
            best = max(best, min(w // cols, self.top, int((tall - FOOT) / self.shape)))
        if best < self.low:
            w -= 12
            best = w // max(1, w // int(self.low * 1.15))
            best = max(int(self.low * .7), min(best, int((h - FOOT) / self.shape)))      # al menos una fila entera a la vista
        z = QSize(best, int(best * self.shape) + FOOT)
        if z != self.gridSize():
            self.setGridSize(z)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.lay()


class Look(QWidget):
    """Una foto grande con su nombre, o el antes y el después lado a lado."""

    def __init__(self, before: str, after: str):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        self.words = before, after
        self.before, self.after = FitLabel(150, 170), FitLabel(150, 170)
        self.names, self.cols = [], []
        for lab, text in ((self.before, before), (self.after, after)):
            col = QWidget()
            v = QVBoxLayout(col)
            v.setContentsMargins(0, 0, 0, 0)
            name = QLabel(text)
            name.setObjectName("blockTitle")
            name.setAlignment(Qt.AlignCenter)
            lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)      # la foto llena el sitio que hay; no lo pide
            v.addWidget(lab, 1)
            v.addWidget(name)
            h.addWidget(col, 1)
            self.names.append(name)
            self.cols.append(col)
        self.one(QPixmap(), "")

    def one(self, pm: QPixmap, name: str) -> None:
        self.before.setPixmap(pm)
        self.after.setPixmap(QPixmap())
        self.names[0].setText(name)
        self.cols[1].hide()

    def both(self, before: QPixmap, after: QPixmap) -> None:
        self.cols[1].show()
        self.before.setPixmap(before)
        self.after.setPixmap(after)
        self.names[0].setText(self.words[0])


class Ask(VK.Blank):
    """No hay nada que enseñar todavía: por qué, y el botón que lo arregla."""

    def __init__(self, ws):
        self.fn = None
        super().__init__(ws, "", "", "", lambda: self.fn and self.fn())
        self.hide()

    def say(self, title: str, text: str = "", action: str = "", icon: str = "", fn=None) -> None:
        self.title.setText(title)
        self.text.setText(text)
        self.button.setText("  " + action)
        self.button.setIcon(I.icon(icon, 16) if icon else QIcon())
        self.button.setVisible(bool(action))
        self.fn = fn
