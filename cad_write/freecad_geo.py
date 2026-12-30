"""Quitar de un croquis lo que sobra (sin Qt): FreeCAD da por error una relación que ya se deduce de las demás.

Se mira con el rango: cada relación, en el orden en que va, se queda solo si añade algo a las anteriores, con el croquis en su sitio.
"""
from __future__ import annotations

import math

import numpy as np

EPS, STEP = 1e-6, 1e-6


def keep(geo: list[tuple], cons: list[tuple]) -> list[tuple]:
    """`geo` = [(clase, datos, auxiliar)]; `cons` = [(nombre, clase, [(línea, punto)…], valor, cuenta)]. Las que hacen falta, en su orden."""
    x, at = [], []
    for kind, d, _ in geo:
        at.append(len(x))
        x += {"line": lambda: [*d[0][:2], *d[1][:2]], "circle": lambda: [*d[0][:2], d[1]], "arc": lambda: [*d[0][:2], *d[1:]], "point": lambda: [*d[0][:2]]}[kind]()
    x = np.array(x, float)
    base, out = np.zeros((0, len(x))), []
    for c in cons:
        rows = _slope(lambda v, c=c: _error(geo, at, v, c), x)
        new = 0
        for r in rows:
            size = np.linalg.norm(r)
            if size < EPS:
                continue
            r = r / size
            for _ in range(2):                              # dos pasadas: una sola deja restos
                r = r - base.T @ (base @ r)
            if np.linalg.norm(r) > EPS * 10:
                base = np.vstack([base, r / np.linalg.norm(r)])
                new += 1
        if new:
            out.append(c)
    return out


def _slope(f, x) -> list:
    n = len(f(x))
    J = np.zeros((n, len(x)))
    for i in range(len(x)):
        h = STEP * max(1.0, abs(x[i]))
        a, b = x.copy(), x.copy()
        a[i] += h
        b[i] -= h
        J[:, i] = (np.array(f(a)) - np.array(f(b))) / (2 * h)
    return list(J)


def _error(geo, at, x, c) -> list[float]:
    kind, refs = c[1], c[2]

    def v(g):
        return x[at[g]:]

    def pt(r):
        g, p = r
        d, k = v(g), geo[g][0]
        if k == "line":
            return d[2 * (p - 1)], d[2 * (p - 1) + 1]
        if k == "arc" and p in (1, 2):
            return d[0] + d[2] * math.cos(d[2 + p]), d[1] + d[2] * math.sin(d[2 + p])
        return d[0], d[1]

    def way(g):
        d = v(g)
        return d[2] - d[0], d[3] - d[1]

    def off(p, g):
        d, (u, w) = v(g), way(g)
        return ((p[0] - d[0]) * w - (p[1] - d[1]) * u) / math.hypot(u, w)

    def heading(r):
        """La tangente en la punta de una línea o un arco."""
        g, p = r
        if geo[g][0] == "line":
            return way(g)
        t = v(g)[2 + p]
        return -math.sin(t), math.cos(t)
    K = [geo[g][0] for g, _ in refs]
    if kind == "Coincident":
        a, b = map(pt, refs)
        return [a[0] - b[0], a[1] - b[1]]
    if kind in ("Horizontal", "Vertical"):
        k = 1 if kind == "Horizontal" else 0
        a, b = (pt(refs[0]), pt(refs[1])) if len(refs) == 2 else (pt((refs[0][0], 1)), pt((refs[0][0], 2)))
        return [a[k] - b[k]]
    if kind in ("DistanceX", "DistanceY"):
        k = int(kind == "DistanceY")
        return [pt(refs[0])[k] if len(refs) == 1 else pt(refs[1])[k] - pt(refs[0])[k]]
    if kind == "Distance":
        return [math.dist(*map(pt, refs)) if refs[1][1] else off(pt(refs[0]), refs[1][0])]
    if kind in ("Radius", "Diameter"):
        return [v(refs[0][0])[2]]
    if kind == "PointOnObject":
        p, g = pt(refs[0]), refs[1][0]
        return [off(p, g) if K[1] == "line" else math.dist(p, v(g)[:2]) - v(g)[2]]
    if kind == "Equal":
        a, b = (math.hypot(*way(g)) if k == "line" else v(g)[2] for (g, _), k in zip(refs, K))
        return [a - b]
    if kind in ("Parallel", "Perpendicular", "Angle"):
        (a, b), (p, q) = way(refs[0][0]), way(refs[1][0])
        cross, dot = a * q - b * p, a * p + b * q
        return [dot / math.hypot(a, b) / math.hypot(p, q) if kind == "Perpendicular" else cross / math.hypot(a, b) / math.hypot(p, q) if kind == "Parallel"
                else math.atan2(cross, dot)]
    if kind == "Symmetric":
        a, b = pt(refs[0]), pt(refs[1])
        if refs[2][1]:
            m = pt(refs[2])
            return [a[0] + b[0] - 2 * m[0], a[1] + b[1] - 2 * m[1]]
        u, w = way(refs[2][0])
        return [off(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), refs[2][0]), ((b[0] - a[0]) * u + (b[1] - a[1]) * w) / math.hypot(u, w)]
    if refs[0][1]:                                          # tangentes en su punta
        a, b = map(pt, refs)
        (p, q), (u, w) = map(heading, refs)
        return [a[0] - b[0], a[1] - b[1], (p * w - q * u) / math.hypot(p, q) / math.hypot(u, w)]
    if "line" in K:
        ln, r = (refs[0][0], refs[1][0]) if K[0] == "line" else (refs[1][0], refs[0][0])
        return [abs(off(v(r)[:2], ln)) - v(r)[2]]
    a, b = v(refs[0][0]), v(refs[1][0])
    d = math.dist(a[:2], b[:2])
    inside = abs(d - abs(a[2] - b[2])) < abs(d - a[2] - b[2])
    return [d - abs(a[2] - b[2]) if inside else d - a[2] - b[2]]
