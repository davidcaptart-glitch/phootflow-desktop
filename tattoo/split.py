"""La división «2D + 3D» que se arrastra (D-327): agarre ancho, doble clic para mitad y mitad, y ningún lado baja de su mínimo útil (Qt)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSplitter, QSplitterHandle

import theme as T

GRIP = 12                                    # px que se pueden agarrar
STEP = 0.02                                  # lo que mueve cada flecha


class _Handle(QSplitterHandle):
    def __init__(self, o, parent, color: str):
        super().__init__(o, parent)
        self.color, self.hot = QColor(color), False
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName("División entre el dibujo y la piel")
        self.setToolTip("Arrastra para dar más sitio al dibujo o a la piel. Doble clic: mitad y mitad.")

    def event(self, e) -> bool:
        if e.type() in (QEvent.HoverEnter, QEvent.HoverLeave, QEvent.FocusIn, QEvent.FocusOut):
            self.hot = e.type() in (QEvent.HoverEnter, QEvent.FocusIn)
            self.update()
        return super().event(e)

    def mouseDoubleClickEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self.splitter().set_share(0.5, True)

    def keyPressEvent(self, e) -> None:
        k = {Qt.Key_Left: -STEP, Qt.Key_Right: STEP}.get(e.key())
        if k is None:
            super().keyPressEvent(e)
        else:
            self.splitter().set_share(self.splitter().share + k, True)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.CHROME))
        p.setPen(Qt.NoPen)
        p.setBrush(self.color if self.hot else QColor(T.MUTED))
        p.drawRoundedRect(QRectF(self.width() / 2 - 2, self.height() / 2 - 26, 4, 52), 2, 2)


class Split(QSplitter):
    """Dos lados con su reparto en `share` (parte del primero, 0..1). Al cambiar la ventana, el reparto se conserva."""
    shared = Signal(float)                   # lo ha cambiado la persona: hay que recordarlo

    def __init__(self, color: str, least: tuple[int, int], share: float = 0.45):
        self._color = color
        super().__init__(Qt.Horizontal)
        self.least, self.share, self._soon = least, share, False
        self.setChildrenCollapsible(False)
        self.setHandleWidth(GRIP)
        self.splitterMoved.connect(self._moved)

    def createHandle(self) -> QSplitterHandle:
        return _Handle(self.orientation(), self, self._color)

    def both(self) -> bool:
        return self.count() == 2 and not self.widget(0).isHidden() and not self.widget(1).isHidden()

    def room(self) -> int:
        return max(self.width() - self.handleWidth(), 1)

    def limits(self) -> tuple[float, float]:
        """Entre qué partes puede estar la división. Si no caben los dos mínimos, cada lado cede lo mismo."""
        a, b = (max(m, self.widget(i).minimumSizeHint().width()) for i, m in enumerate(self.least))
        r = self.room()
        return (a / (a + b),) * 2 if a + b >= r else (a / r, 1 - b / r)

    def set_share(self, x: float, tell: bool = False) -> None:
        self.share = min(max(x, 0.05), 0.95)
        self.apply()
        if tell:
            lo, hi = self.limits()
            self.share = min(max(self.share, lo), hi) if lo < hi else self.share
            self.shared.emit(self.share)

    def apply(self) -> None:
        """Pone la división en su sitio, sin pasar de los mínimos y sin olvidar el reparto elegido."""
        if self.both() and self.width() > 1:
            lo, hi = self.limits()
            a = round(min(max(self.share, lo), hi) * self.room())
            self.setSizes([a, self.room() - a])

    def _moved(self, pos: int, _i: int) -> None:
        if self.both():
            self.set_share(pos / self.room(), True)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.apply()
