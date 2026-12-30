"""Piezas sueltas de las pantallas de Joyería (Qt): tarjetas con dibujo, reguladores con su cifra, avisos, filas de datos y cómo se escriben los números."""
from __future__ import annotations

import functools
import os
import re

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget

import icons as I
import theme as T
import workspaces.view_kit as VK

ART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "jewelry", "fichas")
TINT = {"warn": T.WARN, "bad": T.DANGER, "ok": T.OK, "info": T.ICON, "missing": T.MUTED}
PIECE = T.either(T.TEXT_SOFT, "EDGE_HOVER")           # la pieza sin avisos en el 3D: clara sobre el fondo de noche, media sobre el de día
ICON = {"warn": "warn", "bad": "x", "ok": "check", "info": "info", "missing": "info"}


def ink_on(color: str) -> str:
    """La tinta que mejor se lee sobre ese color, de noche y de día."""
    return T.INK if VK.contrast(T.INK, color) >= VK.contrast(T.WHITE, color) else T.WHITE


def num(v: float, n: int = 2) -> str:
    return f"{v:,.{n}f}".replace(",", " ").replace(".", ",")


def short(v: float, n: int = 2) -> str:
    """Sin ceros de más: 2,2 y no 2,20."""
    s = num(v, n)
    return s.rstrip("0").rstrip(",") if "," in s else s


def read(text: str) -> float:
    """Lo que escribe una persona: con coma o punto y con su unidad detrás. `ValueError` si no es un número."""
    t = text.strip().replace(" ", "")
    for u in ("mm", "%", "€/g", "€", "g/cm³", "g"):
        t = t.removesuffix(u)
    return float(t.replace(",", "."))


