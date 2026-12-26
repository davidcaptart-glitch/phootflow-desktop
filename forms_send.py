"""Llevar lo abierto en FORMS (una pieza o un ensamblaje) a RENDER y a SCULPT, con sus materiales puestos (D-293)."""
from __future__ import annotations

import math
import os
import shutil

import numpy as np

from forms import look as LK
from settings_link import tr
from textos import claro

SCULPT_MESH = {"deflection": 0.05, "angle": 8.0}
TRIS = 60_000                                   # para toda la figura, más o menos
FOLDER = "a_sculpt"                            # dentro de la pieza: la última que se llevó


def even(sc: dict, target: int = TRIS) -> None:
    """Reparte la malla para poder esculpirla: parte por la mitad las aristas largas, sin mover la superficie ni abrir juntas (la misma arista se parte
    igual en las dos caras que la comparten, porque solo depende de su largo)."""
    from render3d import scene as SC
    from sculpt.remesh import split_long
    used = {}
    for n in sc["nodes"]:
        used[n["mesh"]] = used.get(n["mesh"], 0) + 1
    prims = [(q, used.get(i, 0)) for i, m in sc["meshes"].items() for q in m["prims"]]
    area = 0.0
    for q, k in prims:
        a, b, c = (q["pos"][q["tri"][:, j]] for j in range(3))
        area += k * float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()) / 2
    most = math.sqrt(area / target * 4 / math.sqrt(3)) * 1.4
    for q, _k in prims:
        pos, tri = np.asarray(q["pos"], float), np.asarray(q["tri"], np.int64)
        pos, tri = split_long(pos, tri, lambda p, u: np.linalg.norm(p[u[:, 0]] - p[u[:, 1]], axis=1) > most)
        q.update(SC.prim(pos, tri, mat=q["mat"]))


def _there(v, name: str) -> bool:
    if v.shell is None or not hasattr(v.shell, "open_in"):
        v.ui.say(name + tr(" se abre desde la ventana de PhootFlow"))
        return False
    return True


def to_render(v, path: str) -> bool:
    """Enlazado: si cambia aquí, allí avisa. Con vuelta aquí. Si la escena ya lo tiene, se pone al día."""
    if not _there(v, "RENDER") or not v.shell.open_in("render", None, "forms", True):
        return False
    rv, item = v.shell.render, _doc(v)["id"]
    mid = next((m for m, x in rv.doc["models"].items() if (s := x.get("source") or {}).get("linked") and s.get("kind") == "part" and s.get("item") == item), None)
    if mid is None:
        return rv.bring_item("part", path, item)
    rv.compare_got.pop(mid, None)                             # lo que hubiera leído es de antes
    rv.update_model(mid)
    return True


def to_sculpt(v) -> bool:
    """Una copia, cada cuerpo una parte de una figura nueva y con el color de su material. Sin enlace: lo esculpido ya no vuelve a ser una receta."""
    if not _there(v, "SCULPT"):
        return False
    d = _doc(v)
    folder = os.path.dirname(v.path())
    out = os.path.join(folder, FOLDER, "".join(c if c not in '<>:"/\\|?*' and ord(c) > 31 else " " for c in d["name"]).strip(" .")[:80] or "Pieza")

    def make():
        sc, notes = LK.scene(v.cfg, d, v.engine, folder, SCULPT_MESH, flat=True)
        even(sc)
        from render3d import scene_glb
        data = scene_glb.glb_bytes(sc, d["name"])
        shutil.rmtree(os.path.dirname(out), ignore_errors=True)
        os.makedirs(os.path.dirname(out))
        with open(out + ".glb", "wb") as f:
            f.write(data)
        return notes

    def end(notes, err):
        if err is not None:
            if getattr(err, "code", "") != "cancelled":
                v._warn(tr("No se ha podido llevar a SCULPT: ") + claro(err))
            return
        if v.shell.open_in("sculpt", None, "forms", True):
            v.shell.sculpt.add_model(out + ".glb", fresh=True)
        if notes:
            v.ui.say(". ".join(notes[:3]))
    return v.work(make, end, "Preparándola para SCULPT…")


def _doc(v) -> dict:
    return v.s.doc if hasattr(v, "s") else v.doc
