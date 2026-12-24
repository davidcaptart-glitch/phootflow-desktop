"""Guardar para el programa de la impresora (sin Qt): 3MF y STL en mm, y **volver a leerlos** antes de darlos por buenos.

    got = save("bandeja.3mf", placed(pieces, tray), overwrite=False)      # {"path", "format", "objects", "tris", "volume", "size", "bytes", "notes"}

- **3MF** (el recomendado): dice que está en milímetros, y cada pieza va con su nombre; las copias no repiten sus triángulos.
- **STL**: todo en una sola malla, sin nombres ni unidades.

No lleva ajustes de impresión: ni relleno, ni soportes, ni tiempos. Eso se pone en el programa del usuario.
"""
from __future__ import annotations

import io
import os
import zipfile
from xml.sax.saxutils import quoteattr

import numpy as np

from forms import export as FE
from sculpt import mesh as M
from sculpt.progress import tick

from . import piece as P

FORMATS = {".3mf": "3MF", ".stl": "STL"}
SaveError = FE.ExportError


def placed(pieces: list[dict], tray: dict) -> list[dict]:
    """Las piezas de una bandeja de `plate.arrange`: [{"id", "name", "pos", "tri", "spots": [(x, y, girada)]}], cada una una sola vez."""
    by, out = {x["id"]: x for x in pieces}, {}
    for o in tray["items"]:
        x = by[o["id"]]
        out.setdefault(o["id"], {"id": o["id"], "name": x.get("name") or str(o["id"]), "pos": P.drop(x["pos"]), "tri": x["tri"], "spots": []})
        out[o["id"]]["spots"].append((o["x"], o["y"], bool(o.get("turned"))))
    return list(out.values())


def _turn(size, x: float, y: float, turned: bool) -> tuple[np.ndarray, np.ndarray]:
    """(giro, traslado) de una copia. Girada, un cuarto de vuelta: su caja vuelve a empezar en (x, y)."""
    if not turned:
        return np.eye(3), np.array([x, y, 0.0])
    return np.array([[0, -1.0, 0], [1, 0, 0], [0, 0, 1]]), np.array([x + size[1], y, 0.0])


def meshes(items: list[dict]) -> list[tuple[np.ndarray, np.ndarray]]:
    """Una malla por copia, en su sitio de la cama."""
    out = []
    for i in items:
        size = np.ptp(i["pos"], axis=0)
        for s in i.get("spots") or [(0.0, 0.0, False)]:
            r, d = _turn(size, *s)
            out.append((i["pos"] @ r.T + d, i["tri"]))
    return out


def _model(items: list[dict], title: str):
    """El documento del 3MF, a trozos: una pieza grande no se tiene entera en un texto."""
    yield (f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="es-ES" xmlns="{FE.NS}"><metadata name="Title">'
           f'{quoteattr(title)[1:-1]}</metadata><metadata name="Application">PhootFlow</metadata><resources>')
    for k, i in enumerate(items, 1):
        yield f'<object id="{k}" type="model" name={quoteattr(i["name"])}><mesh><vertices>'
        for s in range(0, len(i["pos"]), 50_000):
            yield "".join(f'<vertex x="{x:.9g}" y="{y:.9g}" z="{z:.9g}"/>' for x, y, z in i["pos"][s:s + 50_000].tolist())
        yield "</vertices><triangles>"
        for s in range(0, len(i["tri"]), 50_000):
            tick(0.6 * (k - 1 + s / len(i["tri"])) / len(items))
            yield "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in i["tri"][s:s + 50_000].tolist())
        yield "</triangles></mesh></object>"
    yield "</resources><build>"
    for k, i in enumerate(items, 1):
        size = np.ptp(i["pos"], axis=0)
        for s in i.get("spots") or [(0.0, 0.0, False)]:
            r, d = _turn(size, *s)
            m = " ".join(f"{v:.9g}" for v in (*r.T.reshape(-1), *d))           # el 3MF multiplica por la izquierda: el giro va traspuesto
            yield f'<item objectid="{k}" transform="{m}"/>'
    yield "</build></model>"


def _write_3mf(path: str, items: list[dict], title: str) -> None:
    FE.pack_3mf(path, "")                                  # el envoltorio de siempre; el documento se escribe aparte, sin tenerlo entero
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist() if n != "3D/3dmodel.model"}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for n, b in parts.items():
            z.writestr(n, b)
        with z.open("3D/3dmodel.model", "w", force_zip64=True) as f, io.TextIOWrapper(f, encoding="utf-8", newline="\n") as w:
            for s in _model(items, title):
                w.write(s)


def _facts(ms: list) -> dict:
    lo, hi = np.min([p.min(axis=0) for p, _t in ms], axis=0), np.max([p.max(axis=0) for p, _t in ms], axis=0)
    return {"volume": float(sum(M.volume(p, t) for p, t in ms)), "tris": sum(len(t) for _p, t in ms), "lo": lo, "hi": hi}


def _back(path: str, fmt: str) -> dict:
    """Lo que hay en el archivo, leído con el lector de SCULPT y RENDER: otro código que el que lo escribe."""
    if fmt == "STL":
        p, t = FE.read_stl(path)
        return _facts([(p, t)])
    from library import models3d as L3
    from sculpt import bring as B
    m, sc = L3.read(path, want_scene=True)
    if sc is None or m["units"] != "mm":
        raise SaveError("El 3MF no se lee bien: " + (m["error"] or "no dice que esté en milímetros"))
    return _facts([B._raw(prims)[:2] for _name, prims in B._listed(sc, np.eye(4), "", [])])


def save(path: str, items: list[dict], title: str = "", overwrite: bool = False) -> dict:
    """`items`: [{"name", "pos", "tri", "spots"}] de pie sobre Z. Si algo no se lee igual que se escribió, `SaveError` y no queda archivo."""
    fmt = FORMATS.get(os.path.splitext(path)[1].lower())
    if not fmt:
        raise SaveError("Se guarda en 3MF o en STL")
    if not items or not all(len(i["tri"]) for i in items):
        raise SaveError("No hay nada que guardar")
    bad = [i["name"] for i in items if not M.closed(i["tri"])]
    if bad:
        raise SaveError(f"«{bad[0]}» no está cerrada: arréglala antes de guardarla")
    if os.path.exists(path) and not overwrite:
        raise SaveError("Ya hay un archivo con ese nombre")
    want, part = _facts(meshes(items)), path + ".part" + os.path.splitext(path)[1]
    try:
        if fmt == "3MF":
            _write_3mf(part, items, title or os.path.splitext(os.path.basename(path))[0])
        else:
            FE.write_stl(part, *FE.join(meshes(items)))
        tick(0.7)
        got, tol = _back(part, fmt), 1e-5 * max(float(np.abs([want["lo"], want["hi"]]).max()), 1.0)
        if fmt == "3MF" and got["tris"] != want["tris"] or max(np.abs(got["lo"] - want["lo"]).max(), np.abs(got["hi"] - want["hi"]).max()) > tol:
            raise SaveError("El archivo no se lee igual que se escribió")
        if abs(got["volume"] - want["volume"]) > 1e-4 * abs(want["volume"]):
            raise SaveError("El volumen cambia al volver a leer el archivo")
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    tick(1.0)
    return {"path": path, "format": fmt, "objects": len(items), "copies": sum(len(i.get("spots") or [0]) for i in items), "tris": want["tris"], "volume": want["volume"],
            "size": (want["hi"] - want["lo"]).tolist(), "bytes": os.path.getsize(path),
            "notes": ["El STL no dice en qué unidades está: ábrelo en milímetros"] if fmt == "STL" else []}
