"""El menú «Prendas» de «Probar en 3D» (D-532): arriba y abajo por separado, con el dibujo plano de cada prenda, nunca un cuerpo."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QGridLayout, QMenu, QToolButton, QVBoxLayout, QWidget, QWidgetAction

import theme as T
import workspaces.view_kit as VK
from body3d import garments as G

# en 48 × 48: contornos de la mitad izquierda, de arriba abajo; la otra mitad es su espejo
SHAPES = {
    "bra": [[(24, 25), (19, 20), (12, 19), (7, 24), (6, 32), (24, 34)]], "sport": [[(24, 20), (17, 17), (16, 6), (9, 6), (8, 18), (5, 23), (6, 36), (24, 38)]],
    "band": [[(24, 17), (6, 16), (7, 33), (24, 34)]],
    "brief": [[(24, 14), (5, 13), (5, 20), (19, 36), (24, 37)]], "culotte": [[(24, 14), (6, 13), (4, 29), (18, 35), (24, 36)]],
    "thong": [[(24, 15), (5, 13), (5, 17), (15, 22), (21, 36), (24, 37)]],
    "boxer": [[(24, 11), (8, 10), (4, 37), (21, 39), (24, 27)]], "slip": [[(24, 13), (6, 12), (6, 21), (17, 36), (24, 38)]],
}
STRAPS = {"bra": [(12, 19), (15, 5)]}
BASE_OF = {"top": "band", "bottom": "boxer"}


@T.picture
def picture(key: str, part: str, size: int = 44, color: str | None = None) -> QPixmap:
    base = key == G.BASE
    key = BASE_OF[part] if base else key
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size * 2 / 48, size * 2 / 48)
    pen = QPen(QColor(color or T.TEXT), 1.7, Qt.DashLine if base else Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    fill = QColor(T.MUTED)
    fill.setAlpha(70)
    for half in SHAPES[key]:
        q = QPainterPath(QPointF(*half[0]))
        for x, y in half[1:]:
            q.lineTo(x, y)
        for x, y in reversed(half):
            q.lineTo(48 - x, y)
        q.closeSubpath()
        p.setPen(pen)
        p.setBrush(fill)
        p.drawPath(q)
    for (a, b), (c, d) in zip(STRAPS.get(key, [])[::2], STRAPS.get(key, [])[1::2]):
        p.drawLine(QPointF(a, b), QPointF(c, d))
        p.drawLine(QPointF(48 - a, b), QPointF(48 - c, d))
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def names(sex: str, part: str) -> dict:
    return {G.BASE: ("Top" if part == "top" else "Pantalón corto") + " de siempre", **(G.TOPS if part == "top" else G.BOTTOMS)[sex]}


class WearMenu(QMenu):
    chosen = Signal(str, str)                # «top» o «bottom», y la prenda

    def __init__(self, parent=None):
        super().__init__(parent)
        self.b: dict = {}
        self._now = None

    def show_wear(self, sex: str, now: dict) -> None:
        if self._now != sex:
            self._now, self.b = sex, {}
            self.clear()
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(12, 10, 12, 12)
            v.setSpacing(6)
            for part, title in (("top", "Arriba"), ("bottom", "Abajo")):
                if part == "top" and sex != "female":
                    continue
                v.addWidget(VK.note(title, "muted"))
                g = QGridLayout()
                g.setSpacing(6)
                for i, (k, name) in enumerate(names(sex, part).items()):
                    b = QToolButton()
                    b.setObjectName("personChip")
                    b.setCheckable(True)
                    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
                    b.setIconSize(QSize(44, 44))
                    b.setIcon(QIcon(picture(k, part)))
                    b.setText(name)
                    b.setAccessibleName(f"{title}: {name}")
                    b.setCursor(Qt.PointingHandCursor)
                    b.setFixedWidth(172)
                    b.clicked.connect(lambda _=False, p=part, x=k: self.chosen.emit(p, x))
                    self.b[(part, k)] = b
                    g.addWidget(b, i // 2, i % 2)
                v.addLayout(g)
            a = QWidgetAction(self)
            a.setDefaultWidget(w)
            self.addAction(a)
        for (part, k), b in self.b.items():
            b.setChecked(now[part] == k)
