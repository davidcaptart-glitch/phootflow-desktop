"""«Repartidas en planchas», al guardar los DXF del láser: la medida de la plancha, la separación, la veta y cómo queda cada una. Las cuentas, en
`forms.nest`."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QToolButton, QVBoxLayout, QWidget

import settings_link as SL
import render_icons as RI
import theme as T
from forms import nest as N
from forms.sheet import num
from forms_canvas import ACCENT
from sketch2d import geom as GE
from sketch2d import model as M

tr = SL.tr


def outline(sk: dict) -> QPainterPath:
    """El dibujo de una pieza, para verlo: con el cero en la esquina de su caja."""
    from forms_sheet_view import polyline
    x0, y0, _x, _y = GE.bbox(sk, False)
    p = QPainterPath()
    for e in M.curves(sk):
        pts = polyline(GE.curve(sk, e), 24)
        p.moveTo(pts[0][0] - x0, pts[0][1] - y0)
        for x, y in pts[1:]:
            p.lineTo(x - x0, y - y0)
    return p


class Sheet(QWidget):
    """Una plancha con sus piezas puestas."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(170)
        self.plan, self.n, self._paths = None, 0, {}

    def show_plan(self, plan: dict | None, n: int) -> None:
        self.plan, self.n = plan, n
        self.update()

    def _path(self, it: dict) -> QPainterPath:
        k = (id(it["row"]), it["turn"])
        if k not in self._paths:
            self._paths[k] = outline(N.turned(it["row"]["sketch"]) if it["turn"] else it["row"]["sketch"])
        return self._paths[k]

    def paintEvent(self, _e) -> None:
        if not self.plan or not self.plan["sheets"]:
            return
        p, (W, H) = QPainter(self), self.plan["size"]
        p.setRenderHint(QPainter.Antialiasing)
        k = min((self.width() - 4) / W, (self.height() - 4) / H)
        p.translate((self.width() - W * k) / 2, (self.height() + H * k) / 2)
        p.scale(k, -k)
        p.setPen(QPen(QColor(T.MUTED), 1 / k))
        p.setBrush(QColor(T.SURFACE_4))
        p.drawRect(QRectF(0, 0, W, H))
        fill = QColor(ACCENT)
        fill.setAlpha(46)
        p.setPen(QPen(QColor(ACCENT), 1.2 / k))
        p.setBrush(fill)
        for it in self.plan["sheets"][self.n]["items"]:
            p.drawPath(self._path(it).translated(QPointF(it["x"], it["y"])))


class NestBox(QWidget):
    """Los ajustes del reparto y lo que sale. `changed` cada vez que hay otro reparto."""

    changed = Signal()

    def __init__(self, rows: list[dict], cfg: str):
        from forms_panels import button, label
        super().__init__()
        self.rows, self.cfg, self.s, self.plan, self.n = rows, cfg, N.load(cfg), None, 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        h = QHBoxLayout()
        h.setSpacing(8)
        self.f = {}
        for k, name, v in (("w", "Largo", self.s["size"][0]), ("h", "Ancho", self.s["size"][1]), ("gap", "Entre piezas", self.s["gap"]), ("margin", "Al borde", self.s["margin"])):
            e = self.f[k] = QLineEdit(num(v))
            e.setAccessibleName(tr(name))
            e.setFixedWidth(72 if k in "wh" else 54)
            e.editingFinished.connect(self.look)
            h.addWidget(label(name, "fmHint", False))
            h.addWidget(e)
        h.addWidget(label("mm", "fmHint", False))
        h.addStretch(1)
        lay.addLayout(h)
        h = QHBoxLayout()
        h.setSpacing(6)
        self.sizes = {}
        for w, d in N.SIZES:
            b = self.sizes[w, d] = button(f"{w} × {d}", lambda _=0, w=w, d=d: self.size(w, d), "Una medida corriente de plancha")
            b.setAutoDefault(False)
            h.addWidget(b)
        self.grain = QCheckBox(tr("Con veta: el largo de cada pieza, a lo largo de la plancha"))
        self.grain.setChecked(self.s["grain"])
        self.grain.toggled.connect(self.look)
        h.addSpacing(8)
        h.addWidget(self.grain)
        h.addStretch(1)
        lay.addLayout(h)
        self.view = Sheet()
        lay.addWidget(self.view, 1)
        h = QHBoxLayout()
        self.b = {}
        for d, t, tip in ((-1, "‹", "La plancha de antes"), (1, "›", "La plancha siguiente")):
            b = self.b[d] = QToolButton()
            b.setObjectName("fmBtn")
            b.setText(t)
            b.setToolTip(tr(tip))
            b.setAccessibleName(tr(tip))
            b.clicked.connect(lambda _=0, d=d: self.go(d))
            h.addWidget(b)
        self.what = label("", "fmHint", False)
        h.addWidget(self.what)
        h.addStretch(1)
        lay.addLayout(h)
        self.say = label("", "fmBody")
        lay.addWidget(self.say)
        lay.addWidget(label("La separación y el borde son un punto de partida: pregúntalos en tu taller. Se reparten las piezas por lo que ocupan de largo y ancho; "
                            "no se mete una en el hueco de otra. El cero del DXF es la esquina de la plancha.", "fmHint"))

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.plan is None:
            QTimer.singleShot(0, self.look)

    def size(self, w: float, h: float) -> None:
        self.f["w"].setText(num(w))
        self.f["h"].setText(num(h))
        self.look()

    def look(self, *_a) -> None:
        """Vuelve a repartir con lo escrito."""
        from forms import draft as DR
        v = {k: DR.number(e.text().strip().removesuffix("mm").strip()) for k, e in self.f.items()}
        s = {"size": [v["w"], v["h"]], "gap": v["gap"], "margin": v["margin"], "grain": self.grain.isChecked()}
        right = N.clean(s)
        if None in v.values() or sorted(s["size"]) != sorted(right["size"]) or (v["gap"], v["margin"]) != (right["gap"], right["margin"]):
            self.plan = {"sheets": [], "bad": [tr("Escribe medidas en mm: la plancha, de 10 a 20 000; lo demás, de 0 a 500")], "size": right["size"], "margin": 0}
        else:
            self.s = right
            self.plan = N.plan(self.rows, right)
        self.n = min(self.n, max(0, len(self.plan["sheets"]) - 1))
        self._show()
        self.changed.emit()

    def go(self, d: int) -> None:
        self.n = max(0, min(self.n + d, len(self.plan["sheets"]) - 1))
        self._show()

    def _show(self) -> None:
        bad, all_ = self.plan["bad"], self.plan["sheets"]
        self.view.show_plan(None if bad else self.plan, self.n)
        self.say.setText(". ".join(bad[:3]) + (f" ({tr('y')} {len(bad) - 3} {tr('más')})" if len(bad) > 3 else "") if bad else N.say(self.plan))
        self.say.setStyleSheet(f"color: {T.DANGER if bad else RI.STRONG};")
        self.what.setText("" if bad or not all_ else f"{all_[self.n]['group']} · {tr('plancha')} {all_[self.n]['n']} {tr('de')} {all_[self.n]['of']} · "
                          + tr("{} piezas").format(len(all_[self.n]["items"])))
        for d, b in self.b.items():
            b.setVisible(not bad and len(all_) > 1)
            b.setEnabled(0 <= self.n + d < len(all_))
