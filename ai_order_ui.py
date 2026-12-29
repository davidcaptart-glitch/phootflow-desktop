"""Ventana del encargo a la IA (D-253, láminas IAChat1–4): a la izquierda la conversación, a la derecha el trabajo, que solo
se mira, con un divisor que se arrastra. Enseña un `ai_order.OrderState` y manda sus órdenes; no decide nada.

- `OrderView(orden, …)`: fila de pasos, `Conversation`, `WorkSide`; modos «both», «max» (el trabajo a todo, la conversación
  en una tira), «fold» (al revés) y «out» (el trabajo en su ventana, `WorkWindow`).
- `Fetcher`: pide las vistas previas en un hilo y solo la última de cada sitio.
- `OrderBox`: el campo de la bienvenida C para escribir el encargo y añadirle fotos o documentos.
- Los adjuntos (D-254) son fichas de `ai_order_files_ui`: en la bienvenida, en el campo de abajo y en la conversación.
Todo texto que viene del motor se pinta como texto llano, nunca como HTML."""
from __future__ import annotations

import os
import threading
from dataclasses import replace

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QProgressBar,
                               QPushButton, QScrollArea, QSizePolicy, QSplitter, QToolButton, QVBoxLayout, QWidget)

import ai_order as O
import icons
import settings_link as SL
import theme as T

tr = SL.tr
CONV_W = 440            # ancho de la conversación la primera vez (lámina)
CONV_MIN, WORK_MIN = 360, 380
READ_W = 760            # la conversación a todo el ancho no pasa de aquí
MASCOT = 56

QSS = f"""
QWidget#aoView, QWidget#aoBody {{ background: {T.CHROME}; }}
QFrame#aoSteps {{ background: {T.CHROME}; border: 0; border-bottom: 1px solid {T.LINE}; }}
QFrame#aoStep {{ border-radius: 8px; background: transparent; border: 1px solid transparent; }}
QFrame#aoStep[k="now"] {{ background: {T.SURFACE_3}; border-color: {T.ACCENT}; }}
QFrame#aoStep[k="wait"] {{ background: {T.SURFACE_3}; border-color: {T.WARN}; }}
QFrame#aoConv {{ background: {T.SURFACE}; border: 0; }}
QFrame#aoHead {{ background: transparent; border: 0; border-bottom: 1px solid {T.LINE}; }}
QFrame#aoFoot {{ background: transparent; border: 0; border-top: 1px solid {T.LINE}; }}
QLabel#aoName {{ color: {T.TEXT_STRONG}; font-size: 11pt; font-weight: 700; }}
QLabel#aoText {{ color: {T.TEXT}; font-size: 10pt; }}
QLabel#aoStrong {{ color: {T.TEXT_STRONG}; font-size: 10pt; font-weight: 700; }}
QLabel#aoTitle {{ color: {T.TEXT_STRONG}; font-size: 11.5pt; font-weight: 700; }}
QLabel#aoVal {{ color: {T.TEXT_STRONG}; font-size: 10pt; }}
QLabel#aoKey {{ color: {T.MUTED}; font-size: 9.5pt; }}
QLabel#aoSoft {{ color: {T.TEXT_SOFT}; font-size: 9.5pt; }}
QLabel#aoTiny {{ color: {T.MUTED}; font-size: 8.5pt; }}
QLabel#aoGuess {{ color: {T.WARN}; font-size: 8.5pt; }}
QLabel#aoMe {{ background: {T.SURFACE_4}; color: {T.TEXT_STRONG}; border-radius: 10px; padding: 9px 12px; font-size: 10pt; }}
QLabel#aoFile {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; border: 1px solid {T.EDGE}; border-radius: 7px;
  padding: 4px 8px; font-size: 9pt; }}
QFrame#aoCard {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QFrame#aoCard[k="warn"] {{ border-color: {T.WARN}; }}
QFrame#aoCard[k="bad"] {{ border-color: {T.DANGER}; }}
QFrame#aoCard[k="idea"] {{ border-color: {T.ACCENT}; }}
QFrame#aoRow[k="now"] {{ background: {T.SURFACE_3}; border-radius: 8px; }}
QFrame#aoFact:hover {{ background: {T.SURFACE_3}; border-radius: 6px; }}
QFrame#aoIdea {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QFrame#aoIdea[on="true"] {{ border-color: {T.ACCENT}; }}
QPushButton#aoBtn {{ min-height: 30px; padding: 0 12px; border-radius: 7px; border: 1px solid {T.EDGE};
  background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; font-size: 9.5pt; }}
QPushButton#aoBtn:hover {{ border-color: {T.ACCENT}; }}
QPushButton#aoBtn:disabled {{ color: {T.FAINT}; }}
QPushButton#aoStop {{ min-height: 30px; padding: 0 12px; border-radius: 7px; border: 1px solid {T.DANGER};
  background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; font-size: 9.5pt; font-weight: 700; }}
QPushButton#aoMain {{ min-height: 32px; padding: 0 14px; border-radius: 7px; border: 0; color: white; font-weight: 700;
  font-size: 9.5pt; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET}); }}
QPushButton#aoMain:hover {{ background: {T.ACCENT_HOVER}; }}
QPushButton#aoMain:disabled {{ background: {T.SURFACE_3}; color: {T.FAINT}; }}
QPushButton#aoChip {{ min-height: 28px; padding: 0 12px; border-radius: 14px; border: 1px solid {T.EDGE};
  background: {T.SURFACE}; color: {T.TEXT}; font-size: 9.5pt; }}
QPushButton#aoChip:hover {{ border-color: {T.ACCENT}; }}
QPushButton#aoChip:checked {{ border-color: {T.ACCENT}; background: {T.SURFACE_4}; color: {T.TEXT_STRONG}; }}
QPushButton#aoFlat {{ border: 0; background: transparent; color: {T.TEXT_SOFT}; font-size: 9.5pt; padding: 2px 0; text-align: left; }}
QPushButton#aoFlat:hover {{ color: {T.TEXT_STRONG}; }}
QToolButton#aoIcon {{ border: 1px solid {T.EDGE}; border-radius: 7px; background: {T.SURFACE_2}; min-width: 30px; min-height: 30px; }}
QToolButton#aoIcon:hover {{ border-color: {T.ACCENT}; }}
QToolButton#aoBare {{ border: 0; background: transparent; min-width: 28px; min-height: 28px; color: {T.MUTED}; font-size: 13pt; }}
QToolButton#aoBare:hover {{ color: {T.TEXT_STRONG}; background: {T.SURFACE_3}; border-radius: 6px; }}
QLineEdit#aoSay, QLineEdit#aoFree {{ min-height: 32px; padding: 0 10px; border-radius: 8px; border: 1px solid {T.EDGE};
  background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; font-size: 10pt; }}
QLineEdit#aoFree {{ min-height: 28px; font-size: 9.5pt; }}
QLineEdit#aoSay:focus, QLineEdit#aoFree:focus {{ border-color: {T.ACCENT}; }}
QProgressBar#aoCap {{ border: 0; border-radius: 2px; background: {T.LINE}; max-height: 4px; min-height: 4px; }}
QProgressBar#aoCap::chunk {{ border-radius: 2px; background: {T.OK}; }}
QProgressBar#aoCap[k="warn"]::chunk {{ background: {T.WARN}; }}
QProgressBar#aoCap[k="bad"]::chunk {{ background: {T.DANGER}; }}
QFrame#aoWork {{ background: {T.BG}; border: 0; }}
QFrame#aoWorkHead {{ background: {T.SURFACE}; border: 0; border-bottom: 1px solid {T.LINE}; }}
QFrame#aoNow {{ background: {T.CHROME}; border: 0; border-top: 1px solid {T.LINE}; }}
QLabel#aoLook {{ background: {T.SURFACE_3}; color: {T.MUTED}; border-radius: 9px; padding: 3px 9px; font-size: 8.5pt; }}
QScrollArea#aoScroll, QWidget#aoFlow {{ background: transparent; border: 0; }}
QSplitter#aoSplit::handle {{ background: {T.CHROME}; border-left: 1px solid {T.LINE}; border-right: 1px solid {T.LINE}; }}
QSplitter#aoSplit::handle:hover {{ background: {T.SURFACE_4}; }}
QFrame#aoBox {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QFrame#aoBox[on="true"] {{ border-color: {T.ACCENT}; }}
QPlainTextEdit#aoWrite {{ background: transparent; border: 0; padding: 0; color: {T.TEXT_STRONG}; font-size: 13pt; }}
QFrame#aoPill {{ background: {T.SURFACE_3}; border: 1px solid {T.OK}; border-radius: 9px; }}
QFrame#aoPill[k="ask"] {{ border-color: {T.WARN}; }}
QFrame#aoPill QPushButton#aoBtn {{ min-height: 22px; padding: 0 9px; font-size: 9pt; }}
QFrame#aoLevel {{ background: transparent; border: 1px solid transparent; border-radius: 9px; }}
QFrame#aoLevel:hover, QFrame#aoLevel:focus {{ background: {T.SURFACE_3}; }}
QFrame#aoLevel[edge="true"] {{ border-color: {T.LINE}; }}
QFrame#aoLevel[on="true"] {{ background: {T.SURFACE_3}; border-color: {T.ACCENT}; }}
QFrame#aoLevel[off="true"]:hover {{ background: transparent; }}
QFrame#aoLine {{ background: {T.LINE}; border: 0; max-height: 1px; min-height: 1px; }}
QWidget#aoWin {{ background: {T.BG}; }}
"""


# ------------------------------------------------------------------ piezas
def lbl(text: str, name: str = "aoText", wrap: bool = True) -> QLabel:
    w = QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setText(str(text))
    w.setObjectName(name)
    w.setWordWrap(wrap)
    if wrap:
        w.setMinimumWidth(20)
        sp = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        sp.setHeightForWidth(True)
        w.setSizePolicy(sp)
    return w


def pic(name: str, size: int = 16, color: str = T.ICON) -> QLabel:
    w = QLabel()
    w.setPixmap(icons.pixmap(name, size, color))
    w.setFixedSize(size, size)
    return w


def btn(text: str, fn=None, main: bool = False, icon: str = "", name: str = "") -> QPushButton:
    b = QPushButton((" " if icon and text else "") + text)
    b.setObjectName(name or ("aoMain" if main else "aoBtn"))
    b.setCursor(Qt.PointingHandCursor)
    b.setAutoDefault(False)
    if icon:
        b.setIcon(icons.icon(icon, 15, T.WHITE if main else T.ICON))
        b.setIconSize(QSize(15, 15))
    if fn is not None:
        b.clicked.connect(lambda _=False: fn())
    return b


