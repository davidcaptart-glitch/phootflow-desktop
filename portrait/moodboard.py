"""El moodboard de PORTRAIT STUDIO sobre el motor común de referencias (`references/`, R-6), sin Qt.

Cada proyecto tiene su tablero en `<proyecto>/.phootflow/referencias/` (la carpeta del proyecto en
`%APPDATA%\\PhootFlow\\portrait\\proyectos\\<id>`), con el nombre del proyecto: así sale en el panel de Referencias,
en «De otros proyectos…» y en LIBRARY › Mis referencias.

`sync(doc, cfg)` pasa al tablero, **enlazadas** (nunca se copian ni se tocan), las imágenes de `doc["references"]`
que aún no estén, con su nota si la ficha no tiene. No se pierde nada: `doc["references"]` sigue igual (es lo que
usan la planificación y el panel de Portrait) y lo que no es imagen (diseños, documentos) o ya no está en el disco
se queda solo ahí y se cuenta. Se puede llamar las veces que haga falta.
"""
from __future__ import annotations

import os

import portrait.model as PM
from portrait import store as PS
from references import model as RM


def project_dir(cfg_dir: str, doc: dict) -> str:
    return PS.STORE.project_dir(cfg_dir, doc["id"])


def board(cfg_dir: str, doc: dict) -> RM.Board:
    b = RM.Board.open(project_dir(cfg_dir, doc), cfg_dir)
    if doc.get("name") and b.data.get("name") != doc["name"]:
        b.data["name"] = doc["name"]
    return b


def sync(doc: dict, cfg_dir: str) -> dict:
    """{linked, already, other, missing}: nuevas en el tablero, que ya estaban, que no son imagen, que faltan."""
    st = {"linked": 0, "already": 0, "other": 0, "missing": 0}
    if not doc.get("references"):
        return st
    b = board(cfg_dir, doc)
    before = {i["id"] for i in b.items}
    for r in doc["references"]:
        path = PM.reference_path(doc, r)
        if not os.path.isfile(path):
            st["missing"] += 1
            continue
        try:
            it = b.add_file(path)
        except RM.RefError:
            st["other"] += 1
            continue
        if it["id"] in before:
            st["already"] += 1
        else:
            st["linked"] += 1
            before.add(it["id"])
        if r.get("note") and not it.get("notes"):
            b.update(it["id"], notes=r["note"])
    b.save()
    return st
