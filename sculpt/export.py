"""Exportar la figura a GLB, OBJ, 3MF o STL, volviendo a leer lo escrito antes de darlo por bueno (sin Qt).

    export(model, "figura.glb")  →  {"files", "parts", "tris", "volume" (mm³, la suma de las partes), "size" (mm), "notes"}

Se escribe en una carpeta aparte, se lee y se compara con la figura: mismas partes y triángulos, mallas cerradas, mismo volumen y
mismas medidas. Solo entonces ocupa su sitio. Si algo no cuadra, `ExportError` y el archivo que hubiera sigue como estaba.

GLB (en metros, como pide el formato) y OBJ (en mm, con su .mtl y sus .png) llevan color y dibujo; lo pintado va en su textura (`atlas`). 3MF (en
mm y de pie sobre Z, para imprimir) lleva el color en cada esquina, que es lo que leen los programas de impresión. STL (en mm) solo forma.
Las partes salen como cuerpos sueltos que se meten unos en otros. Los programas de impresión 3D suelen juntarlos solos, pero **no**
es una sola piel: para eso hace falta unirlas (`manifold3d`, por decidir).
"""
from __future__ import annotations

import os
import re
import struct
import tempfile
import xml.etree.ElementTree as ET
import zipfile

import numpy as np

from forms import export as FE
from render3d import glb as GLB
from render3d import model_import as MI
from render3d import scene_glb as SG

from . import atlas as A
from . import mesh as M
from .doc import Model
from .scene import scene

FORMATS = {".glb": "GLB", ".obj": "OBJ", ".stl": "STL", ".3mf": "3MF"}
MAT = "http://schemas.microsoft.com/3dmanufacturing/material/2015/02"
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


def _whole_parts(model: Model, sc: dict) -> list[tuple]:
    """Las partes de la escena con la malla tal cual (sin repetir los puntos de las costuras), de pie sobre Z."""
    return [(n["name"], _up(model.mesh(n["id"])["pos"]), model.mesh(n["id"])["tri"]) for n in sc["nodes"]]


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


# ------------------------------------------------------------------ 3MF
def _corner_colors(model: Model, pid: str) -> np.ndarray:
    """El color que se ve en cada esquina de cada triángulo (n, 3, 3), en 0..255."""
    m = model.mesh(pid)
    f, out = np.arange(len(m["tri"])), []
    for k in range(3):
        rgb = A.base_at(model, pid, f, np.tile(np.eye(3)[k], (len(f), 1)))
        if m.get("col") is not None:
            c = m["col"][m["tri"][:, k]]
            rgb = rgb * (1 - c[:, 3:]) + c[:, :3] * c[:, 3:]
        out.append(rgb)
    return np.clip(np.round(np.stack(out, axis=1) * 255), 0, 255).astype(np.uint8)


def _up(p: np.ndarray) -> np.ndarray:
    """De pie sobre Z, como pide el 3MF."""
    return np.column_stack([p[:, 0], -p[:, 2], p[:, 1]])


def _write_3mf(path: str, title: str, parts: list[tuple]) -> None:
    """`parts`: (nombre, puntos, triángulos, colores de las esquinas)."""
    from xml.sax.saxutils import escape, quoteattr
    res, items = [], []
    for i, (name, p, t, rgb) in enumerate(parts):
        u, inv = np.unique(rgb.reshape(-1, 3), axis=0, return_inverse=True)
        cols = "".join('<m:color color="#%02X%02X%02XFF"/>' % tuple(c) for c in u.tolist())
        vs = "".join('<vertex x="%.9g" y="%.9g" z="%.9g"/>' % tuple(x) for x in p.tolist())
        ts = "".join('<triangle v1="%d" v2="%d" v3="%d" pid="%d" p1="%d" p2="%d" p3="%d"/>' % (*a, 2 * i + 1, *b)
                     for a, b in zip(t.tolist(), inv.reshape(-1, 3).tolist()))
        res.append(f'<m:colorgroup id="{2 * i + 1}">{cols}</m:colorgroup><object id="{2 * i + 2}" type="model" name={quoteattr(name)} pid="{2 * i + 1}"'
                   f' pindex="0"><mesh><vertices>{vs}</vertices><triangles>{ts}</triangles></mesh></object>')
        items.append(f'<item objectid="{2 * i + 2}"/>')
    body = (f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="es-ES" xmlns="{FE.NS}" xmlns:m="{MAT}">'
            f'<metadata name="Title">{escape(title)}</metadata><metadata name="Application">PhootFlow</metadata>'
            f'<resources>{"".join(res)}</resources><build>{"".join(items)}</build></model>')
    FE.pack_3mf(path, body)


def _read_3mf(path: str) -> list[tuple]:
    """Lo escrito, leído otra vez."""
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("3D/3dmodel.model"))
    if root.get("unit") != "millimeter":
        raise ExportError("El 3MF no está en milímetros")
    q, c = "{" + FE.NS + "}", "{" + MAT + "}"
    cols = {g.get("id"): np.array([[int(x.get("color")[i:i + 2], 16) for i in (1, 3, 5)] for x in g.iter(c + "color")], np.uint8) for g in root.iter(c + "colorgroup")}
    out = []
    for o in root.iter(q + "object"):
        tri = list(o.iter(q + "triangle"))
        p = np.array([[float(v.get(k)) for k in "xyz"] for v in o.iter(q + "vertex")])
        t = np.array([[int(x.get(k)) for k in ("v1", "v2", "v3")] for x in tri], np.int64)
        at = np.array([[int(x.get(k)) for k in ("p1", "p2", "p3")] for x in tri])
        out.append((o.get("name"), p, t, cols[o.get("pid")][at]))
    return out


# ------------------------------------------------------------------ todos
def export(model: Model, path: str, parts=None) -> dict:
    """Las partes visibles (o las de `parts`) a un archivo; el formato, por la extensión."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in FORMATS:
        raise ExportError("SCULPT exporta a GLB, OBJ, 3MF y STL")
    sc = scene(model, parts)
    if not sc["nodes"]:
        raise ExportError("No hay ninguna parte a la vista que exportar")
    _unique(sc)
    want, path = _objects(sc), os.path.abspath(path)
    folder, stem = os.path.dirname(path), os.path.splitext(os.path.basename(path))[0]
    notes = []
    if len(want) > 1 and ext in (".stl", ".3mf"):
        notes.append(f"Son {len(want)} cuerpos sueltos que se meten unos en otros, no una sola piel.")
    if ext == ".stl" and any(A.painted(model.mesh(n["id"])) for n in sc["nodes"]):
        notes.append("El STL no lleva color: para llevarlo, GLB, OBJ o 3MF.")
    if ext == ".3mf" and any(model.paint(n["id"])[0] for n in sc["nodes"]):
        notes.append("En el 3MF el dibujo va con un color por punto: lo más fino que los triángulos se pierde.")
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
            elif ext == ".3mf":
                want = [(name, _up(p), t) for name, p, t in want]
                put = [(name, p.astype(np.float32), t, _corner_colors(model, n["id"])) for (name, p, t), n in zip(_whole_parts(model, sc), sc["nodes"])]
                _write_3mf(out, model.doc["name"], put)
                read = _read_3mf(out)
                if not all(np.array_equal(a[3], b[3]) for a, b in zip(put, read)):
                    raise ExportError("Los colores no se leen igual")
                got, back, skipped = [r[:3] for r in read], None, []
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
            _same(want, got if back is None else _objects(back), ext != ".stl")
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