def tool(icon: str, tip: str, fn, name: str = "aoIcon", text: str = "") -> QToolButton:
    b = QToolButton()
    b.setObjectName(name)
    if icon:
        b.setIcon(icons.icon(icon, 16, T.ICON))
    if text:
        b.setText(text)
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda _=False: fn())
    return b


def row(*ws, gap: int = 8, stretch: bool = True) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(gap)
    for w in ws:
        h.addWidget(w)
    if stretch:
        h.addStretch(1)
    return h


def card(kind: str = "") -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("aoCard")
    f.setProperty("k", kind)
    v = QVBoxLayout(f)
    v.setContentsMargins(13, 11, 13, 12)
    v.setSpacing(9)
    return f, v


def restyle(w, **props) -> None:
    for k, v in props.items():
        w.setProperty(k, v)
    w.style().unpolish(w)
    w.style().polish(w)


def clear(lay) -> None:
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            it.widget().hide()
            it.widget().deleteLater()
        elif it.layout() is not None:
            clear(it.layout())


def _space_name(env: str) -> str:
    """«Impresión 3D» de «ws:print3d»: el nombre que ve la persona."""
    from ai_system import errand as ER
    return ER.words(env)["name"] or env.split(":")[-1].capitalize()


class Press(QFrame):
    """Un marco que se pulsa entero, también con Intro o Espacio."""
    clicked = Signal()

    def __init__(self, name: str, tip: str = ""):
        super().__init__()
        self.setObjectName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setToolTip(tip)
        self.setAccessibleName(tip)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)


class Spin(QWidget):
    """La rueda de «lo está haciendo»; quieta con el movimiento reducido."""

    def __init__(self, size: int = 14, color: str = T.ACCENT):
        super().__init__()
        self.setFixedSize(size, size)
        self.color, self.a = color, 0
        self.t = QTimer(self)
        self.t.setInterval(60)
        self.t.timeout.connect(self._turn)

    def _turn(self):
        self.a = (self.a - 20) % 360
        self.update()

    def showEvent(self, e):
        import mascots_ui as MU
        if not MU.reduce_motion():
            self.t.start()

    def hideEvent(self, e):
        self.t.stop()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(self.color), 2.4, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(self.rect()).adjusted(2, 2, -2, -2), self.a * 16, 270 * 16)
        p.end()


class Face(QWidget):
    """La mascota en la cabecera, sin el aire de alrededor de sus vídeos (Pula lo trae muy ancho)."""

    def __init__(self, mascot, height: int = MASCOT):
        super().__init__()
        import mascots_ui as MU
        self.v = MU.MascotView(mascot, height, "idle", self)
        self.mascot = mascot
        self.setFixedSize(round(height * 1.15), height)
        self._fit()

    def show_pose(self, pose: str) -> None:
        self.v.show_pose(pose)
        self._fit()

    def _fit(self) -> None:
        m = self.v.movie
        size = m.scaledSize() if m is not None else self.v.pixmap().deviceIndependentSize().toSize()
        a, b = _drawn(m.fileName(), size) if m is not None else (0, size.width())
        self.v.resize(size)
        self.v.move(round(self.width() / 2 - (a + b) / 2), 0)


_DRAWN: dict = {}


def _drawn(path: str, size) -> tuple:
    """Entre qué columnas hay dibujo, mirando unos cuantos fotogramas (se recuerda)."""
    key = (path, size.width(), size.height())
    if key not in _DRAWN:
        import numpy as np
        from PySide6.QtGui import QMovie
        mv, a, b = QMovie(path), size.width(), 0
        mv.setScaledSize(size)
        n = max(1, mv.frameCount())
        for i in range(0, n, max(1, n // 5)):
            mv.jumpToFrame(i)
            im = mv.currentImage().convertToFormat(QImage.Format_RGBA8888)
            if im.isNull():
                continue
            al = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, 3:im.width() * 4:4]
            xs = np.where((al > 20).any(axis=0))[0]
            if len(xs):
                a, b = min(a, int(xs[0])), max(b, int(xs[-1]) + 1)
        _DRAWN[key] = (a, b) if b > a else (0, size.width())
    return _DRAWN[key]


class Fetcher(QObject):
    """Vistas previas en un hilo: de cada sitio («big», una idea) solo cuenta la última pedida."""
    got = Signal(str, object, object)       # sitio, clave, QImage

    def __init__(self, order, parent=None):
        super().__init__(parent)
        self.order = order
        self._lock = threading.Lock()
        self._want: dict = {}
        self._run = False

    def ask(self, place: str, piece: str, rev: int, side: int) -> None:
        with self._lock:
            self._want[place] = (piece, rev, side)
            if self._run:
                return
            self._run = True
        threading.Thread(target=self._loop, name="encargo-vista", daemon=True).start()

    def _loop(self) -> None:
        while True:
            with self._lock:
                if not self._want:
                    self._run = False
                    return
                place = next(iter(self._want))
                key = self._want.pop(place)
            try:
                data = self.order.preview(key[0], key[2])
                img = QImage.fromData(data) if data else QImage()
            except Exception:       # la vista es un extra: sin ella se sigue
                img = QImage()
            try:
                self.got.emit(place, key, img)
            except RuntimeError:    # la ventana ya no está
                return


class Preview(QWidget):
    """La pieza, entera y centrada, con un halo suave en lo último que ha tocado."""
    resized = Signal()

    def __init__(self):
        super().__init__()
        self.img = QImage()
        self.caption, self.touched, self.ghost = "", (), False
        self.air = 0                            # margen alrededor; 0 = el de la pieza sola, con su nombre encima
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(200, 200)

    def show_image(self, img: QImage) -> None:
        self.img = img
        self.update()

    def describe(self, caption: str, touched=(), ghost: bool = False) -> None:
        self.caption, self.touched, self.ghost = caption, touched, ghost
        self.setAccessibleName(caption)
        self.update()

    def side(self) -> int:
        """Lado que hace falta, en saltos de 256 para no pedir otra al mover el divisor."""
        n = max(self.width(), self.height()) * self.devicePixelRatioF()
        return max(512, min(2560, int((n + 255) // 256) * 256))

    def page(self) -> QRectF:
        if self.img.isNull():
            return QRectF()
        m = self.air
        a = QRectF(self.rect()).adjusted(*((m, m, -m, -m) if m else (28, 40, -28, -24)))
        k = min(a.width() / self.img.width(), a.height() / self.img.height())
        w, h = self.img.width() * k, self.img.height() * k
        return QRectF(a.center().x() - w / 2, a.center().y() - h / 2, w, h)

    def resizeEvent(self, e):
        self.resized.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = self.page()
        if r.isEmpty():
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, tr("Preparando la vista…"))
            p.end()
            return
        for i in range(6, 0, -1):                       # sombra de la página
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 16))
            p.drawRoundedRect(r.adjusted(-i, -i + 3, i, i + 5), i, i)
        p.drawImage(r, self.img)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(r.left(), r.top() - 24, max(r.width(), 260), 18), Qt.AlignLeft | Qt.AlignVCenter, self.caption)
        p.setBrush(Qt.NoBrush)
        if self.ghost:
            p.setPen(QPen(QColor(T.MUTED), 2, Qt.DashLine))
            p.drawRect(r.adjusted(-2, -2, 2, 2))
        for x, y, w, h in self.touched:
            q = QRectF(r.left() + x * r.width(), r.top() + y * r.height(), w * r.width(), h * r.height())
            c = QColor(T.ACCENT)
            for i in range(8, 0, -1):
                c.setAlpha(12)
                p.setPen(QPen(c, i * 2))
                p.drawRoundedRect(q, 5, 5)
            c.setAlpha(150)
            p.setPen(QPen(c, 1.5))
            p.drawRoundedRect(q, 5, 5)
        p.end()


class Outline(QWidget):
    """Antes de que haya nada: la silueta de lo que saldrá."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(212, 300)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.EDGE_HOVER), 2, Qt.DashLine))
        p.drawRoundedRect(QRectF(1, 1, 210, 298), 4, 4)
        p.drawEllipse(QPointF(106, 98), 58, 58)
        for x, y, w in ((40, 196, 132), (62, 224, 88), (78, 250, 56)):
            p.drawLine(QPointF(x, y), QPointF(x + w, y))
        p.end()


class Strip(QWidget):
    """La tira del lado que no se ve: clic = vuelve."""
    clicked = Signal()

    def __init__(self, text: str, tip: str):
        super().__init__()
        self.text = text
        self.setFixedWidth(34)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setToolTip(tip)
        self.setAccessibleName(tip)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.SURFACE))
        p.setPen(QColor(T.LINE))
        p.drawLine(0, 0, 0, self.height())
        p.drawLine(33, 0, 33, self.height())
        p.setPen(QColor(T.TEXT_STRONG if self.underMouse() or self.hasFocus() else T.TEXT))
        p.translate(34, 14)
        p.rotate(90)
        p.drawText(QRectF(0, 0, self.height() - 20, 34), Qt.AlignLeft | Qt.AlignVCenter, self.text)
        p.end()


def egress_row(eg: O.Egress) -> QWidget:
    """Qué sale y a quién. Verde: nada. Ámbar: ha salido o está saliendo."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(9)
    c = T.OK if eg.state == "none" else T.WARN
    h.addWidget(pic("lock" if eg.state == "none" else "export", 16, c), 0, Qt.AlignTop)
    v = QVBoxLayout()
    v.setSpacing(1)
    a = lbl(eg.head, "aoStrong")
    a.setStyleSheet(f"color: {c}; font-size: 9.5pt;")
    v.addWidget(a)
    if eg.text:
        v.addWidget(lbl(eg.text, "aoSoft"))
    h.addLayout(v, 1)
    return w


def spend_text(s: O.Spend) -> tuple[str, str]:
    a = tr("Este encargo") + " " + s.order if s.order else ""
    b = (tr("Este mes") + " " + s.month + (f" {tr('de')} {s.cap}" if s.cap else "")) if s.month else ""
    return a, b


