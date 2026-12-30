"""El interior de las pantallas en la dirección C: UNA pieza (la forma la da `shell_frame`, los botones de abajo `shell_buttons`).

Para una pantalla que ocupa la zona de trabajo: el trabajo grande sobre gris neutro (`Wall`, `Photo`), un solo panel a la derecha (`Side`) con
sus piezas (`section`, `text`, `pair`, `button`, `Segments`, `Slider`, `row`, `check`, `notice`, `card`, `Level`) y los pasos en la barra de
abajo (`step` dice qué palabra y qué valor lleva cada botón de la pantalla).

Cómo se usa: `dress(vista, clave_del_módulo, entorno, modo)` una vez (y al cambiar de color o de modo); desde ahí todo lo de dentro toma su letra,
sus medidas y el color del módulo. `dress(vista, "")` la deja como estaba. **Solo con el marco encendido** (`on(widget)`): apagado, la pantalla
sigue con sus piezas de siempre.

Medidas y colores: NORMAS_C.md §2 bis y §3 (docs/marco_c.md). Magenta no hay: es de la P y de Exportar. Un aviso lleva siempre signo y frase."""
from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

import shell_buttons as B
import theme as T

SIDE_W, SIDE_LOW, SIDE_TOUCH = 320, 300, 340       # el panel de una pantalla entera, en una ventana de menos de 1500 y con el dedo
GAP = 8                           # entre fotos y entre piezas
HIT = {"mouse": 34, "pen": 36, "touch": 48}
TICK = os.path.join(B.SIGNS, "casilla.svg").replace("\\", "/")


def tick(tone: str) -> str:
    """La marca de una casilla encendida: la oscura, o la clara si el color lleno es oscuro."""
    return TICK if B.contrast(T.INK, tone) >= 4.5 else TICK.replace("casilla.svg", "casilla_clara.svg")

MARKS = {"warn": T.WARN, "error": T.DANGER, "ok": T.OK}


# ---------------------------------------------------------------- vestir
def on(w) -> bool:
    """El marco nuevo está encendido en la ventana de este widget."""
    fc = getattr(w.window(), "frame_c", None) if w is not None else None
    return bool(fc is not None and fc.on)


def tone_of(w) -> str:
    """El color del módulo de la pantalla en la que está."""
    while w is not None:
        t = w.property("inTone")
        if t:
            return t
        w = w.parentWidget()
    return T.TEXT_STRONG


def mode_of(w) -> str:
    while w is not None:
        t = w.property("inMode")
        if t:
            return t
        w = w.parentWidget()
    return "mouse"


def dress(w: QWidget, key: str, env: str = "", mode: str = "mouse") -> None:
    """La letra, las medidas y el color del módulo `key` para todo lo que haya dentro de `w`; sin clave, como estaba."""
    old = w.property("inSheet")
    if not key:
        if old is not None:
            w.setStyleSheet(old)
            for k in ("inSheet", "inTone", "inMode"):
                w.setProperty(k, None)
        return
    if old is None:
        w.setProperty("inSheet", w.styleSheet())
    tone = B.color_of(key, env)
    if old is not None and (w.property("inTone"), w.property("inMode")) == (tone, mode):
        return
    w.setProperty("inTone", tone)
    w.setProperty("inMode", mode)
    w.setStyleSheet((w.property("inSheet") or "") + css(tone, mode))
    for c in w.findChildren(QWidget):
        if isinstance(c, (Photo, Wall, Segments, Slider, Level)):
            c.updateGeometry()
            c.update()


T.redo["inSheet"] = lambda w: w.setStyleSheet((w.property("inSheet") or "") + css(w.property("inTone"), w.property("inMode")))


