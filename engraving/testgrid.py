"""Rejilla de prueba de material de ENGRAVING STUDIO (sin Qt).

PhootFlow no sabe qué potencia y velocidad necesita **tu** máquina en **tu** material: lo averiguas grabando una
rejilla. Cada fila es una potencia y cada columna una velocidad, todas con el resto igual (pasadas e intervalo);
las etiquetas dicen los valores. Después eliges la celda que ha quedado bien y esos valores pasan a la receta del
material, anotados como «de una prueba».

La rejilla es **un trabajo de grabado normal** (`.pfengrave` con su diseño de Vector): cada celda tiene un color
propio, así que es una operación propia con sus valores (`engraving.operations`), y se exporta como cualquier
otro trabajo. En el trabajo queda:

    doc["test"] = {"material": id, "kind": fill|line|cut, "powers": [...], "speeds": [...], "passes",
                   "interval_mm", "cells": {clave de operación: [fila, columna]}, "labels": clave | None,
                   "chosen": [fila, columna] | None}

Los intervalos de potencia y velocidad los escribe el usuario: no hay valores propuestos.
"""
from __future__ import annotations

import colorsys
import time

from engraving import materials as MT
from engraving import model as EM
from engraving import operations as OP
from engraving import products as PR
from textos import coma

KINDS = {"fill": "Relleno (cuadros llenos)", "line": "Línea (contornos)", "cut": "Corte (contornos que atraviesan)"}
MAX_STEPS = 12
LABEL_COLOR = "#000000"


def steps(lo: float, hi: float, n: int, integer: bool = False) -> list[float]:
    """n valores repartidos entre lo y hi, ambos incluidos."""
    n = max(1, min(MAX_STEPS, int(n)))
    if n == 1:
        vals = [float(lo)]
    else:
        vals = [lo + (hi - lo) * i / (n - 1) for i in range(n)]
    return [float(round(v)) if integer else round(v, 2) for v in vals]


def validate(spec: dict) -> list[str]:
    """Lo que falta o no vale (vacío = se puede crear)."""
    err = []
    if spec.get("kind") not in KINDS:
        err.append("Elige qué se prueba.")
    pw, sp = spec.get("powers") or [], spec.get("speeds") or []
    if not pw or any(v is None or not MT.POWER[0] < v <= MT.POWER[1] for v in pw):
        err.append("Escribe la potencia más baja y la más alta (en %, hasta 100).")
    if not sp or any(v is None or not MT.SPEED[0] <= v <= MT.SPEED[1] for v in sp):
        err.append("Escribe la velocidad más baja y la más alta (en mm/min).")
    if (spec.get("kind") == "fill" or spec.get("labels", True)) and not spec.get("interval_mm"):
        err.append("Escribe el intervalo entre líneas del relleno.")
    if len(pw) * len(sp) > 100:
        err.append("Como mucho 100 celdas.")
    return err


