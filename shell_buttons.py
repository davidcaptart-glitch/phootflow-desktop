"""Los botones de la dirección C: UNA pieza con dos estilos (D-497). Quien los usa da datos; cómo se ven se cambia aquí.

- **Marco** (`FrameButton`): la P y el nombre, Vista, modo, Exportar, Historial, Últimos trabajos, Atajos, Colaboración. Pequeño, una
  línea, con su dibujo; Red Hat Text. Abierto = borde del color del módulo y un fondo suave.
- **Tarea** (`WordButton`): las de cada módulo. La palabra (Oxanium) y debajo lo que llevas puesto (Red Hat Text): «Luz / +0,35». Sin
  dibujo. El valor es siempre un dato real: un texto o una función que lo lee; si no hay, solo la palabra. Elegida, llena del color del
  módulo con el texto oscuro, así que se distingue también sin ver el color. **Ancho fijo:** `samples` = los pares (palabra, valor) que
  puede llegar a enseñar.

El color es el del módulo o espacio al que pertenece el botón (D-496), nunca fijo: `color_of(clave)`; `primary` = el degradado de la marca
(Exportar). La esquina cortada, abajo a la derecha, es la de la P."""
from __future__ import annotations

import os
import re
from typing import Callable

from PySide6.QtCore import QByteArray, QEvent, QObject, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

import brand_icons as BI
import theme as T

INK = T.INK                       # el texto sobre un botón lleno de color
CUT = 13                          # la esquina cortada de una tarea
SIZES = {                         # tarea: palabra, valor, alto y margen, según con qué se trabaja
    "mouse": {"word": 19, "value": 14, "h": 54, "pad": 12},
    "pen": {"word": 19, "value": 14, "h": 54, "pad": 12},
    "touch": {"word": 21, "value": 16, "h": 78, "pad": 16},
    "touch_slim": {"word": 19, "value": 16, "h": 78, "pad": 10},    # con el dedo, cuando no caben todas
    "pick": {"word": 19, "value": 14, "h": 36, "pad": 22},       # el selector de arriba (D-505): ratón, lápiz y dedo
    "pick_pen": {"word": 19, "value": 14, "h": 36, "pad": 22},
    "pick_touch": {"word": 21, "value": 16, "h": 52, "pad": 26},
    "pick_slim": {"word": 17, "value": 14, "h": 36, "pad": 12},  # el mismo, cuando arriba queda poco sitio
    "pick_touch_slim": {"word": 19, "value": 16, "h": 52, "pad": 15},
    "small": {"word": 16, "value": 13, "h": 54, "pad": 8},      # portátil o panel estrecho
}
ICONS = {                         # tarea con icono y nombre (D-512): dibujo, nombre, valor, margen y ancho mínimo; el alto, el de SIZES
    "mouse": {"icon": 26, "word": 14, "value": 13, "pad": 11, "min": 80},
    "pen": {"icon": 26, "word": 14, "value": 13, "pad": 11, "min": 80},
    "touch": {"icon": 34, "word": 17, "value": 15, "pad": 13, "min": 92},
    "touch_slim": {"icon": 32, "word": 16, "value": 15, "pad": 6, "min": 78},
    "small": {"icon": 24, "word": 13, "value": 12, "pad": 7, "min": 60},
}
FRAME = {                         # marco: letra, alto, margen (el de Exportar aparte) y dibujo
    "mouse": {"font": 15, "h": 34, "pad": 10, "main": 14, "icon": 19},
    "pen": {"font": 15, "h": 36, "pad": 10, "main": 14, "icon": 19},
    "touch": {"font": 17, "h": 50, "pad": 14, "main": 20, "icon": 23},
}


# ---------------------------------------------------------------- color
def color_of(key: str | None, env: str = "") -> str:
    """El color de un módulo («studio»), en un entorno si se da (D-503), o de un espacio («ws:tattoo» o «tattoo»). Sin ninguno (Inicio, Library, Ajustes), claro: el magenta es solo de la P y de Exportar."""
    k = (key or "").removeprefix("ws:")
    if k in BI.ACCENT:
        return BI.tones(k, env)[0]
    return BI.SPACE_GRADIENT[k][1] if k in BI.SPACE_GRADIENT else T.TEXT_STRONG


