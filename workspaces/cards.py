"""Fichas con foto, en rejilla (Qt): lo que antes era una fila de una tabla, para verlo de un vistazo (los momentos de una boda, las personas,
los equipos y los partidos de un club). Cuantas menos, más grandes; con muchas, se desplaza.

Cada ficha: `Item(id, título, nota, etiqueta, foto, gente, número, color, marca, aviso)`. Sin foto, las iniciales de quién sale, o el número grande."""
from __future__ import annotations

import math
from dataclasses import dataclass

import shiboken6
from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QListWidget, QListWidgetItem, QSizePolicy, QStyle, QStyledItemDelegate

import theme as T
from workspaces.view_layout import _Holder

ID, ITEM = Qt.UserRole, Qt.UserRole + 1
LOW, HIGH = 216, 620                                           # lo que mide de ancho una ficha
FOOT = 84                                                      # título y dos líneas


@dataclass
class Item:
    id: str
    title: str
    note: str = ""
    tag: str = ""
    pic: str = ""
    who: tuple = ()                                            # nombres: se pintan sus iniciales
    number: str = ""
    color: str = ""                                            # el fondo sin foto (la equipación)
    mark: str = ""                                             # segunda línea
    kind: str = ""                                             # ok | warn: el color de `mark`
    dim: bool = False


def initials(name: str) -> str:
    w = [x for x in name.split() if x[0].isalnum()]
    return "".join(x[0] for x in (w[:1] + w[-1:] if len(w) > 1 else w)).upper()


def _ink(c: QColor) -> QColor:
    """Letra que se lee sobre ese color."""
    from workspaces.view_kit import contrast
    return QColor(max((T.TEXT_STRONG, T.SURFACE), key=lambda x: contrast(x, c.name())))


def _cover(p, r: QRectF, pm) -> bool:
    """La foto, llenando el hueco; de una vertical se ve la parte de arriba, que es donde están las caras."""
    if pm is None or pm.isNull():
        return False
    k = max(r.width() / pm.width(), r.height() / pm.height())
    w, h = r.width() / k, r.height() / k
    p.drawPixmap(r, pm, QRectF((pm.width() - w) / 2, (pm.height() - h) * .3, w, h))
    return True


def _no_photo(p, r: QRectF, x: Item, accent: str) -> None:
    from workspaces.view_kit import mix
    back = QColor(x.color) if x.color else QColor(mix(accent, T.SURFACE, .10))
    p.fillRect(r, back)
    f = QFont(p.font())
    if x.number:
        f.setBold(True)
        f.setPixelSize(max(12, int(r.height() * .56)))
        p.setFont(f)
        p.setPen(_ink(back))
        p.drawText(r, Qt.AlignCenter, x.number)
        return
    names = [n for n in x.who if n]
    if not names:
        return
    n = min(len(names), 4)
    d = min(r.height() * .62, r.width() * .84 / (1 + .72 * (n - 1)))
    left = r.center().x() - d * (1 + .72 * (n - 1)) / 2
    f.setBold(True)
    f.setPixelSize(max(9, int(d * .34)))
    p.setFont(f)
    for k in range(n):
        c = QRectF(left + k * d * .72, r.center().y() - d / 2, d, d)
        p.setPen(QPen(back, 3))
        p.setBrush(QColor(mix(accent, T.SURFACE_2, .30 if k % 2 else .42)))
        p.drawEllipse(c)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(c, Qt.AlignCenter, f"+{len(names) - 3}" if k == 3 and len(names) > 4 else initials(names[k]))


