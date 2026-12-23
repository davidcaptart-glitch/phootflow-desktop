"""Exportar la figura a GLB, OBJ o STL, volviendo a leer lo escrito antes de darlo por bueno (sin Qt).

    export(model, "figura.glb")  →  {"files", "parts", "tris", "volume" (mm³, la suma de las partes), "size" (mm), "notes"}

Se escribe en una carpeta aparte, se lee y se compara con la figura: mismas partes y triángulos, mallas cerradas, mismo volumen y
mismas medidas. Solo entonces ocupa su sitio. Si algo no cuadra, `ExportError` y el archivo que hubiera sigue como estaba.

GLB (en metros, como pide el formato) y OBJ (en mm, con su .mtl y sus .png) llevan color y dibujo. STL (en mm) solo forma.
Las partes salen como cuerpos sueltos que se meten unos en otros. Los programas de impresión 3D suelen juntarlos solos, pero **no**
es una sola piel: para eso hace falta unirlas (`manifold3d`, por decidir).
"""
from __future__ import annotations

import os
import re
import struct
import tempfile

import numpy as np

from forms import export as FE
from render3d import glb as GLB
from render3d import model_import as MI
from render3d import scene_glb as SG

from . import mesh as M
from .doc import Model
from .scene import scene

FORMATS = {".glb": "GLB", ".obj": "OBJ", ".stl": "STL"}
TOL = 1e-4                       # diferencia de volumen y de medidas que se admite, relativa


class ExportError(ValueError):
    pass


def _weld(pieces: list[tuple]) -> tuple[np.ndarray, np.ndarray]:
    """Las piezas de un objeto con sus puntos comunes otra vez unidos: solo los idénticos."""
    pos, tri, n = [], [], 0
    for p, t in pieces:
        pos.append(np.asarray(p, np.float32))
        tri.append(np.asarray(t) + n)
        n += len(p)
    u, inv = np.unique(np.concatenate(pos), axis=0, return_inverse=True)
    return u.astype(float), inv.reshape(-1)[np.concatenate(tri)]


def _objects(sc: dict) -> list[tuple]:
    return [(n["name"], *_weld([(p["pos"], p["tri"]) for p in sc["meshes"][n["mesh"]]["prims"]]))
            for n in sc["nodes"] if n["mesh"]]


def _whole(t: np.ndarray) -> bool:
    """Sin agujeros: cada lado, tantas veces en un sentido como en el otro. Más de una si dos zonas se tocan justo ahí, que al unir
    los puntos por su sitio quedan como la misma."""
    e = np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]).astype(np.int64)
    n = int(t.max()) + 1
    return bool(np.array_equal(np.sort(e[:, 0] * n + e[:, 1]), np.sort(e[:, 1] * n + e[:, 0])))


def _same(want: list[tuple], got: list[tuple], names: bool = True) -> None:
    if len(want) != len(got):
        raise ExportError(f"Al leer el archivo salen {len(got)} partes y son {len(want)}")
    for (name, p, t), (other, q, s) in zip(want, got):
        if names and name != other:
            raise ExportError(f"«{name}» sale con otro nombre: «{other}»")
        size = float(np.ptp(p, axis=0).max())
        if len(t) != len(s) or not _whole(s):
            raise ExportError(f"«{name}» no se lee entera")
        if abs(M.volume(p, t) - M.volume(q, s)) > TOL * abs(M.volume(p, t)):
            raise ExportError(f"«{name}» sale con otro volumen")
        if max(np.abs(p.min(axis=0) - q.min(axis=0)).max(), np.abs(p.max(axis=0) - q.max(axis=0)).max()) > TOL * size:
            raise ExportError(f"«{name}» sale con otras medidas")


def _unique(sc: dict) -> None:
    """Nombres distintos: en un OBJ, dos partes con el mismo nombre se leerían como una."""
    seen = set()
    for n in sc["nodes"]:
        base = " ".join(n["name"].split()) or "Parte"
        name, k = base, 2
        while name in seen:
            name, k = f"{base} ({k})", k + 1
        seen.add(name)
        n["name"] = name


# ------------------------------------------------------------------ OBJ
def _safe(folder: str, stem: str) -> str:
    """El nombre del .mtl y los .png. Solo pisa los que dejó aquí este mismo OBJ, nunca otros que se llamen igual."""
    base = re.sub(r"[^A-Za-z0-9-]+", "_", stem).strip("_") or "figura"
    try:
        with open(os.path.join(folder, stem + ".obj"), encoding="utf-8", errors="replace") as f:
            head = f.read(4096)
        own = head.startswith("# PhootFlow") and (m := re.search(r"^mtllib (\S+)\.mtl$", head, re.M))
        if own and re.fullmatch(re.escape(base) + r"(-\d+)?", m.group(1)):
            return m.group(1)
    except OSError:
        pass
    there, name, k = [f.lower() for f in os.listdir(folder)], base, 2
    while any(f == name.lower() + ".mtl" or re.fullmatch(re.escape(name.lower()) + r"_\d+\.png", f) for f in there):
        name, k = f"{base}-{k}", k + 1
    return name


