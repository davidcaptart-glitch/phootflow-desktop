"""VECTOR: la cuadrícula (sin Qt). `doc["grid"]` = {size, every, kind, angle}.

- `kind` "rect" = la de siempre: celdas cuadradas de `size`.
- `kind` "iso" = rejilla isométrica: líneas verticales y dos familias a ±`angle` grados (30 = isométrica; 26,57 = la de
  dos por uno de los dibujos de píxeles). `size` = el lado del rombo. Las tres familias pasan por los mismos puntos, que
  son los que atrae el imán: un cubo de lado 3 celdas cierra exacto.

El cero está en el (0, 0) del dibujo, como en la cuadrada."""
from __future__ import annotations

import math

DEFAULT = {"size": 10.0, "every": 10, "kind": "rect", "angle": 30.0}
KINDS = (("rect", "Cuadrada"), ("iso", "Isométrica"))
ANGLES = ((30.0, "30° · isométrica"), (26.565, "26,57° · dos por uno (píxeles)"))
A_MIN, A_MAX = 10.0, 60.0


def normalize(g) -> dict:
    g = dict(DEFAULT, **(g if isinstance(g, dict) else {}))
    for k, lo, hi in (("size", 0.01, 1e6), ("angle", A_MIN, A_MAX)):
        try:
            v = float(g[k])
        except (TypeError, ValueError):
            v = DEFAULT[k]
        g[k] = min(hi, max(lo, v)) if math.isfinite(v) else DEFAULT[k]
    try:
        g["every"] = max(1, int(g["every"]))
    except (TypeError, ValueError):
        g["every"] = DEFAULT["every"]
    if g["kind"] not in ("rect", "iso"):
        g["kind"] = "rect"
    return g


def iso(g) -> tuple[float, float] | None:
    """(ancho, alto) entre líneas de la isométrica: verticales cada `ancho`; inclinadas, cada `alto` en vertical."""
    if not g or g.get("kind") != "iso":
        return None
    a = math.radians(g.get("angle", 30.0))
    return g["size"] * math.cos(a), 2 * g["size"] * math.sin(a)


def nearest(step: tuple[float, float], x: float, y: float) -> tuple[float, float]:
    """El cruce más cercano. En la columna k los cruces están en y = (j + k/2) · alto."""
    w, h = step
    best = None
    k0 = math.floor(x / w)
    for k in (k0, k0 + 1):
        off = (k % 2) * h / 2
        p = (k * w, round((y - off) / h) * h + off)
        d = math.hypot(p[0] - x, p[1] - y)
        if best is None or d < best[0]:
            best = (d, p)
    return best[1]


def value(step: tuple[float, float], axis: str, v: float) -> float:
    """Para una guía: la columna (x) o la fila de cruces (y) más cercana."""
    s = step[0] if axis == "x" else step[1] / 2
    return round(v / s) * s


def constrain(g: dict, dx: float, dy: float) -> tuple[float, float]:
    """Dirección de la rejilla (±ángulo, vertical u horizontal) más parecida, con el largo que ya tenía."""
    a, n = math.radians(g["angle"]), math.hypot(dx, dy)
    t = math.atan2(dy, dx)
    dirs = [q + s for q in (0.0, a, math.pi / 2, -a) for s in (0.0, math.pi)]
    t = min(dirs, key=lambda q: abs(math.remainder(q - t, 2 * math.pi)))
    return n * math.cos(t), n * math.sin(t)


def lines(g: dict, box, step_k: int = 1) -> list[tuple[float, float, float, float, bool]]:
    """Segmentos (x0, y0, x1, y1, marcada) de la isométrica que cruzan `box`, uno de cada `step_k`."""
    w, h = iso(g)
    x0, y0, x1, y1 = box
    every, t = g["every"], math.tan(math.radians(g["angle"]))
    out = []
    for k in range(math.ceil(x0 / w / step_k), math.floor(x1 / w / step_k) + 1):
        k *= step_k
        out.append((k * w, y0, k * w, y1, k % every == 0))
    for s in (t, -t):                                            # y = s·x + j·alto
        c = [y - s * x for x in (x0, x1) for y in (y0, y1)]
        for j in range(math.ceil(min(c) / h / step_k), math.floor(max(c) / h / step_k) + 1):
            j *= step_k
            out.append((x0, s * x0 + j * h, x1, s * x1 + j * h, j % every == 0))
    return out