def css(tone: str, mode: str = "mouse") -> str:
    text, title = T.ui_css(T.UI_TEXT), T.ui_css(T.UI_TITLE)
    hit = HIT.get(mode, 34)
    px = 17 if mode == "touch" else 15
    ink, line = B.ink_of(tone), B.tone_of(tone)
    return f"""
QLabel, QPushButton, QCheckBox, QRadioButton, QComboBox, QLineEdit, QListWidget, QToolButton {{ {text} font-size: {px}px; }}
QLabel {{ background: transparent; color: {T.TEXT_STRONG}; }}
QLabel#inTitle {{ {title} font-size: 19px; font-weight: 600; color: {T.TEXT_STRONG}; }}
QLabel#inSection {{ {title} font-size: 14px; font-weight: 600; color: {T.TEXT_SOFT}; }}
QLabel#inSoft {{ font-size: 14px; color: {T.TEXT_SOFT}; }}
QLabel#inStrong {{ font-weight: 600; }}
QLabel#inTone {{ font-weight: 600; color: {ink}; }}
QFrame#inCard {{ background: {T.SURFACE_2}; border: 0; border-radius: 11px; }}
QFrame#inCard[on="true"] {{ border: 2px solid {line}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
QPushButton {{ min-height: {hit - 2}px; padding: 0 12px; border: 1px solid {T.EDGE_HOVER}; border-radius: 9px; background: {T.SURFACE_3};
    color: {T.TEXT_STRONG}; font-weight: 500; }}
QPushButton:hover {{ background: {T.SURFACE_4}; border-color: {T.EDGE_HOVER}; }}
QPushButton:focus {{ border-color: {T.TEXT_STRONG}; }}
QPushButton:checked, QPushButton#inMain {{ background: {tone}; border-color: {tone}; color: {B.on_fill(tone)}; font-weight: 700; }}
QPushButton#inMain:focus {{ border-color: {T.TEXT_STRONG}; }}
QPushButton:disabled {{ color: {T.MUTED}; background: {T.SURFACE_2}; border-color: {T.EDGE}; }}
QPushButton#inQuiet {{ background: transparent; border-color: transparent; color: {T.TEXT_SOFT}; text-align: left; padding: 0 4px; }}
QPushButton#inQuiet:hover {{ color: {T.TEXT_STRONG}; background: {T.SURFACE_3}; }}
QPushButton#inQuiet:focus {{ border-color: {T.TEXT_STRONG}; }}
QLineEdit, QComboBox {{ min-height: {hit - 2}px; padding: 0 11px; border: 1px solid {T.EDGE_HOVER}; border-radius: 9px; background: {T.SURFACE_3};
    color: {T.TEXT_STRONG}; selection-background-color: {tone}; selection-color: {B.on_fill(tone)}; }}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid {T.TEXT_STRONG}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {T.MUTED}; }}
QLineEdit#inName {{ background: transparent; border-color: transparent; font-weight: 600; padding: 0 6px; }}
QLineEdit#inName:hover {{ border-color: {T.EDGE_HOVER}; }}
QLineEdit#inName:focus {{ background: {T.SURFACE_3}; border-color: {T.TEXT_STRONG}; }}
QCheckBox, QRadioButton {{ spacing: 9px; min-height: {hit - 8}px; color: {T.TEXT_STRONG}; background: transparent; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border-radius: 5px; border: 1px solid {T.MUTED}; background: {T.SURFACE_2}; }}
QCheckBox::indicator:checked {{ background: {tone}; border-color: {tone}; image: url("{tick(tone)}"); }}
QRadioButton::indicator {{ width: 15px; height: 15px; border-radius: 8px; border: 1px solid {T.MUTED}; background: {T.SURFACE_2}; }}
QRadioButton::indicator:checked {{ background: {tone}; border-color: {T.TEXT_STRONG}; }}
QCheckBox:focus, QRadioButton:focus {{ color: {T.TEXT_STRONG}; text-decoration: underline; }}
QListWidget {{ background: transparent; border: 0; outline: 0; }}
QListWidget::item {{ border-radius: 9px; color: {T.TEXT_STRONG}; }}
QListWidget::item:hover {{ background: {T.SURFACE_3}; }}
QListWidget::item:selected {{ background: {T.SURFACE_3}; border-left: 4px solid {line}; border-radius: 0; color: {T.TEXT_STRONG}; }}
"""


