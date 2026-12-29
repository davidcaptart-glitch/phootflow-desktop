"""Sacar las piezas para láser (D-300) a un dibujo de VECTOR y a DXF, en mm y a tamaño real. Sin ventana.

VECTOR: una capa técnica por material y grueso, MARCAS y los pliegues en las suyas, y encima una capa normal con los rótulos (no se cortan).
DXF: un archivo por pieza (con cuántas en el nombre) o uno por material y grueso con todas las copias, una al lado de otra; o uno por
plancha, con las piezas repartidas (`forms.nest`). Con ellos, `lista.csv`.
"""
from __future__ import annotations

import copy
import csv
import os

from sketch2d import dxf
from sketch2d import geom as GE
from sketch2d import model as M

from . import laser as L
from . import sheet as S
from .sheet import num

GAP, LABEL = 20.0, 16.0                           # mm entre piezas y para su rótulo
ROW = 1200.0                                      # mm: a partir de aquí, otra fila


def group(r: dict) -> str:
    from .laser_link import group as g
    return g(r)


def groups(rows: list[dict]) -> dict[str, list[dict]]:
    """{material y grueso: sus piezas}, de más gruesa a más fina."""
    out: dict[str, list[dict]] = {}
    for r in sorted((r for r in rows if r["sketch"]), key=lambda r: (r["material"], -r["t"])):
        out.setdefault(group(r), []).append(r)
    return out


def merge(dst: dict, src: dict, dx: float, dy: float, layers: dict | None = None) -> None:
    """Mete un croquis en otro, movido; `layers` = {capa: su nombre aquí}. Las restricciones no viajan: es para cortar."""
    ids = {}
    for e in src["entities"]:
        q = copy.deepcopy(e)
        q["id"] = ids[e["id"]] = M.new_id(dst)
        for k in ("a", "b", "c", "s", "e"):
            if isinstance(q.get(k), str):
                q[k] = ids[q[k]]
        if q["type"] == "point":
            q["p"] = [q["p"][0] + dx, q["p"][1] + dy]
        if "poles" in q:
            q["poles"] = [[x + dx, y + dy] for x, y in q["poles"]]
        if layers and q.get("layer") in layers:
            q["layer"] = layers[q["layer"]]
        dst["entities"].append(q)


def place(items: list[tuple[dict, dict]], label: float = LABEL) -> list[tuple[dict, float, float, float, float]]:
    """[(fila, x, y, ancho, alto)] de abajo arriba, en filas; `items` = [(fila, su croquis)]."""
    out, x, y, tall = [], 0.0, 0.0, 0.0
    for r, sk in items:
        x0, y0, x1, y1 = GE.bbox(sk, False)
        w, h = x1 - x0, y1 - y0
        if x > 0 and x + w > ROW:
            x, y, tall = 0.0, y + tall + GAP + label, 0.0
        out.append((r, x - x0, y - y0, w, h))
        x, tall = x + w + GAP, max(tall, h)
    return out


def to_vector(rows: list[dict], name: str, form: dict | None = None, folder: str = "") -> dict:
    """Documento nuevo de VECTOR: cada contorno una vez, con cuántas hacen falta en su rótulo; con `form`, enlazado con su pieza."""
    import vector_technical_dxf as VTD

    from . import laser_link as LL
    gs = groups(rows)
    if not gs:
        raise ValueError("No hay ninguna pieza que llevar")
    sk, spots = M.new_sketch(), place([(r, r["sketch"]) for g in gs.values() for r in g])
    for r, dx, dy, _w, _h in spots:
        merge(sk, r["sketch"], dx, dy)
    doc, tx = VTD.build_document(sk, {}, name), VTD._NoHistory()                          # la mesa, a su medida; las piezas se ponen una a una
    ox, oy = doc["root"]["children"][0]["sketch_meta"]["origin"]
    doc["root"]["children"] = []
    names = {e.get("layer") for r in rows if r["sketch"] for e in r["sketch"]["entities"]}
    for n in [*reversed([n for n in (L.MARKS, S.UP, S.DOWN) if n in names]), *reversed(gs)]:
        LL._layer(tx, doc, LL.NAMES.get(n, n), [ox, oy])
    made = [LL.put(tx, doc, r, dx, dy, [ox, oy]) for r, dx, dy, _w, _h in spots]
    ab, up = doc["artboards"][0], LABEL * 96 / 25.4                                      # sitio para el rótulo de la fila de arriba
    ab["y"], ab["h"] = ab["y"] - up, ab["h"] + up
    if form is not None:
        LL.link(doc, made, form, folder)
    return doc


