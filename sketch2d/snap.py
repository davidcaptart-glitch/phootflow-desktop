"""Imanes exactos del croquis, sin Qt.

`snap(sk, p, radius, ref=None, kinds=None)` → el mejor `Snap` cerca de `p` (a menos de `radius`, en mm del croquis;
quien llama lo pasa desde píxeles de pantalla) o None. `candidates(...)` = todos, del mejor al peor.

Tipos (`KINDS`, por prioridad: con dos a la misma distancia gana el primero):
- `endpoint`: puntos sueltos y extremos de las curvas abiertas;
- `intersection`: cruces entre curvas (exactos en líneas, arcos y círculos; Newton con elipse y B-spline);
- `midpoint`: mitad de la longitud de líneas, arcos, arcos de elipse y B-splines;
- `center`: centros de círculos, arcos y elipses;
- `quadrant`: 0°, 90°, 180° y 270° de círculos y arcos; extremos de los ejes de la elipse;
- `tangent`: puntos de tangencia vistos desde `ref` (el punto de donde sale lo que se dibuja);
- `perpendicular`: pie de la perpendicular desde `ref`;
- `extension`: sobre la prolongación de una línea o del círculo de un arco, pasado su final;
- `nearest`: el punto más cercano de una curva (el último recurso).

Lo de construcción también imanta. `exclude` = ids que no cuentan (lo que se está dibujando).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import geom as GE
from . import intersect as IX
from . import model as M
from . import tol

KINDS = ("endpoint", "intersection", "midpoint", "center", "quadrant", "tangent", "perpendicular", "extension",
         "nearest")
PRIORITY = {k: i for i, k in enumerate(KINDS)}
WEAK = ("extension", "nearest")     # solo ganan si no hay ningún punto concreto a menos del radio


@dataclass
class Snap:
    kind: str
    p: tuple[float, float]
    ents: list[str] = field(default_factory=list)
    t: float | None = None        # parámetro en la primera entidad, si lo hay
    dist: float = 0.0


def _d(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def at_length(cv: GE.Curve, frac: float) -> float:
    """Parámetro a la fracción `frac` de la longitud (exacto en línea y arco; bisección en el resto)."""
    if isinstance(cv, (GE.Line, GE.Arc)):
        return cv.t0 + frac * (cv.t1 - cv.t0)
    total = cv.length()
    goal = frac * total
    a, b = cv.t0, cv.t1
    for _ in range(80):
        m = (a + b) / 2
        if cv.length(cv.t0, m) < goal:
            a = m
        else:
            b = m
        if (b - a) * math.hypot(*cv.tangent(m)) < tol.SOLVE:
            break
    return (a + b) / 2


def _near_box(box, p, r) -> bool:
    return box[0] - r <= p[0] <= box[2] + r and box[1] - r <= p[1] <= box[3] + r


def _tangent_points(cv: GE.Curve, q) -> list[float]:
    """Parámetros donde la recta desde q toca la curva tangente: (C(t) − q) × C'(t) = 0."""
    if isinstance(cv, GE.Arc):
        d = _d(q, cv.c)
        if d <= cv.r + tol.LINEAR:
            return []
        base = math.atan2(q[1] - cv.c[1], q[0] - cv.c[0])
        off = math.acos(cv.r / d)
        out = []
        for ang in (base + off, base - off):
            t = cv.param_of_angle(ang)
            if t is not None:
                out.append(t)
        return out
    if isinstance(cv, GE.Line):
        return []

    def f(t):
        p, d1 = cv.point(t), cv.tangent(t)
        return (p[0] - q[0]) * d1[1] - (p[1] - q[1]) * d1[0]
    return IX.roots(f, cv.t0, cv.t1, max(256, 64 * (len(cv.breaks()) + 1)))


def _perp_points(cv: GE.Curve, q) -> list[float]:
    """Parámetros del pie de la perpendicular desde q: (C(t) − q) · C'(t) = 0."""
    if isinstance(cv, GE.Line):
        t = cv.nearest(q)[0]
        return [t] if 0 < t < 1 else []
    if isinstance(cv, GE.Arc):
        if _d(q, cv.c) <= tol.LINEAR:
            return []
        base = math.atan2(q[1] - cv.c[1], q[0] - cv.c[0])
        return [t for t in (cv.param_of_angle(base), cv.param_of_angle(base + math.pi)) if t is not None]

    def f(t):
        p, d1 = cv.point(t), cv.tangent(t)
        return (p[0] - q[0]) * d1[0] + (p[1] - q[1]) * d1[1]
    return IX.roots(f, cv.t0, cv.t1, max(256, 64 * (len(cv.breaks()) + 1)))


