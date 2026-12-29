"""Piezas sueltas de las pantallas de Impresión 3D (Qt): avisos, filas de datos, tarjetas que se eligen y textos de cifras."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

import icons as I
import theme as T
import workspaces.view_kit as VK

TINT = {"warn": T.WARN, "bad": T.DANGER, "ok": T.OK, "info": T.ICON}
ICON = {"warn": "warn", "bad": "x", "ok": "check", "info": "info"}


def open_file(path: str) -> None:
    """Abre un archivo del usuario con el programa que su equipo tenga para él; `OSError` si no hay ninguno."""
    import sys
    if sys.platform == "win32":
        import os
        os.startfile(path)  # noqa: S606
        return
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
        raise OSError("no hay ningún programa para abrir ese archivo")


def num(v: float, n: int = 1) -> str:
    s = f"{v:,.{n}f}".replace(",", " ").replace(".", ",")
    return s.rstrip("0").rstrip(",") if n and "," in s else s


def size(s) -> str:
    return " × ".join(num(v, 1 if min(s) < 20 else 0) for v in s) + " mm"


def cm3(mm3: float) -> str:
    v = mm3 / 1000
    return f"{num(v, 2 if v < 10 else 1 if v < 100 else 0)} cm³"


def money(v: float) -> str:
    return f"{v:,.2f} €".replace(",", " ").replace(".", ",")


def clock(seconds: float) -> str:
    m = max(1, round(seconds / 60))
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


def pixmap(rgba, ratio: float = 1.0) -> QPixmap:
    h, w = rgba.shape[:2]
    pm = QPixmap.fromImage(QImage(rgba.tobytes(), w, h, w * 4, QImage.Format_RGBA8888).copy())
    pm.setDevicePixelRatio(ratio)
    return pm


class Notice(QFrame):
    """Un aviso con su color: una frase en negrita, otra que la explica y sus botones debajo. `number`: el del dibujo."""

    def __init__(self, kind: str, title: str, more: str = "", buttons=(), number: str = "", color: str = ""):
        super().__init__()
        self.kind, self.title, self.more = kind, title, more
        q = QColor(color or TINT[kind])
        rgb = f"{q.red()}, {q.green()}, {q.blue()}"
        self.setObjectName("p3Notice")
        plain = bool(number) or kind == "info"
        self.setStyleSheet(f"QFrame#p3Notice {{ background: {T.SURFACE_2}; border-radius: 10px; border: 1px solid {T.LINE if plain else f'rgba({rgb}, 0.6)'}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(10)
        ic = QLabel(number)
        if number:
            ic.setFixedSize(22, 22)
            ic.setAlignment(Qt.AlignCenter)
            ic.setStyleSheet(f"background: rgb({rgb}); color: {T.WHITE}; border-radius: 11px; font-weight: 700;")
        else:
            ic.setPixmap(I.icon(ICON[kind], 18, color or TINT[kind]).pixmap(18, 18))
        h.addWidget(ic, 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(3)
        for text, name in ((title, ""), (more, "muted")):
            if text:
                lab = QLabel(text)
                lab.setWordWrap(True)
                lab.setObjectName(name)
                if not name:
                    lab.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
                v.addWidget(lab)
        self.buttons = {}
        if buttons:
            from ui import flow
            for label, fn in buttons:
                b = VK.button(label)
                b.clicked.connect(lambda _=False, f=fn: f())
                self.buttons[label] = b
            v.addWidget(flow(list(self.buttons.values())))
        h.addLayout(v, 1)


def head(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("cardTitle")
    lab.setWordWrap(True)
    return lab


def cell(name: str, value: str, how: str = "", color: str = "") -> QLabel:
    """Una cifra del pie: su nombre, el valor y de dónde sale."""
    text = f"<span style='color:{T.MUTED}'>{name}</span><br><b style='color:{color or T.TEXT_STRONG}; font-size:15px'>{value}</b>"
    w = QLabel(f"{text} <span style='color:{T.FAINT}'>{how}</span>" if how else text)
    w.setToolTip(how)
    w.short, w.long = text, w.text()                       # con poco sitio, de dónde sale va en la ayuda
    return w


class Row(QAbstractButton):
    """Una fila que se elige: nombre, una línea debajo y un punto de color a la derecha."""

    def __init__(self, color: str, title: str, text: str, dot: str):
        super().__init__()
        self.color, self.sub, self.dot = color, text, dot
        self.setText(title)
        self.setAccessibleName(f"{title}, {text}")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(52)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked() or self.hasFocus()
        p.setPen(QPen(QColor(self.color if on else T.EDGE_HOVER if self.underMouse() else T.LINE), 2 if on else 1))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.dot))
        p.drawEllipse(self.width() - 18, 15, 7, 7)
        f, w = p.font(), self.width() - 34
        for text, y, px, bold, c in ((self.text(), 8, 13, True, T.TEXT_STRONG), (self.sub, 27, 11, False, T.MUTED)):
            f.setPixelSize(px)
            f.setBold(bold)
            p.setFont(f)
            p.setPen(QColor(c))
            p.drawText(QRectF(12, y, w + (12 if y > 20 else 0), 18), Qt.AlignVCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, w))


def line(name: str, value: QWidget | str) -> QWidget:
    """Una fila: el nombre a la izquierda y su valor a la derecha."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 3, 0, 3)
    a = QLabel(name)
    a.setObjectName("muted")
    h.addWidget(a)
    if isinstance(value, str):
        text, value = value, QLabel()
        value.setText(text)
        value.setWordWrap(True)
        value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        value.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
        h.addWidget(value, 1)
    else:
        h.addStretch(1)
        h.addWidget(value)
    w.value = value
    return w