def _safe(s: str) -> str:
    return "".join(c if c not in '\\/:*?"<>|' and ord(c) > 31 else " " for c in s).strip(" .")[:120] or "Pieza"


def files(rows: list[dict], by: str = "piece") -> list[tuple[str, list[dict]]]:
    """[(nombre del archivo, sus piezas)]; `by` = piece | thickness."""
    if by == "thickness":
        return [(_safe(g) + ".dxf", rs) for g, rs in groups(rows).items()]
    out, seen = [], {}
    for g, rs in groups(rows).items():
        for r in rs:
            n = _safe(f"{r['name']} · {g} · x{r['count']}")
            seen[n] = seen.get(n, 0) + 1
            out.append((n + (f" ({seen[n]})" if seen[n] > 1 else "") + ".dxf", [r]))
    return out


def save(rows: list[dict], folder: str, by: str = "piece", marks: bool = True, bends: bool = True, plates: dict | None = None) -> list[str]:
    """Escribe los DXF y la lista en `folder`, sin pisar nada. Devuelve las rutas. `plates` = el reparto de `nest.plan`: un archivo por plancha."""
    if plates is not None and plates["bad"]:
        raise ValueError(plates["bad"][0])
    sheets = {} if plates is None else {_safe(f"{q['group']} · plancha {q['n']} de {q['of']}") + ".dxf": q for q in plates["sheets"]}
    fs = [(n, list({id(it["row"]): it["row"] for it in q["items"]}.values())) for n, q in sheets.items()] if plates is not None else files(rows, by)
    if not fs:
        raise ValueError("No hay ninguna pieza que guardar")
    bad = next((r for _n, rs in fs for r in rs if r["r"] and not r["r"]["ok"]), None)
    if bad:
        raise ValueError(f"«{bad['name']}»: {bad['why']}")
    out = [(_free(folder, n), rs) for n, rs in fs]
    made = dict(zip((p for p, _ in out), sheets.values()))
    drop = {*(() if marks else (L.MARKS,)), *(() if bends else (S.UP, S.DOWN))}
    os.makedirs(folder, exist_ok=True)
    for path, rs in out:
        if path in made:
            from . import nest
            sk = nest.drawing(made[path])
        else:
            sk = M.new_sketch()
            for r, dx, dy, _w, _h in place([(r, r["sketch"]) for r in rs for _ in range(r["count"] if by == "thickness" else 1)], 0.0):
                merge(sk, r["sketch"], dx, dy)
        sk["entities"] = [e for e in sk["entities"] if e.get("layer") not in drop]
        dxf.write(sk, path)
    lst = _free(folder, "lista.csv")
    with open(lst, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Pieza", "Cuántas", "Material", "Grueso (mm)", "Largo (mm)", "Ancho (mm)", "Peso de una (kg)", "Del láser sale", "Después", "Archivo"])
        for path, rs in out:
            for r in rs:
                n = sum(it["row"] is r for it in made[path]["items"]) if path in made else r["count"]
                w.writerow([r["name"], n, r["material"], num(r["t"]), num(r["size"][0]), num(r["size"][1]), "" if r["weight"] is None else num(r["weight"], 3),
                            "En bruto" if r["kind"] == "raw" else "Acabada", r["say"], os.path.basename(path)])
    return [p for p, _ in out] + [lst]


def _free(folder: str, name: str) -> str:
    base, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{base} ({n}){ext}"), n + 1
    return path