def candidates(sk: dict, p, radius: float, ref=None, kinds=None, exclude=()) -> list[Snap]:
    kinds = set(kinds or KINDS)
    p = (float(p[0]), float(p[1]))
    out: list[Snap] = []

    def add(kind, q, ents, t=None):
        d = _d(p, q)
        if d <= radius and kind in kinds:
            out.append(Snap(kind, (q[0], q[1]), list(ents), t, d))

    ents = [e for e in sk["entities"] if e["id"] not in exclude]
    curves = []
    used = M.used_points(sk)
    for e in ents:
        if e["type"] == "point":
            if "endpoint" in kinds and e["id"] not in used:
                add("endpoint", tuple(e["p"]), [e["id"]])
            continue
        cv = GE.curve(sk, e)
        box = cv.bbox()
        curves.append((e, cv, box))
        near = _near_box(box, p, radius)
        if near and not cv.closed:
            a, b = cv.ends()
            add("endpoint", a, [e["id"]], cv.t0)
            add("endpoint", b, [e["id"]], cv.t1)
        if near and "midpoint" in kinds and not cv.closed:
            t = at_length(cv, 0.5)
            add("midpoint", cv.point(t), [e["id"]], t)
        if e["type"] in ("circle", "arc", "ellipse"):
            add("center", M.xy(sk, e["c"]), [e["id"]])
        if near and "quadrant" in kinds:
            if isinstance(cv, GE.Arc):
                for k in range(4):
                    t = cv.param_of_angle(k * math.pi / 2)
                    if t is not None:
                        add("quadrant", cv.point(t), [e["id"]], t)
            elif isinstance(cv, GE.Ellipse):
                for k in range(-4, 8):
                    t = k * math.pi / 2
                    if cv.t0 - tol.ANGULAR <= t <= cv.t1 + tol.ANGULAR:
                        add("quadrant", cv.point(t), [e["id"]], t)
        if ref is not None and "tangent" in kinds:
            for t in _tangent_points(cv, ref):
                add("tangent", cv.point(t), [e["id"]], t)
        if ref is not None and "perpendicular" in kinds:
            for t in _perp_points(cv, ref):
                add("perpendicular", cv.point(t), [e["id"]], t)
        if "extension" in kinds and not cv.closed:
            if isinstance(cv, GE.Line):
                d = cv.tangent(0)
                L2 = d[0] ** 2 + d[1] ** 2
                t = ((p[0] - cv.a[0]) * d[0] + (p[1] - cv.a[1]) * d[1]) / L2
                if t < 0 or t > 1:
                    add("extension", cv.point(t), [e["id"]], t)
            elif isinstance(cv, GE.Arc) and _d(p, cv.c) > tol.LINEAR:
                ang = math.atan2(p[1] - cv.c[1], p[0] - cv.c[0])
                if cv.param_of_angle(ang) is None:
                    add("extension", (cv.c[0] + cv.r * math.cos(ang), cv.c[1] + cv.r * math.sin(ang)), [e["id"]],
                        IX._arc_t(cv, ang, False))
        if near and "nearest" in kinds:
            t, q, _ = cv.nearest(p)
            add("nearest", q, [e["id"]], t)
    if "intersection" in kinds:
        close = [(e, cv) for e, cv, box in curves if _near_box(box, p, radius)]
        for i, (e1, c1) in enumerate(close):
            for e2, c2 in close[i + 1:]:
                for h in IX.intersect(c1, c2):
                    add("intersection", h.p, [e1["id"], e2["id"]], h.t1)
            for h in IX.self_intersect(c1):
                add("intersection", h.p, [e1["id"]], h.t1)
    # una prolongación que cae sobre otra curva ya es su intersección prolongada: se deja; lo repetido, fuera
    out.sort(key=lambda s: (s.kind in WEAK, round(s.dist / max(radius, 1e-300) * 8), PRIORITY[s.kind], s.dist))
    uniq: list[Snap] = []
    for s in out:
        if not any(u.kind == s.kind and _d(u.p, s.p) <= tol.LINEAR for u in uniq):
            uniq.append(s)
    return uniq


def snap(sk: dict, p, radius: float, ref=None, kinds=None, exclude=()) -> Snap | None:
    """El mejor imán: un punto concreto antes que prolongación o punto más cercano; entre ellos, el más cercano por
    franjas de un octavo del radio y, dentro de la franja, por prioridad."""
    c = candidates(sk, p, radius, ref, kinds, exclude)
    return c[0] if c else None