def _lum(c: QColor) -> float:
    f = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
    return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]


def contrast(a, b) -> float:
    x, y = sorted((_lum(QColor(a)), _lum(QColor(b))), reverse=True)
    return (x + .05) / (y + .05)


def _each(kind: str, color: str, work: Callable[[str, str], str]) -> str:
    """Lo que sale de ese color en cada tema (`work(color, tema)`), apuntado para poder cambiar con todo abierto (D-536)."""
    k = (kind, T.THEME["id"], color.lower())
    if k not in _WORKED:
        got = {t: work(T.value_in(color, t), t) for t in T.THEMES}
        if len({v.lower() for v in got.values()}) > 1 and T.value_in(color, T.DAY) == color:
            T.per_theme(dict.fromkeys(T.THEMES, color))  # el relleno, igual en todos: lo escrito con ese color se distingue de él por una unidad que no se ve
        _WORKED[k] = color if all(v.lower() == color.lower() for v in got.values()) else T.per_theme(got)
    return _WORKED[k]


_WORKED: dict = {}


def on_fill(color: str) -> str:
    """La tinta que se lee sobre ese color lleno: la oscura de siempre; sobre uno oscuro (Inicio y Ajustes, de día), la clara."""
    return _each("tinta", color, lambda c, t: T.of("INK", t) if contrast(T.of("INK", t), c) >= 4.5 else T.of("SURFACE", t))


def under(photo: int, alpha: float = .94, theme: str = "") -> QColor:
    """Lo que se ve de un grupo sobre una foto toda blanca (1) o toda negra (0)."""
    c = QColor(T.of("SURFACE", theme))
    return QColor.fromRgbF(*(alpha * v + (1 - alpha) * photo for v in (c.redF(), c.greenF(), c.blueF())))


def _light(theme: str) -> bool:
    """Paneles claros (D-522): el color de un módulo rellena igual, pero no se lee escrito."""
    return _lum(QColor(T.of("SURFACE", theme))) > .4


def _tone(color: str, theme: str) -> str:
    if not _light(theme):
        return color
    c = QColor(color)
    for m in (T.THEMES[theme].get("modules") or {}).values():
        if m["fill"].upper() == c.name().upper():
            return m["tone"]
    dark = under(0, theme=theme)
    for _ in range(40):
        if contrast(c, dark) >= 4.85:
            break
        c = QColor.fromRgbF(*(v * .94 for v in (c.redF(), c.greenF(), c.blueF())))
    return c.name()


def tone_of(color: str) -> str:
    """Ese color para escribir, dibujar o hacer un borde fino. De noche, el mismo. De día, su tono oscuro: el del tema, o (un espacio) oscurecido hasta leerse."""
    return _each("tono", color, _tone)


def _ink(color: str, theme: str) -> str:
    if _light(theme):
        return _tone(color, theme)
    c, white = QColor(color), under(1, theme=theme)
    for _ in range(20):
        if contrast(c, white) >= 4.6:
            break
        c = QColor.fromRgbF(*(v + (1 - v) * .08 for v in (c.redF(), c.greenF(), c.blueF())))
    return c.name()


def ink_of(color: str) -> str:
    """Ese color para escribir un valor: aclarado lo justo para leerse (4,5) aunque debajo haya una foto blanca. De día, su tono oscuro."""
    return _each("letra", color, _ink)


def cut_path(r: QRectF, cut: float) -> QPainterPath:
    """El rectángulo con la esquina de abajo a la derecha cortada."""
    p = QPainterPath(r.topLeft())
    for q in (r.topRight(), QPointF(r.right(), r.bottom() - cut), QPointF(r.right() - cut, r.bottom()), r.bottomLeft()):
        p.lineTo(q)
    p.closeSubpath()
    return p