def colors(n: int) -> list[str]:
    """n colores distintos y vivos, ninguno negro (el negro es de las etiquetas)."""
    out, i = [], 0
    while len(out) < n:
        h = (i * 0.61803398875) % 1.0
        v = (0.95, 0.75, 0.55)[(i // 13) % 3]
        r, g, b = colorsys.hsv_to_rgb(h, 0.85, v)
        c = f"#{round(r * 255):02X}{round(g * 255):02X}{round(b * 255):02X}"
        if c not in out and c != LABEL_COLOR:
            out.append(c)
        i += 1
    return out


def layout(spec: dict) -> dict:
    """Medidas en mm: celda, separación, márgenes para las etiquetas y el tamaño total."""
    cell, gap = float(spec.get("cell_mm") or 10.0), float(spec.get("gap_mm") or 3.0)
    left = 14.0 if spec.get("labels", True) else 3.0
    top = 12.0 if spec.get("labels", True) else 3.0
    rows, cols = len(spec["powers"]), len(spec["speeds"])
    return {"cell": cell, "gap": gap, "left": left, "top": top,
            "w": round(left + cols * cell + (cols - 1) * gap + 3.0, 2),
            "h": round(top + rows * cell + (rows - 1) * gap + 3.0, 2)}


def build(spec: dict) -> tuple[list[dict], dict[str, list[int]]]:
    """Nodos de Vector de la rejilla (en unidades de Vector) y {color: [fila, columna]}."""
    import vector_model as VM
    k = EM.MM_PX
    L = layout(spec)
    rows, cols = len(spec["powers"]), len(spec["speeds"])
    cols_hex = colors(rows * cols)
    nodes, cells = [], {}
    for r in range(rows):
        for c in range(cols):
            col = cols_hex[r * cols + c]
            x = (L["left"] + c * (L["cell"] + L["gap"])) * k
            y = (L["top"] + r * (L["cell"] + L["gap"])) * k
            s = L["cell"] * k
            if spec["kind"] == "fill":
                st = VM.style(fill=col, stroke=None, stroke_w=0.0)
            else:
                st = VM.style(fill=None, stroke=col, stroke_w=0.2 * k)
            nodes.append(VM.rect(x, y, s, s, st=st,
                                 name=f"{coma(spec['powers'][r]):g} % · {coma(spec['speeds'][c]):g} mm/min"))
            cells[col] = [r, c]
    if spec.get("labels", True):
        size = 2.6 * k
        lab = VM.style(fill=LABEL_COLOR, stroke=None, stroke_w=0.0)
        nodes.append(VM.text("mm/min →", L["left"] * k, 4.0 * k, st=lab, size=size * 0.9, name="Velocidad"))
        nodes.append(VM.text("% ↓", 1.0 * k, 4.0 * k, st=lab, size=size * 0.9, name="Potencia"))
        for c, v in enumerate(spec["speeds"]):
            x = (L["left"] + c * (L["cell"] + L["gap"]) + L["cell"] / 2) * k
            nodes.append(VM.text(f"{coma(v):g}", x, (L["top"] - 2.0) * k, st=lab, size=size, align="center",
                                 name=f"{coma(v):g} mm/min"))
        for r, v in enumerate(spec["powers"]):
            y = (L["top"] + r * (L["cell"] + L["gap"]) + L["cell"] / 2 + 1.0) * k
            nodes.append(VM.text(f"{coma(v):g}", 1.0 * k, y, st=lab, size=size, name=f"{coma(v):g} %"))
    return nodes, cells


def create_job(cfg_dir: str, material: dict, spec: dict, store=None) -> dict:
    """Crea el trabajo de la prueba (pieza = la rejilla, diseño, operaciones con sus valores) y lo anota en el
    material (sin guardar la biblioteca: lo hace quien llama). → el trabajo."""
    import vector_model as VM
    from engraving import store as ES
    store = store or ES
    bad = validate(spec)
    if bad:
        raise ValueError(" ".join(bad))
    L = layout(spec)
    name = f"Prueba · {material['name']}"
    doc = EM.new_project(name[:120])
    doc["product"] = PR.normalize({"id": "prueba_material", "name": "Rejilla de prueba", "group": "Libre",
                                   "shape": "rect", "w_mm": L["w"], "h_mm": L["h"], "margin_mm": 0})
    pdir = store.project_dir(cfg_dir, doc["id"])
    EM.create_design(doc, pdir)
    vd = EM.load_design(doc)
    nodes, cells = build(spec)
    lay = next(n for n in VM.layers(vd) if not PR.is_guide(n))
    lay["name"] = "Prueba"
    lay["children"] = nodes
    EM.save_design(doc, VM.normalize(vd))
    OP.sync(doc, vd)
    src = "fill" if spec["kind"] == "fill" else "line"
    doc["test"] = {"material": material["id"], "kind": spec["kind"], "powers": list(spec["powers"]),
                   "speeds": list(spec["speeds"]), "passes": int(spec.get("passes") or 1),
                   "interval_mm": spec.get("interval_mm"), "cells": {}, "labels": None, "chosen": None}
    for col, (r, c) in cells.items():
        o = OP.by_key(doc, f"{src}:{col}")
        OP.update(doc, o["id"], kind=spec["kind"], power=spec["powers"][r], speed=spec["speeds"][c],
                  passes=doc["test"]["passes"], interval_mm=spec.get("interval_mm"), source="test",
                  name=f"{coma(spec['powers'][r]):g} % · {coma(spec['speeds'][c]):g} mm/min")
        doc["test"]["cells"][o["key"]] = [r, c]
    lab = OP.by_key(doc, f"fill:{LABEL_COLOR}")
    if lab is not None:
        # las etiquetas se graban con los valores de la celda del medio; cámbialos si hace falta
        r, c = len(spec["powers"]) // 2, len(spec["speeds"]) // 2
        OP.update(doc, lab["id"], kind="fill", power=spec["powers"][r], speed=spec["speeds"][c], passes=1,
                  interval_mm=spec.get("interval_mm"), source="test", name="Etiquetas")
        doc["test"]["labels"] = lab["key"]
    OP.sort_default(doc)
    doc["material"] = OP.snapshot(material)
    material.setdefault("tests", []).append({"id": doc["id"], "job": doc["id"], "kind": spec["kind"],
                                             "date": time.time()})
    store.save(cfg_dir, doc)
    return doc


def is_test(doc: dict) -> bool:
    return isinstance(doc.get("test"), dict) and bool(doc["test"].get("cells"))


def cell_values(doc: dict, r: int, c: int) -> dict:
    t = doc["test"]
    return {"power": t["powers"][r], "speed": t["speeds"][c], "passes": t["passes"],
            "interval_mm": t.get("interval_mm") if t["kind"] in MT.NEEDS_INTERVAL else None}


def choose(doc: dict, r: int, c: int, lib: MT.Library) -> dict:
    """La celda que ha quedado bien → receta del material para ese tipo de operación (con la prueba anotada).
    → el material guardado."""
    t = doc["test"]
    if not (0 <= r < len(t["powers"]) and 0 <= c < len(t["speeds"])):
        raise ValueError("Esa celda no está en la rejilla.")
    m = lib.get(t["material"])
    if m is None:
        raise ValueError("El material de esta prueba ya no está en tu biblioteca.")
    MT.set_recipe(m, t["kind"], dict(cell_values(doc, r, c), source="test", test=doc["id"], cell=[r, c],
                                     date=time.time()))
    t["chosen"] = [r, c]
    return lib.save(m)
