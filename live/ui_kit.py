"""Piezas de la ventana del directo (Qt). Colores de `theme.py`, textos por `settings_link.tr`, botones de 44 a 56 px."""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

import icons as I
import theme as T
from settings_link import tr

LIVE = T.DANGER                 # el rojo del directo
LIVE_2 = "#FF9A6B"              # final del degradado del espacio (lámina aprobada; irá a brand_icons al darlo de alta)


def ago(seconds: float | None) -> str:
    if seconds is None:
        return ""
    s = int(max(0, seconds))
    if s < 60:
        return tr("hace {n} s").format(n=s)
    if s < 3600:
        return tr("hace {n} min").format(n=s // 60)
    if s < 86400:
        return tr("hace {n} h").format(n=s // 3600)
    return tr("el {d}").format(d=time.strftime("%d/%m/%Y", time.localtime(time.time() - s)))


def gb(n: float | None) -> str:
    if n is None:
        return "—"
    g = n / 2 ** 30
    return (f"{g:.1f}".replace(".", ",") if g < 10 else f"{g:.0f}") + " GB"


def count(n: int, one: str, many: str) -> str:
    """«1 foto» / «3 fotos»."""
    return f"{n} {tr(one if n == 1 else many)}"


def rgba(color: str, a: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {a})"


def font(widget, px: int, bold: bool = False) -> QFont:
    f = QFont(widget.font())
    f.setPixelSize(px)
    f.setWeight(QFont.Bold if bold else QFont.Normal)
    return f


CHIP = "QPushButton#chip { min-height: 26px; border-radius: 18px; }"      # los del tema son bajos para el dedo


def qr_image(text: str) -> QImage:
    """El código a un píxel por módulo, con el margen blanco que necesitan los lectores. Se agranda sin suavizar."""
    import cv2
    import numpy as np
    a = cv2.QRCodeEncoder.create().encode(text)
    dark = a < 128
    a = np.pad(a[np.ix_(dark.any(1), dark.any(0))], 4, constant_values=255)
    a = np.ascontiguousarray(a)
    return QImage(a.data, a.shape[1], a.shape[0], a.shape[1], QImage.Format_Grayscale8).copy()


class QrView(QWidget):
    """El código en blanco y negro; sin él, por qué no lo hay."""

    def __init__(self, side: int):
        super().__init__()
        self.setFixedSize(side, side)
        self.text, self.why, self._im = "", "", None

    def set(self, text: str, why: str = "") -> None:
        if (text, why) != (self.text, self.why):
            self.text, self.why, self._im = text, why, qr_image(text) if text else None
            self.setAccessibleName(tr("Código QR") if text else why)
            self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen if self._im else QPen(QColor(T.EDGE), 1, Qt.DashLine))
        p.setBrush(QColor(T.WHITE) if self._im else QColor(T.SURFACE))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 8, 8)
        if self._im:
            n = self._im.width()
            k = max(1, self.width() // n)
            at = (self.width() - n * k) // 2
            p.drawPixmap(at, at, QPixmap.fromImage(self._im.scaled(n * k, n * k)))
        else:
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect().adjusted(18, 18, -18, -18), Qt.AlignCenter | Qt.TextWordWrap, self.why)
        p.end()


class Plain(QLabel):
    """Texto que ha escrito otra persona (un invitado, el nombre de un móvil): tal cual, nunca como formato."""

    def __init__(self, text: str = "", name: str = ""):
        super().__init__(text)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        if name:
            self.setObjectName(name)