class _Paint(QStyledItemDelegate):
    def sizeHint(self, _o, _i) -> QSize:
        return self.parent().gridSize()

    def paint(self, p: QPainter, o, i) -> None:
        w, x = self.parent(), i.data(ITEM)
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(o.rect).adjusted(6, 6, -6, -6)
        on, over = bool(o.state & QStyle.State_Selected), bool(o.state & QStyle.State_MouseOver)
        p.setPen(QPen(QColor(w.color if on else T.EDGE if over else T.LINE), 2 if on else 1))
        p.setBrush(QColor(T.SURFACE_3 if on else T.SURFACE_2))
        p.drawRoundedRect(r, 10, 10)
        if x.dim:
            p.setOpacity(.5)
        top = QRectF(r.left() + 1, r.top() + 1, r.width() - 2, r.height() - FOOT)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(top.left(), top.top(), top.width(), top.height() + 12), 9, 9)
        p.save()
        p.setClipRect(top)
        p.setClipPath(clip, Qt.IntersectClip)
        if not _cover(p, top, w.thumbs.get(x.pic) if x.pic and w.thumbs is not None else None):
            _no_photo(p, top, x, w.color)
        p.restore()
        f = QFont(o.font)
        f.setBold(True)
        small = QFontMetricsF(o.font)
        if x.tag:
            t = QRectF(top.left() + 8, top.bottom() - 32, small.horizontalAdvance(x.tag) + 18, 24)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.SURFACE))
            p.drawRoundedRect(t, 6, 6)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(t, Qt.AlignCenter, x.tag)
        line = QRectF(r.left() + 14, top.bottom() + 9, r.width() - 28, 22)
        for text, font, color in ((x.title, f, T.TEXT_STRONG), (x.note, o.font, T.MUTED), (x.mark, o.font, {"ok": T.OK, "warn": T.WARN}.get(x.kind, T.MUTED))):
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(line, Qt.AlignLeft | Qt.AlignVCenter, QFontMetricsF(font).elidedText(text, Qt.ElideRight, line.width()))
            line.translate(0, 22)
        p.restore()


