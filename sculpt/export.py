"""Exportar la figura a GLB, OBJ, 3MF o STL, volviendo a leer lo escrito antes de darlo por bueno (sin Qt).

    export(model, "figura.glb")  →  {"files", "parts", "tris", "volume" (mm³, la suma de las partes), "size" (mm), "notes"}

Se escribe en una carpeta aparte, se lee y se compara con la figura: mismas partes y triángulos, mallas cerradas, mismo volumen y
mismas medidas. Solo entonces ocupa su sitio. Si algo no cuadra, `ExportError` y el archivo que hubiera sigue como estaba.

GLB (en metros, como pide el formato) y OBJ (en mm, con su .mtl y sus .png) llevan color y dibujo; lo pintado va en su textura (`skin`). 3MF (en
mm y de pie sobre Z, para imprimir) lleva la misma textura. STL (en mm y también de pie sobre Z), solo forma.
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
from textos import claro

from . import mesh as M
from . import skin as SK
from .doc import Model, get
from .progress import tick
from .scene import dressed, scene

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
def _up(p: np.ndarray) -> np.ndarray:
    """De pie sobre Z, como pide el 3MF y esperan los programas de impresión."""
    return np.column_stack([p[:, 0], -p[:, 2], p[:, 1]])


def _write_3mf(path: str, title: str, parts: list[tuple]) -> None:
    """`parts`: (nombre, puntos, triángulos, color de la parte, uv de cada esquina o None, qué triángulos llevan textura, PNG)."""
    from xml.sax.saxutils import escape, quoteattr
    res, items, files, n = [], [], {}, 0
    for name, p, t, color, uvc, on, png in parts:
        base, obj, tex, grp = range(n + 1, n + 5)
        n += 4
        res.append(f'<basematerials id="{base}"><base name={quoteattr(name)} displaycolor="{color}FF"/></basematerials>')
        put = np.zeros((len(t), 4), np.int64)
        put[:, 0] = base
        if png is not None:
            at = f"/3D/Textures/{len(files) + 1}.png"
            files[at] = png
            u, inv = np.unique(np.round(uvc[on].reshape(-1, 2) * [1, -1] + [0, 1], 7), axis=0, return_inverse=True)       # la v, hacia arriba
            res.append(f'<m:texture2d id="{tex}" path="{at}" contenttype="image/png" tilestyleu="clamp" tilestylev="clamp"/><m:texture2dgroup id="{grp}" texid="{tex}">'
                       + "".join('<m:tex2coord u="%.7g" v="%.7g"/>' % tuple(x) for x in u.tolist()) + "</m:texture2dgroup>")
            put[on] = np.column_stack([np.full(int(on.sum()), grp), inv.reshape(-1, 3)])
        vs = "".join('<vertex x="%.9g" y="%.9g" z="%.9g"/>' % tuple(x) for x in p.tolist())
        ts = "".join('<triangle v1="%d" v2="%d" v3="%d" pid="%d" p1="%d" p2="%d" p3="%d"/>' % (*a, *b) for a, b in zip(t.tolist(), put.tolist()))
        res.append(f'<object id="{obj}" type="model" name={quoteattr(name)} pid="{base}" pindex="0"><mesh><vertices>{vs}</vertices><triangles>{ts}</triangles></mesh></object>')
        items.append(f'<item objectid="{obj}"/>')
    body = (f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="es-ES" xmlns="{FE.NS}" xmlns:m="{MAT}">'
            f'<metadata name="Title">{escape(title)}</metadata><metadata name="Application">PhootFlow</metadata>'
            f'<resources>{"".join(res)}</resources><build>{"".join(items)}</build></model>')
    FE.pack_3mf(path, body, files)


def _read_3mf(path: str) -> list[tuple]:
    """Lo escrito, leído otra vez, como se le dio a `_write_3mf`."""
    q, c = "{" + FE.NS + "}", "{" + MAT + "}"
    out = []
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("3D/3dmodel.model"))
        if root.get("unit") != "millimeter":
            raise ExportError("El 3MF no está en milímetros")
        base = {g.get("id"): g[0].get("displaycolor")[:7] for g in root.iter(q + "basematerials")}
        tex = {g.get("id"): z.read(g.get("path").lstrip("/")) for g in root.iter(c + "texture2d")}
        grp = {g.get("id"): (tex[g.get("texid")], np.array([[float(x.get("u")), 1 - float(x.get("v"))] for x in g])) for g in root.iter(c + "texture2dgroup")}
    for o in root.iter(q + "object"):
        tri = list(o.iter(q + "triangle"))
        p = np.array([[float(v.get(k)) for k in "xyz"] for v in o.iter(q + "vertex")])
        t = np.array([[int(x.get(k)) for k in ("v1", "v2", "v3")] for x in tri], np.int64)
        at = np.array([[int(x.get(k)) for k in ("p1", "p2", "p3")] for x in tri])
        on = np.array([x.get("pid") in grp for x in tri])
        png, uv = next((grp[x.get("pid")] for x in tri if x.get("pid") in grp), (None, None))
        uvc = np.zeros((len(t), 3, 2))
        if png is not None:
            uvc[on] = uv[at[on]]
        out.append((o.get("name"), p, t, base[o.get("pid")], uvc, on, png))
    return out


def _dress_3mf(model: Model, sc: dict) -> list[tuple]:
    out = []
    for n in sc["nodes"]:
        p = get(model.doc, n["id"])
        m, sides, png = dressed(model, p)
        drawn = [side for side, on in sides if on]
        on = np.zeros(len(m["tri"]), bool) if not drawn else np.ones(len(m["tri"]), bool) if drawn == [None] else m["side"] == drawn[0]
        uvc = np.asarray(m["uvc"], float) if m.get("uvc") is not None else model.uv(p["id"])[m["tri"]]
        out.append((n["name"], _up(m["pos"]).astype(np.float32), m["tri"], p["color"], np.clip(uvc, 0, 1), on, png))
    return out


def _dressed_same(a: tuple, b: tuple) -> bool:
    return a[3] == b[3] and a[6] == b[6] and np.array_equal(a[5], b[5]) and (a[6] is None or np.allclose(a[4][a[5]], b[4][a[5]], atol=1e-6))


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
    if ext == ".stl" and any(SK.seen(model, n["id"]) for n in sc["nodes"]):
        notes.append("El STL no lleva color: para llevarlo, GLB, OBJ o 3MF.")
    cut, size, done = [], max(1, sum(len(t) for _n, _p, t in want)), 0
    for name, p, t in want:
        tick(0.05 + 0.6 * done / size)
        if len(M.self_cuts(p, t)):
            cut.append(name)
        done += len(t)
    tick(0.65)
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
                put = _dress_3mf(model, sc)
                _write_3mf(out, model.doc["name"], put)
                read = _read_3mf(out)
                if not all(_dressed_same(a, b) for a, b in zip(put, read)):
                    raise ExportError("Los colores no se leen igual")
                got, back, skipped = [r[:3] for r in read], None, []
            else:
                want = [(name, _up(p), t) for name, p, t in want]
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
            tick(0.85)
            if skipped:
                raise ExportError("Al leer lo escrito: " + "; ".join(skipped))
            _same(want, got if back is None else _objects(back), ext != ".stl")
            if back is not None and _colors(sc) != _colors(back):
                raise ExportError("Los colores o los dibujos no se leen igual")
            tick(0.98)                                    # la última ocasión de cancelar: desde aquí se escribe donde toca
            for f in files[1:] + files[:1]:               # el principal, el último
                os.replace(os.path.join(tmp, f), os.path.join(folder, f))
    except (OSError, struct.error, ValueError, FE.ExportError, MI.ImportError3D, GLB.GlbError) as e:
        if isinstance(e, ExportError):
            raise
        raise ExportError(f"No se ha podido exportar ({claro(e)})") from None
    pts = np.concatenate([p for _n, p, _t in want])
    return {"files": [os.path.join(folder, f) for f in files], "parts": len(want), "tris": sum(len(t) for _n, _p, t in want),
            "volume": sum(M.volume(p, t) for _n, p, t in want), "size": np.ptp(pts, axis=0).tolist(), "notes": notes}