def frame_path(r: QRectF, radius: float, cut: float) -> QPainterPath:
    """La forma del marco: esquinas redondas y la de abajo a la derecha, cortada."""
    x0, y0, x1, y1, d = r.left(), r.top(), r.right(), r.bottom(), 2 * radius
    p = QPainterPath(QPointF(x0 + radius, y0))
    p.lineTo(x1 - radius, y0)
    p.arcTo(QRectF(x1 - d, y0, d, d), 90, -90)
    p.lineTo(x1, y1 - cut)
    p.lineTo(x1 - cut, y1)
    p.lineTo(x0 + radius, y1)
    p.arcTo(QRectF(x0, y1 - d, d, d), 270, -90)
    p.lineTo(x0, y0 + radius)
    p.arcTo(QRectF(x0, y0, d, d), 180, -90)
    p.closeSubpath()
    return p


def paint_on(w, color: str, radius: float = 9, cut: float = 0) -> None:
    """Lo elegido en el marco: borde de 2 y un fondo suave, del color de su módulo."""
    p = QPainter(w)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    p.setPen(QPen(c, 2))
    c.setAlphaF(.16)
    p.setBrush(c)
    r = QRectF(w.rect()).adjusted(1, 1, -1, -1)
    p.drawPath(frame_path(r, radius, cut) if cut else frame_path(r, radius, radius * .3))
    p.end()


# ---------------------------------------------------------------- signos
SIGNS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "interfaz", "signos")


def has_sign(name: str) -> bool:
    return bool(name) and os.path.isfile(os.path.join(SIGNS, name + ".svg"))


@T.picture
def sign(name: str, size: int = 19, color: str = "") -> QPixmap:
    """Un dibujo propio (`assets/interfaz/signos`) en sus dos tonos, o en `color` entero (blanco en Exportar, apagado)."""
    with open(os.path.join(SIGNS, name + ".svg"), encoding="utf-8") as f:
        svg = f.read()
    for old, new in (("#EEF0F6", color or T.TEXT_STRONG), ("#8F9ABA", color or T.MUTED), ("#C0C7D8", color or T.TEXT_SOFT)):
        svg = svg.replace(old, new)
    return _drawn(svg, size)


def _drawn(svg: str, size: int) -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


TASKS = os.path.join(os.path.dirname(SIGNS), "barra")


def _mix(a: str, b: str, t: float) -> str:
    x, y = QColor(a), QColor(b)
    return QColor(*(round(u + (v - u) * t) for u, v in zip(x.getRgb()[:3], y.getRgb()[:3]))).name()


def _over(color: str) -> str:
    """El toque de un dibujo encima del color del módulo: blanco, o la tinta si ese color es tan claro que el blanco no se ve."""
    lum = sum(k * (u / 12.92 if u <= .04045 else ((u + .055) / 1.055) ** 2.4) for k, u in zip((.2126, .7152, .0722), QColor(color).getRgbF()[:3]))
    return "#FFFFFF" if 1.05 / (lum + .05) >= 1.6 else INK


@T.picture
def task_icon(name: str, size: int, color: str, state: str = "") -> QPixmap:
    """El dibujo de una tarea (`assets/interfaz/barra`) con el color del módulo; `state` = "" normal, "on" elegida (sobre el color) u "off" apagada."""
    with open(os.path.join(TASKS, name + ".svg"), encoding="utf-8") as f:
        svg = f.read()
    faces = ("#EEF0F6", "#A9B0C2", "#6B738A", "#0B0E17", "#FF883C", "#3ED598", "#FF6B6B")
    if state == "on":
        ink = on_fill(color)
        now = (ink, _mix(ink, color, .34), _mix(ink, color, .55), color) + (_over(color),) * 3
    elif state == "off":
        now = tuple(_mix(T.SURFACE, T.MUTED, q) for q in (.8, .55, .38)) + (T.SURFACE,) + (_mix(T.SURFACE, T.MUTED, .95),) * 3
    else:
        now = (T.TEXT_STRONG, faces[1], faces[2], T.SURFACE, color, T.OK, T.DANGER_TEXT)
    return _drawn(re.sub("|".join(faces), lambda m: QColor(now[faces.index(m[0])]).name(), svg), size)


