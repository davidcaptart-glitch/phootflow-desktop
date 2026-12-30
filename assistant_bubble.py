"""El bocadillo de la mascota (Qt; D-538, lámina «bocadillo»): su nombre, lo que le has dicho, lo que contesta, hasta tres botones y un
hueco para escribirle. Solo enseña y avisa: quien contesta y hace es `assistant_chat.Chat`.

- Los colores se leen de `theme` cada vez que se enseña o se pinta: con el botón de noche y día cambia solo.
- `say(...)` = una conversación; `set_content(...)` = un aviso (sugerencia, error, aprobación), con los botones de siempre."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

import settings_link as SL
import theme as T

tr = SL.tr
WIDE = 328
TAIL = 18                 # el pico que apunta a la mascota
RADIUS = 13
DOT_MS = 380              # lo que tarda en pasar al punto siguiente
MIN_BODY = 60


def _a(color: str, alpha: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


def css() -> str:
    """El aspecto con los colores de ahora."""
    on = T.either(T.INK, "WHITE")
    v, press = T.VIOLET_LIGHT, T.VIOLET
    return f"""
QFrame#asBubble, QFrame#asBubble QScrollArea, QWidget#asBody {{ background: transparent; border: none; }}
QFrame#asBubble QLabel, QFrame#asBubble QPushButton, QFrame#asBubble QLineEdit {{ {T.ui_css(T.UI_TEXT)} font-size: 14px; }}
QLabel#asName {{ color: {v}; font-weight: 700; }}
QLabel#asText {{ color: {T.TEXT_STRONG}; }}
QLabel#asSteps {{ color: {T.TEXT}; }}
QLabel#asHint {{ color: {T.MUTED}; font-size: 13px; }}
QLabel#asSaid {{ background: {_a(press, 0.50 if T.THEME["id"] == T.NIGHT else 0.16)}; color: {T.TEXT_STRONG}; border-radius: 8px; padding: 5px 11px; }}
QPushButton#asBtn, QPushButton#asChip {{ background: {T.SURFACE_3}; border: 1px solid {T.EDGE}; border-radius: 8px; color: {T.TEXT_STRONG};
    padding: 0 11px; min-height: 30px; font-weight: 600; }}
QPushButton#asChip {{ font-size: 13px; font-weight: 500; min-height: 26px; padding: 0 9px; }}
QPushButton#asBtn:hover, QPushButton#asChip:hover {{ border-color: {v}; }}
QPushButton#asMain, QPushButton#asSend {{ background: {v}; border: 1px solid {v}; border-radius: 8px; color: {on}; padding: 0 13px;
    min-height: 30px; font-weight: 700; }}
QPushButton#asSend {{ padding: 0; min-height: 26px; max-height: 26px; min-width: 26px; max-width: 26px; }}
QPushButton#asSend:disabled {{ background: {T.SURFACE_4}; border-color: {T.SURFACE_4}; }}
QPushButton#asMain:hover, QPushButton#asSend:hover {{ border-color: {T.TEXT_STRONG}; }}
QPushButton#asBtn:focus, QPushButton#asChip:focus, QPushButton#asMain:focus, QPushButton#asClose:focus {{ border: 2px solid {T.TEXT_STRONG}; }}
QPushButton#asClose {{ background: transparent; border: 1px solid transparent; border-radius: 6px; }}
QPushButton#asClose:hover {{ background: {T.SURFACE_3}; }}
QFrame#asField {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 8px; }}
QFrame#asField[on="true"] {{ border-color: {v}; }}
QLineEdit#asWrite {{ background: transparent; border: none; color: {T.TEXT_STRONG}; padding: 0; selection-background-color: {press}; selection-color: {T.WHITE}; }}
"""


class Dots(QWidget):
    """Tres puntos que se van resaltando uno tras otro mientras trabaja; con movimiento reducido, fijos."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(52, 22)
        self.at, self.still = 0, False
        self.setAccessibleName(tr("Trabajando"))
        self._t = QTimer(self, interval=DOT_MS, timeout=self._next)

    def run(self, on: bool, still: bool = False) -> None:
        self.still, self.at = still, 0
        self.setVisible(on)
        self._t.start() if on and not still else self._t.stop()
        self.update()

    def _next(self) -> None:
        self.at = (self.at + 1) % 3
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for i in range(3):
            lit = self.still or i == self.at
            c = QColor(T.VIOLET_LIGHT)
            c.setAlphaF(1.0 if lit else 0.35)
            p.setBrush(c)
            r = 4.6 if lit and not self.still else 3.6
            p.drawEllipse(QPointF(7 + i * 17, self.height() / 2), r, r)


