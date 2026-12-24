"""Repartir piezas y copias en bandejas o cubas (sin Qt): una **propuesta**, por la caja de cada pieza, con el reparto de `dtf.sheet`.

    got = arrange([{"id": "tapa", "size": [40, 30, 12], "qty": 6}], printer, gap=5)
    # {"trays": [{"items": [{"id", "copy", "x", "y", "turned", "locked"}], "height", "used"}], "left": [{"id", "copy", "why"}], "text"}

(x, y) = la esquina de su caja en la cama, en mm. Lo que lleva candado (`keep`: elementos ya puestos, con su bandeja) no se mueve. En una
bandeja no se pone una pieza sobre otra. Por la caja y no por la forma: dos piezas en L podrían ir más juntas.
"""
from __future__ import annotations

from dtf import sheet as SH

MAX_COPIES = 2000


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
            trays.setdefault(int(k.get("tray", 0)), []).append({**{a: k[a] for a in ("id", "copy", "x", "y")}, "turned": bool(k.get("turned")), "locked": True})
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
        busy = [(o["x"] - m, o["y"] - m, *_box(by[o["id"]]["size"], o["turned"])) for o in trays.get(i, ())]
        done, rest, _long = SH.pack(todo, w, d, gap, obstacles=busy)
        trays.setdefault(i, []).extend({"id": k[0], "copy": k[1], "x": x + m, "y": y + m, "turned": r, "locked": False} for k, x, y, r in done)
        rest = set(rest)
        todo = [p for p in todo if p[0] in rest]
        i += 1
    out = []
    for i in sorted(k for k in trays if trays[k]):
        items = trays[i]
        sizes = [by[o["id"]]["size"] for o in items]
        out.append({"tray": i, "items": items, "height": max(s[2] for s in sizes), "used": sum(s[0] * s[1] for s in sizes) / (w * d)})
    return {"trays": out, "left": left, "text": "Propuesta: puedes mover lo que quieras" if out else "No hay nada colocado"}


def problems(items: list[dict], pieces: list[dict], printer: dict, gap: float) -> dict:
    """De una bandeja movida a mano: {"close": [(a, b)] a menos de la separación, "outside": [(id, copia)]}."""
    w, d, z = bed(printer)
    m, by = printer.get("margin_mm") or 0.0, {x["id"]: x["size"] for x in pieces}
    r = [((o["id"], o["copy"]), (o["x"], o["y"], *_box(by[o["id"]], o.get("turned")))) for o in items]
    t = SH.TOL
    return {"close": [(a, b) for i, (a, p) in enumerate(r) for b, q in r[i + 1:] if SH._overlap(p, q, gap)],
            "outside": [k for k, (x, y, a, b) in r if x < m - t or y < m - t or x + a > m + w + t or y + b > m + d + t or by[k[0]][2] > z + SH.EPS]}