# ---------------------------------------------------------------- la forma del marco en los paneles de siempre
class _Skin(QObject):
    """Pinta el fondo con la forma del marco debajo de lo que pinte el panel."""

    def eventFilter(self, w, e):
        if e.type() == QEvent.Paint:
            p = QPainter(w)
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(QColor(T.SURFACE))
            p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
            p.drawPath(frame_path(QRectF(w.rect()).adjusted(.5, .5, -.5, -.5), 14, 18))
            p.end()
        return False


def skin(w, on: bool, titles: str = "", paint: bool = True) -> None:
    """Un panel de siempre (la tira del Historial, Colaboración, Atajos) con la forma y la letra del marco; `on=False` lo deja como estaba.
    `titles` = los nombres de sus títulos (QLabel) que pasan a Oxanium 19."""
    old = w.property("mcSheet")
    if on == (old is not None):
        return
    if on:
        w.setProperty("mcSheet", w.styleSheet())
        n = w.objectName()
        css = f"\nQLabel, QPushButton, QLineEdit {{ {T.ui_css(T.UI_TEXT)} }}"
        if paint:
            css += f'\nQFrame#{n}, QFrame#{n}[docked="true"], QFrame#{n}[docked="false"] {{ background: transparent; border: 0; }}'
            w._skin = _Skin(w)
            w.installEventFilter(w._skin)
        css += "".join(f"\nQLabel#{t} {{ {T.ui_css(T.UI_TITLE)} font-size: 19px; font-weight: 600; padding-top: 3px; }}" for t in titles.split())
        w.setStyleSheet(w.styleSheet() + css)
    else:
        w.setProperty("mcSheet", None)
        if getattr(w, "_skin", None) is not None:
            w.removeEventFilter(w._skin)
            w._skin = None
        w.setStyleSheet(old)


