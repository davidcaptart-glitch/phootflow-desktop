"""Repartir piezas y copias en bandejas o cubas (sin Qt): una **propuesta**, por la caja de cada pieza, con el reparto de `dtf.sheet`.

    got = arrange([{"id": "tapa", "size": [40, 30, 12], "qty": 6}], printer, gap=5)
    # {"trays": [{"items": [{"id", "copy", "x", "y", "turned", "locked"}], "height", "used"}], "left": [{"id", "copy", "why"}], "text"}

(x, y) = la esquina de su caja en la cama, en mm. Lo que lleva candado (`keep`: elementos ya puestos, con su bandeja) no se mueve. En una
bandeja no se pone una pieza sobre otra. Por la caja y no por la forma: dos piezas en L podrían ir más juntas. Aprovechar la altura y meter
unas en otras es cosa de `tower`; si de verdad se tocan, lo dice `clash`.

Cómo está puesta una copia, en sus datos: "turned" = un cuarto de vuelta; o "rot" = su propio giro, con la "size" de su caja ya girada y el
"low" de sus puntos; "z" = lo que está subida. Sin "rot" ni "z", como siempre: `pose` lo traduce para todos.
"""
from __future__ import annotations

import numpy as np

from dtf import sheet as SH

MAX_COPIES = 2000
QUARTER = np.array([[0, -1.0, 0], [1, 0, 0], [0, 0, 1]])


def bed(printer: dict) -> tuple[float, float, float]:
    """La zona donde se puede poner algo, ya sin el margen."""
    if not all(printer.get(k) for k in ("x_mm", "y_mm", "z_mm")):
        raise ValueError("Faltan las medidas de la impresora en su ficha")
    m = printer.get("margin_mm") or 0.0
    w, d = printer["x_mm"] - 2 * m, printer["y_mm"] - 2 * m
    if w <= 0 or d <= 0:
        raise ValueError("El margen se come toda la cama")
    return w, d, printer["z_mm"]


def _box(size, turned: bool) -> tuple[float, float]:
    return (size[1], size[0]) if turned else (size[0], size[1])


def extent(o: dict, size) -> list[float]:
    """La caja de una copia tal como está puesta. `size`: la de su pieza sin girar."""
    return list(o["size"]) if o.get("rot") else [*_box(size, bool(o.get("turned"))), size[2]]


def pose(o: dict, size) -> tuple[np.ndarray, np.ndarray]:
    """(giro, traslado): cada punto de la pieza, apoyada en (0, 0, 0), va a giro · p + traslado."""
    at = np.array([o["x"], o["y"], o.get("z") or 0.0], float)
    if o.get("rot"):
        return np.array(o["rot"], float), at - o["low"]
    return (QUARTER, at + [size[1], 0, 0]) if o.get("turned") else (np.eye(3), at)


def turned_box(points: np.ndarray, rot) -> dict:
    """Lo que guarda una copia con su propio giro. `points`: los de su pieza (o sus más salientes), apoyada en (0, 0, 0)."""
    q = np.asarray(points, float) @ np.asarray(rot, float).T
    lo = q.min(axis=0)
    return {"rot": np.asarray(rot, float).tolist(), "size": (q.max(axis=0) - lo).tolist(), "low": lo.tolist(), "turned": False}


def arrange(pieces: list[dict], printer: dict, gap: float, keep: list[dict] = ()) -> dict:
    """`pieces`: [{"id", "size": [x, y, z], "qty": 1, "turn": si se puede girar un cuarto de vuelta}]."""
    w, d, z = bed(printer)
    m = printer.get("margin_mm") or 0.0
    if gap is None or gap < 0:
        raise ValueError("Di cuánta separación dejar entre piezas")
    by = {x["id"]: x for x in pieces}
    if sum(int(x.get("qty", 1)) for x in pieces) > MAX_COPIES:
        raise ValueError(f"Son más de {MAX_COPIES} copias: repártelas en varios trabajos")
    trays: dict[int, list] = {}
    fixed = set()
    for k in keep:
        if k["id"] in by and k["copy"] < int(by[k["id"]].get("qty", 1)):
            trays.setdefault(int(k.get("tray", 0)), []).append({**{a: k[a] for a in ("id", "copy", "x", "y", "z", "rot", "size", "low", "base", "tower") if a in k},
                                                                "turned": bool(k.get("turned")), "locked": True})
            fixed.add((k["id"], k["copy"]))
    todo, left = [], []
    for x in pieces:
        a, b, h = x["size"]
        why = "Es más alta que la impresora" if h > z + SH.EPS else None
        turn = x.get("turn", True)
        if not why and not (a <= w + SH.EPS and b <= d + SH.EPS or turn and b <= w + SH.EPS and a <= d + SH.EPS):
            why = "No cabe en la cama"
        for c in range(int(x.get("qty", 1))):
            if (x["id"], c) in fixed:
                continue
            if why:
                left.append({"id": x["id"], "copy": c, "why": why})
            else:
                todo.append(((x["id"], c), a, b, turn))
    i = 0
    while todo:
        busy = [(o["x"] - m, o["y"] - m, *extent(o, by[o["id"]]["size"])[:2]) for o in trays.get(i, ())]
        done, rest, _long = SH.pack(todo, w, d, gap, obstacles=busy)
        trays.setdefault(i, []).extend({"id": k[0], "copy": k[1], "x": x + m, "y": y + m, "turned": r, "locked": False} for k, x, y, r in done)
        rest = set(rest)
        todo = [p for p in todo if p[0] in rest]
        i += 1
    out = []
    for i in sorted(k for k in trays if trays[k]):
        items = trays[i]
        sizes = [extent(o, by[o["id"]]["size"]) for o in items]
        out.append({"tray": i, "items": items, "height": max(s[2] + (o.get("z") or 0.0) for s, o in zip(sizes, items)), "used": sum(s[0] * s[1] for s in sizes) / (w * d)})
    return {"trays": out, "left": left, "text": "Propuesta: puedes mover lo que quieras" if out else "No hay nada colocado"}


def outside(items: list[dict], pieces: list[dict], printer: dict) -> list[tuple]:
    """De una bandeja movida a mano, las que se salen de la zona o pasan de la altura: [(id, copia)]."""
    w, d, z = bed(printer)
    m, by, t, out = printer.get("margin_mm") or 0.0, {x["id"]: x["size"] for x in pieces}, SH.TOL, []
    for o in items:
        (a, b, h), low = extent(o, by[o["id"]]), o.get("z") or 0.0
        if o["x"] < m - t or o["y"] < m - t or o["x"] + a > m + w + t or o["y"] + b > m + d + t or low < -t or low + h > z + SH.EPS:
            out.append((o["id"], o["copy"]))
    return out