# ---------------------------------------------------------------- letra
def text(s: str, kind: str = "inSoft", wrap: bool = True) -> QLabel:
    """Texto llano. `kind`: «inSoft» (apoyo, 14), «» (normal), «inStrong», «inTone» (un valor, en el color del módulo)."""
    lb = QLabel(s)
    lb.setTextFormat(Qt.PlainText)
    lb.setObjectName(kind)
    lb.setWordWrap(wrap)
    if wrap:
        lb.setMinimumWidth(1)
    return lb


def section(s: str) -> QLabel:
    """El título de una sección, con su aire: 14 encima y 6 debajo (lo que falta lo pone la separación del panel)."""
    lb = text(s, "inSection", False)
    lb.setContentsMargins(0, 8, 0, 0)
    return lb


def title(s: str) -> QLabel:
    return text(s, "inTitle", False)


def pair(a: str, b: str, tone: bool = False, color: str = "") -> QHBoxLayout:
    """Un dato: el nombre a la izquierda y el valor a la derecha."""
    h = QHBoxLayout()
    h.setSpacing(10)
    h.addWidget(text(a, ""), 1)
    lb = text(b, "inTone" if tone else "inStrong", False)
    lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    if color:
        lb.setStyleSheet(f"color: {color};")
    h.addWidget(lb)
    return h


# ---------------------------------------------------------------- mandos
def button(s: str, fn, kind: str = "", tip: str = "") -> QPushButton:
    """`kind`: «» (normal), «inMain» (lleno del color del módulo: uno por pantalla) o «inQuiet» (sin caja)."""
    b = QPushButton(s)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(tip)
    b.setFocusPolicy(Qt.TabFocus)
    b.clicked.connect(lambda _=False: fn())
    return b


def step(b: QPushButton, word: str = "", value: str = "", here: bool = False) -> QPushButton:
    """Cómo sale un botón de la pantalla en la barra de abajo: la palabra, su valor real y si es el paso en el que estás (subrayado).
    El que se llena es el principal («primary» o «inMain»)."""
    b.setProperty("mcWord", word)
    b.setProperty("mcValue", value)
    b.setProperty("mcHere", here)
    return b


def row(name: str, w: QWidget, wide: int = 92) -> QHBoxLayout:
    """Un campo con su nombre delante."""
    h = QHBoxLayout()
    h.setSpacing(8)
    lb = text(name, "inSoft", False)
    lb.setFixedWidth(wide)
    lb.setBuddy(w)
    w.setAccessibleName(name)
    h.addWidget(lb)
    h.addWidget(w, 1)
    return h


def check(s: str, on_: bool, fn, tip: str = "") -> QCheckBox:
    c = QCheckBox(s)
    c.setChecked(on_)
    c.setToolTip(tip)
    c.setCursor(Qt.PointingHandCursor)
    c.toggled.connect(fn)
    return c


class _Seg(QPushButton):
    """Mide siempre lo de su palabra elegida (en negrita): al elegir otra no se corta ni baila."""

    def sizeHint(self):
        mode = mode_of(self)
        w = QFontMetricsF(T.ui_font(T.UI_TEXT, 17 if mode == "touch" else 15, 700)).horizontalAdvance(self.text())
        return QSize(int(w) + 14, HIT.get(mode, 34))

    minimumSizeHint = sizeHint


class Segments(QFrame):
    """Varias opciones y una elegida, llena del color del módulo. Mismo trato que `events_pick_ui.Segments`: `b`, `set`, `value`, `changed`."""
    changed = Signal(str)

    def __init__(self, items, on_: str = "", fill: bool = True):
        super().__init__()
        self.group = QButtonGroup(self)
        h = QHBoxLayout(self)
        h.setContentsMargins(3, 3, 3, 3)
        h.setSpacing(2)
        self.b = {}
        for k, s in items:
            b = _Seg(s)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.TabFocus)
            b.setStyleSheet("QPushButton { border-radius: 6px; padding: 0 2px; } QPushButton:!checked { background: transparent; border-color: transparent; }"
                            f"QPushButton:!checked:hover {{ background: {T.SURFACE_4}; }} QPushButton:!checked:focus {{ border-color: {T.TEXT_STRONG}; }}"
                            f"QPushButton:!checked:disabled {{ color: {T.MUTED}; }}")
            b.clicked.connect(lambda _=False, k=k: self.changed.emit(k))
            self.group.addButton(b)
            self.b[k] = b
            h.addWidget(b, 1 if fill else 0)
        self.setSizePolicy(QSizePolicy.Expanding if fill else QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.set(on_ or (items[0][0] if items else ""))

    def set(self, k: str) -> None:
        if k in self.b:
            self.b[k].setChecked(True)

    def none(self) -> None:
        """Ninguna elegida (el valor no es de los que se ofrecen)."""
        self.group.setExclusive(False)
        for b in self.b.values():
            b.setChecked(False)
        self.group.setExclusive(True)

    def value(self) -> str:
        return next((k for k, b in self.b.items() if b.isChecked()), "")

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.setBrush(QColor(T.SURFACE_3))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 9, 9)
        p.end()


