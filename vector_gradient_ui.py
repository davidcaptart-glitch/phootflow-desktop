"""VECTOR: editor de degradados del panel Apariencia.

Barra con el degradado y sus paradas debajo: clic en la barra añade una parada con el color que hay ahí,
arrastrar una parada la mueve, sacarla hacia abajo (o Supr) la quita, doble clic elige su color. Debajo, el color
y la posición de la parada elegida, el ángulo (lineal), cómo se repite, invertir y «Editar en el lienzo» (G).
Emite `changed(degradado, clave_de_fusión)`: los arrastres se funden en un paso del historial.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel,
                               QVBoxLayout, QWidget)

import graphics as GR
import theme as T
import ui as UI
import vector_paint as VP
import vector_render as VR

SPREAD_NAMES = (("pad", "Extender el último color"), ("reflect", "Reflejar"), ("repeat", "Repetir"))


def checker(p: QPainter, r: QRectF, size: int = 6) -> None:
    p.save()
    p.setClipRect(r)
    p.fillRect(r, QColor("#ffffff"))
    y, row = r.top(), 0
    while y < r.bottom():
        x = r.left() + (size if row % 2 else 0)
        while x < r.right():
            p.fillRect(QRectF(x, y, size, size), QColor("#cfd3da"))
            x += 2 * size
        y += size
        row += 1
    p.restore()


class GradientBar(QWidget):
    """La barra del degradado con sus paradas."""
    stopsChanged = Signal(list, str)  # paradas, clave de fusión
    selected = Signal(int)
    pickColor = Signal(int)

    BAR_H, STOP_H, PAD = 18, 14, 9

    def __init__(self):
        super().__init__()
        self.setFixedHeight(self.BAR_H + self.STOP_H + 6)
        self.setMinimumWidth(120)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Clic: añadir parada · arrastrar: moverla · sacarla hacia abajo o Supr: quitarla · "
                        "doble clic: su color")
        self.stops: list[dict] = [{"o": 0.0, "c": "#FFFFFF"}, {"o": 1.0, "c": "#000000"}]
        self.current = 0
        self._drag: int | None = None
        self._removing = False

    def set_stops(self, stops, current: int | None = None) -> None:
        self.stops = [dict(s) for s in stops]
        if current is not None:
            self.current = current
        self.current = max(0, min(self.current, len(self.stops) - 1))
        self.update()

    def _bar(self) -> QRectF:
        return QRectF(self.PAD, 2, self.width() - 2 * self.PAD, self.BAR_H)

    def _x(self, o: float) -> float:
        b = self._bar()
        return b.left() + o * b.width()

    def _o(self, x: float) -> float:
        b = self._bar()
        return max(0.0, min(1.0, (x - b.left()) / max(1.0, b.width())))

    def _stop_at(self, pos) -> int | None:
        if pos.y() < self._bar().bottom() - 2:
            return None
        best = min(range(len(self.stops)), key=lambda i: abs(self._x(self.stops[i]["o"]) - pos.x()), default=None)
        if best is not None and abs(self._x(self.stops[best]["o"]) - pos.x()) <= 8:
            return best
        return None

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        b = self._bar()
        checker(p, b)
        g = QLinearGradient(b.left(), 0, b.right(), 0)
        g.setStops([(s["o"], VR.qcolor(s["c"])) for s in self.stops])
        p.fillRect(b, g)
        p.setPen(QPen(QColor("#3a3f4b"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(b)
        for i, s in enumerate(self.stops):
            if self._removing and i == self._drag:
                continue
            x, y = self._x(s["o"]), b.bottom() + 1
            path = QPainterPath()
            path.moveTo(x, y)
            path.lineTo(x + 6, y + 5)
            path.lineTo(x + 6, y + self.STOP_H)
            path.lineTo(x - 6, y + self.STOP_H)
            path.lineTo(x - 6, y + 5)
            path.closeSubpath()
            sel = i == self.current
            p.setPen(QPen(QColor(T.ACCENT if sel else "#8a90a2"), 2 if sel else 1))
            p.setBrush(QColor("#0d1018"))
            p.drawPath(path)
            inner = QRectF(x - 4, y + 6, 8, self.STOP_H - 8)
            checker(p, inner, 2)
            p.fillRect(inner, VR.qcolor(s["c"]))
        p.end()

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.LeftButton:
            return
        i = self._stop_at(e.position())
        if i is None:  # nueva parada con el color de ese punto
            o = self._o(e.position().x())
            g, i = VP.add_stop(VP.linear(self.stops), o)
            self.stops = g["stops"]
            self.stopsChanged.emit(self.stops, "")
        self.current = self._drag = i
        self._removing = False
        self.selected.emit(i)
        self.update()

    def mouseMoveEvent(self, e) -> None:
        if self._drag is None:
            return
        self._removing = len(self.stops) > 2 and e.position().y() > self.height() + 18
        moving = dict(self.stops[self._drag], o=self._o(e.position().x()))
        self.stops[self._drag] = moving
        if not self._removing:
            order = sorted(range(len(self.stops)), key=lambda k: (self.stops[k]["o"], k != self._drag))
            self.stops = [self.stops[k] for k in order]
            self._drag = self.current = order.index(self._drag)
            self.stopsChanged.emit(self.stops, "grad-stop")
        self.update()

    def mouseReleaseEvent(self, _e) -> None:
        if self._drag is not None and self._removing:
            self.stops = [s for k, s in enumerate(self.stops) if k != self._drag]
            self.current = max(0, self._drag - 1)
            self.stopsChanged.emit(self.stops, "")
            self.selected.emit(self.current)
        self._drag = None
        self._removing = False
        self.update()

    def mouseDoubleClickEvent(self, e) -> None:
        i = self._stop_at(e.position())
        if i is not None:
            self.pickColor.emit(i)

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and len(self.stops) > 2:
            self.stops = [s for k, s in enumerate(self.stops) if k != self.current]
            self.current = max(0, self.current - 1)
            self.stopsChanged.emit(self.stops, "")
            self.selected.emit(self.current)
            self.update()
            return
        super().keyPressEvent(e)


class GradientEditor(QWidget):
    changed = Signal(dict, str)
    editOnCanvas = Signal()

    def __init__(self, extra_colors=None):
        super().__init__()
        self.grad = VP.linear([(0, "#FFFFFF"), (1, "#000000")])
        self.box_w, self.box_h = 1.0, 1.0
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 0)
        v.setSpacing(6)
        self.bar = GradientBar()
        self.bar.stopsChanged.connect(self._stops_changed)
        self.bar.selected.connect(lambda _i: self._show_stop())
        self.bar.pickColor.connect(self._pick)
        v.addWidget(self.bar)
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        self.stop_color = GR.ColorButton("#FFFFFF", allow_none=False, extra=extra_colors)
        self.stop_color.setToolTip("Color de la parada elegida (doble clic en la parada: selector con opacidad)")
        self.stop_color.changed.connect(self._stop_color)
        self.stop_pos = QDoubleSpinBox()
        self.stop_pos.setRange(0, 100)
        self.stop_pos.setDecimals(1)
        self.stop_pos.setSuffix(" %")
        self.stop_pos.setToolTip("Posición de la parada elegida")
        self.stop_pos.valueChanged.connect(self._stop_pos)
        g.addWidget(self._field("Parada", self.stop_color), 0, 0)
        g.addWidget(self._field("Posición", self.stop_pos), 0, 1)
        self.angle = QDoubleSpinBox()
        self.angle.setRange(-360, 360)
        self.angle.setDecimals(1)
        self.angle.setSuffix("°")
        self.angle.setWrapping(True)
        self.angle.setToolTip("Ángulo del degradado lineal (0° = de izquierda a derecha)")
        self.angle.valueChanged.connect(self._angle)
        self.spread = QComboBox()
        for k, name in SPREAD_NAMES:
            self.spread.addItem(name, k)
        self.spread.setToolTip("Qué pasa fuera de los extremos del degradado")
        self.spread.currentIndexChanged.connect(
            lambda _i: self._emit(VP.with_props(self.grad, spread=self.spread.currentData()), ""))
        self.angle_box = self._field("Ángulo", self.angle)
        g.addWidget(self.angle_box, 1, 0)
        g.addWidget(self._field("Fuera de los extremos", self.spread), 1, 1)
        v.addLayout(g)
        row = QHBoxLayout()
        row.setSpacing(2)
        b_rev = UI.icon_button("swap", "Invertir el degradado", size=16)
        b_rev.clicked.connect(lambda: self._emit(VP.reversed_grad(self.grad), ""))
        b_del = UI.icon_button("trash", "Quitar la parada elegida (Supr)", size=16)
        b_del.clicked.connect(self._remove_stop)
        b_canvas = UI.icon_button("gradient", "Editar en el lienzo (G): arrastra para trazar el degradado y "
                                  "mueve sus puntos", size=16)
        b_canvas.clicked.connect(self.editOnCanvas.emit)
        row.addWidget(b_rev)
        row.addWidget(b_del)
        row.addStretch(1)
        row.addWidget(b_canvas)
        v.addLayout(row)

    @staticmethod
    def _field(text, w):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lab = QLabel(text)
        lab.setObjectName("vecField")
        lay.addWidget(lab)
        lay.addWidget(w)
        return box

    # ------------------------------------------------------------------ estado
    def set_gradient(self, g: dict, box_w: float = 1.0, box_h: float = 1.0) -> None:
        self.grad = g
        self.box_w, self.box_h = max(box_w, 1e-9), max(box_h, 1e-9)
        self.bar.set_stops(g["stops"])
        self.angle_box.setVisible(g["type"] == "linear")
        for w in (self.angle, self.spread):
            w.blockSignals(True)
        if g["type"] == "linear":
            self.angle.setValue(round(VP.angle(g, self.box_w, self.box_h), 1))
        self.spread.setCurrentIndex(max(0, self.spread.findData(g.get("spread", "pad"))))
        for w in (self.angle, self.spread):
            w.blockSignals(False)
        self._show_stop()

    def _show_stop(self) -> None:
        s = self.grad["stops"][max(0, min(self.bar.current, len(self.grad["stops"]) - 1))]
        self.stop_color.set(s["c"])
        self.stop_pos.blockSignals(True)
        self.stop_pos.setValue(s["o"] * 100)
        self.stop_pos.blockSignals(False)

    def _emit(self, g: dict, merge: str) -> None:
        self.grad = g
        self.bar.set_stops(g["stops"])
        self._show_stop()
        self.changed.emit(g, merge)

    # ------------------------------------------------------------------ cambios
    def _stops_changed(self, stops, merge) -> None:
        self.grad = VP.with_stops(self.grad, stops)
        self._show_stop()
        self.changed.emit(self.grad, merge)

    def _set_current(self, **kw) -> None:
        i = self.bar.current
        stops = [dict(s) for s in self.grad["stops"]]
        stops[i].update(kw)
        order = sorted(range(len(stops)), key=lambda k: (stops[k]["o"], k != i))
        self.bar.current = order.index(i)
        self._emit(VP.with_stops(self.grad, [stops[k] for k in order]), "grad-pos" if "o" in kw else "")

    def _stop_color(self, c: str) -> None:
        self._set_current(c=c.upper())

    def _stop_pos(self, v: float) -> None:
        self._set_current(o=v / 100.0)

    def _pick(self, i: int) -> None:
        self.bar.current = i
        cur = VR.qcolor(self.grad["stops"][i]["c"])
        c = QColorDialog.getColor(cur, self, "Color de la parada", QColorDialog.ShowAlphaChannel)
        if c.isValid():
            self._set_current(c=VP.hexa(c.red(), c.green(), c.blue(), c.alpha()))

    def _remove_stop(self) -> None:
        if len(self.grad["stops"]) > 2:
            g = VP.remove_stop(self.grad, self.bar.current)
            self.bar.current = max(0, self.bar.current - 1)
            self._emit(g, "")

    def _angle(self, deg: float) -> None:
        if self.grad["type"] == "linear":
            self._emit(VP.with_angle(self.grad, deg, self.box_w, self.box_h), "grad-angle")
