"""Llevar lo abierto en FORMS (una pieza o un ensamblaje) a RENDER y a SCULPT, con sus materiales puestos (D-293)."""
from __future__ import annotations

import copy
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


def _stub(doc: dict, v, fid: str) -> dict:
    """La misma pieza, con solo lo de al lado del corte: el encaje entero y 5 mm más."""
    from forms import doc as D
    from forms import params as PA
    d = copy.deepcopy(doc)
    part = D.first(d)
    f, home = D.get(part, fid), v.split_home(D.get(part, fid))
    if isinstance(f["plane"], dict) and "face" in f["plane"]:
        raise ValueError("Ese corte va por una cara de la pieza: para el trozo de prueba, parte por una medida o por un plano auxiliar")
    p, vals = ((v.s.result or {}).get("pegs") or {})[fid], D.values(part, d["params"])
    at, far = PA.number(f.get("offset") or 0, vals), p["depth"] + p["gap"] + 5
    if isinstance(f["plane"], str):
        n = np.array({"YZ": (1, 0, 0), "XZ": (0, -1, 0), "XY": (0, 0, 1)}[f["plane"]], float)
        base = np.zeros(3)
    else:
        g = v.s.result["helpers"][f["plane"]["helper"]]
        n, base = np.array(g["n"], float), np.array(g["c"], float)
    for body, off, keep, way in ((fid, at + far, "back", 1), (home, at - far, "front", -1)):
        box = v.body_box(body)
        t = [way * float((np.array([box[i][0], box[j][1], box[k][2]]) - base) @ n - off) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
        if max(t) > 0.05:                                     # si es más corto, va entero
            D.add(part, "split", plane=copy.deepcopy(f["plane"]), offset=off, keep=keep, body=body, pieces=True)
    d["name"] = "Prueba del encaje"
    return d


def to_print(v, path: str, fid: str = "", test: bool = False) -> bool:
    """A un trabajo nuevo de IMPRESIÓN 3D, cada cuerpo por su lado. Las piezas van enlazadas; el trozo de prueba es una copia."""
    if not _there(v, "IMPRESIÓN 3D"):
        return False

    def go(add, name):
        if not v.shell.open_in("ws:print3d", None, "forms", True):
            return False
        pv = v.shell._ws_views()["ws:print3d"]
        pv.new_project(name)
        add(pv)
        return True
    if not test:
        d = _doc(v)
        return go(lambda pv: pv.add_linked({"kind": "part", "path": path, "project": d["id"], "item": d["id"], "name": d["name"], "project_name": "FORMS"}), d["name"])
    return print_copy(v, _stub(_doc(v), v, fid), "test:" + path, os.path.dirname(path), "el trozo de prueba")


def print_copy(v, d: dict, key: str, folder: str, what: str) -> bool:
    """El documento `d` (algo solo para probar), a un trabajo nuevo de IMPRESIÓN 3D. No queda enlazado a la pieza."""
    from render3d.link import FORM_MESH
    if not _there(v, "IMPRESIÓN 3D"):
        return False

    def end(got, err):
        if err is not None:
            if getattr(err, "code", "") != "cancelled":
                v._warn(tr("No se ha podido preparar:") + " " + claro(err))
            return
        from print3d import piece as P
        if v.shell.open_in("ws:print3d", None, "forms", True):
            pv = v.shell._ws_views()["ws:print3d"]
            pv.new_project(d["name"])
            pv._bring(key, lambda: P.from_scene(got[0], d["name"]), {"module": "FORMS"}, d["name"], "")
    return v.work(lambda: LK.scene(v.cfg, d, v.engine, folder, FORM_MESH), end, f"Preparando {what}…")


def _doc(v) -> dict:
    return v.s.doc if hasattr(v, "s") else v.doc
