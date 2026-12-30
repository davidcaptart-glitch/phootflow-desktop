"""Las piezas de la pantalla de Broadcast: una imagen en vivo, una escena que se pulsa, la barra de un micrófono y la ventana de la otra pantalla."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

import shell_buttons as B
import theme as T

OUT, NEXT = "out", "next"                              # sale ahora · lo siguiente


def picture(a: np.ndarray | None) -> QImage | None:
    if a is None:
        return None
    h, w = a.shape[:2]
    return QImage(a.data, w, h, w * 3, QImage.Format.Format_BGR888).copy()


class Pic(QWidget):
    """Una imagen 16:9. `tag` = su nombre, arriba a la izquierda; `role` = OUT (rojo) o NEXT (verde); `key` = el número del teclado."""
    clicked = Signal()

    def __init__(self, tag: str = "", live: bool = False, least: int = 120):
        super().__init__()
        self.im, self.tag, self.role, self.key, self.empty, self.hot = None, tag, "", "", "", live
        self.least = least
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if live:
            self.setCursor(Qt.PointingHandCursor)
            self.setFocusPolicy(Qt.TabFocus)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.setFixedHeight(round(self.width() * 9 / 16))        # su alto es el de su ancho: dentro de una hoja que se desplaza, Qt no lo calcula bien

    def sizeHint(self):
        return QSize(self.least, round(self.least * 9 / 16))

    minimumSizeHint = sizeHint

    def put(self, a: np.ndarray | None) -> None:
        if a is not None:
            self.im = picture(a)
            self.update()

    def look(self, tag: str = "", role: str = "", key: str = "", empty: str = "") -> None:
        if (tag, role, key, empty) != (self.tag, self.role, self.key, self.empty):
            self.tag, self.role, self.key, self.empty = tag, role, key, empty
            self.setAccessibleName(", ".join(x for x in (tag, {OUT: "sale ahora", NEXT: "lo siguiente"}.get(role, "")) if x))
            self.update()

    def box(self) -> QRectF:
        w, h = self.width(), self.height()
        k = min(w / 16, h / 9)
        return QRectF((w - 16 * k) / 2, (h - 9 * k) / 2, 16 * k, 9 * k)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = self.box().adjusted(1.5, 1.5, -1.5, -1.5)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        p.fillPath(path, QColor(T.SURFACE_2))
        p.setClipPath(path)
        if self.im is not None and not self.empty:
            p.drawImage(r, self.im)
        elif self.empty:
            p.setFont(T.ui_font(T.UI_TEXT, 14, 500))
            p.setPen(QColor(T.TEXT_SOFT))
            p.drawText(r.adjusted(10, 24, -10, -6), Qt.AlignCenter | Qt.TextWordWrap, self.empty)
        tone = {OUT: T.DANGER, NEXT: T.OK}.get(self.role, "")
        f = T.ui_font(T.UI_TEXT, 13, 600)
        p.setFont(f)
        words = [(self.tag, Qt.AlignLeft)] + ([(self.key, Qt.AlignRight)] if self.key else [])
        for s, side in words:
            if s:
                fm = p.fontMetrics()
                s = fm.elidedText(s, Qt.ElideRight, int(r.width() - 40))
                w = fm.horizontalAdvance(s) + 16
                q = QRectF(r.x() if side == Qt.AlignLeft else r.right() - w, r.y(), w, 24)
                fill = QColor(tone) if tone and side == Qt.AlignLeft else QColor(T.SURFACE)
                p.fillRect(q, fill)
                p.setPen(QColor(B.on_fill(tone)) if tone and side == Qt.AlignLeft else QColor(T.TEXT_STRONG))
                p.drawText(q, Qt.AlignCenter, s)
        p.setClipping(False)
        hot = self.hot and (self.underMouse() or self.hasFocus())
        p.setPen(QPen(QColor(tone or (T.TEXT_STRONG if hot else T.EDGE)), 3 if tone else 1.5 if hot else 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.end()

    def mouseReleaseEvent(self, e):
        if self.hot and e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, e):
        if self.hot and e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)


class Meter(QWidget):
    """Lo que oye un micrófono, de −60 a 0 dB. Verde; ámbar si va muy alto. `peak` = lo más alto desde que se abrió."""

    def __init__(self):
        super().__init__()
        self.v, self.peak, self.off = -99.0, -99.0, False
        self.setFixedHeight(8)
        self.setMinimumWidth(80)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def put(self, v: float, off: bool = False) -> None:
        self.peak = max(self.peak, v)
        if (round(v), off) != (round(self.v), self.off):
            self.v, self.off = v, off
            self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        r = QRectF(self.rect())
        p.setBrush(QColor(T.SURFACE_4))
        p.drawRoundedRect(r, 4, 4)
        k = max(0.0, min(1.0, (self.v + 60) / 60))
        if k > .02:
            p.setBrush(QColor(T.MUTED if self.off else T.WARN if self.v > -6 else T.OK))
            p.drawRoundedRect(QRectF(0, 0, max(8.0, r.width() * k), 8), 4, 4)
        p.end()


class Dot(QWidget):
    """El punto rojo de estar grabando."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(14, 14)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.DANGER))
        p.drawEllipse(QPointF(7, 7), 5, 5)
        p.end()


class Tv(QWidget):
    """Lo que sale, a pantalla completa en otro monitor. Sin nada más encima y sin quitar el foco a quien trabaja. Doble clic o Esc: se cierra."""
    gone = Signal()

    def __init__(self, geo, screen=None):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.im, self.geo = None, geo
        self.setWindowTitle("PhootFlow · Broadcast")
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setCursor(Qt.BlankCursor)
        if screen is not None:
            self.setScreen(screen)
        self.setGeometry(geo)

    def put(self, a) -> None:
        if a is not None:
            self.im = picture(a)
            self.update()

    def moveEvent(self, e):
        super().moveEvent(e)
        if self.isVisible() and not self.geo.contains(self.geometry().center()):       # han quitado ese monitor
            self.close()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), Qt.black)
        if self.im is not None:
            k = min(self.width() / 16, self.height() / 9)
            p.drawImage(QRectF((self.width() - 16 * k) / 2, (self.height() - 9 * k) / 2, 16 * k, 9 * k), self.im)
        p.end()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close()

    def mouseDoubleClickEvent(self, _e):
        self.close()

    def closeEvent(self, e):
        super().closeEvent(e)
        self.gone.emit()


def sheet() -> str:
    """Lo que `shell_inside` no trae: el botón de grabar y el de lo que está puesto."""
    return f"""
QPushButton#castRec {{ background: {T.DANGER}; border-color: {T.DANGER}; color: {B.on_fill(T.DANGER)}; font-weight: 700; font-size: 17px; min-height: 46px; }}
QPushButton#castRec:hover {{ border-color: {T.TEXT_STRONG}; }}
QPushButton#castRec:disabled {{ background: {T.SURFACE_2}; border-color: {T.EDGE}; color: {T.MUTED}; }}
QPushButton#castOn {{ background: {T.DANGER}; border-color: {T.DANGER}; color: {B.on_fill(T.DANGER)}; }}
QLabel#castBig {{ {T.ui_css(T.UI_TITLE)} font-size: 26px; font-weight: 600; color: {T.TEXT_STRONG}; }}
QLabel#castOk {{ color: {T.OK}; font-weight: 600; }}
QLabel#castWarn {{ color: {T.WARN}; font-weight: 600; }}
"""
