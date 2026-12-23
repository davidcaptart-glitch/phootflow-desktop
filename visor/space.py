"""El modelo en 3D, con el visor común de PhootFlow (`render3d.viewer`). Aquí nada se elige ni se mueve: se gira y se mide."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtCore import QRectF, Qt

import theme as T
from render3d.viewer import SceneViewer


class Space(SceneViewer):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 160)
        self.setAccessibleName("Modelo 3D")
        self.result = ""
        self.measured.connect(self._measured)

    def put(self, r: dict) -> None:
        self.set_tool("select")
        self.result = ""
        self.set_option("z_up", r["z_up"])
        self.set_option("edges", r["solid"])           # una pieza se lee por sus aristas; una figura, sin ellas
        self.layout3d.cams[self.layout3d.active].set_view("persp")
        self.set_scene(r["scene"])

    def _click(self, x, y, add):
        """Mirar no elige nada."""

    def _measured(self, m):
        self.result = "" if m is None else f"{m['mm']:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " mm"
        self.update()

    def paint_over(self, p: QPainter) -> None:
        text = self.result or ("Marca dos puntos" if self.tool == "measure" else "")
        if not text:
            return
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(text) + 26
        r = QRectF((self.width() - w) / 2, 14, w, 30)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(T.ACCENT))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(r, Qt.AlignCenter, text)