def _write_obj(folder: str, stem: str, safe: str, sc: dict) -> list[str]:
    files, mtl, tex = [stem + ".obj", safe + ".mtl"], ["# PhootFlow"], {}
    for i, (tid, t) in enumerate(sc["textures"].items(), 1):
        tex[tid] = f"{safe}_{i}.png"
        files.append(tex[tid])
        with open(os.path.join(folder, tex[tid]), "wb") as f:
            f.write(t["data"])
    mats = {mid: f"m{i}" for i, mid in enumerate(sc["materials"], 1)}
    for mid, m in sc["materials"].items():
        c = [int(m["color"][k:k + 2], 16) / 255 for k in (1, 3, 5)]
        mtl += [f"\nnewmtl {mats[mid]}", "Kd " + " ".join(f"{x:.6f}" for x in c), f"Pr {m['roughness']:g}", f"Pm {m['metallic']:g}", "d 1"]
        if "base" in m["maps"]:
            mtl.append("map_Kd " + tex[m["maps"]["base"]])
    with open(os.path.join(folder, files[1]), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(mtl) + "\n")
    n = 1
    with open(os.path.join(folder, files[0]), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# PhootFlow · medidas en mm\nmtllib {files[1]}\n")
        for node in sc["nodes"]:
            f.write(f"o {node['name']}\n")
            for p in sc["meshes"][node["mesh"]]["prims"]:
                for tag, a in (("v", p["pos"].astype(np.float32)), ("vt", p["uv"] * [1, -1] + [0, 1]), ("vn", p["nrm"])):
                    fmt = tag + " %.9g" * a.shape[1]
                    f.write("\n".join(fmt % tuple(r) for r in a.tolist()) + "\n")
                f.write(f"usemtl {mats[p['mat']]}\n")
                f.write("\n".join("f %d/%d/%d %d/%d/%d %d/%d/%d" % (a, a, a, b, b, b, c, c, c) for a, b, c in (p["tri"] + n).tolist()) + "\n")
                n += len(p["pos"])
    return files


def _colors(sc: dict) -> list[tuple]:
    """Por objeto, sus colores y sus texturas."""
    return [sorted((sc["materials"][p["mat"]]["color"], sc["textures"][t]["data"] if (t := sc["materials"][p["mat"]]["maps"].get("base")) else b"")
                   for p in sc["meshes"][n["mesh"]]["prims"]) for n in sc["nodes"] if n["mesh"]]


# ------------------------------------------------------------------ todos
def export(model: Model, path: str, parts=None) -> dict:
    """Las partes visibles (o las de `parts`) a un archivo; el formato, por la extensión."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in FORMATS:
        raise ExportError("SCULPT exporta a GLB, OBJ y STL")
    sc = scene(model, parts)
    if not sc["nodes"]:
        raise ExportError("No hay ninguna parte a la vista que exportar")
    _unique(sc)
    want, path = _objects(sc), os.path.abspath(path)
    folder, stem = os.path.dirname(path), os.path.splitext(os.path.basename(path))[0]
    notes = []
    if len(want) > 1 and ext == ".stl":
        notes.append(f"Son {len(want)} cuerpos sueltos que se meten unos en otros, no una sola piel.")
    cut = [name for name, p, t in want if len(M.self_cuts(p, t))]
    if cut:
        notes.append("Se atraviesan a sí mismas: " + ", ".join(f"«{c}»" for c in cut) + ". Suaviza esa zona antes de imprimirla.")
    try:
        with tempfile.TemporaryDirectory(prefix=".sculpt-", dir=folder) as tmp:
            out = os.path.join(tmp, stem + ext)
            files = [stem + ext]
            if ext == ".glb":
                SG.export(out, sc, model.doc["name"])
                back, skipped = SG.load(out)
            elif ext == ".obj":
                files = _write_obj(tmp, stem, _safe(folder, stem), sc)
                back, skipped = MI.load_obj(out)
            else:
                pos = np.concatenate([p for _n, p, _t in want])
                at = np.cumsum([0] + [len(p) for _n, p, _t in want])
                tri = np.concatenate([t + a for (_n, _p, t), a in zip(want, at)])
                FE.write_stl(out, pos, tri)
                q, s = FE.read_stl(out)
                # cada parte, con sus propios triángulos: van en el mismo orden
                got, k = [], 0
                for name, _p, t in want:
                    mine = s[k:k + len(t)]
                    ids, inv = np.unique(mine, return_inverse=True)
                    got.append((name, q[ids], inv.reshape(-1, 3)))
                    k += len(t)
                if k != len(s):
                    raise ExportError("El STL no se lee entero")
                back, skipped = None, []
            if skipped:
                raise ExportError("Al leer lo escrito: " + "; ".join(skipped))
            _same(want, got if back is None else _objects(back), back is not None)
            if back is not None and _colors(sc) != _colors(back):
                raise ExportError("Los colores o los dibujos no se leen igual")
            for f in files[1:] + files[:1]:               # el principal, el último
                os.replace(os.path.join(tmp, f), os.path.join(folder, f))
    except (OSError, struct.error, ValueError, FE.ExportError, MI.ImportError3D, GLB.GlbError) as e:
        if isinstance(e, ExportError):
            raise
        raise ExportError(f"No se ha podido exportar ({e})") from None
    pts = np.concatenate([p for _n, p, _t in want])
    return {"files": [os.path.join(folder, f) for f in files], "parts": len(want), "tris": sum(len(t) for _n, _p, t in want),
            "volume": sum(M.volume(p, t) for _n, p, t in want), "size": np.ptp(pts, axis=0).tolist(), "notes": notes}