class Slider(QWidget):
    """Regulador de la dirección C: fila de 44, el nombre y la cifra encima, la barra de 4 debajo con lo movido en el color del módulo.
    `changed(valor, ¿ya está?)`: False mientras se arrastra. Doble clic: a su valor de partida. Flechas, Inicio y Fin con el teclado."""
    changed = Signal(float, bool)

    def __init__(self, name: str, lo: float, hi: float, value: float, start: float | None = None, step: float = 1, fmt=None):
        super().__init__()
        self.name, self.lo, self.hi, self.step = name, lo, hi, step
        self.start = value if start is None else start                    # de dónde sale y a dónde vuelve
        self.fmt = fmt or (lambda v: f"{v:g}".replace(".", ","))
        self._v, self._drag = value, False
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._say()

    def sizeHint(self):
        return QSize(120, 66 if mode_of(self) == "touch" else 44)

    minimumSizeHint = sizeHint

    def value(self) -> float:
        return self._v

    def _say(self) -> None:
        self.setAccessibleName(f"{self.name}, {self.fmt(self._v)}")

    def set(self, v: float, emit: bool = False, final: bool = True) -> None:
        v = max(self.lo, min(self.hi, self.lo + round((v - self.lo) / self.step) * self.step))
        v = round(v, 6)
        moved = v != self._v
        if moved:
            self._v = v
            self._say()
            self.update()
        if emit and (moved or final):
            self.changed.emit(v, final)

    def _x(self, v: float) -> float:
        return 8 + (self.width() - 16) * (v - self.lo) / ((self.hi - self.lo) or 1)

    def _at(self, e, final: bool) -> None:
        self.set(self.lo + (self.hi - self.lo) * (e.position().x() - 8) / max(1, self.width() - 16), True, final)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() > self.height() / 3:
            self._drag = True
            self._at(e, False)

    def mouseMoveEvent(self, e):
        if self._drag:
            self._at(e, False)

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = False
            self._at(e, True)

    def mouseDoubleClickEvent(self, _e):
        self._drag = False
        self.set(self.start, True)

    def wheelEvent(self, e):
        e.ignore()                                       # la rueda es del panel: pasar por encima no cambia nada

    def keyPressEvent(self, e):
        d = {Qt.Key_Left: -1, Qt.Key_Down: -1, Qt.Key_Right: 1, Qt.Key_Up: 1, Qt.Key_PageDown: -10, Qt.Key_PageUp: 10}.get(e.key())
        if d:
            return self.set(self._v + d * self.step, True)
        if e.key() in (Qt.Key_Home, Qt.Key_End):
            return self.set(self.lo if e.key() == Qt.Key_Home else self.hi, True)
        super().keyPressEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        touch, ok = mode_of(self) == "touch", self.isEnabled()
        tone = tone_of(self) if ok else T.MUTED
        f = T.ui_font(T.UI_TEXT, 17 if touch else 15, 400)
        g = T.ui_font(T.UI_TEXT, 17 if touch else 15, 600)
        m, val = QFontMetricsF(g), self.fmt(self._v)
        base = 6 + m.capHeight()
        p.setPen(QColor(T.TEXT_STRONG if ok else T.MUTED))
        p.setFont(f)
        p.drawText(QPointF(0, base), QFontMetricsF(f).elidedText(self.name, Qt.ElideRight, self.width() - m.horizontalAdvance(val) - 10))
        p.setFont(g)
        p.drawText(QPointF(self.width() - m.horizontalAdvance(val), base), val)
        y, r = self.height() - (18 if touch else 11), 12 if touch else 8
        p.setPen(QPen(QColor(T.EDGE_HOVER), 4, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(4, y), QPointF(self.width() - 4, y))
        a, b = self._x(self.start), self._x(self._v)
        if abs(a - b) > .5:
            p.setPen(QPen(QColor(B.tone_of(tone)), 4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(a, y), QPointF(b, y))
        p.setPen(QPen(QColor(T.TEXT_STRONG if self.hasFocus() else T.CHROME), 2 if self.hasFocus() else 1))
        p.setBrush(QColor(T.TEXT_STRONG if ok else T.MUTED))
        p.drawEllipse(QPointF(b, y), r, r)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(T.TEXT_STRONG), 2))
            p.drawEllipse(QPointF(b, y), r + 3, r + 3)
        p.end()