# ---------------------------------------------------------------- marco
class FrameButton(QAbstractButton):
    """`icon` = un signo propio (`sign`), un dibujo de `icons` o un QPixmap (el logo del módulo). `arrow` = la flecha de «se abre»; `badge` = el número o «•» de lo nuevo."""
    THEMED = ("_color", "_icon")

    def __init__(self, text: str = "", icon: str | QPixmap = "", tip: str = "", *, primary: bool = False, name: str = "", arrow: bool = False, weight: int = 500,
                 parent=None):
        super().__init__(parent)
        self.arrow, self.weight = arrow, 600 if primary else weight
        self.primary, self.badge, self.off = primary, "", False
        self._icon, self._pms, self._color = icon, {}, T.TEXT_STRONG
        self._mode, self._on, self._compact = "mouse", False, False
        self.setText(text)
        self.setToolTip(tip)
        self.setAccessibleName(name or text or tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def theme_changed(self) -> None:
        self._pms = {}

    def _again(self) -> None:
        self.updateGeometry()
        self.update()

    def set_text(self, text: str) -> None:
        if text != self.text():
            self.setText(text)
            self._again()

    def set_icon(self, icon) -> None:
        self._icon, self._pms = icon, {}
        self._again()

    def set_badge(self, text: str) -> None:
        if text != self.badge:
            self.badge = text
            self._again()

    def set_off(self, off: bool) -> None:
        """Más apagado (Colaboración sin usar): se puede pulsar igual."""
        if off != self.off:
            self.off = off
            self.update()

    def set_key(self, key: str | None, env: str = "") -> None:
        c = color_of(key, env)
        if c != self._color:
            self._color = c
            self.update()

    def color(self) -> str:
        return self._color

    def set_mode(self, mode: str) -> None:
        if mode != self._mode:
            self._mode, self._pms = mode, {}
            self._again()

    def set_compact(self, on: bool) -> None:
        """Solo el dibujo; el nombre queda en la ayuda y para los lectores de pantalla."""
        if on != self._compact:
            self._compact = on
            self._again()

    def set_on(self, on: bool) -> None:
        if on != self._on:
            self._on = on
            self.update()

    def is_on(self) -> bool:
        return self._on or self.isChecked()

    def label(self) -> str:
        return "" if self._compact and self._icon else self.text()

    def _font(self):
        return T.ui_font(T.UI_TEXT, FRAME[self._mode]["font"], self.weight)

    def _pm(self, color: str) -> QPixmap | None:
        if not self._icon:
            return None
        if isinstance(self._icon, QPixmap):
            return self._icon
        if color not in self._pms:
            z = FRAME[self._mode]["icon"]
            if has_sign(self._icon):
                self._pms[color] = sign(self._icon, z, "" if color == T.TEXT_STRONG else color)
            else:
                import icons as I
                self._pms[color] = I.pixmap(self._icon, z, color)
        return self._pms[color]

    def sizeHint(self) -> QSize:
        s, pm, text = FRAME[self._mode], self._pm(T.TEXT_STRONG), self.label()
        w = 2 * (s["main"] if self.primary else s["pad"])
        w += pm.deviceIndependentSize().width() if pm is not None else 0
        w += QFontMetricsF(self._font()).horizontalAdvance(text) + 1 if text else 0
        w += 7 if pm is not None and text else 0
        w += 18 if self.arrow else 0
        w += (max(18, QFontMetricsF(self._font()).horizontalAdvance(self.badge)) + 6) if self.badge else 0
        return QSize(int(w + .99), s["h"])

    minimumSizeHint = sizeHint

    def paintEvent(self, _e):
        s, on, ok = FRAME[self._mode], self.is_on(), self.isEnabled()
        if on and not self.primary:
            paint_on(self, self._color)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        path = frame_path(r.adjusted(1, 1, -1, -1), 9, 10 if self.primary else 2.7)
        p.setPen(Qt.NoPen)
        hot = self.underMouse() and ok
        if self.primary and ok:
            g = QLinearGradient(r.topLeft(), r.topRight())
            g.setColorAt(0, QColor(T.ACCENT_HOVER if hot else T.ACCENT_FILL))
            g.setColorAt(1, QColor(T.VIOLET_LIGHT if hot else T.VIOLET))
            p.setBrush(g)
            p.drawPath(path)
        elif hot and not on:
            p.setBrush(QColor(T.SURFACE_3))
            p.drawPath(path)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(T.TEXT_STRONG), 2))
            p.drawPath(path)
        ink = T.WHITE if self.primary and ok else T.MUTED if not ok or (self.off and not on) else T.TEXT_STRONG
        x, pm, text = r.left() + (s["main"] if self.primary else s["pad"]), self._pm(ink), self.label()
        if pm is not None:
            z = pm.deviceIndependentSize()
            p.drawPixmap(QPointF(x, (r.height() - z.height()) / 2), pm)
            x += z.width() + 7
        f = self._font()
        m = QFontMetricsF(f)
        p.setFont(f)
        p.setPen(QColor(ink))
        if text:
            room = r.right() - x - 6 - (24 if self.badge else 0) - (18 if self.arrow else 0)
            t = m.elidedText(text, Qt.ElideRight, room) if m.horizontalAdvance(text) > room + 1 else text
            p.drawText(QPointF(x, (r.height() + m.capHeight()) / 2), t)
            x += m.horizontalAdvance(t) + 6
        elif self.badge:
            x -= 2
        if self.arrow:
            a = sign("abrir", 11)
            p.save()
            p.translate(r.right() - s["pad"] - 5.5, r.height() / 2)
            if on:                                       # abierto: hacia arriba
                p.rotate(180)
            p.drawPixmap(QPointF(-5.5, -5.5), a)
            p.restore()
        if self.badge == "•":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT))
            p.drawEllipse(QPointF(x + 5, r.height() / 2), 4, 4)
        elif self.badge:
            g = T.ui_font(T.UI_TEXT, 13, 700)
            w = max(18.0, QFontMetricsF(g).horizontalAdvance(self.badge) + 10)
            box = QRectF(x, r.height() / 2 - 9, w, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT))
            p.drawRoundedRect(box, 9, 9)
            p.setFont(g)
            p.setPen(QColor(INK))
            p.drawText(box, Qt.AlignCenter, self.badge)
        p.end()


