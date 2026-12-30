"""El panel «Color» de SCULPT (lámina SculptIA, D-283): elegir el color, los de la figura, los últimos usados y dónde se pinta."""
from __future__ import annotations

import colorsys
import re

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QToolButton, QVBoxLayout, QWidget

import icons as IC
import settings_link as SL
import sculpt_look as LK
import theme as T
from forms_panels import button, label
from sculpt import skin as SK
from vector_studio import StripSlider, SVPlane

tr = SL.tr
MOST = 8


class Swatches(QWidget):
    def __init__(self, name: str, pick):
        super().__init__()
        self.name, self.pick, self.colors = name, pick, []
        self.now = ""
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(6)
        self.row.addStretch(1)

    def put(self, colors: list[str], now: str) -> None:
        self.colors, self.now = list(colors), now
        while self.row.count() > 1:
            w = self.row.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for i, c in enumerate(self.colors):
            b = QToolButton()
            b.setFixedSize(28, 28)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(c)
            b.setAccessibleName(f"{self.name} {c}")
            line = f"2px solid {LK.STRONG}" if c == now else f"1px solid {T.EDGE_HOVER}"
            b.setStyleSheet(f"QToolButton {{ background: {c}; border: {line}; border-radius: 8px; padding: 0; min-width: 0; min-height: 0; max-width: 26px; max-height: 26px; }} QToolButton:hover {{ border-color: {LK.STRONG}; }}")
            b.setProperty("ownColors", True)
            b.clicked.connect(lambda _=0, c=c: self.pick(c))
            self.row.insertWidget(i, b)

    def theme_changed(self) -> None:
        self.put(self.colors, self.now)


