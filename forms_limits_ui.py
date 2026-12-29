"""Las medidas con nombre de una pieza, en «Parámetros»: su casilla, sus límites y, con los dos puestos, un deslizador que nunca se sale de ellos. Mientras se tira se ve la
pieza (`FormsView.pull`); al soltar, es un paso. Las cuentas, en `forms.doc` (`set_param`, `set_limits`)."""
from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QSlider, QToolButton, QWidget

import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from textos import claro

tr = SL.tr
STEPS = 400


def step_of(lo: float, hi: float) -> float:
    """Un paso redondo (1, 2 o 5 y ceros) para que el recorrido tenga unos cientos."""
    raw = (hi - lo) / STEPS
    ten = 10.0 ** math.floor(math.log10(raw))
    return next(k * ten for k in (1, 2, 5, 10) if k * ten >= raw * 0.999999)


def value_at(i: int, lo: float, hi: float) -> float:
    return round(min(hi, lo + i * step_of(lo, hi)), 6)


def slider(name: str, value: float, lo: float, hi: float, unit: str, look, done) -> QSlider:
    """De un tope al otro. `look(x)` mientras se tira; `done(x)` al soltar, o con las flechas y la rueda."""
    from forms_canvas import ACCENT
    from forms_panels import written
    s = QSlider(Qt.Horizontal)
    s.setRange(0, math.ceil((hi - lo) / step_of(lo, hi) - 1e-9))
    s.setValue(round((value - lo) / step_of(lo, hi)))
    span = f"{tr('De')} {written(lo)} {tr('a')} {written(hi)}{unit}"
    s.setAccessibleName(f"{name}: {span}")
    s.setToolTip(span)
    s.setStyleSheet(f"QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {T.SURFACE_4}; }} QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }} "
                    f"QSlider::handle:horizontal {{ background: {RI.STRONG}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}")
    end = lambda: done(value_at(s.value(), lo, hi))  # noqa: E731
    s.valueChanged.connect(lambda i: look(value_at(i, lo, hi)) if s.isSliderDown() else end())
    s.sliderReleased.connect(end)
    return s


def pair(name: str, p: dict, done, left: int = 98) -> tuple[QWidget, QLineEdit, QLineEdit]:
    """Las dos casillas de los topes: «Desde» y «Hasta». `done(desde, hasta)` con lo escrito."""
    from forms_panels import written
    both = QWidget()
    g = QHBoxLayout(both)
    g.setContentsMargins(left, 0, 0, 0)
    lo, hi = QLineEdit(written(p["min"]) if "min" in p else ""), QLineEdit(written(p["max"]) if "max" in p else "")
    for w, t, what in ((lo, "Desde", "el menor"), (hi, "Hasta", "el mayor")):
        w.setPlaceholderText(tr(t))
        w.setAccessibleName(f"{name}: {tr(what)}")
        w.setToolTip(tr("Vacío, sin tope"))
        w.editingFinished.connect(lambda w=w: w.isModified() and (w.setModified(False), done(lo.text(), hi.text())))
        g.addWidget(w)
    return both, lo, hi


def flip(text: str, tip: str, on: bool, opened: set, key: str, both: QWidget, first: QLineEdit) -> QToolButton:
    """El botón que enseña y esconde las dos casillas. `opened` recuerda cuáles están a la vista."""
    from forms_canvas import ACCENT
    from forms_panels import put
    b = QToolButton()
    b.setObjectName("fmBtn")
    b.setText(tr(text))
    b.setCheckable(True)
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(tr(tip))
    b.setStyleSheet(f"color: {ACCENT if on else T.MUTED};")
    both.setVisible(key in opened)
    both.setProperty("shut", key not in opened)
    put(b, key in opened)

    def go(on_):
        (opened.add if on_ else opened.discard)(key)
        both.setVisible(on_)
        if on_:
            first.setFocus()
    b.toggled.connect(go)
    return b


def fill(ui) -> None:
    from forms_panels import Measure, written
    v = ui.v
    ui.limits, ui.limits_open = {}, getattr(ui, "limits_open", set())      # las que tienen sus límites a la vista
    for name, p in v.part["params"].items():
        e = Measure(p.get("expr", p.get("value")), ui.reads, "", True)
        e.editingFinished.connect(lambda e=e, name=name, was=e.text(): e.text() != was and (v.set_param(name, e.text()) or e.setText(was)))
        both, lo, hi = pair(name, p, lambda a, b, name=name: v.set_limits(name, a, b))
        b = flip("Límites", "De cuánto a cuánto puede ir, para no romper la pieza. Con los dos puestos sale un deslizador", "min" in p or "max" in p, ui.limits_open, name, both, lo)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        h.addWidget(e, 1)
        h.addWidget(b)
        ui._row(name, row)
        e.setAccessibleName(name)
        ui.p_lay.addWidget(both)
        s = None
        if "value" in p and "min" in p and "max" in p:
            def look(x, name=name, e=e):
                e.setText(written(x))
                v.pull("", lambda q: D.set_param(q, name, x))

            def done(x, name=name, now=p["value"]):
                v.pull("", None, True)
                if abs(x - now) > 1e-9 and not v.set_param(name, written(x)):
                    v.pull("", None)
            s = slider(name, p["value"], p["min"], p["max"], "", look, done)
            ui.p_lay.addWidget(s)
        ui.limits[name] = {"value": e, "button": b, "lo": lo, "hi": hi, "slider": s}


def limits(v, name: str, lo: str, hi: str) -> bool:
    """Los límites escritos en las dos casillas. Uno a medias («Desde» sin «Hasta») vale."""
    try:
        two = []
        for t in (lo, hi):
            x = v.read(t) if t.strip() else None
            if isinstance(x, str):
                raise ValueError("Un límite es un número, no una cuenta")
            two.append(x)
        D.set_limits({"params": dict(v.part["params"])}, name, *two)
    except ValueError as e:
        v.ui.say(claro(e))
        return False
    v.change("Límites de una medida", lambda p: D.set_limits(p, name, *two))
    return True
