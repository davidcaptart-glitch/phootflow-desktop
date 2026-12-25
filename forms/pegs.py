"""Las clavijas con que se vuelve a unir una pieza partida (sin Qt ni OCCT): cuántas, de qué tamaño y dónde, según la sección.

En `split`, `pegs` = {"kind": round/flat (con un lado plano, para que no gire), "count", "diameter", "depth" = lo que entra, "gap" = holgura por lado, "on": back/front =
en qué trozo sobresale, "at": [[x, y]…] en el plano del corte}. Con "kind" = dovetail es una cola de milano, que cruza la pieza de lado a lado y entra deslizando:
"diameter" es el ancho de su cuello, "angle" lo que se abre y "dir" hacia dónde desliza (en grados, en el plano del corte). Lo que falte se propone. Las medidas de aquí son un punto de partida para imprimir, no una norma.
"""
from __future__ import annotations

import math

from . import holes as HO
from . import params as PA

WALL = 1.2                                                     # la pared que se intenta dejar alrededor del agujero, en mm
BIG, SMALL = 12.0, 2.0                                         # entre qué diámetros se propone
MOST = 8
FLAT = 0.7                                                     # el lado plano, a esta parte del radio
TAIL = 15.0                                                    # lo que se abre una cola de milano, en grados
KINDS = ("round", "flat", "dovetail")


def mm(v: float) -> str:
    return f"{v:.3g}".replace(".", ",")


def resolve(p: dict | None, vals: dict) -> dict | None:
    if not p:
        return None

    def num(k, what, low=0.0):
        if p.get(k) in (None, ""):
            return None
        n = PA.number(p[k], vals)
        if not math.isfinite(n) or n < low or low == 0 == n and k != "gap":
            raise ValueError(f"{what} del encaje tiene que ser mayor que cero" if k != "gap" else "La holgura del encaje no puede ser negativa")
        return n
    s = {"kind": p.get("kind") or None, "on": p.get("on") or "back", "diameter": num("diameter", "El diámetro"), "depth": num("depth", "La profundidad"),
         "gap": num("gap", "La holgura"), "count": num("count", "La cantidad")}
    if s["kind"] == "dovetail":
        s["angle"], s["dir"] = TAIL if p.get("angle") in (None, "") else PA.number(p["angle"], vals), None if p.get("dir") in (None, "") else PA.number(p["dir"], vals)
        if not 3 <= s["angle"] <= 45:
            raise ValueError("Una cola de milano se abre entre 3° y 45°")
    if s["kind"] not in (None, *KINDS) or s["on"] not in ("back", "front"):
        raise ValueError("No se entiende cómo es el encaje")
    s["gap"] = HO.GAP if s["gap"] is None else s["gap"]
    s["at"] = [[PA.number(c, vals) for c in q] for q in p["at"]] if p.get("at") else None
    if s["at"]:
        s["count"] = len(s["at"])
    if s["count"] is not None and (s["count"] != round(s["count"]) or not 1 <= s["count"] <= MOST):
        raise ValueError(f"Un corte lleva de 1 a {MOST} encajes")
    s["count"] = None if s["count"] is None else round(s["count"])
    return s


# ------------------------------------------------------------------------------------------------ la sección
def room(rings: list, p) -> float:
    """Lo que hay de `p` al borde de la sección; negativo si cae fuera."""
    x, y = p
    inside, best = False, math.inf
    for r in rings:
        for (ax, ay), (bx, by) in zip(r, r[1:] + r[:1]):
            if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
                inside = not inside
            dx, dy = bx - ax, by - ay
            q = dx * dx + dy * dy
            t = 0.0 if q == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / q))
            best = min(best, math.hypot(ax + t * dx - x, ay + t * dy - y))
    return best if inside else -best


def field(rings: list, n: int = 41) -> list[tuple]:
    """[(punto, lo que hay hasta el borde)] por toda la sección, con el sitio más ancho afinado y delante."""
    xs, ys = [p[0] for r in rings for p in r], [p[1] for r in rings for p in r]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    step = max(x1 - x0, y1 - y0) / (n - 1)
    out = []
    for i in range(math.ceil((x1 - x0) / step) + 1):
        for j in range(math.ceil((y1 - y0) / step) + 1):      # centrada: en una sección simétrica, los sitios también lo son
            p = ((x0 + x1) / 2 + (i - math.ceil((x1 - x0) / step) / 2) * step, (y0 + y1) / 2 + (j - math.ceil((y1 - y0) / step) / 2) * step)
            d = room(rings, p)
            if d > 0:
                out.append((p, d))
    if not out:
        return []
    mid = ((x0 + x1) / 2, (y0 + y1) / 2)
    p, d = max(out, key=lambda q: (round(q[1], 6), -math.dist(q[0], mid)))
    while step > 1e-3:
        near = [(p[0] + a * step, p[1] + b * step) for a in (-1, 0, 1) for b in (-1, 0, 1)]
        q = max(near, key=lambda c: room(rings, c))
        if room(rings, q) > d + 1e-9:
            p, d = q, room(rings, q)
        else:
            step /= 2
    return [(p, d), *out]