class Choice(QAbstractButton):
    """Una opción con su dibujo, su nombre, una frase y sus datos; la elegida, con el borde del color del espacio."""

    def __init__(self, color: str, title: str = "", text: str = ""):
        super().__init__()
        self.color, self.pix = color, None
        self.big, self.more, self.text2, self.rows, self.wait = "", "", text, [], ""
        self.setText(title)
        self.setAccessibleName(title)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(170, 260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def tell(self, **kw) -> None:
        """title, text2, big, more, rows, pix, wait: lo que cambie."""
        if "title" in kw:
            self.setText(kw.pop("title"))
            self.setAccessibleName(self.text())
        for k, v in kw.items():
            setattr(self, k, v)
        self.setToolTip(self.text2)
        self.update()

    def _foot(self) -> int:
        return 34 + (18 if self.text2 else 0) + (26 if self.big or self.more else 0) + 30 * len(self.rows)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, QColor(T.SURFACE))
        on = self.isChecked()
        foot = self._foot() + 8
        box = QRectF(r.x() + 10, r.y() + 10, r.width() - 20, r.height() - foot - 14)
        f = p.font()
        if self.pix is not None and not self.wait:
            s = self.pix.deviceIndependentSize()
            k = min(box.width() / s.width(), box.height() / s.height())
            w, h = s.width() * k, s.height() * k
            p.drawPixmap(QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h), self.pix, QRectF(self.pix.rect()))
        elif self.wait:
            p.setPen(QColor(T.MUTED))
            p.drawText(box, Qt.AlignCenter | Qt.TextWordWrap, self.wait)
        x, y, w = r.x() + 14, r.bottom() - foot + 4, r.width() - 28

        def write(text, px, color, bold=False, right=False, at=None):
            f.setPixelSize(px)
            f.setBold(bold)
            p.setFont(f)
            p.setPen(QColor(color))
            m = p.fontMetrics()
            q = QRectF(x, at if at is not None else y, w, px + 8)
            p.drawText(q, (Qt.AlignRight if right else Qt.AlignLeft) | Qt.AlignVCenter, m.elidedText(text, Qt.ElideRight, int(w)))
            return m.horizontalAdvance(text)
        write(self.text(), 14, T.TEXT_STRONG, True)
        y += 24
        if self.text2:
            write(self.text2, 13, T.MUTED)
            y += 18
        if self.big or self.more:
            n = write(self.big, 17, T.either(self.color, "OK") if on else T.TEXT_STRONG, True)
            x, w = x + n + 8, w - n - 8
            write(self.more, 12, T.MUTED, at=y + 3)
            x, w = r.x() + 14, r.width() - 28
            y += 26
        for name, value in self.rows:
            write(name, 13, T.MUTED, at=y + 3)
            write(value, 14, T.TEXT_STRONG, True, True, at=y + 3)
            p.setPen(QPen(QColor(T.LINE), 1))
            p.drawLine(int(x), int(y + 28), int(x + w), int(y + 28))
            y += 30
        focus = self.hasFocus()
        p.setPen(QPen(QColor(self.color if on else T.EDGE_HOVER if self.underMouse() or focus else T.LINE), 2 if on or focus else 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)


class Counter(QWidget):
    """− n +"""
    changed = Signal(int)

    def __init__(self, name: str, lo: int = 1, hi: int = 500):
        super().__init__()
        self.lo, self.hi, self.n = lo, hi, lo
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        self.less, self.lab, self.more = VK.button("−", "flat"), QLabel(), VK.button("+", "flat")
        for b, d, tip in ((self.less, -1, "Una menos"), (self.more, 1, "Una más")):
            b.setFixedWidth(28)
            b.setAccessibleName(f"{name}: {tip.lower()}")
            b.setToolTip(tip)
            b.setAutoRepeat(True)
            b.clicked.connect(lambda _=False, d=d: self._step(d))
        self.lab.setMinimumWidth(24)
        self.lab.setAlignment(Qt.AlignCenter)
        self.lab.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
        for w in (self.less, self.lab, self.more):
            h.addWidget(w)
        self.set(lo)

    def set(self, n: int) -> None:
        self.n = n
        self.lab.setText(str(n))
        self.less.setEnabled(n > self.lo)
        self.more.setEnabled(n < self.hi)

    def _step(self, d: int) -> None:
        n = max(self.lo, min(self.hi, self.n + d))
        if n != self.n:
            self.set(n)
            self.changed.emit(n)