class ColorSide(QWidget):
    def __init__(self, v, color: str):
        super().__init__()
        self.v, self.last = v, []
        self.h, self.s, self.vv = 0.0, 0.59, 0.91
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(9)
        self.plane = SVPlane()
        self.plane.setFixedHeight(150)
        self.plane.setAccessibleName(tr("Saturación y brillo"))
        self.plane.moved.connect(self._sv)
        lay.addWidget(self.plane)
        self.hue = StripSlider("hue")
        self.hue.setAccessibleName(tr("Tono"))
        self.hue.moved.connect(self._hue)
        lay.addWidget(self.hue)
        h = QHBoxLayout()
        self.now = QFrame()
        self.now.setFixedSize(44, 34)
        h.addWidget(self.now)
        self.hex = QLineEdit()
        self.hex.setMaxLength(7)
        self.hex.setMinimumHeight(34)
        self.hex.setMinimumWidth(80)
        self.hex.setAccessibleName(tr("Color en hexadecimal"))
        self.hex.editingFinished.connect(self._typed)
        h.addWidget(self.hex, 1)
        self.drop = QToolButton()
        self.drop.setObjectName("fmBtn")
        self.drop.setIcon(IC.icon("dropper", 17))
        self.drop.setIconSize(QSize(17, 17))
        self.drop.setMinimumHeight(34)
        self.drop.setToolTip(tr("Coger un color de la figura (Alt + clic)"))
        self.drop.setAccessibleName(tr("Cuentagotas"))
        self.drop.clicked.connect(lambda: self.v.press("pick"))
        h.addWidget(self.drop)
        lay.addLayout(h)
        lay.addWidget(label("COLORES DE LA FIGURA", "fmLbl", False))
        self.of = Swatches(tr("Color de la figura"), self.choose)
        lay.addWidget(self.of)
        self.last_lbl = label("ÚLTIMOS USADOS", "fmLbl", False)
        lay.addWidget(self.last_lbl)
        self.used = Swatches(tr("Último usado"), self.choose)
        lay.addWidget(self.used)
        lay.addWidget(label("SE PINTA EN", "fmLbl", False))
        f = QFrame()
        f.setObjectName("scRows")
        h = QHBoxLayout(f)
        h.setContentsMargins(10, 7, 10, 7)
        self.dot = QFrame()
        self.dot.setFixedSize(22, 22)
        h.addWidget(self.dot)
        c = QVBoxLayout()
        c.setSpacing(0)
        self.part = label("", "scBig", False)
        c.addWidget(self.part)
        c.addWidget(label("Debajo se conserva su color", "fmHint", False))
        h.addLayout(c, 1)
        lay.addWidget(f)
        from sculpt_panels import Amount                     # aquí: `sculpt_panels` importa esto
        lay.addWidget(label("ARISTAS Y HUECOS", "fmLbl", False))
        self.edges = [Amount("Aclarar aristas", 0, 100, "%", "Lo que sobresale, más claro, como gastado por el uso. Se mide en la forma de la parte elegida y se deshace como un trazo", 0),
                      Amount("Oscurecer huecos", 0, 100, "%", "Lo que se hunde, más oscuro, como si se juntara la sombra. Lo tapado con la máscara no cambia", 0),
                      Amount("Ancho", 0.1, 10, "mm", "Hasta dónde llega el claro o el oscuro desde la arista", 1)]
        for a in self.edges:
            a.moved.connect(lambda _x: v.edges_soon())
            lay.addWidget(a)
        lay.addWidget(label("Lo de detrás también se pinta: gira la figura. Con la simetría, lo que pintas en un lado sale en el otro.", "fmHint"))
        lay.addStretch(1)
        b = button("Llevar a RENDER", v.to_render, "", True)
        b.setFixedHeight(38)
        lay.addWidget(b)
        self.clear = button("Quitar todo lo pintado", v.clear_paint, "De la parte elegida. Se puede deshacer")
        lay.addWidget(self.clear)
        self.show_color(color)

    # ------------------------------------------------------------------ elegir
    def show_color(self, c: str) -> None:
        q = QColor(c)
        h, self.s, self.vv = colorsys.rgb_to_hsv(q.redF(), q.greenF(), q.blueF())
        if self.s > 0.001 and self.vv > 0.001:               # un gris no tiene tono: se queda el que había
            self.h = h
        self._show(c)

    def _show(self, c: str) -> None:
        self.plane.set_hsv(self.h, self.s, self.vv)
        self.hue.set_value(self.h)
        LK.swatch(self.now, c)
        self.hex.setText(c)

    def choose(self, c: str) -> None:
        """Un color ya hecho: se queda puesto en el pincel."""
        self.v.viewer.color = c.upper()
        self.show_color(self.v.viewer.color)
        self._rows()
        if self.v.kind in ("pick", "erase"):
            self.v.set_brush("paint")

    def _mixed(self) -> None:
        r, g, b = colorsys.hsv_to_rgb(self.h % 1.0, self.s, self.vv)
        self.v.viewer.color = "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))
        self._show(self.v.viewer.color)

    def _sv(self, s: float, v: float, done: bool) -> None:
        self.s, self.vv = s, v
        self._mixed()
        if done:
            self._rows()

    def _hue(self, h: float, done: bool) -> None:
        self.h = min(h, 0.9999)
        self._mixed()
        if done:
            self._rows()

    def _typed(self) -> None:
        t = "#" + self.hex.text().strip().lstrip("#")
        if re.fullmatch(r"#[0-9a-fA-F]{6}", t):
            if t.upper() != self.v.viewer.color:
                self.choose(t)
        else:
            self.hex.setText(self.v.viewer.color)

    # ------------------------------------------------------------------ poner al día
    def painted(self) -> None:
        """Se ha pintado con el color de ahora."""
        c = self.v.viewer.color
        self.last = [c, *(x for x in self.last if x != c)][:MOST]
        self.sync()

    def _rows(self) -> None:
        now = self.v.viewer.color
        self.of.put(self.of.colors, now)
        self.used.put(self.last, now)

    def sync(self) -> None:
        v = self.v
        self.of.colors = [] if v.busy else SK.palette(v.model, most=MOST)
        self._rows()
        self.last_lbl.setVisible(bool(self.last))
        self.used.setVisible(bool(self.last))
        p = v.part
        self.part.setText(p["name"] if p else "")
        self.dot.setProperty("ownColors", True if p else None)
        self.dot.setStyleSheet(f"background: {p['color'] if p else T.EDGE}; border-radius: 6px;")
        k = v.model._mesh.get(v.sel, {}).get("skin")
        self.clear.setEnabled(k is not None and k.painted)
        self._edges()

    def _edges(self) -> None:
        """Los reguladores enseñan lo último que se ha hecho con ellos; si después se ha pintado o se ha elegido otra parte, vuelven a cero."""
        from sculpt import edges as ED
        v, p = self.v, self.v.part
        for a in self.edges:
            a.setEnabled(p is not None and not p["locked"])
        if v.edging() or v.busy or any(a.bar.isSliderDown() for a in self.edges):
            return
        light, dark, wide = v.edge_dials() or (0, 0, None)
        if p is not None:
            most = 5 * ED.usual(v.model.mesh(p["id"]))
            self.edges[2].range(0.1, max(1.0, round(most, 1)))
            self.edges[2].put(wide if wide else most / 5)
        self.edges[0].put(light)
        self.edges[1].put(dark)