# ---------------------------------------------------------------- tarea
class WordButton(QAbstractButton):
    THEMED = ("_color", "_ink", "pm")

    def __init__(self, word: str, value: str | Callable[[], str] = "", key: str | None = None, tip: str = "", *, samples=(),
                 primary: bool = False, boxed: bool = False, wide: bool = False, pixmap: QPixmap | None = None,
                 decision: str = "", parent=None):
        super().__init__(parent)
        self._word, self._value, self._shown = word, value, ""
        self.samples, self.primary, self.boxed, self.pm = list(samples), primary, boxed, pixmap
        self._color, self._ink, self.decision = "", "", decision
        self._mode, self._on, self.max_word = "mouse", False, 0
        self.here = False                                 # el paso en el que estás, sin ser lo elegido: la palabra en su color y una raya debajo
        self.icon_name, self._short, self._tip = "", None, tip      # con dibujo: su nombre debajo y el valor, corto, al lado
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

    def set_task_icon(self, name: str, short: Callable[[str], str] | None = None) -> None:
        """Dibujo con su nombre (D-512). `short` = el valor que cabe junto al dibujo; el entero lo dicen la ayuda y el lector de pantalla."""
        self.icon_name, self._short = name, short
        self._shown = ""
        self.sync()
        self.updateGeometry()
        self.update()

    def _small(self, value: str) -> str:
        if value in ("", "–"):
            return ""
        return self._short(value) if self._short else value

    @staticmethod
    def _even(m: QFontMetricsF, text: str) -> float:
        """Lo que ocupa una cifra, valga lo que valga: con «1» y con «8», con «+» y con «−», lo mismo."""
        signs = max(m.horizontalAdvance(c) for c in "+−") if text[:1] in ("+", "−") else 0
        return signs + sum(max(m.horizontalAdvance(d) for d in "0123456789") if c.isdigit() else m.horizontalAdvance(c) for c in (text[1:] if signs else text))

    def set_value(self, value) -> None:
        self._value = value
        self.sync()

    def sync(self) -> None:
        """Vuelve a leer el valor. Barato: si no ha cambiado no repinta."""
        v = self._value() if callable(self._value) else self._value
        v = str(v or "")
        name = ", ".join(x for x in (self._word, "" if self.icon_name and v == "–" else v) if x)
        if name != self.accessibleName():
            self.setAccessibleName(name)
        if v != self._shown:
            came = self.icon_name and bool(self._small(v)) != bool(self._small(self._shown))
            self._shown = v
            if self.icon_name:                            # lo que junto al dibujo va resumido, entero al pasar por encima
                self.setToolTip("\n".join(x for x in (v if v != "–" and self._small(v) != v else "", self._tip) if x))
            if not self.samples or came:
                self.updateGeometry()
            self.update()

    def set_key(self, key: str | None, env: str = "") -> None:
        c = {"yes": T.OK, "no": T.DANGER}.get(self.decision) or color_of(key, env)
        if c != self._color:
            self._color, self._ink = c, T.DANGER_TEXT if self.decision == "no" else ink_of(c)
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

    def set_here(self, here: bool) -> None:
        if here != self.here:
            self.here = here
            self.update()

    # --- medidas
    def _fonts(self):
        if self.icon_name:
            s = ICONS[self._mode]
            return T.ui_font(T.UI_TEXT, s["word"], 500), T.ui_font(T.UI_TEXT, s["value"], 600)
        s = SIZES[self._mode]
        return T.ui_font(T.UI_TITLE, s["word"], 600), T.ui_font(T.UI_TEXT, s["value"], 600)

    def two_lines(self) -> bool:
        return bool(self._shown or any(v for _w, v in self.samples))

    def sizeHint(self) -> QSize:
        s = SIZES[self._mode]
        a, b = (QFontMetricsF(f) for f in self._fonts())
        if self.icon_name:
            i = ICONS[self._mode]
            # el sitio de la cifra solo se guarda cuando la hay (que no baile al cambiar); vacía, dejaba un hueco junto al dibujo
            v = max(self._even(b, self._small(y)) for _x, y in [("", self._shown), *self.samples]) if self._small(self._shown) else 0
            return QSize(max(i["min"], int(max(a.horizontalAdvance(self._word), i["icon"] + (v + 6 if v else 0)) + 2 * i["pad"] + 2)), s["h"])
        w = max(max(a.horizontalAdvance(x) if not self.max_word else min(self.max_word, a.horizontalAdvance(x)), b.horizontalAdvance(y))
                for x, y in [(self._word, self._shown), *self.samples])
        pm = self.pm.deviceIndependentSize().width() + 9 if self.pm is not None else 21 if self.decision else 0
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
            g.setColorAt(0, QColor(T.ACCENT_HOVER if hot else T.ACCENT_FILL))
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
        if self.icon_name:
            self._paint_icon(p, r, on, ok)
            p.end()
            return
        x = r.left() + s["pad"]
        if self.here and not on:
            p.fillRect(QRectF(x, self.height() - 4, 26, 3), QColor(tone_of(self._color)))
        if self.pm is not None:
            z = self.pm.deviceIndependentSize()
            p.drawPixmap(QPointF(x, (self.height() - z.height()) / 2), self.pm)
            x += z.width() + 9
        fw, fv = self._fonts()
        dark = on and not self.primary
        if self.decision:                                # el signo siempre: verde y rojo no los distingue todo el mundo
            mark = sign("aprobar" if self.decision == "yes" else "cerrar", 16, on_fill(self._color) if dark else self._ink if ok else T.MUTED)
            p.drawPixmap(QPointF(x, (self.height() - 16) / 2), mark)
            x += 21
        room = r.right() - x - 6
        p.setPen(QColor(on_fill(self._color) if dark else T.WHITE if self.primary and ok else self._ink if (self.decision or self.here) and ok else T.TEXT_STRONG if ok else T.MUTED))
        p.setFont(fw)
        mw, mv = QFontMetricsF(fw), QFontMetricsF(fv)
        word = mw.elidedText(self._word, Qt.ElideRight, room)
        if self._shown:
            top = (self.height() - mw.capHeight() - 7 - mv.capHeight()) / 2
            p.drawText(QPointF(x, top + mw.capHeight()), word)
            p.setFont(fv)
            p.setPen(QColor(on_fill(self._color) if dark else T.WHITE if self.primary and ok else self._ink if ok else T.MUTED))
            p.drawText(QPointF(x, top + mw.capHeight() + 7 + mv.capHeight()), mv.elidedText(self._shown, Qt.ElideRight, room))
        else:
            if self.primary:
                x = r.left() + max(s["pad"], (r.width() - mw.horizontalAdvance(word)) / 2)
            p.drawText(QPointF(x, (self.height() + mw.capHeight()) / 2), word)
        p.end()

    def _paint_icon(self, p: QPainter, r: QRectF, on: bool, ok: bool) -> None:
        i = ICONS[self._mode]
        fw, fv = self._fonts()
        mw, mv = QFontMetricsF(fw), QFontMetricsF(fv)
        size, value = i["icon"], self._small(self._shown)
        room = r.width() - 8
        value = mv.elidedText(value, Qt.ElideRight, room - size - 6) if value else ""
        wide = size + (6 + mv.horizontalAdvance(value) if value else 0)
        gap = 9 if self._mode.startswith("touch") else 5
        top = (self.height() - size - gap - mw.capHeight()) / 2
        x = r.center().x() - wide / 2
        p.drawPixmap(QPointF(x, top), task_icon(self.icon_name, size, self._color, "on" if on else "" if ok else "off"))
        p.setFont(fv)
        if value:
            p.setPen(QColor(on_fill(self._color) if on else self._ink if ok else T.MUTED))
            p.drawText(QPointF(x + size + 6, top + (size + mv.capHeight()) / 2), value)
        p.setFont(fw)
        p.setPen(QColor(on_fill(self._color) if on else self._ink if self.decision and ok else T.TEXT_STRONG if ok else T.MUTED))
        word = mw.elidedText(self._word, Qt.ElideRight, room)
        p.drawText(QPointF(r.center().x() - mw.horizontalAdvance(word) / 2, top + size + gap + mw.capHeight()), word)