class Cover(QAbstractButton):
    """Una foto que llena su hueco, con las esquinas redondas; un clic lleva a lo suyo."""

    def __init__(self, thumbs, color: str, tip: str = ""):
        super().__init__()
        self.thumbs, self.path, self.color, self.who = thumbs, "", color, ()
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setMinimumSize(200, 150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        thumbs.ready.connect(lambda _p: self.update())

    def sizeHint(self) -> QSize:
        return QSize(360, 240)

    def show_photo(self, path: str, who=()) -> None:
        self.path, self.who = path, tuple(who)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, 10, 10)
        p.setClipPath(clip)
        if not _cover(p, r, self.thumbs.get(self.path) if self.path else None):
            _no_photo(p, r, Item("", "", who=self.who), self.color)
        if self.hasFocus():
            p.setPen(QPen(QColor(self.color), 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 10, 10)
        p.end()


class Cards(QListWidget):
    picked = Signal(str)                                       # elegida con el ratón o el teclado, nunca al rellenar
    opened = Signal(str)                                       # doble clic o Intro
    menuAsked = Signal(str, QPoint)

    def __init__(self, color: str, thumbs=None, name: str = "", ratio: float = .62, high: int = HIGH, empty: str = ""):
        super().__init__()
        self.color, self.thumbs, self.ratio, self.high, self.empty = color, thumbs, ratio, high, empty
        self.setObjectName("cards")
        self.setStyleSheet("QListWidget#cards { background: transparent; border: 0; outline: 0; }")
        self.setAccessibleName(name)
        self.setViewMode(QListWidget.IconMode)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.setFrameShape(QListWidget.NoFrame)
        self.setItemDelegate(_Paint(self))
        self.setMinimumHeight(round(LOW * ratio) + FOOT + 14)
        self.currentItemChanged.connect(lambda it, _o: it is not None and self.picked.emit(it.data(ID)))
        self.itemActivated.connect(lambda it: self.opened.emit(it.data(ID)))
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        if thumbs is not None:
            thumbs.ready.connect(lambda _p: self.viewport().update())

    def _menu(self, pos) -> None:
        it = self.itemAt(pos)
        if it is not None:
            self.menuAsked.emit(it.data(ID), self.viewport().mapToGlobal(pos))

    def fill(self, items: list[Item], current: str = "") -> None:
        self.blockSignals(True)
        pos = self.verticalScrollBar().value()
        self.clear()
        for x in items:
            it = QListWidgetItem(x.title)
            it.setData(ID, x.id)
            it.setData(ITEM, x)
            it.setToolTip("\n".join(s for s in (x.title, x.note, x.mark) if s))
            it.setData(Qt.AccessibleTextRole, ", ".join(s for s in (x.title, x.tag, x.note, x.mark) if s))
            self.addItem(it)
            if x.id == current:
                self.setCurrentItem(it)
        self.blockSignals(False)
        self.lay()
        self.verticalScrollBar().setValue(pos)

    def set_current(self, iid: str) -> None:
        self.blockSignals(True)
        row = next((n for n in range(self.count()) if self.item(n).data(ID) == iid), -1)
        self.setCurrentRow(row)
        if row < 0:
            self.clearSelection()
        else:
            self.scrollToItem(self.item(row))
        self.blockSignals(False)
        self.viewport().update()

    def current(self) -> str:
        it = self.currentItem()
        return it.data(ID) if it is not None else ""

    def lay(self) -> None:
        """La ficha más grande con la que caben todas; si ni las pequeñas caben, se desplaza."""
        W, H, n = self.width() - 22, self.height() - 4, max(1, self.count())
        if W < 80:
            return
        most, best = max(1, W // LOW), None
        for cols in range(1, most + 1):
            w = min(W // cols, self.high)
            h = min(H // math.ceil(n / cols) - FOOT, round(w * .8))            # si sobra alto, la foto crece hasta casi cuadrada
            if h >= w * .42 and h > 80 and (best is None or w * h > best[0]):
                best = (w * h, w, h + FOOT)
        if best is None:                                                       # ni las pequeñas caben: se desplaza
            w = W // most
            best = (0, w, round(w * self.ratio) + FOOT)
        cell = QSize(*best[1:])
        if cell != self.gridSize():
            self.setGridSize(cell)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.lay()

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        if self.empty and not self.count():
            p = QPainter(self.viewport())
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(self.viewport().rect()).adjusted(24, 24, -24, -24), Qt.AlignCenter | Qt.TextWordWrap, self.empty)


class FloatList(_Holder):
    """La lista propia de una página, a su izquierda: con el marco nuevo flota como la tira y las propiedades, y mide lo que lleva."""

    def __init__(self, side, lst: QListWidget, title: str):
        super().__init__("left")
        self.side, self.look = side, side.styleSheet()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(side)
        side.setAccessibleName(title)
        lay = side.layout()

        def need() -> int:
            m, rest = lay.contentsMargins(), 0
            for i in range(lay.count()):
                it = lay.itemAt(i)
                if not it.isEmpty() and it.widget() is not lst:
                    w = max(1, side.width() - m.left() - m.right())
                    rest += (it.heightForWidth(w) if it.hasHeightForWidth() else it.sizeHint().height()) + lay.spacing()
            return rest + m.top() + m.bottom() + sum(max(0, lst.sizeHintForRow(i)) for i in range(lst.count())) + 24
        self.need = need
        for sig in (lst.model().rowsInserted, lst.model().rowsRemoved, lst.model().modelReset):
            sig.connect(lambda *_: shiboken6.isValid(self) and self.updateGeometry())

    def hasHeightForWidth(self) -> bool:                       # noqa: N802
        return not self.floating and super().hasHeightForWidth()      # flotando manda `need`; con una nota de varias líneas, Qt no lo miraba

    def follow(self, frame) -> None:
        """Flota si flotan los lados del espacio."""
        on = bool(getattr(frame._sides, "floating", False))
        if self.floating != on:
            self.set_floating(on)
            self.side.setStyleSheet("QFrame#sidebar { background: transparent; border: 0; }" if on else self.look)
            self.parentWidget().layout().setAlignment(self, Qt.AlignTop if on else Qt.Alignment())