class Level(QWidget):
    """Una barra que se llena (cuánto va, cuántas de cada). `put(0..1)`; None = trabajando, sin saber cuánto falta."""

    def __init__(self, f: float | None = 0.0, h: int = 6):
        super().__init__()
        self.f = f
        self.setFixedHeight(h)
        self.setMinimumWidth(60)

    def put(self, f: float | None) -> None:
        self.f = None if f is None else max(0.0, min(1.0, f))
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        r = QRectF(self.rect())
        k = r.height() / 2
        p.setBrush(QColor(T.EDGE_HOVER))
        p.drawRoundedRect(r, k, k)
        if self.f is None or self.f > 0:
            p.setBrush(QColor(tone_of(self)))
            w = r.width() * (.3 if self.f is None else self.f)
            p.drawRoundedRect(QRectF((r.width() - w) / 2 if self.f is None else 0, 0, max(r.height(), w), r.height()), k, k)
        p.end()


# ---------------------------------------------------------------- avisos y tarjetas
_MARK: dict = {}


def mark(kind: str, size: int = 16, color: str = "") -> QPixmap:
    """El signo de un aviso: ✓, × o el triángulo; «fijar» y los demás, los de `shell_buttons`."""
    c = color or MARKS.get(kind, T.TEXT_STRONG)
    if kind != "warn":
        return B.sign({"ok": "aprobar", "error": "cerrar"}.get(kind, kind), size, c)
    if (size, c) not in _MARK:
        pm = QPixmap(size * 2, size * 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 8, size / 8)                      # dibujado en 16 × 16
        tri = QPainterPath(QPointF(8, 1.6))
        tri.lineTo(15.2, 14.4)
        tri.lineTo(.8, 14.4)
        tri.closeSubpath()
        p.setPen(QPen(QColor(c), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(QColor(c))
        p.drawPath(tri)
        p.setPen(QPen(QColor(T.INK), 1.8, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(8, 6), QPointF(8, 9.6))
        p.drawPoint(QPointF(8, 12.2))
        p.end()
        pm.setDevicePixelRatio(2)
        _MARK[size, c] = pm
    return _MARK[size, c]


def card(margin: int = 12, spacing: int = 8) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("inCard")
    v = QVBoxLayout(f)
    v.setContentsMargins(margin, margin, margin, margin)
    v.setSpacing(spacing)
    return f, v


def notice(kind: str, head: str, more: str = "", *buttons: QPushButton) -> QFrame:
    """Un aviso, junto a lo que afecta: el signo (`warn`, `error`, `ok`), la frase y, debajo, qué se puede hacer."""
    f, v = card(11, 6)
    f.setProperty("kind", kind)
    h = QHBoxLayout()
    h.setSpacing(9)
    s = QLabel()
    s.setPixmap(mark(kind))
    s.setFixedWidth(16)
    h.addWidget(s, 0, Qt.AlignTop)
    t = QVBoxLayout()
    t.setSpacing(1)
    t.addWidget(text(head, "inStrong"))
    if more:
        t.addWidget(text(more))
    h.addLayout(t, 1)
    v.addLayout(h)
    if buttons:
        x = QHBoxLayout()
        x.setSpacing(6)
        for b in buttons:
            x.addWidget(b, 1)
        v.addLayout(x)
    f.setAccessibleName(". ".join(a for a in (head, more) if a))
    return f


# ---------------------------------------------------------------- el panel
class Side(QFrame):
    """El panel de la derecha: la forma del marco (esquinas de 14, corte de 18), su título y lo de dentro (`body`), que se desplaza si no cabe.
    `foot` = lo que se queda siempre a la vista abajo. Mide de alto lo que lleva dentro."""

    def __init__(self, name: str = "", width: int = SIDE_W):
        super().__init__()
        self.setObjectName("inSide")
        self.setFixedWidth(width)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Maximum)
        v = QVBoxLayout(self)
        v.setContentsMargins(15, 11, 7, 16)
        v.setSpacing(6)
        self.head = QHBoxLayout()
        self.head.setContentsMargins(0, 0, 8, 0)
        self.name = title(name)
        self.name.setFixedHeight(32)
        self.head.addWidget(self.name, 1)
        v.addLayout(self.head)
        self.name.setVisible(bool(name))
        self.inner = QWidget()
        self.body = QVBoxLayout(self.inner)
        self.body.setContentsMargins(0, 0, 8, 0)
        self.body.setSpacing(GAP - 1)
        self.sc = _Fit(self.inner)
        v.addWidget(self.sc, 1)
        self.foot = QVBoxLayout()
        self.foot.setContentsMargins(0, 0, 8, 0)
        self.foot.setSpacing(GAP - 1)
        v.addLayout(self.foot)
        self._moved = QTimer(self, singleShot=True, interval=80)          # su alto cambia con lo que lleva: la mascota se aparta otra vez
        self._moved.timeout.connect(self._tell)

    def _tell(self) -> None:
        a = getattr(self.window(), "assistant", None)
        if a is not None and self.isVisible():
            a._place()

    def showEvent(self, e):
        super().showEvent(e)
        self._moved.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._moved.start()

    def set_name(self, s: str) -> None:
        self.name.setText(s)
        self.name.setVisible(bool(s))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(T.SURFACE))
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.drawPath(B.frame_path(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 14, 18))
        p.end()


class _Fit(QScrollArea):
    """Se desplaza solo si no cabe: pide de alto lo que mide lo de dentro a su ancho."""

    def __init__(self, w: QWidget):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.setFocusPolicy(Qt.NoFocus)
        self.setWidget(w)

    def _h(self) -> int:
        w, lay = self.widget(), self.widget().layout()
        return lay.heightForWidth(self.viewport().width()) if lay.hasHeightForWidth() else w.sizeHint().height()

    def sizeHint(self):
        return QSize(self.widget().sizeHint().width(), self._h())

    def minimumSizeHint(self):
        return QSize(0, min(120, self._h()))

    def eventFilter(self, o, e):
        if e.type() == e.Type.LayoutRequest and o is self.widget():
            self.updateGeometry()
        return super().eventFilter(o, e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            self.updateGeometry()


def aside(centre, side: QWidget) -> QWidget:
    """La pantalla: el trabajo al centro, con todo el sitio, y el panel a la derecha, arriba."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(14)
    if isinstance(centre, QWidget):
        h.addWidget(centre, 1)
    else:
        h.addLayout(centre, 1)
    c = QVBoxLayout()                                    # arriba y sin estirarse; si no cabe, hasta abajo
    c.setContentsMargins(0, 0, 0, 0)
    c.addWidget(side)
    c.addStretch(1)
    c.setStretch(0, 1000)
    h.addLayout(c)
    return w


# ---------------------------------------------------------------- fotos
class Photo(QAbstractButton):
    """Una foto entera, sin recortar ni redondear. Elegida, borde de 4 del color del módulo; `mark` = su aviso en la esquina, como en la tira."""
    double = Signal()

    def __init__(self, pm: QPixmap | None, tip: str = "", mark: str = "", size: QSize | None = None, cover: bool = False):
        super().__init__()
        self.pm, self.mark, self.on, self.cover = pm, mark, False, cover
        self.edge = ""                                   # otro color de borde (la que entra, la que sale)
        self.setToolTip(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setFocusPolicy(Qt.NoFocus)                  # la pantalla lleva las flechas
        if size is not None:
            self.setFixedSize(size)

    def ratio(self) -> float:
        return self.pm.width() / self.pm.height() if self.pm is not None and self.pm.height() else 1.5

    def set_on(self, on_: bool) -> None:
        if on_ != self.on:
            self.on = on_
            self.update()

    def set_mark(self, kind: str) -> None:
        if kind != self.mark:
            self.mark = kind
            self.update()

    def mouseDoubleClickEvent(self, _e):
        self.double.emit()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        paint_photo(p, self.rect(), self.pm, self.on, self.mark, tone_of(self), self.edge, self.underMouse(), self.cover)
        p.end()


def fit_rect(r: QRect, pm: QPixmap) -> QRect:
    s = min(r.width() / pm.width(), r.height() / pm.height())
    w, h = round(pm.width() * s), round(pm.height() * s)
    return QRect(r.x() + (r.width() - w) // 2, r.y() + (r.height() - h) // 2, w, h)


def paint_photo(p: QPainter, r: QRect, pm: QPixmap | None, on_: bool, sign: str, tone: str, edge: str = "", hot: bool = False,
                cover: bool = False) -> QRect:
    """La foto como en la tira de Events (también para los delegados de las listas). Devuelve dónde ha quedado."""
    at = r
    if pm is None or pm.isNull():
        p.fillRect(r, QColor(T.SURFACE_2))
    elif cover:
        s = max(r.width() / pm.width(), r.height() / pm.height())
        w, h = r.width() / s, r.height() / s
        p.drawPixmap(r, pm, QRect(int((pm.width() - w) / 2), int((pm.height() - h) * .35), int(w), int(h)))
    else:
        at = fit_rect(r, pm)
        p.drawPixmap(at, pm)
    if sign:
        box = QRect(at.right() - 23, at.y(), 24, 24)
        p.fillRect(box, QColor(T.CHROME))
        p.drawPixmap(box.x() + 4, box.y() + 4, mark(sign))
    if on_ or edge or hot:
        k = 4 if on_ else 3 if edge else 2
        c = QColor(tone if on_ else edge or T.TEXT_STRONG)
        for x in (QRect(at.x(), at.y(), at.width(), k), QRect(at.x(), at.bottom() - k + 1, at.width(), k),
                  QRect(at.x(), at.y(), k, at.height()), QRect(at.right() - k + 1, at.y(), k, at.height())):
            p.fillRect(x, c)
        if on_:                                          # un filo oscuro por dentro: se ve sobre cualquier foto
            p.setPen(QPen(QColor(T.INK), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(at.adjusted(k, k, -k - 1, -k - 1))
    return at


class Wall(QScrollArea):
    """Muchas fotos a la vez, enteras y tan grandes como quepan. Van seguidas, en filas del mismo alto; la primera de cada grupo lleva su nombre
    encima. Si ni así caben, se desplaza."""
    LOW, TIGHT, HIGH, HEAD = 92, 112, 340, 22

    def __init__(self):
        super().__init__()
        self.items: list = []                            # [(foto, «título» o «»)]
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)
        self.box = _Heads(self)
        self.setWidget(self.box)
        self.heads: list = []
        self.named = True                                # con sitio para los títulos

    def put(self, items) -> None:
        """Cambia lo que se enseña; se queda donde estaba."""
        pos = self.verticalScrollBar().value()
        for w, _h in self.items:
            if all(w is not x for x, _t in items):
                w.hide()
                w.deleteLater()
        self.items = list(items)
        for w, _h in self.items:
            w.setParent(self.box)
            w.show()
        self.lay()
        self.verticalScrollBar().setValue(pos)

    def _rows(self, width: int, h: float) -> list:
        """[(alto, [índices])] con filas de alto parecido a `h` que llenan el ancho."""
        out, now, tot = [], [], 0.0
        for i, (w, _t) in enumerate(self.items):
            now.append(i)
            tot += w.ratio()
            if tot * h + GAP * (len(now) - 1) >= width:
                out.append(((width - GAP * (len(now) - 1)) / tot, now))
                now, tot = [], 0.0
        if now:
            out.append((min(out[-1][0] if out else h, (width - GAP * (len(now) - 1)) / tot), now))        # la última, como la de encima
        return out

    def _total(self, rows) -> tuple[float, float]:
        """(alto de las fotos, alto de lo demás)."""
        return sum(h for h, _r in rows), sum(self.HEAD for _h, r in rows if self.named and any(self.items[i][1] for i in r)) + GAP * (len(rows) - 1)

    def plan(self, width: int, height: int) -> tuple[list, float]:
        """Las filas y cuánto se encogen para que quepan todas; gana el reparto con las fotos más grandes. En una ventana baja, antes de
        encoger las fotos se quitan los títulos."""
        self.named = True
        best = self._best(width, height)
        if best and best[2] < self.TIGHT:
            self.named = False
            best = self._best(width, height)
        if best and best[2] >= self.LOW:
            return best[0], best[1]
        self.named = True
        return self._rows(width - 10, max(self.LOW, min(150, width / 6))), 1.0       # no caben: se desplaza

    def _best(self, width: int, height: int):
        best = None
        for h in range(self.HIGH, self.LOW - 1, -6):
            rows = self._rows(width, h)
            a, b = self._total(rows)
            s = min(1.0, (height - b) / a) if a else 1.0
            low = min(x for x, _r in rows) * s if rows else 0
            if best is None or low > best[2]:
                best = (rows, s, low)
        return best

    def lay(self) -> None:
        W, H = self.width(), self.height()
        self.heads = []
        if not self.items or W < 40:
            return self.box.resize(W, H)
        rows, s = self.plan(W, H)
        y = 0.0
        for h, r in rows:
            h *= s
            if self.named and any(self.items[i][1] for i in r):
                y += self.HEAD
            x = 0.0
            for i in r:
                w, t = self.items[i]
                k = w.ratio() * h
                w.setGeometry(QRect(round(x), round(y), round(x + k) - round(x), round(y + h) - round(y)))
                if t and self.named:
                    self.heads.append((QRectF(x, y - self.HEAD, max(k, self._room(r, i, h)), self.HEAD - 3), t))
                x += k + GAP
            y += h + GAP
        self.box.resize(W, max(H, int(y - GAP + .99)) if y - GAP > H + 1 else H)
        self.box.update()

    def _room(self, r: list, i: int, h: float) -> float:
        """El ancho que tiene un título: hasta el siguiente de su fila."""
        w = 0.0
        for j in r[r.index(i):]:
            if j != i and self.items[j][1]:
                break
            w += self.items[j][0].ratio() * h + GAP
        return w - GAP

    def see(self, w: QWidget) -> None:
        self.ensureWidgetVisible(w, 0, self.HEAD + 4)

    def step(self, i: int, dx: int, dy: int) -> int:
        """La foto de al lado, o la de encima o debajo, para las flechas."""
        if not self.items:
            return -1
        if dx:
            return max(0, min(len(self.items) - 1, i + dx))
        c = self.items[i][0].geometry().center()
        ys = sorted({w.y() for w, _t in self.items})
        j = ys.index(self.items[i][0].y()) + dy
        if not 0 <= j < len(ys):
            return i
        return min((n for n, (w, _t) in enumerate(self.items) if w.y() == ys[j]), key=lambda n: abs(self.items[n][0].geometry().center().x() - c.x()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.lay()


class _Heads(QWidget):
    def __init__(self, wall):
        super().__init__()
        self.wall = wall

    def paintEvent(self, _e):
        p = QPainter(self)
        f = T.ui_font(T.UI_TITLE, 14, 600)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_SOFT))
        m = QFontMetricsF(f)
        for r, t in self.wall.heads:
            p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, m.elidedText(t, Qt.ElideRight, r.width()))
        p.end()