def euros(text: str) -> float:
    """Como `read`, para dinero: «1.450» son mil cuatrocientos cincuenta."""
    t = text.replace("€", "").replace("\u00a0", "").replace("\u202f", "").replace(" ", "")
    return read(t.replace(".", "") if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", t) else t)


def grams(w, n: int = 1) -> str:
    if not w.known:
        return "—"
    a, b = num(w.low, n), num(w.high, n)
    return f"{a} g" if a == b else f"{a}–{b} g"


def money(a: float, b: float | None = None) -> str:
    n = 2 if a < 10 else 0
    a, b = (num(x, n).replace(" ", ".") for x in (a, a if b is None else b))
    return f"{a} €" if a == b else f"{a}–{b} €"


@functools.lru_cache(96)
def art(name: str) -> QPixmap:
    """Un dibujo de `assets/jewelry/fichas` (o el que haya en esa ruta)."""
    return QPixmap(name if os.path.isabs(name) else os.path.join(ART, name + ".webp"))


def strong(text: str = "", px: int = 0) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;" + (f" font-size: {px}px;" if px else ""))
    return lab


def plain(text: str) -> QLabel:
    """Una frase corta al lado de un título: en una línea."""
    lab = QLabel(text)
    lab.setObjectName("muted")
    return lab


def title(text: str) -> QLabel:
    lab = QLabel(text.upper())
    lab.setObjectName("cardTitle")
    return lab


def act(text: str, fn, kind: str = "ghost", icon: str | None = None, tip: str = "") -> QPushButton:
    b = VK.button(text, kind, icon, tip)
    b.clicked.connect(lambda _=False: fn())
    return b


def row(*widgets, spacing: int = 8) -> QWidget:
    """En fila; None = hueco."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(spacing)
    for x in widgets:
        h.addStretch(1) if x is None else h.addWidget(x)
    return w


def line(name: str, value: str = "", color: str = "") -> QWidget:
    """El nombre a la izquierda y su valor a la derecha, con su raya."""
    w = QFrame()
    w.setObjectName("jwLine")
    w.setStyleSheet(f"QFrame#jwLine {{ border: none; border-bottom: 1px solid {T.LINE}; }}")
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 5, 0, 6)
    a = QLabel(name)
    a.setObjectName("muted")
    b = QLabel(value)
    b.setWordWrap(True)
    b.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    b.setStyleSheet(f"color: {color or T.TEXT_STRONG}; font-weight: 600;")
    h.addWidget(a)
    h.addWidget(b, 1)
    w.value, w.name = b, a
    return w


class Pick(QAbstractButton):
    """Una opción con su dibujo y su nombre debajo; la elegida, con el borde del color del espacio."""

    def __init__(self, color: str, key: str, text: str, pic: str = "", sub: str = "", height: int = 78):
        super().__init__()
        self.color, self.key, self.pic, self.sub = color, key, pic, sub
        self.pix: QPixmap | None = None
        self.setText(text)
        self.setAccessibleName(text + (f". {sub}" if sub else ""))
        self.setToolTip(sub)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(48)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_pic(self, pix: QPixmap | None) -> None:
        self.pix = pix
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(80, self.height())

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 9, 9)
        p.fillPath(path, QColor(T.SURFACE_2))
        p.setOpacity(1.0 if self.isEnabled() else 0.4)
        big = self.height() > 100
        foot = (24 if big else 19) + (15 if self.sub and big else 0)
        pix = self.pix or (art(self.pic) if self.pic else None)
        if pix is not None and not pix.isNull():
            box = QRectF(r.x() + 2, r.y() + 2, r.width() - 4, r.height() - foot - 2)
            s = pix.deviceIndependentSize()
            k = min(box.width() / s.width(), box.height() / s.height())
            if not big:
                k = max(k, min(box.width() / s.width() * 1.25, box.height() / s.height() * 1.25))
            w, h = s.width() * k, s.height() * k
            p.save()
            p.setClipRect(box)
            p.drawPixmap(QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h), pix, QRectF(pix.rect()))
            p.restore()
        f = p.font()
        f.setPixelSize(13 if big else 11)
        f.setBold(big)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG if self.isChecked() or self.underMouse() else T.TEXT))
        q = QRectF(r.x() + 1, r.bottom() - foot, r.width() - 2, 18)
        p.drawText(q, Qt.AlignCenter, p.fontMetrics().elidedText(self.text(), Qt.ElideRight, int(q.width())))
        if self.sub and big:
            f.setBold(False)
            f.setPixelSize(11)
            p.setFont(f)
            p.setPen(QColor(T.MUTED))
            q.translate(0, 16)
            p.drawText(q, Qt.AlignCenter, p.fontMetrics().elidedText(self.sub, Qt.ElideRight, int(q.width())))
        on, hot = self.isChecked(), self.underMouse() or self.hasFocus()
        p.setOpacity(1.0)
        p.setPen(QPen(QColor(self.color if on else T.EDGE_HOVER if hot else T.LINE), 2 if on or self.hasFocus() else 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)


class Pic(QWidget):
    """Un dibujo de los de `art`, entero y tan grande como deje su hueco."""

    def __init__(self, name: str, low: int = 120):
        super().__init__()
        self.pix = art(name)
        self.setMinimumSize(low, low)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def paintEvent(self, _e) -> None:
        if self.pix.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        s = self.pix.deviceIndependentSize()
        k = min(self.width() / s.width(), self.height() / s.height())
        w, h = s.width() * k, s.height() * k
        p.drawPixmap(QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), self.pix, QRectF(self.pix.rect()))


class Picks(QWidget):
    """Varias `Pick` de las que se elige una."""
    picked = Signal(str)

    def __init__(self, color: str, items: list, cols: int, height: int = 78, spacing: int = 6):
        """`items` = [(clave, nombre, dibujo[, frase])]"""
        super().__init__()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.by: dict[str, Pick] = {}
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(spacing)
        for i, it in enumerate(items):
            b = Pick(color, *it[:3], *it[3:4], height=height)
            b.clicked.connect(lambda _=False, k=it[0]: self.picked.emit(k))
            self.group.addButton(b)
            self.by[it[0]] = b
            g.addWidget(b, i // cols, i % cols)
        for c in range(cols):
            g.setColumnStretch(c, 1)

    def set_height(self, h: int) -> None:
        for b in self.by.values():
            if b.height() != h:
                b.setFixedHeight(h)

    def set(self, key: str) -> None:
        self.group.setExclusive(False)
        for k, b in self.by.items():
            b.setChecked(k == key)
        self.group.setExclusive(True)


class Dial(QWidget):
    """Un regulador con su nombre y su cifra, que también se escribe. `moved` = mientras se arrastra; `done` = al soltar o escribir."""
    moved = Signal(float)
    done = Signal(float)

    def __init__(self, color: str, name: str, lo: float, hi: float, step: float, unit: str = "mm", n: int = 1, scale: float = 1.0):
        super().__init__()
        self.lo, self.hi, self.step, self.unit, self.n, self.scale, self.v = lo, hi, step, unit, n, scale, lo
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        lab = self.lab = QLabel(name)
        lab.setObjectName("muted")
        self.edit = QLineEdit()
        self.edit.setObjectName("wsTitle")
        self.edit.setStyleSheet("font-size: 13px;")
        self.edit.setAlignment(Qt.AlignRight)
        self.edit.setFixedWidth(82)
        self.edit.setAccessibleName(name)
        self.edit.setToolTip("Haz clic para escribir la medida")
        self.edit.editingFinished.connect(self._typed)
        v.addWidget(row(lab, None, self.edit, spacing=4))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setStyleSheet(
            f"QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {T.SURFACE_4}; }}"
            f"QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {color}; }}"
            f"QSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -5px 0; border: 1px solid {T.EDGE}; border-radius: 7px; background: {T.WHITE}; }}"
            f"QSlider::handle:horizontal:focus {{ border: 2px solid {color}; margin: -7px 0; border-radius: 9px; }}")
        self.slider.setRange(0, round((hi - lo) / step))
        self.slider.setAccessibleName(name)
        self.slider.valueChanged.connect(self._slid)
        self.slider.sliderReleased.connect(lambda: self.done.emit(self.v))
        v.addWidget(self.slider)
        self._quiet = False

    def set(self, v: float) -> None:
        self.v, self._quiet = v, True
        self.slider.setValue(round((v - self.lo) / self.step))
        self._quiet = False
        self._show()

    def _show(self) -> None:
        v = self.v * self.scale
        self.edit.setText(f"{num(v, self.n) if abs(round(v, self.n) - v) < 1e-6 else short(v, 2)} {self.unit}")

    def _slid(self, i: int) -> None:
        if self._quiet:
            return
        self.v = round(self.lo + i * self.step, 4)
        self._show()
        self.moved.emit(self.v)
        if not self.slider.isSliderDown():
            self.done.emit(self.v)

    def _typed(self) -> None:
        try:
            v = min(max(read(self.edit.text()) / self.scale, self.lo), self.hi)
        except ValueError:
            v = self.v
        if abs(v - self.v) < 1e-9:
            self._show()
            return
        self.set(v)
        self.done.emit(v)


class Segments(QFrame):
    """Una barra de opciones; la elegida, llena del color del espacio."""
    picked = Signal(str)

    def __init__(self, color: str, items: list):
        super().__init__()
        self.setObjectName("jwSeg")
        ink = ink_on(color)
        self.setStyleSheet(
            f"QFrame#jwSeg {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 9px; }}"
            f"QPushButton#jwSegB {{ background: transparent; border: none; border-radius: 7px; padding: 5px 13px; color: {T.TEXT_SOFT}; font-weight: 600; }}"
            f"QPushButton#jwSegB:hover {{ background: {T.SURFACE_3}; }}"
            f"QPushButton#jwSegB:checked {{ background: {color}; color: {ink}; }}"
            f"QPushButton#jwSegB:focus {{ border: 1px solid {T.EDGE_HOVER}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(3, 3, 3, 3)
        h.setSpacing(2)
        self.by: dict[str, QPushButton] = {}
        g = QButtonGroup(self)
        for k, text in items:
            b = QPushButton(text)
            b.setObjectName("jwSegB")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=k: self.picked.emit(k))
            g.addButton(b)
            h.addWidget(b)
            self.by[k] = b

    def set(self, key: str) -> None:
        self.by[key].setChecked(True)


class Facts(QFrame):
    """La franja de datos bajo el anillo: nombre, cifra grande y lo que la acompaña."""

    def __init__(self, names: list):
        super().__init__()
        self.setObjectName("jwFacts")
        self.setProperty("assistantAvoid", True)               # = assistant_ui.AVOID: la mascota no tapa las cifras
        self.bare(False)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 7, 14, 9)
        h.setSpacing(14)
        self.by = {}
        for i, (key, name) in enumerate(names):
            if i:
                bar = QFrame()
                bar.setFixedWidth(1)
                bar.setStyleSheet(f"background: {T.LINE};")
                h.addWidget(bar)
            v = QVBoxLayout()
            v.setSpacing(1)
            a = QLabel(name)
            a.setObjectName("muted")
            b = QLabel()
            b.setTextFormat(Qt.RichText)
            b.setMinimumWidth(40)
            v.addWidget(a)
            v.addWidget(b)
            h.addLayout(v, 1)
            self.by[key] = (a, b)

    def card(self) -> None:
        """Como tarjeta suelta, en una página sin visor detrás."""
        self.setStyleSheet(f"QFrame#jwFacts {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 12px; }}")

    def bare(self, on: bool) -> None:
        """Sin fondo propio, dentro de un grupo que flota sobre el visor."""
        self.setStyleSheet("QFrame#jwFacts { background: transparent; border: none; }" if on else
                           f"QFrame#jwFacts {{ background: {T.CHROME}; border: none; border-top: 1px solid {T.LINE}; }}")

    def set(self, key: str, big: str, small: str = "", name: str = "", color: str = "") -> None:
        a, b = self.by[key]
        if name:
            a.setText(name)
        b.setText(f"<span style='color:{color or T.TEXT_STRONG}; font-size:16px; font-weight:700'>{big}</span>"
                  f" <span style='color:{T.MUTED}; font-size:12px'>{small}</span>")


class Dot(QLabel):
    """El número de un aviso, en su círculo."""

    def __init__(self, kind: str, number: str):
        super().__init__(number)
        self.kind = kind
        self.setFixedSize(22, 22)
        self.setAlignment(Qt.AlignCenter)
        self.theme_changed()

    def theme_changed(self) -> None:
        """La tinta sale del contraste: con otro aspecto puede ser la contraria."""
        q = QColor(TINT[self.kind])
        self.setStyleSheet(f"background: rgb({q.red()}, {q.green()}, {q.blue()}); color: {ink_on(TINT[self.kind])}; border-radius: 11px; font-weight: 700;")


class Notice(QFrame):
    """Un aviso: su número o su icono, una frase en negrita, otra que la explica y sus botones debajo."""

    def __init__(self, kind: str, head: str, more: str = "", buttons=(), number: str = "", side=None):
        super().__init__()
        self.kind, self.head, self.more = kind, head, more
        q = QColor(TINT[kind])
        rgb = f"{q.red()}, {q.green()}, {q.blue()}"
        self.setObjectName("jwNotice")
        plain = bool(number) or kind in ("info", "missing")
        self.setStyleSheet(f"QFrame#jwNotice {{ background: {T.SURFACE_2}; border-radius: 10px; border: 1px solid {T.LINE if plain else f'rgba({rgb}, 0.6)'}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(10)
        ic = Dot(kind, number) if number else QLabel()
        if not number:
            ic.setPixmap(I.pixmap(ICON[kind], 18, TINT[kind]))
        h.addWidget(ic, 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(3)
        a = strong(head)
        a.setWordWrap(True)
        v.addWidget(a)
        if more:
            b = VK.Words(more)
            b.setObjectName("muted")
            v.addWidget(b)
        self.buttons = {}
        if buttons:
            from ui import flow
            for label, fn in buttons:
                self.buttons[label] = act(label, fn)
            v.addWidget(flow(list(self.buttons.values())))
        h.addLayout(v, 1)
        if side is not None:
            h.addWidget(side)