def places(spots: list, n: int, need: float, apart: float) -> list | None:
    """`n` sitios con `need` mm hasta el borde y separados `apart`: el primero, el más ancho si es uno solo; si son varios, bien repartidos. None = no caben."""
    if n == 1:
        return [spots[0][0]] if spots and spots[0][1] >= need - 1e-9 else None
    for k in (1.5, 1.2, 1.0):                                  # si se puede, algo más lejos del borde
        ok = [p for p, d in spots if d >= need * k - 1e-9]
        if len(ok) < n:
            continue
        c = [sum(p[i] for p in ok) / len(ok) for i in (0, 1)]
        got = [max(ok, key=lambda p: (round(math.dist(p, c), 6), p))]
        while len(got) < n:
            got.append(max(ok, key=lambda p: (round(min(math.dist(p, q) for q in got), 6), p)))
        if all(math.dist(p, q) >= apart for i, p in enumerate(got) for q in got[:i]):
            return got
    return None


def tails(s: dict, rings: list, spots: list) -> list[dict]:
    """Como `tries`, para colas de milano."""
    if not spots:
        return []

    def span(w):                                               # lo que mide la sección a lo ancho si desliza hacia `w`
        us = [q[0] * -math.sin(w) + q[1] * math.cos(w) for r in rings for q in r]
        return min(us), max(us)
    if s["dir"] is None:                                       # por lo más corto
        w = min((0.0, math.pi / 2), key=lambda a: span(a + math.pi / 2)[1] - span(a + math.pi / 2)[0])
    else:
        w = math.radians(s["dir"])
    lo, hi = span(w)
    c, out, tan = spots[0][0], [], math.tan(math.radians(s["angle"]))
    v = c[0] * math.cos(w) + c[1] * math.sin(w)
    for n in [s["count"] or 1]:
        room = (hi - lo) / n
        us = [c[0] * -math.sin(w) + c[1] * math.cos(w)] if n == 1 else [lo + (i + 0.5) * room for i in range(n)]
        at = s["at"] or [[v * math.cos(w) - u * math.sin(w), v * math.sin(w) + u * math.cos(w)] for u in us]
        for d in [s["diameter"]] if s["diameter"] else [max(SMALL, math.floor(min(room, 60) * k * 2) / 2) for k in (1 / 3, 1 / 4, 1 / 6)]:
            for h in [s["depth"]] if s["depth"] else [max(1.0, round(d * k * 2) / 2) for k in (0.6, 0.4, 0.25)]:
                if d + 2 * (h * tan + s["gap"]) < room:
                    out.append({"kind": "dovetail", "diameter": d, "depth": h, "at": [list(p) for p in at], "angle": s["angle"], "dir": math.degrees(w)})
    return out


def tries(s: dict, spots: list) -> list[dict]:
    """Lo que se va a probar, de más a menos: {"kind", "diameter", "depth", "at"}. El motor se queda con lo primero que cabe en los dos trozos."""
    wide, out = spots[0][1] if spots else 0.0, []
    big = min(BIG, math.floor(wide * 2) / 2)                   # la mitad de lo más ancho: el resto es pared
    for d in [s["diameter"]] if s["diameter"] else [x for x in dict.fromkeys(max(SMALL, math.floor(big * k * 2) / 2) for k in (1, 0.75, 0.5, 0.3))]:
        need = d / 2 + s["gap"] + WALL
        for n in [s["count"]] if s["count"] else (2, 1):
            at = s["at"] or places(spots, n, need, 2.5 * d) or (places(spots, n, d / 2 + s["gap"], d + 2 * s["gap"] + 0.4) if s["diameter"] else None)
            if not at:
                continue
            kind = s["kind"] or ("flat" if n == 1 else "round")
            for h in [s["depth"]] if s["depth"] else [round(d * k * 2) / 2 for k in (1.5, 1, 0.6)]:
                out.append({"kind": kind, "diameter": d, "depth": h, "at": [list(p) for p in at]})
    return out