class _Flow(QWidget):
    """Botones en fila que pasan a la de abajo si no caben."""

    def __init__(self, gap: int = 7):
        super().__init__()
        self.gap, self.items = gap, []

    def put(self, items: list, wide: int) -> None:
        for w in self.items:
            w.hide()
            w.deleteLater()
        self.items = items
        x = y = row = 0
        for w in items:
            w.setParent(self)
            w.ensurePolished()
            s = w.sizeHint()
            n = min(s.width(), wide)
            if x and x + n > wide:
                x, y, row = 0, y + row + self.gap, 0
            w.setGeometry(x, y, n, s.height())
            w.show()
            x, row = x + n + self.gap, max(row, s.height())
        self.setFixedHeight(y + row)
        self.setVisible(bool(items))


class Bubble(QFrame):
    later = Signal()
    mute = Signal()
    seen = Signal()
    sent = Signal(str)            # lo que se ha escrito
    pressed = Signal(str)         # la clave del botón
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("asBubble")
        self.setFixedWidth(WIDE)
        self.kind = ""
        self.tail_left = False
        self.tail_at = 34             # del borde de su lado a la punta
        self.max_h = 520
        self._chat = False
        v = QVBoxLayout(self)
        v.setContentsMargins(15, 11, 15, 14 + TAIL)
        v.setSpacing(9)
        top = QHBoxLayout()
        self.name = QLabel()
        self.name.setObjectName("asName")
        self.b_close = QPushButton()
        self.b_close.setObjectName("asClose")
        self.b_close.setFixedSize(26, 26)
        self.b_close.setIconSize(QSize(17, 17))
        self.b_close.setCursor(Qt.PointingHandCursor)
        self.b_close.setToolTip(tr("Cerrar (Esc)"))
        self.b_close.setAccessibleName(tr("Cerrar"))
        self.b_close.clicked.connect(self.closed)
        top.addWidget(self.name, 1)
        top.addWidget(self.b_close)
        v.addLayout(top)
        self.area = QScrollArea()
        self.area.setFrameShape(QFrame.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setFocusPolicy(Qt.NoFocus)
        self.area.viewport().setAutoFillBackground(False)
        self.body = QWidget()
        self.body.setObjectName("asBody")
        b = QVBoxLayout(self.body)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(9)
        self.said = QLabel()
        self.said.setObjectName("asSaid")
        self.text = QLabel()
        self.text.setObjectName("asText")
        self.steps = QLabel()
        self.steps.setObjectName("asSteps")
        for w in (self.said, self.text, self.steps):
            w.setWordWrap(True)
            w.setTextFormat(Qt.PlainText)          # lo que se escribe y lo que se lee de una guía, tal cual
            w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.said)
        b.addLayout(row)
        b.addWidget(self.text)
        b.addWidget(self.steps)
        self.area.setWidget(self.body)
        v.addWidget(self.area)
        self.dots = Dots()
        v.addWidget(self.dots, 0, Qt.AlignLeft)
        self.buttons = _Flow()
        v.addWidget(self.buttons)
        self.b_later = self._btn(tr("Ahora no"), self.later)
        self.b_mute = self._btn(tr("No sugerir esto"), self.mute)
        self.b_seen = self._btn(tr("Entendido"), self.seen)
        self.old = QWidget()
        o = QHBoxLayout(self.old)
        o.setContentsMargins(0, 0, 0, 0)
        o.setSpacing(7)
        for w in (self.b_later, self.b_mute, self.b_seen):
            o.addWidget(w)
        o.addStretch(1)
        v.addWidget(self.old)
        self.link = SL.link(tr("Cambiar en Ajustes ›"), "assistant", "ai_assistant")
        v.addWidget(self.link, 0, Qt.AlignLeft)
        self.field = QFrame()
        self.field.setObjectName("asField")
        self.field.setFixedHeight(40)
        f = QHBoxLayout(self.field)
        f.setContentsMargins(11, 0, 5, 0)
        f.setSpacing(6)
        self.write = QLineEdit()
        self.write.setObjectName("asWrite")
        self.write.setMaxLength(400)
        self.write.setAccessibleName(tr("Escribe a la mascota"))
        self.write.returnPressed.connect(self._send)
        self.write.textChanged.connect(self._typed)
        self.write.installEventFilter(self)
        self.b_send = QPushButton()
        self.b_send.setObjectName("asSend")
        self.b_send.setIconSize(QSize(18, 18))
        self.b_send.setCursor(Qt.PointingHandCursor)
        self.b_send.setToolTip(tr("Enviar (Intro)"))
        self.b_send.setAccessibleName(tr("Enviar"))
        self.b_send.clicked.connect(self._send)
        f.addWidget(self.write, 1)
        f.addWidget(self.b_send)
        v.addWidget(self.field)
        self.hint = QLabel(tr("Intro para enviar"))
        self.hint.setObjectName("asHint")
        v.addWidget(self.hint)
        self.dots.run(False)
        self.dress()
        self._typed("")

    def _btn(self, text, sig) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("asBtn")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(sig.emit)
        return b

    def dress(self) -> None:
        """Los colores de ahora."""
        import icons
        s = css()
        if s != self.styleSheet():
            self.setStyleSheet(s)
        self.b_close.setIcon(icons.icon("x", 17, T.TEXT_SOFT))
        self.b_send.setIcon(icons.icon("up", 18, T.either(T.INK, "WHITE")))

    theme_changed = dress

    # ------------------------------------------------------------------ lo que enseña
    def set_content(self, name: str, state: str, text: str) -> None:
        """Un aviso de la mascota, con los botones de su estado."""
        self._chat = False
        self.kind = state
        self._fill(name, "", text, "", (), (), "", False)
        self.b_later.setVisible(state == "suggesting")
        self.b_mute.setVisible(state == "suggesting")
        self.link.setVisible(state == "suggesting")
        self.b_seen.setVisible(state == "error")
        self.old.setVisible(state in ("suggesting", "error"))
        self._fit()

    def say(self, name: str, text: str, said: str = "", steps: str = "", buttons=(), chips=(), ask: str = "", busy: bool = False, still: bool = False) -> None:
        """La conversación: `said` = lo que has escrito, `buttons` = [(clave, texto)] (el primero, el principal), `chips` = propuestas para
        pulsar, `ask` = lo que pone el hueco de escribir ("" = sin él), `busy` = los tres puntos."""
        self._chat = True
        self.kind = "chat"
        self._fill(name, said, text, steps, buttons, chips, ask, busy, still)
        self.old.hide()
        self.link.hide()
        self._fit()

    def _fill(self, name, said, text, steps, buttons, chips, ask, busy, still=False) -> None:
        self.dress()
        self.name.setText(name)
        for w, s in ((self.said, said), (self.text, text), (self.steps, steps)):
            w.setText(s)
            w.setVisible(bool(s))
        self.dots.run(busy, still)
        made = []
        for i, (key, label) in enumerate(buttons):
            b = QPushButton(label)
            b.setObjectName("asBtn" if i or key in ("stop", "drop") else "asMain")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.pressed.emit(k))
            made.append(b)
        for label in chips:
            b = QPushButton(label)
            b.setObjectName("asChip")
            b.ensurePolished()
            short = self.text.fontMetrics().elidedText(label, Qt.ElideRight, WIDE - 56)
            if short != label:
                b.setText(short)
                b.setToolTip(label)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, s=label: self.sent.emit(s))
            made.append(b)
        self.buttons.put(made, WIDE - 30)
        self.field.setVisible(bool(ask))
        if ask:
            self.write.setPlaceholderText(ask)
        self._typed(self.write.text())

    def _fit(self) -> None:
        """El alto justo; si no cabe en la ventana, lo que se lee se desplaza."""
        w = WIDE - 30
        self.said.setMaximumWidth(w - 24)
        fm = self.said.fontMetrics()
        self.said.setFixedWidth(min(w - 24, fm.horizontalAdvance(self.said.text()) + 26))
        lay = self.body.layout()
        lay.activate()
        parts = [(self.said, self.said.width()), (self.text, w - 1), (self.steps, w - 1)]
        tall = [x.heightForWidth(n) for x, n in parts if x.text()]
        want = sum(tall) + 9 * max(0, len(tall) - 1)
        self.body.setFixedSize(w, max(1, want))
        self.area.setFixedHeight(max(1, want))
        self.area.setVisible(want > 0)
        self.layout().activate()
        extra = self.layout().totalSizeHint().height() - self.max_h
        if extra > 0:
            self.area.setFixedHeight(max(MIN_BODY, want - extra))
            self.body.setFixedWidth(w - 12)
        self.layout().activate()
        self.setFixedHeight(self.layout().totalSizeHint().height())
        self.updateGeometry()
        self.update()

    # ------------------------------------------------------------------ escribir
    def _typed(self, s: str) -> None:
        self.b_send.setEnabled(bool(s.strip()))
        show = bool(s.strip()) and not self.field.isHidden()
        if show == self.hint.isHidden():
            self.hint.setVisible(show)
            if self._chat:
                self._fit()
                p = self.parentWidget()
                if p is not None and hasattr(p, "_place") and self.isVisible():
                    p._place()

    def _send(self) -> None:
        s = self.write.text().strip()
        if s:
            self.write.clear()
            self.sent.emit(s)

    def eventFilter(self, obj, e):
        if obj is self.write:
            if e.type() in (QEvent.FocusIn, QEvent.FocusOut):
                self.field.setProperty("on", e.type() == QEvent.FocusIn)
                self.field.style().unpolish(self.field)
                self.field.style().polish(self.field)
            elif e.type() == QEvent.ShortcutOverride:     # se está escribiendo: las teclas del módulo no se enteran
                e.accept()
                return True
        return super().eventFilter(obj, e)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape:
            self.closed.emit()
            return
        super().keyPressEvent(e)

    # ------------------------------------------------------------------ la forma
    def path(self) -> QPainterPath:
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1 - TAIL)
        p = QPainterPath()
        p.addRoundedRect(r, RADIUS, RADIUS)
        at = float(self.tail_at) if self.tail_left else self.width() - float(self.tail_at)
        back = 26 if self.tail_left else -26
        t = QPainterPath(QPointF(at, r.bottom() + TAIL - 1))
        t.lineTo(at + back * 1.1, r.bottom() - 1)
        t.lineTo(at + (-6 if self.tail_left else 6), r.bottom() - 1)
        t.closeSubpath()
        return p.united(t)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        edge = {"error": T.DANGER, "waiting_approval": T.WARN}.get(self.kind, T.VIOLET_LIGHT)
        p.setPen(QPen(QColor(edge), 1.6))
        p.setBrush(QColor(T.SURFACE))
        p.drawPath(self.path())

    def mousePressEvent(self, e) -> None:
        e.accept()                    # pulsar el bocadillo no llega a la mascota ni al lienzo
