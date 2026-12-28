"""El botón de la dirección C: «la palabra y su valor» (D-497). UNA pieza para todos los que flotan.

Sin dibujos: el nombre en grande (Oxanium) y debajo lo que llevas puesto (Red Hat Text): «Luz / +0,35». El valor es siempre
un dato real: se da un texto o una función que lo lee; si no hay, solo la palabra. La esquina cortada es la de la P.

- **Color:** el del módulo o espacio al que pertenece el botón (D-496), nunca fijo: `color_of(clave)`. Lo elegido va lleno de
  ese color con el texto oscuro y negrita, así que se distingue también sin ver el color. `primary` = el degradado de la
  marca (Exportar).
- **Ancho fijo:** `samples` = los pares (palabra, valor) que puede llegar a enseñar; el ancho es el del mayor y no baila.
- Para lectores de pantalla el nombre es «palabra, valor».

Quien lo use solo da datos; cómo se ve se cambia aquí."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

import brand_icons as BI
import theme as T

INK = T.CHROME                    # el texto sobre un botón lleno de color
CUT = 12                          # la esquina cortada de un botón (la de un grupo, 16)
SIZES = {                         # palabra, valor, alto y margen, según con qué se trabaja
    "mouse": {"word": 17, "value": 13, "h": 42, "pad": 11},
    "pen": {"word": 17, "value": 13, "h": 42, "pad": 11},
    "touch": {"word": 20, "value": 15, "h": 56, "pad": 15},
}


# ---------------------------------------------------------------- color
def color_of(key: str | None) -> str:
    """El color de un módulo («studio») o de un espacio («ws:tattoo» o «tattoo»). Sin ninguno, el de la marca."""
    k = (key or "").removeprefix("ws:")
    if k in BI.ACCENT:
        return BI.ACCENT[k]
    return BI.SPACE_GRADIENT[k][1] if k in BI.SPACE_GRADIENT else T.ACCENT


def _lum(c: QColor) -> float:
    f = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
    return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]


def contrast(a, b) -> float:
    x, y = sorted((_lum(QColor(a)), _lum(QColor(b))), reverse=True)
    return (x + .05) / (y + .05)


def under(photo: int, alpha: float = .94) -> QColor:
    """Lo que se ve de un grupo sobre una foto toda blanca (1) o toda negra (0)."""
    c = QColor(T.SURFACE)
    return QColor.fromRgbF(*(alpha * v + (1 - alpha) * photo for v in (c.redF(), c.greenF(), c.blueF())))


def ink_of(color: str) -> str:
    """Ese color para escribir un valor: aclarado lo justo para leerse (4,5) aunque debajo haya una foto blanca."""
    c, white = QColor(color), under(1)
    for _ in range(20):
        if contrast(c, white) >= 4.6:
            break
        c = QColor.fromRgbF(*(v + (1 - v) * .08 for v in (c.redF(), c.greenF(), c.blueF())))
    return c.name()


def cut_path(r: QRectF, cut: float) -> QPainterPath:
    """El rectángulo con la esquina de abajo a la derecha cortada."""
    p = QPainterPath(r.topLeft())
    for q in (r.topRight(), QPointF(r.right(), r.bottom() - cut), QPointF(r.right() - cut, r.bottom()), r.bottomLeft()):
        p.lineTo(q)
    p.closeSubpath()
    return p


# ---------------------------------------------------------------- el botón
class WordButton(QAbstractButton):
    def __init__(self, word: str, value: str | Callable[[], str] = "", key: str | None = None, tip: str = "", *, samples=(),
                 primary: bool = False, boxed: bool = False, wide: bool = False, pixmap: QPixmap | None = None, parent=None):
        super().__init__(parent)
        self._word, self._value, self._shown = word, value, ""
        self.samples, self.primary, self.boxed, self.pm = list(samples), primary, boxed, pixmap
        self._color, self._ink = "", ""
        self._mode, self._on, self.max_word = "mouse", False, 0
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setToolTip(tip)
        self.setSizePolicy(QSizePolicy.Expanding if wide else QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.set_key(key)
        self.sync()

    # --- datos
    def word(self) -> str:
        return self._word

    def value(self) -> str:
        return self._shown

    def set_word(self, word: str) -> None:
        if word != self._word:
            self._word = word
            self.sync()
            self.updateGeometry()
            self.update()

    def set_value(self, value) -> None:
        self._value = value
        self.sync()

    def sync(self) -> None:
        """Vuelve a leer el valor. Barato: si no ha cambiado no repinta."""
        v = self._value() if callable(self._value) else self._value
        v = str(v or "")
        name = ", ".join(x for x in (self._word, v) if x)
        if name != self.accessibleName():
            self.setAccessibleName(name)
        if v != self._shown:
            self._shown = v
            if not self.samples:
                self.updateGeometry()
            self.update()

    def set_key(self, key: str | None) -> None:
        c = color_of(key)
        if c != self._color:
            self._color, self._ink = c, ink_of(c)
            self.update()

    def color(self) -> str:
        return self._color

    def set_mode(self, mode: str) -> None:
        if mode != self._mode:
            self._mode = mode
            self.updateGeometry()
            self.update()

    def set_on(self, on: bool) -> None:
        """Elegido sin ser una casilla: lo que tiene su panel abierto, la pantalla que se ve…"""
        if on != self._on:
            self._on = on
            self.update()

    def is_on(self) -> bool:
        return self._on or self.isChecked()

    # --- medidas
    def _fonts(self):
        s = SIZES[self._mode]
        return T.ui_font(T.UI_TITLE, s["word"], 600), T.ui_font(T.UI_TEXT, s["value"], 600)

    def two_lines(self) -> bool:
        return bool(self._shown or any(v for _w, v in self.samples))

    def sizeHint(self) -> QSize:
        s = SIZES[self._mode]
        a, b = (QFontMetricsF(f) for f in self._fonts())
        w = max(max(a.horizontalAdvance(x) if not self.max_word else min(self.max_word, a.horizontalAdvance(x)), b.horizontalAdvance(y))
                for x, y in [(self._word, self._shown), *self.samples])
        pm = self.pm.deviceIndependentSize().width() + 9 if self.pm is not None else 0
        return QSize(int(w + pm + 2 * s["pad"] + 2), s["h"])

    minimumSizeHint = sizeHint

    # --- pintar
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        s, on, ok = SIZES[self._mode], self.is_on(), self.isEnabled()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = cut_path(r, CUT)
        fill, edge = None, None
        if self.primary and ok:
            g = QLinearGradient(r.topLeft(), r.topRight())
            hot = self.underMouse()
            g.setColorAt(0, QColor(T.ACCENT_HOVER if hot else T.ACCENT))
            g.setColorAt(1, QColor(T.VIOLET_LIGHT if hot else T.VIOLET))
            fill = g
        elif on:
            fill = QColor(self._color)
        elif self.underMouse() and ok:
            fill = QColor(T.SURFACE_3)
        elif self.boxed:
            fill = QColor(T.SURFACE_2)
        if self.boxed and not on:
            edge = QPen(QColor(T.EDGE_HOVER), 1)
        if fill is not None or edge is not None:
            p.setPen(edge or Qt.NoPen)
            p.setBrush(fill if fill is not None else Qt.NoBrush)
            p.drawPath(path)
        if self.hasFocus():                               # por fuera, blanco; por dentro, oscuro: se ve sobre cualquier color
            p.setBrush(Qt.NoBrush)
            if on or self.primary:
                p.setPen(QPen(QColor(INK), 2))
                p.drawPath(cut_path(r.adjusted(2.5, 2.5, -2.5, -2.5), CUT - 1))
            p.setPen(QPen(QColor(T.TEXT_STRONG), 2))
            p.drawPath(path)
        x = r.left() + s["pad"]
        if self.pm is not None:
            z = self.pm.deviceIndependentSize()
            p.drawPixmap(QPointF(x, (self.height() - z.height()) / 2), self.pm)
            x += z.width() + 9
        fw, fv = self._fonts()
        room = r.right() - x - 6
        dark = on and not self.primary
        p.setPen(QColor(INK if dark else T.WHITE if self.primary and ok else T.TEXT_STRONG if ok else T.MUTED))
        p.setFont(fw)
        mw, mv = QFontMetricsF(fw), QFontMetricsF(fv)
        word = mw.elidedText(self._word, Qt.ElideRight, room)
        if self._shown:
            top = (self.height() - mw.capHeight() - 7 - mv.capHeight()) / 2
            p.drawText(QPointF(x, top + mw.capHeight()), word)
            p.setFont(fv)
            p.setPen(QColor(INK if dark else T.WHITE if self.primary and ok else self._ink if ok else T.MUTED))
            p.drawText(QPointF(x, top + mw.capHeight() + 7 + mv.capHeight()), mv.elidedText(self._shown, Qt.ElideRight, room))
        else:
            if self.primary:
                x = r.left() + max(s["pad"], (r.width() - mw.horizontalAdvance(word)) / 2)
            p.drawText(QPointF(x, (self.height() + mw.capHeight()) / 2), word)
        p.end()