class ToolButton(WordButton):
    """Una herramienta de la fila de encima de las tareas: dibujo, nombre y tecla (`hint`) en una línea (D-512)."""
    LINE = {"pick": (24, 15, 13, 12), "pick_pen": (24, 15, 13, 12), "pick_touch": (30, 18, 15, 15)}      # dibujo, nombre, tecla y margen

    def __init__(self, icon: str, word: str, key: str, env: str, tip: str):
        self.key_hint = self.hint = key
        super().__init__(word, "", env, tip)
        self.icon_name = icon
        self.setAccessibleName(f"{word}, {key}" if key else word)

    def sync(self) -> None:
        pass

    def _line(self):
        """Con poco sitio (`…_slim`), sin la tecla, que sigue en la ayuda; con el dedo, además, el nombre debajo del dibujo."""
        icon, word, hint, pad = self.LINE.get(self._mode.removesuffix("_slim"), self.LINE["pick"])
        return icon, T.ui_font(T.UI_TEXT, word, 500), T.ui_font(T.UI_TEXT, hint, 500), pad

    def sizeHint(self) -> QSize:
        icon, a, b, pad = self._line()
        if self._mode == "pick_touch_slim":
            return QSize(int(max(56, QFontMetricsF(T.ui_font(T.UI_TEXT, 14, 500)).horizontalAdvance(self._word) + 18)), SIZES[self._mode]["h"])
        if self._mode == "pick_slim":
            return QSize(int(icon + 6 + QFontMetricsF(a).horizontalAdvance(self._word) + 2 * 9 + 2), SIZES[self._mode]["h"])
        w = icon + 8 + QFontMetricsF(a).horizontalAdvance(self._word) + (8 + QFontMetricsF(b).horizontalAdvance(self.hint) if self.hint else 0)
        return QSize(int(w + 2 * pad + 2), SIZES[self._mode]["h"])

    minimumSizeHint = sizeHint

    def _paint_icon(self, p, r, on: bool, ok: bool) -> None:
        icon, a, b, pad = self._line()
        if self._mode == "pick_touch_slim":
            f = T.ui_font(T.UI_TEXT, 14, 500)
            p.drawPixmap(QPointF(r.center().x() - 12, 5), task_icon(self.icon_name, 24, self._color, "off" if not ok else "on" if on else ""))
            p.setFont(f)
            p.setPen(QColor(on_fill(self._color) if on else T.TEXT_STRONG if ok else T.MUTED))
            p.drawText(QPointF(r.center().x() - QFontMetricsF(f).horizontalAdvance(self._word) / 2, self.height() - 7), self._word)
            return
        slim = self._mode == "pick_slim"
        if slim:
            pad = 9
        x = r.left() + pad
        p.drawPixmap(QPointF(x, (self.height() - icon) / 2), task_icon(self.icon_name, icon, self._color, "off" if not ok else "on" if on else ""))
        x += icon + (6 if slim else 8)
        side = QRectF(x, 0, r.right() - x - pad + 1, self.height())
        p.setFont(a)
        p.setPen(QColor(on_fill(self._color) if on else T.TEXT_STRONG if ok else T.MUTED))
        p.drawText(side, Qt.AlignVCenter | Qt.AlignLeft, self._word)
        if self.hint and not slim:
            p.setFont(b)
            p.setPen(QColor(on_fill(self._color) if on else T.TEXT_SOFT if ok else T.MUTED))
            p.drawText(side, Qt.AlignVCenter | Qt.AlignRight, self.hint)