# ------------------------------------------------------------------ la fila de pasos
class StepsBar(QFrame):
    stop = Signal()
    compare = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("aoSteps")
        self.setFixedHeight(46)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 0, 12, 0)
        self.box = QHBoxLayout()
        self.box.setSpacing(6)
        h.addLayout(self.box)
        h.addStretch(1)
        self.cmp_btn = btn("", self.compare.emit, icon="compare")
        self.cmp_btn.setToolTip(tr("El mismo encargo, con cada nivel, lado a lado"))
        self.cmp_btn.hide()
        h.addWidget(self.cmp_btn)
        self.comparing = False
        self.stop_btn = btn(tr("Parar"), self.stop.emit, icon="stop", name="aoStop")
        self.stop_btn.setToolTip(tr("Para y deja guardado lo hecho"))
        h.addWidget(self.stop_btn)
        self._sig = None

    def set_state(self, st: O.OrderState) -> None:
        self.stop_btn.setVisible(st.phase == O.WORKING and not self.comparing)
        sig = (st.stages, st.phase == O.WORKING)
        if sig == self._sig:
            return
        self._sig = sig
        clear(self.box)
        for i, s in enumerate(st.stages):
            if i:
                self.box.addWidget(lbl("›", "aoKey", False))
            f = QFrame()
            f.setObjectName("aoStep")
            f.setProperty("k", s.state)
            f.setFixedHeight(30)
            h = QHBoxLayout(f)
            h.setContentsMargins(9, 0, 9, 0)
            h.setSpacing(7)
            t = lbl(s.text, "aoVal" if s.state in ("now", "wait") else "aoSoft" if s.state == "ok" else "aoKey", False)
            h.addWidget(t)
            if s.state == "ok":
                h.addWidget(pic("check", 14, T.OK))
            elif s.state == "wait":
                h.addWidget(pic("paw", 14, T.WARN))
            elif s.state == "now":
                h.addWidget(Spin(12) if sig[1] else pic("pause", 13, T.WARN))
            self.box.addWidget(f)


# ------------------------------------------------------------------ la conversación
STATE_LINE = {O.ASKING: ("Te pregunta", T.WARN), O.CHOOSING: ("Elige una idea", T.WARN), O.WORKING: ("Trabajando", T.ACCENT_HOVER),
              O.STOPPED: ("Parado", T.MUTED), O.DONE: ("Terminado", T.OK), O.KEPT: ("Guardado", T.OK),
              O.UNDONE: ("Deshecho", T.MUTED), O.PROBLEM: ("Necesita que mires algo", T.WARN)}
POSE = {O.ASKING: "waiting_approval", O.CHOOSING: "suggesting", O.WORKING: "working", O.PROBLEM: "error"}
SAY = {O.ASKING: "O contéstame aquí con tus palabras…", O.CHOOSING: "Mezcla o cambia lo que quieras…",
       O.WORKING: "Dile algo mientras trabaja…", O.STOPPED: "Dile qué cambiar antes de seguir…",
       O.DONE: "Pide un cambio: «el reloj más pequeño»…", O.KEPT: "Pide otro cambio…",
       O.PROBLEM: "Dile cómo seguir…"}


class Questions(QWidget):
    """Preguntas con sus respuestas para pulsar, o escribir otra cosa. `answers` = {pregunta: valor}."""
    entered = Signal()
    changed = Signal()

    def __init__(self, qs):
        super().__init__()
        self.setObjectName("aoFlow")
        import ui as UI
        c = QVBoxLayout(self)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(12)
        self.answers = {q.id: q.value for q in qs if q.value}
        self.q_btn, self.q_free = {}, {}
        for q in qs:
            c.addWidget(lbl(q.text, "aoStrong"))
            box = QWidget()
            fl = UI.FlowLayout(box, 6)
            grp = QButtonGroup(box)
            grp.setExclusive(False)
            for val, text in q.options:
                b = QPushButton(text)
                b.setObjectName("aoChip")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                b.setChecked(bool(q.value) and val == q.value)
                b.clicked.connect(lambda _=False, i=q.id, x=val: self._answer(i, x))
                grp.addButton(b)
                fl.addWidget(b)
                self.q_btn[(q.id, val)] = b
            if q.free:
                e = QLineEdit()
                e.setObjectName("aoFree")
                e.setPlaceholderText(q.free)
                e.setFixedWidth(150)
                if q.value and q.value not in [o[0] for o in q.options]:
                    e.setText(q.value)
                e.textEdited.connect(lambda t, i=q.id: self._answer(i, t.strip(), True))
                e.returnPressed.connect(self.entered)
                fl.addWidget(e)
                self.q_free[q.id] = e
            c.addWidget(box)

    def _answer(self, qid: str, val: str, typed: bool = False) -> None:
        if val:
            self.answers[qid] = val
        else:
            self.answers.pop(qid, None)
        for (i, x), b in self.q_btn.items():
            if i == qid:
                b.setChecked(bool(val) and x == val)
        if not typed and qid in self.q_free:
            self.q_free[qid].clear()
        self.changed.emit()


