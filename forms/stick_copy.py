"""Traer otro diseño para añadirlo a la pieza (sin Qt): una figura de SCULPT, una pieza de FORMS o un archivo, copiados como un solo cuerpo.

    got = from_sculpt(engine, cfg, id, carpeta)  |  from_forms(…)  |  from_file(engine, ruta, carpeta)
        → {"shape": "own", "file": "cuerpos/<huella>.brep", "name", "source": {"kind", "path"}, "notes": [lo que ha cambiado al traerlo], "size": [mm]}

Lo de fuera nunca se toca: se copia, y la copia ya no depende de él. Una malla se queda en `TRIS` triángulos como mucho: con más, unirla a la pieza tarda demasiado.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile

import numpy as np

from . import doc as D
from . import importer as IM

TRIS = 2500
CLEAN = 24_000                                # con cuántos se rehace entera una figura de varias partes
MESHES = (".stl", ".obj", ".3mf", ".glb", ".ply")
EXTS = (".step", ".stp", *MESHES)
SECONDS = 180


def masks() -> str:
    return "Diseño 3D (" + " ".join("*" + e for e in EXTS) + ")"


def _put(r: dict, folder: str) -> str:
    return IM._keep(r, {"file": r["file"], "sha256": r["sha256"]}, folder)


def _size(r: dict) -> list[float]:
    return [b - a for a, b in zip(*r["bbox"])]


def from_mesh(engine, parts: list[tuple], folder: str, name: str, source: dict, progress=None, cancel=None) -> dict:
    """`parts` = [(puntos, triángulos)] cerradas, en mm y con Z hacia arriba."""
    from sculpt import mesh as SM
    from sculpt import remesh as RM

    from . import export as X
    parts = [X.weld(p, t) for p, t in parts]
    pos, tri, n = [], [], 0
    for p, t in parts:
        pos.append(p)
        tri.append(np.asarray(t) + n)
        n += len(p)
    p, t = np.concatenate(pos), np.concatenate(tri).astype(np.int64)
    had, notes = len(t), []
    m = _bare(p, t)
    small = float(np.ptp(p, axis=0).max())
    if not small > 0:
        raise ValueError("Ese diseño no tiene nada que se vea")
    if len(parts) > 1 or SM.components(t, len(p))[0] > 1 or not SM.closed(t) or (had <= 60_000 and len(SM.self_cuts(p, t))):
        m, _far = RM.remesh(m, CLEAN)                          # una sola piel, cerrada
        if SM.components(m["tri"], len(m["pos"]))[0] > 1:
            raise ValueError("Ese diseño son varias piezas sueltas: une sus partes antes, o trae una sola")
        notes.append("Sus partes se han unido en una sola")
    if len(m["tri"]) > TRIS:
        m = RM.reduce(m, TRIS)
    if had > TRIS * 1.2:
        notes.append(f"Se ha simplificado a {len(m['tri']):,} caras: de cerca se nota un poco menos fina que la suya".replace(",", "."))
    d = tempfile.mkdtemp(prefix="pf_copia_")
    try:
        path = os.path.join(d, "malla.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"pos": np.asarray(m["pos"], float).tolist(), "tri": np.asarray(m["tri"]).tolist()}, f)
        r = engine.call("solidify", {"path": path}, SECONDS, progress, cancel)
        return {"shape": "own", "file": _put(r, folder), "name": name, "source": source, "notes": notes, "size": _size(r)}
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _bare(p, t) -> dict:
    return {"pos": p, "rest": p.copy(), "tri": t, "side": np.zeros(len(t), np.uint8), "mask": np.zeros(len(p))}


def _stood(p) -> np.ndarray:
    """De Y arriba (`sculpt.bring`) a Z arriba, que es lo que sale del metal: un archivo queda de pie sobre la joya. Una figura de SCULPT, mirando hacia fuera."""
    p = np.asarray(p, float)
    return np.column_stack([p[:, 0], -p[:, 2], p[:, 1]])


def from_sculpt(engine, cfg: str, pid: str, folder: str, progress=None, cancel=None) -> dict:
    from sculpt import store as SST
    m, _said = SST.open(cfg, pid)
    parts = [m.mesh(p["id"]) for p in m.doc["parts"] if p["visible"]]
    if not parts:
        raise ValueError("Esa figura está vacía")
    return from_mesh(engine, [(x["pos"], x["tri"]) for x in parts], folder, m.doc["name"], {"kind": "sculpt", "path": SST.STORE.path_of(cfg, pid)}, progress, cancel)


def from_forms(engine, cfg: str, pid: str, folder: str, progress=None, cancel=None) -> dict:
    from . import store as FST
    d, path = FST.STORE.load(cfg, pid), FST.STORE.path_of(cfg, pid)
    part = D.first(d)
    if not D.has_body(part):
        raise ValueError("Esa pieza está vacía")
    r = engine.call("solid_of", {"steps": D.plan(part, common=d["params"], files=os.path.dirname(path))["steps"]}, SECONDS, progress, cancel)
    return {"shape": "own", "file": _put(r, folder), "name": d["name"], "source": {"kind": "forms", "path": path}, "notes": [], "size": _size(r)}


def from_file(engine, path: str, folder: str, units: str | None = None, progress=None, cancel=None) -> dict:
    """`Units` (con sus medidas) si el archivo no dice en qué está; el tamaño se elige después, así que aquí casi nunca hace falta."""
    ext, name = os.path.splitext(path)[1].lower(), os.path.splitext(os.path.basename(path))[0]
    src = {"kind": "file", "path": os.path.abspath(path)}
    if ext in MESHES:
        from sculpt import bring as SB
        info = SB.read(path)
        got = SB.objects(info, (units or info["suggest"]) if info["ask"] else None)
        out = from_mesh(engine, [(_stood(x["mesh"]["pos"]), x["mesh"]["tri"]) for x in got["layers"]], folder, name, src, progress, cancel)
        return {**out, "notes": got["notes"] + out["notes"]}
    if ext not in EXTS:
        raise ValueError(f"Los archivos {ext or 'sin extensión'} no se pueden traer aquí: vale STEP, STL, OBJ, 3MF o GLB")
    r = IM.look(engine, path, progress, cancel)
    good = [b for b in r["bodies"] if b["valid"]]
    if not good:
        raise ValueError("Ese archivo no trae ningún sólido que se pueda unir")
    b = good[0]
    return {"shape": "own", "file": IM._keep(r, b, folder), "name": name, "source": src, "size": IM.size(b),
            "notes": [f"El archivo trae {len(good)} piezas: se ha traído la más grande"] if len(good) > 1 else []}


def copy_bodies(part_or_extras, old: str, new: str) -> None:
    """Las copias de las operaciones `stick`, de una carpeta a otra (el nombre es su huella: si ya está, no se toca)."""
    for f in part_or_extras["features"] if isinstance(part_or_extras, dict) else part_or_extras:
        if f.get("type") == "stick" and f.get("file"):
            a, b = (os.path.join(x, *f["file"].split("/")) for x in (old, new))
            if os.path.isfile(a) and not os.path.isfile(b):
                os.makedirs(os.path.dirname(b), exist_ok=True)
                shutil.copyfile(a, b + ".part")
                os.replace(b + ".part", b)
