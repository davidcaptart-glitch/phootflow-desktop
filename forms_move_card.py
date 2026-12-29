"""Mover y girar un cuerpo en FORMS: la tarjeta del panel de la derecha mientras se elige cuánto. La pieza no cambia hasta «Mover» o
«Girar»; hasta entonces el lienzo solo lo enseña en su sitio nuevo."""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLineEdit, QVBoxLayout

import settings_link as SL
import theme as T
from forms import doc as D
from forms import params as PA
from forms import place as PL
from textos import claro

tr = SL.tr
TOOLS = ("move", "rotate")
AXES = ("X", "Y", "Z")
SAY = {"move": "Tira de una flecha o escribe cuánto. Con el imán se pega a los lados de los otros cuerpos.",
       "rotate": "Tira de un aro o escribe los grados. Con el imán, de 15 en 15."}


def fresh(body: str = "") -> dict:
    return {"body": body, "by": [0.0, 0.0, 0.0], "turns": [], "center": "body"}


def step(tool: str, m: dict, center) -> dict:
    """El paso que quedaría en la receta. `center` = el centro del cuerpo antes de girarlo."""
    if tool == "move":
        return {"type": tool, "body": m["body"], "by": list(m["by"])}
    return {"type": tool, "body": m["body"], "about": [0.0, 0.0, 0.0] if m["center"] == "origin" else [round(float(c), 6) for c in center],
            "turns": [dict(t) for t in m["turns"]]}


def still(m: dict) -> bool:
    """¿Aún no se ha pedido nada?"""
    return m["by"] == [0.0, 0.0, 0.0] and not m["turns"]


def matrix(tool: str, m: dict, center, vals: dict) -> list | None:
    """Dónde queda (3 × 4), o None si no se mueve o lo escrito no vale."""
    try:
        return PL.matrix(step(tool, m, center), vals)
    except ValueError:
        return None


def why(tool: str, m: dict, center, vals: dict) -> str:
    if not m["body"]:
        return "Toca el cuerpo en el lienzo o elígelo aquí."
    try:
        PL.matrix(step(tool, m, center), vals)
    except ValueError as e:
        return str(e)
    return ""


def moved(m: dict, axes: list[int], amount, vals: dict) -> dict:
    """Lo de antes más lo que se ha arrastrado, solo en los ejes que se han tocado."""
    m = {**m, "by": list(m["by"])}
    for i in axes:
        m["by"][i] = round(PA.number(m["by"][i], vals) + float(amount[i]), 9) + 0.0
    return m


def turned(m: dict, axis: int, deg: float, vals: dict) -> dict:
    """Un giro más. Si el último era del mismo eje, se suman."""
    ts = [dict(t) for t in m["turns"]]
    if ts and ts[-1]["axis"] == AXES[axis]:
        deg += PA.number(ts.pop()["angle"], vals)
    deg = round((deg + 180) % 360 - 180, 6)
    deg = 180.0 if deg == -180 else deg
    return {**m, "turns": ts + ([{"axis": AXES[axis], "angle": deg}] if deg else [])}


def _entry(ui, value, unit: str, name: str, done) -> QLineEdit:
    from forms_panels import Measure
    e = Measure(value, ui.reads, unit)
    e.setAccessibleName(tr(name))
    e.setToolTip(tr("Un número o una cuenta con tus parámetros") + f" ({unit})")
    was = e.text()

    def end():
        if e.text().strip() == was:
            return
        try:
            v = ui.v.read(e.text() or "0")
        except ValueError as err:
            ui.v.ui.say(claro(err))
            e.setText(was)
            return
        done(v)
    e.editingFinished.connect(end)
    return e


def fill(ui, tool: str, m: dict, bodies: list[str]) -> None:
    from forms_panels import button, label
    v, lay = ui.v, ui.p_lay
    lay.addWidget(label(SAY[tool]))
    if not bodies:
        lay.addWidget(label("Aún no hay ningún cuerpo: dibuja algo y empújalo, o importa uno."))
        return
    c = ui.mv_body = QComboBox()
    if not m["body"]:
        c.addItem(tr("Tócalo en el lienzo"), "")
    for k in bodies:
        c.addItem(v.op_name(k), k)
    c.setCurrentIndex(max(0, c.findData(m["body"])))
    c.activated.connect(lambda _i: v.use_move(fresh(c.currentData())))
    ui._row("Cuerpo", c)
    ui.mv_f, ui.mv_go, ui.mv_say = [], None, None
    if not m["body"]:
        return
    if tool == "move":
        for i, a in enumerate(AXES):
            def put(x, i=i):
                v.use_move({**m, "by": [x if k == i else o for k, o in enumerate(m["by"])]})
            e = _entry(ui, m["by"][i], "mm", f"Distancia en {a}", put)
            ui.mv_f.append(e)
            ui._row(f"En {a} · mm", e)
    else:
        o = ui.mv_center = QComboBox()
        for k, t in (("body", "Su centro"), ("origin", "El origen de la pieza")):
            o.addItem(tr(t), k)
        o.setCurrentIndex(o.findData(m["center"]))
        o.activated.connect(lambda _i: v.use_move({**m, "center": o.currentData()}))
        ui._row("Alrededor de", o)
        rows = m["turns"] or [{"axis": "Z", "angle": 0.0}]
        for i, t in enumerate(rows):
            turn_row(ui, i, t, lambda i, new, rows=rows: v.use_move({**m, "turns": [new if k == i else r for k, r in enumerate(rows) if k != i or new]}))
        if m["turns"]:
            lay.addWidget(button("＋  Otro giro", lambda: v.use_move({**m, "turns": m["turns"] + [{"axis": "X", "angle": 90.0}]}),
                                 "Después de los de arriba, alrededor del mismo punto"))
    bad = "" if still(m) else v.move_bad()
    if bad:
        f = QFrame()
        f.setObjectName("fmWarn")
        ui.mv_say = label(bad)
        ui.mv_say.setStyleSheet(f"color: {T.TEXT_STRONG};")
        QVBoxLayout(f).addWidget(ui.mv_say)
        lay.addWidget(f)
    if not still(m):
        lay.addWidget(button("Volver a su sitio", lambda: v.use_move(fresh(m["body"])), "Esc"))
    ui.mv_go = button(D.NAMES[tool], v.apply, "Intro", True)
    ui.mv_go.setEnabled(not still(m) and not bad)
    lay.addWidget(ui.mv_go)


def turn_row(ui, i: int, t: dict, use) -> None:
    """Un giro: su eje, sus grados y quitarlo. `use(i, giro | None)`."""
    from PySide6.QtWidgets import QWidget

    from forms_panels import button
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    a = QComboBox()
    for k in AXES:
        a.addItem(tr("Eje") + f" {k}", k)
    a.setCurrentIndex(a.findData(t["axis"]))
    a.setAccessibleName(tr("Eje del giro"))
    a.activated.connect(lambda _i: a.currentData() != t["axis"] and use(i, {**t, "axis": a.currentData()}))
    e = _entry(ui, t["angle"], "°", "Grados", lambda x: use(i, {**t, "axis": a.currentData(), "angle": x}))
    if not hasattr(ui, "mv_f") or i == 0:
        ui.mv_f = []
    ui.mv_f.append(e)
    x = button("×", lambda: use(i, None), "Quitar este giro")
    x.setFixedWidth(30)
    x.setStyleSheet("padding: 0;")
    for w, k in ((a, 3), (e, 3), (x, 0)):
        h.addWidget(w, k)
    ui._row(f"Giro {i + 1} · °", box)