class Strip(QWidget):
    """La franja de 3 px del espacio, bajo su cabecera."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(3)

    def paintEvent(self, _e):
        p = QPainter(self)
        g = QLinearGradient(0, 0, self.width(), 0)
        g.setColorAt(0, QColor(LIVE))
        g.setColorAt(1, QColor(LIVE_2))
        p.fillRect(self.rect(), g)
        p.end()


class BigButton(QPushButton):
    """Botón grande con su icono, el texto en el centro y la tecla al lado. Nunca toma el foco: Espacio es «Pausar»."""

    THEMED = ("color",)

    def __init__(self, text: str, icon: str, key: str = "", color: str = T.TEXT_STRONG, height: int = 56, tip: str = ""):
        super().__init__(text)
        self.key, self.color, self.icon_name = key, color, icon
        self.quiet = color == T.TEXT_STRONG                     # sin color propio: el borde, el de un botón cualquiera
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip(tip or (f"{text} ({key})" if key else text))
        self.setAccessibleName(text)

    def set_look(self, text: str, icon: str) -> None:
        self.setText(text)
        self.setAccessibleName(text)
        self.icon_name = icon
        self.updateGeometry()

    def sizeHint(self):
        w = QFontMetrics(font(self, 14, True)).horizontalAdvance(self.text()) + 20 + 9 + 36
        if self.key:
            w += 8 + QFontMetrics(font(self, 11)).horizontalAdvance(tr(self.key))
        return QSize(w, self.height())

    def minimumSizeHint(self):                                  # en una ventana estrecha, sin la tecla (sigue en la ayuda)
        return QSize(QFontMetrics(font(self, 14, True)).horizontalAdvance(self.text()) + 20 + 9 + 24, self.height())

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, live = self.isChecked(), self.isEnabled()
        c = QColor(self.color if live else T.FAINT)
        bg = QColor(T.SURFACE_2)
        if on:
            bg = QColor(c)
        elif live and self.isDown():
            bg = QColor(T.CHROME)
        elif live and self.underMouse():
            bg = QColor(T.SURFACE_3)
        edge = QColor(c)
        if not on and self.quiet:
            edge = QColor(T.EDGE_HOVER if live else T.LINE)
        elif not on:
            edge.setAlphaF(0.65 if live else 0.3)
        p.setPen(QPen(edge, 1))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 12, 12)
        ink = T.CHROME if on else c.name()                    # verde, rojo y ámbar se oscurecen de día: la letra, al revés
        f, fk = font(self, 14, True), font(self, 11)
        tw = QFontMetrics(f).horizontalAdvance(self.text())
        kw = QFontMetrics(fk).horizontalAdvance(tr(self.key)) + 8 if self.key else 0
        if 29 + tw + kw > self.width() - 12:
            kw = 0
        x = (self.width() - (29 + tw + kw)) / 2
        p.drawPixmap(int(x), (self.height() - 20) // 2, I.pixmap(self.icon_name, 20, ink))
        p.setFont(f)
        p.setPen(QColor(ink))
        p.drawText(QRectF(x + 29, 0, tw + 2, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if kw:
            p.setFont(fk)
            p.setPen(QColor(T.CHROME if on else T.MUTED))
            p.drawText(QRectF(x + 29 + tw + 8, 0, kw, self.height()), Qt.AlignVCenter | Qt.AlignLeft, tr(self.key))
        p.end()


class Option(QAbstractButton):
    """Fila que se elige (una de varias), con su explicación debajo."""

    def __init__(self, title: str, text: str = "", tag: str = ""):
        super().__init__()
        self.setText(title)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)
        self.dot = 16
        self.setMinimumHeight(48)                               # también las de una línea se tocan con el dedo
        self.body = QHBoxLayout(self)
        self.body.setContentsMargins(38, 7, 12, 7)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.title = QLabel(title)
        self.sub = QLabel(text)
        self.sub.setObjectName("meta")
        for lab in (self.title, self.sub):
            lab.setWordWrap(True)
            col.addWidget(lab)
        self.body.addLayout(col, 1)
        self.sub.setVisible(bool(text))                         # ya con padre: antes saldría suelta y se llevaría el foco
        if tag:
            t = QLabel(tag)
            t.setObjectName("chip")
            self.body.addWidget(t, 0, Qt.AlignVCenter)
        for w in self.findChildren(QLabel):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

    def set_text(self, title: str, text: str) -> None:
        self.setText(title)
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)
        self.title.setText(title)
        self.sub.setText(text)
        self.sub.setVisible(bool(text))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return max(48, self.body.heightForWidth(w))

    def sizeHint(self):
        return QSize(260, self.heightForWidth(max(200, self.width())))

    def minimumSizeHint(self):
        return QSize(180, 48)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, live = self.isChecked(), self.isEnabled()
        bg = QColor(LIVE if on else (T.SURFACE_3 if live and self.underMouse() else T.SURFACE))
        if on:
            bg.setAlphaF(0.10)
        p.setBrush(bg)
        p.setPen(QPen(QColor(LIVE if on or self.hasFocus() else T.EDGE), 1.5 if on else 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
        r = QRectF(13, (self.height() - self.dot) / 2, self.dot, self.dot)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(LIVE if on else (T.FAINT if live else T.EDGE)), 2))
        p.drawEllipse(r.adjusted(1, 1, -1, -1))
        if on:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(LIVE))
            p.drawEllipse(r.adjusted(4, 4, -4, -4))
        p.end()

    def nextCheckState(self):                                   # elegida, no se apaga pulsándola otra vez
        g = self.group()                                        # Qt también llama aquí para apagar la anterior del grupo
        self.setChecked(g is None or not self.isChecked() or g.checkedButton() is self)


class Switch(QAbstractButton):
    def __init__(self, on: bool = False, name: str = ""):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)
        self.setFixedSize(46, 44)                               # se ve de 38×22, pero se toca en 44 px de alto

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(4, 11, 38, 22)
        p.setPen(QPen(QColor(T.TEXT_STRONG), 1) if self.hasFocus() else Qt.NoPen)
        c = QColor(T.OK if self.isChecked() else T.EDGE)
        if not self.isEnabled():
            c.setAlphaF(0.4)
        p.setBrush(c)
        p.drawRoundedRect(r, 11, 11)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.WHITE if self.isEnabled() else T.MUTED))
        p.drawEllipse(QRectF(r.right() - 19 if self.isChecked() else r.left() + 3, 14, 16, 16))
        p.end()


class Step(QLabel):
    """El número en su círculo rojo."""

    def __init__(self, n: int):
        super().__init__(str(n))
        self.setFixedSize(24, 24)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(LIVE))
        p.drawEllipse(self.rect())
        p.setPen(QColor(T.WHITE))
        p.setFont(font(self, 12, True))
        p.drawText(self.rect(), Qt.AlignCenter, self.text())
        p.end()


class Tag(QLabel):
    """Etiqueta con borde: «Próximamente», «SIN DECIDIR» (discontinua)."""

    def __init__(self, text: str, color: str = T.WARN, dashed: bool = True):
        super().__init__(text)
        self.setStyleSheet(f"color: {color}; border: 1px {'dashed' if dashed else 'solid'} {color}; border-radius: 5px;"
                           "padding: 1px 6px; font-size: 8pt; font-weight: 600;")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)


class AlertBand(QWidget):
    """El único aviso, a lo ancho y encima de todo. No se cierra solo."""

    action = Signal(str)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(52)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setObjectName("liveAlert")
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 4, 12, 4)
        h.setSpacing(10)
        self.icon = QLabel()
        self.text = QLabel()
        self.text.setWordWrap(True)
        h.addWidget(self.icon)
        h.addWidget(self.text, 1)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        h.addLayout(self.buttons)
        self.now: tuple | None = None
        self.hide()

    def show_alert(self, level: str, title: str, text: str, actions: list[tuple[str, str]]) -> None:
        """level: red, amber o grey; actions: (clave, texto). Lo mismo dos veces no rehace nada (un clic a medias valdría)."""
        now = (level, title, tuple(actions))
        self.text.setText(f"<b>{title}</b>" + (f" · {text}" if text else ""))
        if now == self.now:
            return
        self.now = now
        # sobre rojo, blanco; sobre ámbar, oscuro: con blanco no llega al contraste mínimo
        bg, ink = {"red": (T.DANGER, T.WHITE), "amber": (T.CROSS_WARN, T.CHROME), "grey": (T.SURFACE_4, T.TEXT_STRONG)}[level]
        veil = T.INK if level != "grey" else T.CHROME        # sobre un color, siempre oscuro; sobre el gris, el del tema
        self.setStyleSheet(f"QWidget#liveAlert {{ background: {bg}; }} QLabel {{ color: {ink}; font-size: 11pt; }}"
                           f"QPushButton {{ background: {rgba(veil, .30 if level != 'amber' else .16)}; border: none;"
                           f"color: {ink}; border-radius: 9px; padding: 0 14px; font-weight: 600; }}"
                           f"QPushButton:hover {{ background: {rgba(veil, .45 if level != 'amber' else .28)}; }}")
        self.icon.setPixmap(I.pixmap("warn" if level != "grey" else "clock", 22, ink))
        while self.buttons.count():
            w = self.buttons.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for key, label in actions:
            b = QPushButton(label)
            b.setMinimumHeight(44)
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.action.emit(k))
            self.buttons.addWidget(b)
        self.show()

    def clear(self) -> None:
        self.now = None
        self.hide()


class Figure(QWidget):
    """Una cifra de la franja: el número grande y debajo qué es."""

    def __init__(self, label: str, color: str = T.TEXT_STRONG):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 0, 16, 0)
        v.setSpacing(1)
        self.value, self.label = QLabel("0"), QLabel(label)
        self.label.setObjectName("meta")
        self.tint(color)
        v.addStretch(1)
        v.addWidget(self.value)
        v.addWidget(self.label)
        v.addStretch(1)

    def tint(self, color: str, size: int = 20) -> None:
        self.value.setStyleSheet(f"color: {color}; font-size: {size}px; font-weight: 700;")

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setPen(QColor(T.LINE))
        p.drawLine(0, 8, 0, self.height() - 8)
        p.end()


class Note(QWidget):
    """Aviso en su recuadro, como en las láminas: icono, título, una línea y sus botones. `kind`: ok, warn, no o plain."""

    THEMED = ("color",)
    LOOK = {"ok": ("check", T.OK), "warn": ("warn", T.CROSS_WARN), "no": ("x", T.DANGER), "plain": ("info", T.MUTED)}

    def __init__(self, kind: str, title: str, text: str = "", *buttons):
        super().__init__()
        ic, self.color = self.LOOK[kind]
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(10)
        i = QLabel()
        i.setPixmap(I.pixmap(ic, 18, self.color))
        h.addWidget(i, 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(3)
        self.title, self.text = Plain(title), Plain(text, "muted")
        self.title.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
        v.addWidget(self.title)
        v.addWidget(self.text)
        self.text.setVisible(bool(text))
        if buttons:
            r = QHBoxLayout()
            r.setSpacing(8)
            for b in buttons:
                r.addWidget(b)
            r.addStretch(1)
            v.addLayout(r)
        h.addLayout(v, 1)

    def say(self, title: str, text: str = "") -> None:
        self.title.setText(title)
        self.text.setText(text)
        self.text.setVisible(bool(text))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(self.color)
        c.setAlphaF(.4)
        p.setPen(QPen(c, 1))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 10, 10)
        p.end()


class Dot(QLabel):
    """«● Abierta»."""

    def say(self, text: str, color: str) -> None:
        self.setText("●  " + text)
        self.setStyleSheet(f"color: {color}; font-weight: 600;")