class Conversation(QFrame):
    cmd = Signal(str, dict)
    another = Signal()
    history = Signal(QWidget)
    idea_shown = Signal(str)
    repeat = Signal(str)                    # el mismo encargo, con otro nivel

    def __init__(self, mascot=None, name: str = "Pula", parent=None, cfg: str = "", attach: bool = False):
        super().__init__(parent)
        import ai_order_files_ui as FU
        self.cfg, self.attach = cfg, attach     # attach: el motor admite adjuntos a mitad del encargo
        self._send_after = False
        self.service = None                     # fn() -> el servicio
        self.levels = lambda: ()                # los que quedan por probar con este encargo (los da el motor)
        self.setObjectName("aoConv")
        self.setMinimumWidth(CONV_MIN)
        self.st: O.OrderState | None = None
        self.idea = ""
        self.fetch: Fetcher | None = None
        self.thumbs: dict = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QFrame()
        head.setObjectName("aoHead")
        head.setFixedHeight(64)
        h = QHBoxLayout(head)
        h.setContentsMargins(12, 2, 10, 2)
        h.setSpacing(10)
        self.face = None
        if mascot is not None:
            self.face = Face(mascot)
            h.addWidget(self.face)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addStretch(1)
        col.addWidget(lbl(name, "aoName", False))
        self.status = lbl("", "aoKey", False)
        col.addWidget(self.status)
        col.addStretch(1)
        h.addLayout(col, 1)
        h.addWidget(btn(tr("Otro encargo"), self.another.emit, icon="plus"))
        self.hist = tool("clock", tr("Tus encargos"), lambda: self.history.emit(self.hist), "aoBare")
        h.addWidget(self.hist)
        v.addWidget(head)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("aoScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        flow = QWidget()
        flow.setObjectName("aoFlow")
        outer = QHBoxLayout(flow)
        outer.setContentsMargins(14, 14, 14, 14)
        inner = QWidget()
        inner.setObjectName("aoFlow")
        inner.setMaximumWidth(READ_W)
        outer.addWidget(inner)
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(12)
        self.parts: dict = {}
        for key in ("log", "facts", "last", "ideas", "questions", "steps", "photo", "problem", "delivery", "suggestion"):
            w = QWidget()
            w.setObjectName("aoFlow")
            q = QVBoxLayout(w)
            q.setContentsMargins(0, 0, 0, 0)
            q.setSpacing(10)
            self.lay.addWidget(w)
            self.parts[key] = [w, q, None]
        self.lay.addStretch(1)
        self.scroll.setWidget(flow)
        v.addWidget(self.scroll, 1)
        foot = QFrame()
        foot.setObjectName("aoFoot")
        fo = QHBoxLayout(foot)
        fo.setContentsMargins(14, 10, 14, 12)
        fi = QWidget()
        fi.setMaximumWidth(READ_W)
        fo.addWidget(fi)
        self.foot = QVBoxLayout(fi)
        self.foot.setContentsMargins(0, 0, 0, 0)
        self.foot.setSpacing(8)
        self.eg_box = QVBoxLayout()
        self.foot.addLayout(self.eg_box)
        sp = QHBoxLayout()
        sp.setSpacing(7)
        self.coin = pic("coin", 16, T.TEXT_SOFT)
        sp.addWidget(self.coin)
        self.sp_order = lbl("", "aoSoft", False)
        self.sp_month = lbl("", "aoSoft", False)
        sp.addWidget(self.sp_order, 1)
        sp.addWidget(self.sp_month)
        self.foot.addLayout(sp)
        self.cap = QProgressBar()
        self.cap.setObjectName("aoCap")
        self.cap.setTextVisible(False)
        self.cap.setRange(0, 1000)
        self.foot.addWidget(self.cap)
        self.tray = FU.Tray(cfg, first=self._next_file)
        self.tray.changed.connect(self._tray_changed)
        self.foot.addWidget(self.tray)
        say = QHBoxLayout()
        say.setSpacing(6)
        self.add_btn = tool("clip", tr("Añadir imágenes, documentos o referencias"), self._add_menu)
        self.add_btn.setVisible(attach)
        say.addWidget(self.add_btn)
        self.say = QLineEdit()
        self.say.setAcceptDrops(False)          # lo suelto lo recoge la ventana entera
        self.say.installEventFilter(self)
        self.say.textChanged.connect(self.tray.set_text)
        self.say.setObjectName("aoSay")
        self.say.setMaxLength(4000)
        self.say.returnPressed.connect(self._say)
        say.addWidget(self.say, 1)
        self.send_btn = tool("send", tr("Enviar"), self._say)
        say.addWidget(self.send_btn)
        self.foot.addLayout(say)
        v.addWidget(foot)
        self._eg = None
        self._stick = True          # sigue el final mientras la persona no suba
        bar = self.scroll.verticalScrollBar()
        bar.valueChanged.connect(lambda x: setattr(self, "_stick", x >= bar.maximum() - 24))
        bar.rangeChanged.connect(lambda _a, b: self._stick and bar.setValue(b))

    # -------------------------------------------------------- estado
    def set_state(self, st: O.OrderState) -> None:
        old, self.st = self.st, st
        if self.idea not in [i.id for i in st.ideas]:
            self.idea = st.ideas[0].id if st.ideas else ""
        text, col = STATE_LINE[st.phase]
        if st.suggestion is not None and st.phase == O.KEPT:
            text, col = "Tiene una idea", T.ACCENT_HOVER
        self.status.setText(tr(text))
        self.status.setStyleSheet(f"color: {col};")
        if self.face is not None and (old is None or old.phase != st.phase):
            m = self.face.mascot
            self.face.show_pose(m.pose_of(POSE.get(st.phase, "idle")) if m else "idle")
        k = len(st.log)
        cut = k
        ficha = st.phase in (O.ASKING, O.CHOOSING) and bool(st.facts)    # D-252: la ficha, antes del plan
        if ficha:                                           # lo entendido, delante de lo último que dice
            while cut and st.log[cut - 1].who == "ai":
                cut -= 1
        choosing = st.phase == O.CHOOSING
        can = st.phase in SAY
        files = st.files if can else tuple(replace(f, fixed=True) for f in st.files)     # cerrado: solo se miran
        log = lambda ms: (ms, tuple(f for f in files if any(f.id in m.files for m in ms)), can) if ms else ()   # noqa: E731
        self._part("log", log(st.log[:cut]), self._log)
        self._part("facts", st.facts if ficha else (), self._facts)
        self._part("last", log(st.log[cut:]), self._log)
        if not choosing:
            self.thumbs = {}                    # una miniatura que llegue tarde ya no tiene dónde ir
        self._part("ideas", st.ideas if choosing else (), self._ideas)
        self._part("questions", st.questions if st.phase == O.ASKING else (), self._questions)
        self._part("steps", (st.steps, st.phase) if st.phase in (O.WORKING, O.STOPPED, O.PROBLEM) and st.steps else (),
                   self._steps)
        self._part("photo", st.photo if st.phase == O.WORKING else None, self._photo)
        self._part("problem", st.problem if st.phase == O.PROBLEM else None, self._problem)
        self._part("delivery", st.delivery if st.phase == O.DONE else None, self._delivery)
        self._part("suggestion", st.suggestion, self._suggestion)
        if st.egress != self._eg:
            self._eg = st.egress
            clear(self.eg_box)
            if st.egress.head or st.egress.text:
                self.eg_box.addWidget(egress_row(st.egress))
        a, b = spend_text(st.spend)
        self.sp_order.setText(a)
        self.sp_month.setText(b)
        self.coin.setVisible(bool(a or b))
        self.cap.setVisible(bool(st.spend.cap))
        self.cap.setValue(int(max(0.0, min(1.0, st.spend.ratio)) * 1000))
        restyle(self.cap, k="bad" if st.spend.full else "warn" if st.spend.ratio >= .8 else "")
        self.say.setEnabled(can)
        self.add_btn.setEnabled(can)
        self.send_btn.setEnabled(can)
        self.hint()

    def hint(self) -> None:
        phase = self.st.phase if self.st is not None else ""
        self.say.setPlaceholderText(tr(SAY.get(phase, "Para seguir, pulsa «Otro encargo»")))

    def _part(self, key: str, data, build) -> None:
        p = self.parts[key]
        if p[2] is not None and p[2] == data:
            return                                          # igual que antes: no se toca (ni lo que se está escribiendo)
        p[2] = data
        clear(p[1])
        p[0].setVisible(bool(data))
        if data:
            build(p[1], data)

    def _say(self) -> None:
        t = self.say.text().strip()
        if not (t or self.tray.items) or self.st is None or self.st.phase not in SAY:
            return
        if self.tray.reading:                   # sale solo en cuanto se acabe de leer
            self._send_after = True
            return
        self._send_after = False
        files = self.tray.take()                # antes de vaciar el campo: el uso propuesto sale de lo escrito
        self.say.clear()
        self._stick = True
        self.cmd.emit("say", {"text": t, "files": files} if files else {"text": t})

    # -------------------------------------------------------- adjuntos
    def _next_file(self) -> int:
        import ai_order_files as F
        return max([F.number(f.id) for f in self.st.files] if self.st is not None else [], default=0) + 1

    def _add_menu(self) -> None:
        import ai_order_files_ui as FU
        self._menu = FU.add_menu(self, self.cfg, self.add_files)
        self._menu.popup(self.add_btn.mapToGlobal(self.add_btn.rect().topLeft()) - QPoint(0, self._menu.sizeHint().height()))

    def add_files(self, entries) -> bool:
        if not entries or not self.attach or self.st is None or self.st.phase not in SAY:
            return False
        self._send_after = False
        self.tray.add(entries)
        self.say.setFocus()
        return True

    def _tray_changed(self) -> None:
        if self._send_after and not self.tray.reading:
            self._say()

    def eventFilter(self, o, e):
        if o is self.say and self.attach:
            import ai_order_files_ui as FU
            if FU.paste_key(e):
                return self.add_files(FU.from_mime(QApplication.clipboard().mimeData(), True))
        return super().eventFilter(o, e)

    # -------------------------------------------------------- partes
    def _log(self, v, data) -> None:
        import ai_order_files_ui as FU
        log, files, can = data
        byid = {f.id: f for f in files}
        for m in log:
            if m.who == "me":
                if m.text:
                    b = lbl(m.text, "aoMe")
                    b.setMaximumWidth(560)
                    h = QHBoxLayout()
                    h.addStretch(1)
                    h.addWidget(b, 6)
                    v.addLayout(h)
                for i in m.files:
                    if i in byid:
                        c = FU.FileCard(byid[i], actions=can and self.attach)
                        c.setMaximumWidth(560)
                        c.use.connect(lambda k, u: self.cmd.emit("file_use", {"id": k, "use": u}), Qt.QueuedConnection)
                        c.remove.connect(lambda k: self.cmd.emit("detach", {"id": k}), Qt.QueuedConnection)
                        h = QHBoxLayout()
                        h.addStretch(1)
                        h.addWidget(c, 6)
                        v.addLayout(h)
                names = [n for n in m.files if n not in byid]
                if names:
                    f = QHBoxLayout()
                    f.addStretch(1)
                    for n in names[:3]:
                        c = lbl(n, "aoFile", False)
                        f.addWidget(c)
                    if len(names) > 3:
                        f.addWidget(lbl(f"+{len(names) - 3}", "aoFile", False))
                    v.addLayout(f)
            else:
                v.addWidget(lbl(m.text, "aoTitle" if m.kind == "title" else "aoText"))

    def _facts(self, v, facts) -> None:
        f, c = card()
        c.setSpacing(2)
        c.addLayout(row(lbl(tr("Lo que he entendido"), "aoStrong", False)))
        c.itemAt(0).layout().addWidget(lbl(tr("Pulsa para corregir"), "aoKey", False))
        for fa in facts:
            r = Press("aoFact", tr("Corregir") + ": " + fa.label)
            h = QHBoxLayout(r)
            h.setContentsMargins(4, 3, 4, 3)
            h.setSpacing(9)
            k = lbl(fa.label, "aoKey", False)
            k.setFixedWidth(64)
            h.addWidget(k)
            val = lbl(fa.value, "aoVal")
            h.addWidget(val, 1)
            missing = fa.source == "missing"
            guess = lbl(tr("falta") if missing else tr("lo supongo yo"), "aoGuess", False)
            guess.setVisible(missing or (fa.source == "guess" if fa.source else fa.assumed))
            h.addWidget(guess)
            r.clicked.connect(lambda h=h, val=val, g=guess, fa=fa: self._correct(h, val, g, fa))
            c.addWidget(r)
        v.addWidget(f)

    def _correct(self, h, val, guess, fa) -> None:
        if val.isHidden():
            return
        e = QLineEdit(fa.value)
        e.setObjectName("aoFree")
        val.hide()
        guess.hide()
        h.insertWidget(1, e, 1)
        e.setFocus()
        e.selectAll()
        done = [False]

        def end():
            if done[0]:
                return
            done[0] = True
            t = e.text().strip()
            if t and t != fa.value:
                val.setText(t)
                self.cmd.emit("correct", {"key": fa.key, "value": t})
            else:
                guess.setVisible(fa.source in ("guess", "missing") if fa.source else fa.assumed)
            val.show()
            e.hide()
            e.deleteLater()
        e.editingFinished.connect(end)

    def _ideas(self, v, ideas) -> None:
        h = QHBoxLayout()
        h.setSpacing(8)
        self.thumbs, self._idea_w = {}, {}
        for i in ideas:
            w = Press("aoIdea", i.title)
            q = QVBoxLayout(w)
            q.setContentsMargins(8, 8, 8, 8)
            q.setSpacing(6)
            th = QLabel()
            th.setAlignment(Qt.AlignCenter)
            th.setFixedHeight(146)
            q.addWidget(th)
            t = lbl(i.title, "aoStrong")
            t.setAlignment(Qt.AlignCenter)
            q.addWidget(t)
            w.clicked.connect(lambda k=i.id: self.pick(k))
            h.addWidget(w, 1)
            self.thumbs[i.id] = th
            self._idea_w[i.id] = w
            if self.fetch is not None and i.piece:
                self.fetch.ask("idea:" + i.id, i.piece, 0, 320)
        v.addLayout(h)
        self._idea_text = lbl("", "aoText")
        v.addWidget(self._idea_text)
        v.addLayout(row(btn(tr("Hacer esta"), lambda: self.cmd.emit("choose", {"idea": self.idea}), True),
                        btn(tr("Otras tres"), lambda: self.cmd.emit("more_ideas", {}))))
        self.pick(self.idea)

    def pick(self, iid: str) -> None:
        self.idea = iid
        i = next((x for x in self.st.ideas if x.id == iid), None)
        if i is None:
            return
        for k, w in self._idea_w.items():
            restyle(w, on=k == iid)
        self._idea_text.setText(i.text)
        self._idea_text.setVisible(bool(i.text))
        self.idea_shown.emit(iid)

    def set_thumb(self, iid: str, img: QImage) -> None:
        th = self.thumbs.get(iid)
        if th is None or img.isNull():
            return
        from PySide6.QtGui import QPixmap
        d = self.devicePixelRatioF()
        pm = QPixmap.fromImage(img.scaled(int(100 * d), int(142 * d), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        pm.setDevicePixelRatio(d)
        th.setPixmap(pm)

    def _questions(self, v, qs) -> None:
        f, c = card()
        self.qs = Questions(qs)
        self.qs.entered.connect(self._go)
        self.q_btn, self.q_free = self.qs.q_btn, self.qs.q_free
        c.addWidget(self.qs)
        v.addWidget(f)
        v.addLayout(row(btn(tr("Seguir"), self._go, True), btn(tr("Decide tú el resto"), lambda: self._go(True))))

    def _go(self, rest: bool = False) -> None:
        self.cmd.emit("answer", {"values": dict(self.qs.answers), "rest": bool(rest)})

    def _steps(self, v, data) -> None:
        steps, phase = data
        stopped = phase != O.WORKING
        box = QVBoxLayout()
        box.setSpacing(1)
        for s in steps:
            r = QFrame()
            r.setObjectName("aoRow")
            r.setProperty("k", s.state)
            h = QHBoxLayout(r)
            h.setContentsMargins(9, 7, 9, 7)
            h.setSpacing(10)
            if s.state == "ok":
                m = pic("check", 15, T.OK)
            elif s.state == "wait" or (s.state == "now" and stopped):
                m = pic("pause", 15, T.WARN)
            elif s.state == "now":
                m = Spin(15)
            else:
                m = lbl("○", "aoKey", False)
                m.setFixedWidth(15)
                m.setAlignment(Qt.AlignCenter)
            h.addWidget(m, 0, Qt.AlignTop)
            q = QVBoxLayout()
            q.setSpacing(1)
            q.addWidget(lbl(s.text, "aoStrong" if s.state in ("now", "wait") else "aoSoft" if s.state == "ok" else "aoKey"))
            if s.detail:
                q.addWidget(lbl(s.detail, "aoSoft"))
            h.addLayout(q, 1)
            box.addWidget(r)
        v.addLayout(box)
        if phase == O.STOPPED:
            v.addLayout(row(btn(tr("Seguir desde ahí"), lambda: self.cmd.emit("resume", {}), True),
                            btn(tr("Deshacer lo hecho"), lambda: self.cmd.emit("undo", {}), icon="undo")))

    def _settings(self) -> QPushButton:
        return SL.link(tr("Cambiar en Ajustes ›"), "ai", "")

    def _photo(self, v, ph) -> None:
        f, c = card("warn")
        c.addLayout(row(pic("export", 17, T.WARN), lbl(ph.title, "aoStrong", False)))
        for a, b in ph.rows:
            h = QHBoxLayout()
            h.setSpacing(10)
            k = lbl(a, "aoKey", False)
            k.setFixedWidth(62)
            h.addWidget(k, 0, Qt.AlignTop)
            h.addWidget(lbl(b, "aoVal"), 1)
            c.addLayout(h)
        if ph.can_refuse:
            c.addLayout(row(btn(tr("Sin fotos"), lambda: self.cmd.emit("no_photos", {}), icon="x")))
        c.addLayout(row(lbl(tr("Sigue sin esperar."), "aoSoft", False), self._settings()))
        v.addWidget(f)

    def _problem(self, v, p) -> None:
        f, c = card("bad" if p.kind == "cap" else "warn")
        c.addLayout(row(pic("warn", 17, T.DANGER if p.kind == "cap" else T.WARN), lbl(p.title, "aoStrong", False)))
        c.addWidget(lbl(p.text))
        if p.left:
            c.addWidget(lbl(p.left, "aoSoft"))
        if p.actions:
            c.addLayout(row(*[btn(t, lambda k=k: self._act(k), main) for k, t, main in p.actions]))
        v.addWidget(f)

    def _act(self, k: str) -> None:
        if k == "settings":
            SL.open_settings("ai", "")
        elif k in O.COMMANDS:
            self.cmd.emit(k, {})

    def _delivery(self, v, d) -> None:
        v.addWidget(lbl(d.title, "aoTitle"))
        for t in d.lines:
            v.addWidget(lbl(t))
        for u in d.uses:
            f = QFrame()
            f.setObjectName("aoCard")
            h = QHBoxLayout(f)
            h.setContentsMargins(12, 9, 12, 9)
            h.setSpacing(11)
            h.addWidget(pic(u.icon if u.icon in icons.names() else "archive", 18, T.ACCENT_HOVER))
            q = QVBoxLayout()
            q.setSpacing(1)
            q.addWidget(lbl(u.title, "aoStrong"))
            q.addWidget(lbl(u.text, "aoSoft"))
            h.addLayout(q, 1)
            v.addWidget(f)
        if d.cost:
            f = QFrame()
            f.setObjectName("aoCard")
            h = QHBoxLayout(f)
            h.setContentsMargins(12, 9, 12, 9)
            h.setSpacing(11)
            h.addWidget(pic("coin", 18, T.ACCENT_HOVER))
            q = QVBoxLayout()
            q.setSpacing(1)
            for t, n in zip(d.cost, ("aoStrong", "aoSoft")):
                q.addWidget(lbl(t, n))
            h.addLayout(q, 1)
            v.addWidget(f)
        keep = btn(tr("Me lo quedo"), lambda: self.cmd.emit("keep", {}), True, "check")
        chg = btn(tr("Pedir un cambio"), lambda: self.say.setFocus(), icon="send")
        und = btn(tr("Deshacer todo"), lambda: self.cmd.emit("undo", {}), icon="undo")
        und.setToolTip(tr("Lo hecho va a la Papelera de PhootFlow"))
        more = self.levels()
        again = btn(tr("Probar con otro nivel"), lambda: self._again(self.levels()), icon="coin")
        again.setToolTip(tr("Repite el encargo en un diseño nuevo; este no se toca"))
        for b in (keep, chg, again, und):
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        v.addLayout(row(keep, chg, stretch=False))
        self.again_box = None
        if more:
            v.addLayout(row(again, und, stretch=False))
            w = QWidget()
            w.setObjectName("aoFlow")
            self.again_box = QVBoxLayout(w)
            self.again_box.setContentsMargins(0, 0, 0, 0)
            v.addWidget(w)
            w.hide()
        else:
            again.deleteLater()
            v.addWidget(und)
        if d.touched:
            t = lbl("\n".join("· " + x for x in d.touched), "aoSoft")
            t.hide()
            b = btn("▸  " + tr("Qué ha tocado"), name="aoFlat")

            def flip():
                t.setVisible(t.isHidden())
                b.setText(("▸  " if t.isHidden() else "▾  ") + tr("Qué ha tocado"))
            b.clicked.connect(lambda _=False: flip())
            v.addWidget(b)
            v.addWidget(t)

    def _again(self, levels, on: str = "", error: str = "") -> None:
        """«Repetir este encargo con otro nivel»: elegir cuál, viendo qué vuelve a salir, antes de gastar nada."""
        box = self.again_box
        if box is None:
            return
        w = box.parentWidget()
        if not on and not w.isHidden():
            w.hide()
            return
        clear(box)
        on = on or next((x.id for x in levels if x.can), "")
        base = base_name(O.levels(self.service())) if self.service is not None else ""
        f, c = card("idea")
        c.addWidget(lbl(tr("Repetir este encargo con otro nivel"), "aoStrong"))
        self.again_rows = {}
        for x in levels:
            r = Press("aoLevel", x.name if x.can else x.why)
            r.setProperty("on", x.id == on)
            r.setProperty("off", not x.can)
            r.setProperty("edge", True)
            h = QHBoxLayout(r)
            h.setContentsMargins(11, 8, 11, 8)
            q = QVBoxLayout()
            q.setSpacing(2)
            q.addWidget(lbl(x.name + (f" · {x.tag}" if x.tag else ""), "aoStrong" if x.can else "aoKey"))
            n = O.times(x)
            small = (f"{n} " + tr("el precio de") + f" {base}" if n and base else "")
            q.addWidget(lbl(" · ".join(t for t in (x.model, small) if t), "aoTiny"))
            note = x.warn if x.can else x.why
            if note:
                q.addWidget(lbl(note, "aoGuess"))
            h.addLayout(q, 1)
            if x.id == on:
                h.addWidget(pic("check", 16, T.OK))
            if x.can:
                r.clicked.connect(lambda i=x.id: self._again(levels, i))
            else:
                r.setCursor(Qt.ArrowCursor)
                r.setFocusPolicy(Qt.NoFocus)
            c.addWidget(r)
            self.again_rows[x.id] = r
        x = next((x for x in levels if x.id == on), None)
        if x is None:
            c.addWidget(lbl(tr("Ahora no queda otro nivel que probar con este encargo."), "aoSoft"))
        elif x.out or x.ratio:
            h = QHBoxLayout()
            h.setSpacing(9)
            h.addWidget(pic("export", 16, T.WARN), 0, Qt.AlignTop)
            h.addWidget(lbl(x.out or tr("Se paga aparte y cuenta en tu tope."), "aoSoft"), 1)
            c.addLayout(h)
        if error:
            c.addWidget(lbl(error, "aoGuess"))
        no = btn(tr("Ahora no"), w.hide)
        if x is not None:
            go = btn(tr("Probar con") + " " + x.name, None, True)

            def start():
                go.setEnabled(False)            # un doble clic no lo paga dos veces
                self.repeat.emit(x.id)
            go.clicked.connect(lambda _=False: start())
            c.addLayout(row(go, no))
        else:
            c.addLayout(row(no))
        box.addWidget(f)
        w.show()

    def repeat_failed(self, level: str, why: str) -> None:
        self._again(self.levels(), level, why)

    def _suggestion(self, v, s) -> None:
        f, c = card("idea")
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(pic("bulb", 18, T.ACCENT_HOVER), 0, Qt.AlignTop)
        h.addWidget(lbl(s.text, "aoVal"), 1)
        c.addLayout(h)
        go = lambda a: self.cmd.emit("suggestion", {"answer": a})   # noqa: E731
        c.addLayout(row(btn(s.yes, lambda: go("yes"), True), btn(tr("Ahora no"), lambda: go("no"))))
        r = row(btn(tr("No sugerir esto"), lambda: go("mute"), name="aoFlat"))
        r.addWidget(SL.link(tr("Cambiar en Ajustes ›"), "assistant", ""))
        c.addLayout(r)
        if s.note:
            c.addWidget(lbl(s.note, "aoSoft"))
        v.addWidget(f)


# ------------------------------------------------------------------ el lado del trabajo
class WorkSide(QFrame):
    """Cómo va la pieza. Solo se mira: para cambiarla a mano, «Retocar a mano» la abre en su módulo."""
    retouch = Signal(str)
    maximize = Signal()
    detach = Signal()
    fold = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("aoWork")
        self.setMinimumWidth(WORK_MIN)
        self.fetch: Fetcher | None = None
        self.st: O.OrderState | None = None
        self.idea = ""
        self.piece = ""
        self._asked = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QFrame()
        head.setObjectName("aoWorkHead")
        head.setFixedHeight(46)
        h = QHBoxLayout(head)
        h.setContentsMargins(14, 0, 8, 0)
        h.setSpacing(8)
        self.title = lbl("", "aoStrong", False)
        h.addWidget(self.title)
        self.dot = lbl("●", "aoKey", False)
        self.dot.setStyleSheet(f"color: {T.ACCENT};")
        self.dot.setToolTip(tr("Trabajando"))
        h.addWidget(self.dot)
        self.look = lbl(tr("Solo mirar"), "aoLook", False)
        self.look.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        h.addWidget(self.look)
        h.addStretch(1)
        self.hand = btn("", lambda: self.retouch.emit(self.piece), icon="open")
        self.hand.setToolTip(tr("Lo abre para que lo cambies tú. Mientras, la IA no lo toca."))
        h.addWidget(self.hand)
        self.b_max = tool("expand", tr("Ampliar a toda la ventana"), self.maximize.emit)
        self.b_out = tool("monitor", tr("Llevar a otra pantalla"), self.detach.emit)
        self.b_fold = tool("", tr("Plegar"), self.fold.emit, "aoBare", "›")
        for b in (self.b_max, self.b_out, self.b_fold):
            h.addWidget(b)
        v.addWidget(head)
        self.empty = QWidget()
        eh = QHBoxLayout(self.empty)
        eh.addStretch(1)
        self.outline = Outline()
        eh.addWidget(self.outline)
        eh.addSpacing(36)
        col = QVBoxLayout()
        col.setSpacing(12)
        col.addStretch(1)
        self.e_title = lbl("", "aoTitle")
        col.addWidget(self.e_title)
        self.e_rows = []
        for ic, t in (("eye", "Se actualiza solo con cada paso."), ("open", "Para cambiarlo tú, «Retocar a mano»."),
                      ("monitor", "Puedes ampliarlo, plegarlo o llevarlo a otra pantalla.")):
            r = QWidget()
            rh = QHBoxLayout(r)
            rh.setContentsMargins(0, 0, 0, 0)
            rh.setSpacing(10)
            rh.addWidget(pic(ic, 16, T.ACCENT_HOVER), 0, Qt.AlignTop)
            rh.addWidget(lbl(tr(t)), 1)
            r.setFixedWidth(280)
            col.addWidget(r)
            self.e_rows.append(r)
        col.addStretch(1)
        eh.addLayout(col)
        eh.addStretch(1)
        v.addWidget(self.empty, 1)
        self.view = Preview()
        self.view.resized.connect(self._ask)
        v.addWidget(self.view, 1)
        self.now = QFrame()
        self.now.setObjectName("aoNow")
        self.now.setFixedHeight(40)
        n = QHBoxLayout(self.now)
        n.setContentsMargins(14, 0, 18, 0)
        n.setSpacing(10)
        self.spin = Spin(13)
        self.ok = pic("check", 15, T.OK)
        n.addWidget(self.spin)
        n.addWidget(self.ok)
        self.now_text = lbl("", "aoVal", False)
        self.now_text.setMinimumWidth(40)
        self.now_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        n.addWidget(self.now_text, 1)
        self.now_eg = lbl("", "aoSoft", False)
        self.now_sp = lbl("", "aoSoft", False)
        n.addWidget(self.now_eg)
        n.addWidget(self.now_sp)
        v.addWidget(self.now)
        self.alone = False              # sin la conversación al lado: lo que sale y lo gastado, abajo

    def set_mode(self, mode: str) -> None:
        self.alone = mode in ("max", "out")
        self.b_max.setVisible(mode != "out")
        self.b_out.setVisible(mode != "out")
        self.b_fold.setVisible(mode == "both")
        self.b_max.setToolTip(tr("Volver a los dos lados") if mode == "max" else tr("Ampliar a toda la ventana"))
        if self.st is not None:
            self.set_state(self.st)

    def show_idea(self, iid: str) -> None:
        self.idea = iid
        if self.st is not None:
            self.set_state(self.st)

    def set_state(self, st: O.OrderState) -> None:
        self.st = st
        idea = next((i for i in st.ideas if i.id == self.idea), None) or (st.ideas[0] if st.ideas else None)
        if st.phase == O.CHOOSING and idea is not None:
            p = st.piece(idea.piece) or O.Piece(idea.piece, idea.title, status="idea")
            title = tr("Idea") + " " + idea.title
            cap = tr("Todavía no está hecha")
        else:
            p = st.piece(st.working_on) or next(iter(st.pieces), None)
            if p is not None and p.status == "idea":
                p = None
            title = p.title if p else st.title
            cap = " · ".join(x for x in ((p.title, p.size, p.note) if p else ()) if x)
        live = st.phase == O.WORKING
        ghost = p is not None and p.status == "idea"
        self.piece = p.id if p else ""
        self.title.setText(title)
        self.dot.setVisible(live)
        self.look.setVisible(p is not None)
        self.hand.setVisible(p is not None and not ghost)
        if p is not None and not ghost:
            from shell_welcome import MODULE_NAMES
            self.hand.setText(tr("Retocar a mano") + "  ·  " + (MODULE_NAMES.get(p.env) or _space_name(p.env)))
        self.empty.setVisible(p is None)
        self.view.setVisible(p is not None)
        gone = st.phase == O.UNDONE
        self.e_title.setText(tr("Deshecho: aquí ya no queda nada") if gone else tr("Aquí verás el trabajo mientras se hace"))
        self.outline.setVisible(not gone)
        for r in self.e_rows:
            r.setVisible(not gone)
        if p is not None:
            self.view.describe(cap, p.touched if live else (), ghost)
            self._ask()
        done = st.phase == O.KEPT
        text = st.now if live else tr("Guardado") if done else ""
        self.spin.setVisible(live)
        self.ok.setVisible(done)
        self.now_text.setText(text)
        self.now_text.setToolTip(text)
        a, b = spend_text(st.spend)
        self.now_eg.setText(st.egress.head.rstrip(":") if self.alone else "")
        self.now_eg.setToolTip(st.egress.text)
        self.now_eg.setStyleSheet(f"color: {T.OK if st.egress.state == 'none' else T.WARN};")
        self.now_sp.setText(" · ".join(x for x in (a, b) if x) if self.alone else "")
        self.now.setVisible(bool(text) or self.alone)

    def _ask(self) -> None:
        if self.fetch is None or not self.piece or self.st is None or self.view.isHidden():
            return
        p = self.st.piece(self.piece)
        key = (self.piece, p.rev if p else 0, self.view.side())
        if self._asked is not None and self._asked[:2] == key[:2] and self._asked[2] >= key[2]:
            return
        if self._asked is None or self._asked[0] != key[0]:
            self.view.show_image(QImage())      # otra pieza: nunca la de antes con el nombre de esta
        self._asked = key
        self.fetch.ask("big", *key)

    def set_image(self, key, img: QImage) -> None:
        if key[0] == self.piece and not img.isNull():
            self.view.show_image(img)


# ------------------------------------------------------------------ el mismo encargo con cada nivel (D-263)
COL_W = 300                 # ancho mínimo de cada columna; si no caben, se desplaza a un lado
ACT = {"keep": ("Quedarme con este", "check"), "big": ("Ampliar", "expand"), "hand": ("Retocar a mano", "open"),
       "stop": ("Parar este", "stop"), "resume": ("Seguir", "play"), "open": ("Ver qué pasa", "eye"),
       "restore": ("Recuperar", "undo"), "undo": ("Apartar este", "archive")}


class Column(QFrame):
    """Un nivel: cómo va o cómo ha quedado, lo que ha costado y qué se puede hacer con él. Ninguno se destaca."""
    act = Signal(str, str, object)          # id del encargo, qué, datos

    def __init__(self, order):
        super().__init__()
        self.setObjectName("aoCard")
        self.setMinimumWidth(COL_W)
        self.order, self.oid = order, order.state.id
        self.fetch = Fetcher(order, self)
        self.fetch.got.connect(self._got)
        self.piece, self._asked, self._sig, self._foot, self.qs = None, None, None, None, None
        self.buttons: dict = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 13, 14, 14)
        v.setSpacing(10)
        h = QHBoxLayout()
        q = QVBoxLayout()
        q.setSpacing(1)
        self.name = lbl("", "aoTitle", False)
        self.model = lbl("", "aoTiny", False)
        q.addWidget(self.name)
        q.addWidget(self.model)
        h.addLayout(q, 1)
        self.state = lbl("", "aoStrong")
        self.state.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.state, 1)
        v.addLayout(h)
        self.why = lbl("", "aoSoft")
        v.addWidget(self.why)
        self.view = Preview()
        self.view.air = 14
        self.view.resized.connect(self._ask)
        v.addWidget(self.view, 1)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("aoScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        w.setObjectName("aoFlow")
        self.mid = QVBoxLayout(w)
        self.mid.setContentsMargins(0, 0, 0, 0)
        self.mid.setSpacing(11)
        self.scroll.setWidget(w)
        v.addWidget(self.scroll, 1)
        g = QGridLayout()
        g.setVerticalSpacing(4)
        self.keys, self.vals = [], []
        for i, t in enumerate(("Ha costado", "Pasos", "Tiempo")):
            self.keys.append(lbl(tr(t), "aoKey", False))
            self.vals.append(lbl("", "aoStrong", False))
            g.addWidget(self.keys[i], i, 0)
            g.addWidget(self.vals[i], i, 1, Qt.AlignRight)
        v.addLayout(g)
        self.foot = QVBoxLayout()
        self.foot.setSpacing(8)
        v.addLayout(self.foot)

    def set_row(self, r: dict) -> None:
        st = self.order.state
        ph = st.phase
        other = bool(st.compare_of) and ph in (O.ASKING, O.CHOOSING)
        self.name.setText(r.get("tier") or tr("Otro modelo"))
        self.model.setText(r.get("model") or "")
        text, color = STATE_LINE[ph]
        if other:
            text = "Te pregunta algo distinto" if ph == O.ASKING else "Te propone ideas distintas"
        elif ph == O.UNDONE:
            text = "Apartado"
        elif ph == O.PROBLEM and st.problem is not None:
            text = st.problem.title
        self.state.setText(tr(text))
        self.state.setStyleSheet(f"color: {color}; font-size: 9.5pt;")
        self.setProperty("k", "warn" if other else "")
        self.keys[0].setText(tr("Lleva gastado") if ph == O.WORKING else tr("Ha costado"))
        for w, k in zip(self.vals, ("spent", "steps", "time")):
            w.setText(str(r.get(k, "")))
        p = st.piece(st.working_on) or next((x for x in st.pieces if x.status != "idea"), None)
        self.piece = p if p is not None and p.status != "idea" and ph not in (O.ASKING, O.CHOOSING, O.UNDONE) else None
        self.view.setVisible(self.piece is not None)
        self.scroll.setVisible(self.piece is None)
        bad = ph == O.PROBLEM and st.problem is not None and self.piece is not None
        self.why.setVisible(bad)
        self.why.setText(st.problem.text if bad else "")
        sig = (ph, st.questions, st.ideas, bool(r.get("restore")), self.piece is None, st.problem)
        if sig != self._sig:                    # si no cambia, no se toca: puede estar contestando
            self._sig = sig
            restyle(self, k=self.property("k"))
            self._middle(st, other)
            self._actions(st, r)
        if self.piece is not None:
            self.view.describe("", self.piece.touched if ph == O.WORKING else ())
            self._ask()

    def _middle(self, st, other: bool) -> None:
        clear(self.mid)
        self.qs = None
        if self.piece is not None:
            return
        if st.phase == O.ASKING:
            if other:
                self.mid.addWidget(lbl(tr("Con las mismas respuestas, este nivel necesita saber algo más. No lo contesto "
                                          "por ti."), "aoSoft"))
            self.qs = Questions(st.questions)
            self.qs.entered.connect(self._answer)
            self.mid.addWidget(self.qs)
        elif st.phase == O.CHOOSING:
            self.mid.addWidget(lbl(tr("Sus ideas no son las mismas. Elige una para que siga."), "aoSoft"))
            for i in st.ideas:
                f = Press("aoIdea", tr("Hacer esta"))
                q = QVBoxLayout(f)
                q.setContentsMargins(12, 9, 12, 9)
                q.setSpacing(2)
                q.addWidget(lbl(i.title, "aoStrong"))
                if i.text:
                    q.addWidget(lbl(i.text, "aoSoft"))
                f.clicked.connect(lambda x=i.id: self.act.emit(self.oid, "choose", {"idea": x}))
                self.mid.addWidget(f)
        elif st.phase == O.UNDONE:
            self.mid.addWidget(lbl(tr("Este ya no cuenta. No se ha borrado."), "aoSoft"))
        elif st.problem is not None:
            self.mid.addWidget(lbl(st.problem.text, "aoSoft"))
        else:
            self.mid.addWidget(lbl(tr("Preparando la vista…"), "aoKey"))
        self.mid.addStretch(1)

    def _answer(self) -> None:
        if self.qs is not None and self.qs.answers:
            self.act.emit(self.oid, "answer", {"values": dict(self.qs.answers), "rest": True})

    def _actions(self, st, r) -> None:
        clear(self.foot)
        self.buttons = {}
        ph, seen = st.phase, self.piece is not None

        def b(k, main=False):
            t, ic = ACT[k]
            w = btn(tr(t), lambda: self._press(k), main, ic)
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.buttons[k] = w
            return w
        rows = {O.DONE: (("keep",), ("big", "hand")), O.KEPT: (("big", "hand"),), O.WORKING: (("stop",),),
                O.STOPPED: (("resume",), ("undo",)), O.PROBLEM: (("open",), ("undo",)), O.CHOOSING: (("undo",),),
                O.UNDONE: (("restore",),) if r.get("restore") else ()}.get(ph, ())
        if ph == O.ASKING:
            go = btn(tr("Contestar"), self._answer, icon="send")
            go.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.buttons["answer"] = go
            can = lambda: go.setEnabled(bool(self.qs.answers))   # noqa: E731 — sin contestar no hay nada que mandar
            self.qs.changed.connect(can)
            can()
            self.foot.addLayout(row(go, b("undo"), stretch=False))
        for ks in rows:
            ws = [b(k) for k in ks if seen or k not in ("big", "hand")]
            if ws:
                self.foot.addLayout(row(*ws, stretch=False))

    def _press(self, k: str) -> None:
        if k in ("keep", "resume", "undo", "restore", "stop"):
            self.buttons[k].setEnabled(False)   # hasta que el encargo cambie: un doble clic no hace dos cosas
        self.act.emit(self.oid, k, {"piece": self.piece.id} if self.piece is not None else {})

    def _ask(self) -> None:
        if self.piece is None or self.view.isHidden():
            return
        key = (self.piece.id, self.piece.rev, self.view.side())
        if self._asked is None or self._asked[:2] != key[:2] or self._asked[2] < key[2]:
            self._asked = key
            self.fetch.ask("col", *key)

    def _got(self, _place, key, img) -> None:
        if self.piece is not None and key[0] == self.piece.id and not img.isNull():
            self.view.show_image(img)


class CompareView(QFrame):
    """El mismo encargo, con cada nivel, lado a lado. No dice cuál es mejor: eso lo decide la persona."""
    back = Signal()
    act = Signal(str, str, object)

    def __init__(self):
        super().__init__()
        self.setObjectName("aoWork")
        self.cols: dict = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 14, 20, 12)
        v.setSpacing(12)
        h = QHBoxLayout()
        h.setSpacing(14)
        h.addWidget(btn("‹  " + tr("Volver al encargo"), self.back.emit))
        h.addWidget(lbl(tr("El mismo encargo, con cada nivel"), "aoName", False))
        h.addStretch(1)
        self.total = lbl("", "aoSoft", False)
        h.addWidget(self.total)
        v.addLayout(h)
        sc = QScrollArea()
        sc.setObjectName("aoScroll")
        sc.setWidgetResizable(True)
        w = QWidget()
        w.setObjectName("aoFlow")
        self.box = QHBoxLayout(w)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(16)
        sc.setWidget(w)
        v.addWidget(sc, 1)
        self.end = lbl(tr("Mismo texto, mismas respuestas y misma idea. Al quedarte con uno, los otros se apartan y se pueden "
                          "recuperar. PhootFlow no puntúa cuál es mejor: eso lo decides tú."), "aoSoft")
        v.addWidget(self.end)

    def set_rows(self, rows, spend=None) -> None:
        ids = [r["id"] for r in rows]
        for k in [k for k in self.cols if k not in ids]:
            c = self.cols.pop(k)
            c.hide()
            c.deleteLater()
        for i, r in enumerate(rows):
            c = self.cols.get(r["id"])
            if c is None:
                c = self.cols[r["id"]] = Column(r["order"])
                c.act.connect(self.act)
                self.box.insertWidget(i, c, 1)
            c.set_row(r)
        n = {2: tr("Entre los dos llevas"), 3: tr("Entre los tres llevas")}.get(len(rows), tr("Entre todos llevas"))
        t = n + " " + O.money(sum(float(r.get("spent_value") or 0) for r in rows))
        if spend is not None and spend.month:
            t += f"  ·  {tr('Este mes')} {spend.month}" + (f" {tr('de')} {spend.cap}" if spend.cap else "")
        self.total.setText(t)


# ------------------------------------------------------------------ los dos lados
class OrderView(QWidget):
    retouch = Signal(str)
    detach = Signal()
    another = Signal()
    history = Signal(QWidget)
    moded = Signal(str)
    repeat = Signal(str)
    compare_act = Signal(str, str, object)

    def __init__(self, order, mascot=None, name: str = "Pula", settings=None, parent=None, cfg: str = "",
                 attach: bool = False, service=None):
        super().__init__(parent)
        self.setAcceptDrops(attach)
        self.setObjectName("aoView")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(QSS)
        self.order, self.s = order, settings
        self.mode = "both"
        self.fetch = Fetcher(order, self)
        self.fetch.got.connect(self._got)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.steps = StepsBar()
        self.steps.stop.connect(lambda: self.send("stop"))
        v.addWidget(self.steps)
        self.service, self.cmp = service, None
        self.steps.compare.connect(lambda: self.show_compare(True))
        self.tick = QTimer(self)                # el tiempo y lo gastado, mientras alguno trabaja
        self.tick.setInterval(1500)
        self.tick.timeout.connect(self.refresh_compare)
        self.sides = QWidget()
        self.sides.setObjectName("aoBody")
        h = QHBoxLayout(self.sides)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.s_conv = Strip("›  " + tr("Conversación con") + " " + name, tr("Volver a ver la conversación"))
        self.s_work = Strip("‹  " + tr("Trabajo"), tr("Volver a ver el trabajo"))
        for s in (self.s_conv, self.s_work):
            s.clicked.connect(lambda: self.set_mode("both"))
        h.addWidget(self.s_conv)
        self.split = QSplitter(Qt.Horizontal)
        self.split.setObjectName("aoSplit")
        self.split.setHandleWidth(8)
        self.split.setChildrenCollapsible(False)
        self.conv = Conversation(mascot, name, cfg=cfg, attach=attach)
        self.work = WorkSide()
        self.conv.fetch = self.work.fetch = self.fetch
        if hasattr(service, "tiers") and hasattr(service, "compare"):
            self.conv.service = lambda: service
            self.conv.levels = lambda: O.levels(service, (), order)
        self.conv.repeat.connect(self.repeat)
        self.split.addWidget(self.conv)
        self.split.addWidget(self.work)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        h.addWidget(self.split, 1)
        h.addWidget(self.s_work)
        v.addWidget(self.sides, 1)
        self.conv.cmd.connect(self.send)
        self.conv.another.connect(self.another)
        self.conv.history.connect(self.history)
        self.conv.idea_shown.connect(self.work.show_idea)
        self.work.retouch.connect(self.retouch)
        self.work.maximize.connect(lambda: self.set_mode("both" if self.mode == "max" else "max"))
        self.work.fold.connect(lambda: self.set_mode("fold"))
        self.work.detach.connect(self.detach)
        try:
            w = int(settings.value("ai/order_conv_w", CONV_W)) if settings is not None else CONV_W
        except (TypeError, ValueError):
            w = CONV_W
        self.split.setSizes([max(CONV_MIN, w), 1000])
        self.split.splitterMoved.connect(self._moved)
        self.set_mode("both")
        self.set_state(order.state)

    def _moved(self, *_a) -> None:
        if self.s is not None and self.mode == "both":
            self.s.setValue("ai/order_conv_w", self.split.sizes()[0])

    def send(self, cmd: str, data: dict | None = None) -> None:
        self.order.send(cmd, **(data or {}))

    def set_state(self, st: O.OrderState) -> None:
        self.steps.set_state(st)
        self.work.idea = self.conv.idea
        self.conv.set_state(st)
        self.work.idea = self.conv.idea
        self.work.set_state(st)
        self.refresh_compare()

    # -------------------------------------------------------- la comparación
    def rows(self) -> list:
        """El encargo y sus repeticiones; vacío si solo hay uno o el motor no compara."""
        try:
            r = list(self.service.comparison(self.order)) if hasattr(self.service, "comparison") else []
        except Exception:
            r = []
        return r if len(r) > 1 else []

    @property
    def comparing(self) -> bool:
        return self.cmp is not None and not self.cmp.isHidden()

    def show_compare(self, on: bool) -> None:
        rows = self.rows() if on else []
        if rows and self.cmp is None:
            self.cmp = CompareView()
            self.cmp.back.connect(lambda: self.show_compare(False))
            self.cmp.act.connect(self.compare_act)
            self.layout().addWidget(self.cmp, 1)
        if self.cmp is not None:
            self.cmp.setVisible(bool(rows))
        self.sides.setVisible(not rows)
        self.steps.comparing = bool(rows)
        self.steps.set_state(self.order.state)
        self.refresh_compare(rows or None)

    def refresh_compare(self, rows=None) -> None:
        rows = self.rows() if rows is None else rows
        on = self.comparing
        self.steps.cmp_btn.setVisible(bool(rows) and not on)
        self.steps.cmp_btn.setText(f" {tr('Comparar')} ({len(rows)})")
        if on:
            self.cmp.set_rows(rows, self.order.state.spend)
        live = on and any(r["phase"] == O.WORKING for r in rows)
        if live != self.tick.isActive():
            (self.tick.start if live else self.tick.stop)()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.conv.setVisible(mode != "max")
        if mode != "out":
            self.work.setVisible(mode != "fold")
        self.s_conv.setVisible(mode == "max")
        self.s_work.setVisible(mode in ("fold", "out"))
        self.s_work.setToolTip(tr("Traer el trabajo de la otra pantalla") if mode == "out" else tr("Volver a ver el trabajo"))
        self.work.set_mode(mode)
        self.moded.emit(mode)

    # -------------------------------------------------------- soltar en cualquier parte
    def dragEnterEvent(self, e):
        import ai_order_files_ui as FU
        if FU.can_drop(e.mimeData()) and self.conv.add_btn.isEnabled():
            e.acceptProposedAction()
            self.conv.say.setPlaceholderText(tr("Suéltalo para añadirlo al encargo"))

    def dragLeaveEvent(self, e):
        self.conv.hint()

    def dropEvent(self, e):
        import ai_order_files_ui as FU
        self.conv.hint()
        if self.conv.add_files(FU.from_mime(e.mimeData())):
            e.acceptProposedAction()
            if self.mode == "max":              # se ve dónde ha caído
                self.set_mode("both")

    def _got(self, place: str, key, img) -> None:
        if place == "big":
            self.work.set_image(key, img)
        elif place.startswith("idea:"):
            self.conv.set_thumb(place[5:], img)


# ------------------------------------------------------------------ el nivel de la IA (D-263)
LEVEL_SETTING = ("ai", "ai_trial_model")         # donde vive el de siempre


def base_name(levels) -> str:
    """Con cuál se compara el precio: el más barato de pago."""
    return next((x.name for x in levels if x.ratio and x.ratio < 1.5), "")


def level_text(x: O.Level, base: str) -> str:
    """Para qué sirve, cuánto más cuesta y lo que hay que saber, en una frase o dos."""
    n = O.times(x)
    more = (tr("Cuesta") + f" {n} " + (tr("más que") + f" {base}." if base else tr("más."))) if n else ""
    return " ".join(t for t in (x.text, more, x.warn) if t)


class LevelMenu(QFrame):
    """La lista que abre el botón del nivel: vale solo para este encargo; el de siempre se cambia en Ajustes."""
    chosen = Signal(str)

    def __init__(self, levels, current: str, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName("aoLevels")
        self.setStyleSheet(QSS)
        self.setFixedWidth(430)
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(3)
        base = base_name(levels)
        self.rows = {}
        for x in levels:
            w = Press("aoLevel", x.why if not x.can else x.name)
            w.setProperty("on", x.id == current)
            w.setProperty("off", not x.can)
            h = QHBoxLayout(w)
            h.setContentsMargins(11, 9, 12, 9)
            h.setSpacing(11)
            tick = pic("check", 15, T.OK) if x.id == current else QLabel()
            tick.setFixedSize(16, 18)
            h.addWidget(tick, 0, Qt.AlignTop)
            q = QVBoxLayout()
            q.setSpacing(3)
            name = lbl(x.name + (f" · {x.tag}" if x.tag else ""), "aoStrong" if x.can else "aoKey", False)
            q.addWidget(name)
            q.addWidget(lbl(level_text(x, base) if x.can else x.why, "aoSoft" if x.can else "aoGuess"))
            if x.small:
                q.addWidget(lbl(x.small, "aoTiny"))
            h.addLayout(q, 1)
            if x.can:
                w.clicked.connect(lambda i=x.id: self._pick(i))
            else:
                w.setCursor(Qt.ArrowCursor)
                w.setFocusPolicy(Qt.NoFocus)
            v.addWidget(w)
            self.rows[x.id] = w
        line = QFrame()
        line.setObjectName("aoLine")
        v.addSpacing(3)
        v.addWidget(line)
        f = QHBoxLayout()
        f.setContentsMargins(12, 5, 8, 2)
        f.addWidget(lbl(tr("Solo para este encargo"), "aoSoft", False))
        f.addStretch(1)
        self.always = SL.link(tr("El de siempre, en Ajustes ›"), *LEVEL_SETTING)
        self.always.setStyleSheet(f"color: {T.ACCENT_HOVER}; font-weight: 700; border: 0; background: transparent;")
        self.always.clicked.connect(self.close)
        f.addWidget(self.always)
        v.addLayout(f)

    def paintEvent(self, e):
        p = QPainter(self)                      # el fondo a mano: con esquinas redondas, el de la hoja de estilo no sale
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 10, 10)
        p.end()

    def _pick(self, i: str) -> None:
        self.chosen.emit(i)
        self.close()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Down, Qt.Key_Up):
            self.focusNextPrevChild(e.key() == Qt.Key_Down)
        else:
            super().keyPressEvent(e)

    def open_at(self, b) -> None:
        """Bajo el botón o, si no cabe, encima; nunca fuera de la pantalla."""
        h = self.heightForWidth(self.width())
        self.resize(self.width(), h if h > 0 else self.sizeHint().height())
        a = b.screen().availableGeometry()
        p = b.mapToGlobal(b.rect().bottomLeft())
        y = p.y() + 6
        if y + self.height() > a.bottom():
            y = max(a.top(), b.mapToGlobal(b.rect().topLeft()).y() - 6 - self.height())
        self.move(max(a.left(), min(p.x(), a.right() - self.width())), y)
        self.show()
        cur = next((w for w in self.rows.values() if w.property("on")), None)
        if cur is not None:
            cur.setFocus()


