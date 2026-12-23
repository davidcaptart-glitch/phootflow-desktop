"""El menú «Abrir en»: los módulos que valen para ese archivo y «Ver en su carpeta»."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QAbstractButton, QFrame, QVBoxLayout

import icons
import theme as T
from settings_link import tr

FOLDER = "folder"


class Row(QAbstractButton):
    def __init__(self, dest: str, name: str, text: str):
        super().__init__()
        self.dest, self.text2 = dest, text
        self.setText(name)
        self.setAccessibleName(f"{name}. {text}")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        if dest == FOLDER:
            self.pm = icons.pixmap("folder", 20, T.TEXT_SOFT)
        else:
            import brand_icons
            self.pm = brand_icons.pixmap(dest, 28)

    def sizeHint(self):
        return QSize(268, 54)

    def enterEvent(self, e):
        self.setFocus()
        super().enterEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if self.hasFocus() or self.isDown():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_3))
            p.drawRoundedRect(QRectF(self.rect()), 6, 6)
        s = self.pm.deviceIndependentSize()
        p.drawPixmap(QPoint(round(26 - s.width() / 2), round((self.height() - s.height()) / 2)), self.pm)
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(52, 9, self.width() - 60, 18), Qt.AlignVCenter, self.text())
        p.setFont(self.font())
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(52, 27, self.width() - 60, 18), Qt.AlignVCenter, self.text2)


class OpenMenu(QFrame):
    chosen = Signal(str)

    def __init__(self, parent, targets):
        super().__init__(parent, Qt.Popup)
        self.setObjectName("vMenu")
        self.setStyleSheet(f"QFrame#vMenu {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; }}")
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(2)
        self.rows = [Row(d, n, tr(t)) for d, n, t in targets] + [Row(FOLDER, tr("Ver en su carpeta"), tr("En el Explorador de Windows"))]
        for r in self.rows:
            r.clicked.connect(lambda _=False, d=r.dest: self._go(d))
            lay.addWidget(r)
        self.rows[0].setFocus()

    def _go(self, dest: str):
        self.close()
        self.chosen.emit(dest)

    def keyPressEvent(self, e):
        k = e.key()
        i = next((i for i, r in enumerate(self.rows) if r.hasFocus()), 0)
        if k in (Qt.Key_Up, Qt.Key_Down):
            self.rows[(i + (1 if k == Qt.Key_Down else -1)) % len(self.rows)].setFocus()
        elif k in (Qt.Key_Return, Qt.Key_Enter):
            self._go(self.rows[i].dest)
        else:
            super().keyPressEvent(e)

    def above(self, button) -> None:
        self.adjustSize()
        at = button.mapToGlobal(QPoint(button.width(), 0))
        self.move(at.x() - self.width(), at.y() - self.height() - 8)
        self.show()
