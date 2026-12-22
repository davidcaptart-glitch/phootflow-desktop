"""Unir, restar e intersecar cuerpos en FORMS: la tarjeta del panel de la derecha (la misma para lo que se está eligiendo y para una
combinación del árbol) y lo que se dice del resultado."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QVBoxLayout

import settings_link as SL
import theme as T
from forms import doc as D

tr = SL.tr
TOOLS = ("union", "subtract", "intersect")
SAY = {"union": "Los cuerpos quedan en uno solo.", "subtract": "La pieza pierde lo que ocupa la herramienta.",
       "intersect": "Queda solo lo que comparten los dos."}


def fresh() -> dict:
    return {"target": "", "tools": [], "keep": False, "pieces": False}


def pressed(m: dict, body: str) -> dict:
    """Un clic en un cuerpo: el primero es la pieza y los demás, herramientas; otro clic suelta la herramienta (la pieza, solo si aún no
    hay herramientas: en la vista previa lo unido ya es todo pieza)."""
    m = {**m, "tools": list(m["tools"])}
    if body == m["target"]:
        m["target"] = m["target"] if m["tools"] else ""
    elif body in m["tools"]:
        m["tools"].remove(body)
    elif not m["target"]:
        m["target"] = body
    else:
        m["tools"].append(body)
    return m


def swapped(m: dict) -> dict:
    return {**m, "target": m["tools"][0], "tools": [m["target"], *m["tools"][1:]]}


def threads_say(m: dict, op: str, marks: list[dict]) -> list[str]:
    """Con qué agujero se ha hecho la cuenta. `marks` = las roscas de los cuerpos antes de combinarlos."""
    mine = [x for x in marks if x["make"] == "model" and (x["body"] == m["target"] or x["body"] in m["tools"] and op != "subtract")]
    lost = sorted({x["label"] for x in marks if x["body"] in m["tools"]}) if op == "subtract" else []
    out = []
    if mine:
        out.append(tr("Calculado con el agujero simplificado: la hélice de {} se hace al final, con su mano.").format(", ".join(sorted({x["label"] for x in mine}))))
    if lost:
        out.append(tr("La rosca de la herramienta ({}) no pasa a la pieza: se resta con su agujero liso.").format(", ".join(lost)))
    return out


def fill(ui, op: str, m: dict, bodies: list[str], use, live: bool = False) -> None:
    """Pinta la tarjeta. Cada cambio llama a `use(op, combinación)`."""
    from forms_panels import button, label, num_cm3, put
    v, lay = ui.v, ui.p_lay
    lay.addWidget(label(SAY[op]))
    if len(bodies) < 2:
        lay.addWidget(label("Hacen falta dos cuerpos. Con «Empujar / tirar», elige «Cuerpo aparte» arriba; o importa uno y déjalo aparte."))
        return
    if not live:
        c = QComboBox()
        for k, t in D.COMBINE.items():
            c.addItem(tr(t), k)
        c.setCurrentIndex(c.findData(op))
        c.activated.connect(lambda _i: c.currentData() != op and use(c.currentData(), m))
        ui._row("Qué hace", c)
    c = ui.mix_target = QComboBox()
    c.addItem(tr("Tócala en el lienzo"), "")
    for k in bodies:
        c.addItem(v.op_name(k), k)
    c.setCurrentIndex(max(0, c.findData(m["target"])))
    c.activated.connect(lambda _i: use(op, {**m, "target": c.currentData(), "tools": [k for k in m["tools"] if k != c.currentData()]}))
    ui._row("Pieza", c)
    box = QFrame()
    col = QVBoxLayout(box)
    col.setContentsMargins(0, 0, 0, 0)
    ui.mix_tools = {}
    for k in bodies:
        if k == m["target"]:
            continue
        b = ui.mix_tools[k] = QCheckBox(v.op_name(k))
        put(b, k in m["tools"])
        b.clicked.connect(lambda on, k=k: use(op, {**m, "tools": [t for t in m["tools"] if t != k] + [k] * on}))
        col.addWidget(b)
    ui._row("Herramienta" if len(bodies) == 2 else "Herramientas", box)
    if m["target"] and len(m["tools"]) == 1:
        lay.addWidget(button("⇄  Cambiar pieza y herramienta", lambda: use(op, swapped(m)), "La que era herramienta pasa a ser la pieza"))
    for key, text, tip in (("keep", "Conservar la herramienta", "Sigue como otro cuerpo después de combinar"),
                           ("pieces", "Aceptar trozos sueltos", "Si el resultado se parte, se queda así")):
        b = QCheckBox(tr(text))
        b.setToolTip(tr(tip))
        put(b, m[key])
        b.clicked.connect(lambda on, key=key: use(op, {**m, key: bool(on)}))
        setattr(ui, "mix_" + key, b)
        lay.addWidget(b)
    ui.mix_say = None
    if live:
        r = v.trial
        bad = v.trial_bad()
        if r is None:
            text = "" if v.busy else "Elige la pieza y la herramienta: toca los cuerpos en el lienzo o márcalos aquí."
        elif bad:
            text = bad
        else:
            was = next(b for b in v.s.shown["bodies"] if b["id"] == m["target"])["volume"]
            now = next(b for b in r["bodies"] if b["id"] == m["target"])
            loose = f" · {now['solids']} {tr('trozos')}" if now["solids"] > 1 else ""
            text = f"{tr('Resultado')}: {num_cm3(now['volume'])} ({tr('la pieza tenía')} {num_cm3(was)}){loose}"
        if text:
            f = QFrame()
            f.setObjectName("fmWarn" if bad else "fmNote" if r is None else "fmFloat")
            ui.mix_say = label(text)
            ui.mix_say.setStyleSheet(f"color: {T.TEXT_STRONG};")
            QVBoxLayout(f).addWidget(ui.mix_say)
            lay.addWidget(f)
        if not bad and m["target"] and m["tools"]:
            for t in threads_say(m, op, (v.s.shown or {}).get("threads") or []):
                lay.addWidget(label(t))
        ui.mix_go = button(D.COMBINE[op], v.apply, "Intro", True)
        ui.mix_go.setEnabled(r is not None and not bad)
        lay.addWidget(ui.mix_go)