# ------------------------------------------------------------------ la bienvenida C: escribir el encargo
class OrderBox(QFrame):
    """Varias líneas, con adjuntos (`tray`). Se usa como el buscador de siempre: `text()`, `setText()`, `textChanged`, `returnPressed`."""
    textChanged = Signal(str)
    returnPressed = Signal()
    order = Signal()
    files_changed = Signal()
    level_changed = Signal(str)

    def __init__(self, parent=None, cfg: str = "", attach: bool = True):
        super().__init__(parent)
        import ai_order_files_ui as FU
        self.setObjectName("aoBox")
        self.setStyleSheet(QSS)
        self.cfg = cfg
        self.tray = FU.Tray(cfg, wide=True)
        self.tray.plain = not attach
        self.tray.changed.connect(self.files_changed)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 12, 12, 10)
        v.setSpacing(8)
        self.edit = QPlainTextEdit()
        self.edit.setObjectName("aoWrite")
        self.edit.setTabChangesFocus(True)
        self.edit.setAcceptDrops(False)
        self.edit.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.edit.textChanged.connect(self._typed)
        self.edit.installEventFilter(self)
        v.addWidget(self.edit)
        v.addWidget(self.tray)
        r = QHBoxLayout()
        r.setSpacing(8)
        self.add_btn = btn(tr("Añadir"), self.choose, icon="clip")
        self.add_btn.setToolTip(tr("Imágenes, documentos o referencias para este encargo"))
        r.addWidget(self.add_btn)
        self.levels, self.level = (), ""
        self.level_btn = btn("", self.choose_level, icon="coin")
        self.level_btn.hide()                       # sin niveles que elegir, como siempre
        r.addWidget(self.level_btn)
        r.addStretch(1)
        mic = QWidget()
        mh = QHBoxLayout(mic)
        mh.setContentsMargins(0, 0, 6, 0)
        mh.setSpacing(5)
        mh.addWidget(pic("mic", 15, T.FAINT))
        mh.addWidget(lbl(tr("Próximamente"), "aoKey", False))
        mic.setToolTip(tr("Encargar hablando: todavía no"))
        r.addWidget(mic)
        self.go = btn(tr("Encargar"), self.order.emit, True, "send")
        r.addWidget(self.go)
        v.addLayout(r)
        self.setFocusProxy(self.edit)
        self._typed()

    def setPlaceholderText(self, t: str) -> None:
        self.edit.setPlaceholderText(t)

    def text(self) -> str:
        return self.edit.toPlainText()

    def setText(self, t: str) -> None:
        self.edit.setPlainText(t)

    def _typed(self) -> None:
        t = self.text()
        lines = int(self.edit.document().size().height())
        fm = self.edit.fontMetrics()
        self.edit.setFixedHeight(max(2, min(6, lines)) * fm.lineSpacing() + 20)
        restyle(self, on=bool(t.strip()))
        self.tray.set_text(t)
        self.textChanged.emit(t)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        n = int(self.edit.document().size().height())
        self.edit.setFixedHeight(max(2, min(6, n)) * self.edit.fontMetrics().lineSpacing() + 20)

    def eventFilter(self, o, e):
        if e.type() == e.Type.KeyPress and e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.modifiers() & Qt.ShiftModifier:
            self.returnPressed.emit()
            return True
        import ai_order_files_ui as FU
        if FU.paste_key(e):
            fs = FU.from_mime(QApplication.clipboard().mimeData(), True)
            self.tray.add(fs)
            return bool(fs)
        return False

    @property
    def files(self) -> list:
        """Las rutas de lo añadido que está en el disco."""
        return [i.att.local_path if i.att is not None and i.att.local_path else i.entry for i in self.tray.items
                if (i.att is not None and i.att.local_path) or (isinstance(i.entry, str) and os.path.isabs(i.entry))]

    def set_levels(self, levels, current: str) -> None:
        self.levels, self.level = tuple(levels), current
        x = next((x for x in levels if x.id == current), None)
        self.level_btn.setVisible(x is not None)
        if x is not None:
            self.level_btn.setText(f" {x.name}  ▾")
            self.level_btn.setToolTip(tr("Nivel de la IA para este encargo") + (f"\n{x.small}" if x.small else ""))
            self.level_btn.setAccessibleName(tr("Nivel de la IA para este encargo") + f": {x.name}")

    def choose_level(self) -> None:
        self._levels = LevelMenu(self.levels, self.level, self)
        self._levels.chosen.connect(self.level_changed)
        self._levels.open_at(self.level_btn)

    def choose(self) -> None:
        import ai_order_files_ui as FU
        self._menu = FU.add_menu(self, self.cfg, self.add)
        self._menu.popup(self.add_btn.mapToGlobal(self.add_btn.rect().bottomLeft()))

    def add(self, entries) -> None:
        self.tray.add(entries)


# ------------------------------------------------------------------ el aviso de la fila de pestañas
class NoticePill(QFrame):
    """«La IA ha terminado [Ver el trabajo] ×»: en la fila de pestañas, sin tapar ni mover el lienzo."""
    go = Signal()
    closed = Signal()

    def __init__(self, text: str, action: str, ask: bool, mascot=None):
        super().__init__()
        self.setObjectName("aoPill")
        self.setProperty("k", "ask" if ask else "")
        self.setStyleSheet(QSS)
        self.setFixedHeight(32)
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 0, 4, 0)
        h.setSpacing(8)
        h.addWidget(pic("paw" if ask else "check", 15, T.WARN if ask else T.OK))
        from shell_bars import ElidedLabel
        self.text = ElidedLabel(text)           # con poco sitio se acorta: la ventana no crece
        self.text.setTextFormat(Qt.PlainText)
        self.text.setObjectName("aoVal")
        h.addWidget(self.text)
        self.act = btn(action, self.go.emit)
        h.addWidget(self.act)
        h.addWidget(tool("", tr("Cerrar el aviso"), self.closed.emit, "aoBare", "×"))
        self.setAccessibleName(text)
