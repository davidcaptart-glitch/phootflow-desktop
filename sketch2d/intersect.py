"""Intersecciones exactas entre curvas del croquis, sin Qt.

`intersect(c1, c2, bounded=True)` → lista de `Hit(t1, t2, p)` ordenada por `t1`, sin repetidos (a `tol.LINEAR`).
- Línea con línea, línea con arco/círculo y arco con arco: forma cerrada (doble precisión, sin iterar).
- Con elipse o B-spline: candidatos por la caja de tramos de la curva muestreada y Newton en las dos variables hasta
  `tol.SOLVE`; un roce tangente se acepta si queda a menos de `tol.LINEAR`.
- `bounded=False`: la línea como recta infinita y el arco como su círculo entero (para alargar y prolongar). En ese
  caso t de una línea puede salir de [0, 1] y el de un arco va en unidades de su barrido desde el inicio (> 1 =
  pasado el final).

Para piezas a 100 m del origen las fórmulas se calculan respecto a un punto de las curvas (`_origin`), no al 0.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import geom as GE
from . import tol


@dataclass
class Hit:
    t1: float
    t2: float
    p: tuple[float, float]


def _line_t_ok(cv: GE.Line, t: float, bounded: bool) -> float | None:
    if not bounded:
        return t
    slack = tol.LINEAR / max(cv.length(), 1e-300)
    if -slack <= t <= 1 + slack:
        return min(1.0, max(0.0, t))
    return None


def _arc_t(cv: GE.Arc, ang: float, bounded: bool) -> float | None:
    """t del ángulo en el arco. Sin acotar: medido en su sentido desde el inicio, en unidades de su barrido
    (> 1 = pasado el final; un círculo da siempre [0, 1))."""
    if bounded:
        return cv.param_of_angle(ang)
    d = (ang - cv.a0) % tol.TAU if cv.sweep > 0 else (cv.a0 - ang) % tol.TAU
    return d / abs(cv.sweep)


def line_line(a: GE.Line, b: GE.Line, bounded=True) -> list[Hit]:
    d1, d2 = a.tangent(0), b.tangent(0)
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) <= math.hypot(*d1) * math.hypot(*d2) * tol.ANGULAR:
        return []                                            # paralelas (o la misma recta: sin punto único)
    wx, wy = b.a[0] - a.a[0], b.a[1] - a.a[1]
    t = (wx * d2[1] - wy * d2[0]) / den
    u = (wx * d1[1] - wy * d1[0]) / den
    t, u = _line_t_ok(a, t, bounded), _line_t_ok(b, u, bounded)
    if t is None or u is None:
        return []
    return [Hit(t, u, a.point(t))]


def line_arc(a: GE.Line, c: GE.Arc, bounded=True, swap=False) -> list[Hit]:
    d = a.tangent(0)
    L2 = d[0] ** 2 + d[1] ** 2
    fx, fy = a.a[0] - c.c[0], a.a[1] - c.c[1]
    # pie de la perpendicular desde el centro, y media cuerda
    tm = -(fx * d[0] + fy * d[1]) / L2
    hx, hy = fx + tm * d[0], fy + tm * d[1]
    h2 = hx * hx + hy * hy
    r2 = c.r * c.r
    if h2 > r2:
        if math.sqrt(h2) - c.r > tol.LINEAR:
            return []
        dts = [0.0]                                          # tangente (a la tolerancia)
    else:
        half = math.sqrt(r2 - h2) / math.sqrt(L2)
        dts = [-half, half] if half * math.sqrt(L2) > tol.LINEAR else [0.0]
    out = []
    for dt in dts:
        t = _line_t_ok(a, tm + dt, bounded)
        if t is None:
            continue
        p = a.point(tm + dt)
        ang = math.atan2(p[1] - c.c[1], p[0] - c.c[0])
        u = _arc_t(c, ang, bounded)
        if u is None:
            continue
        q = c.point(u)
        out.append(Hit(u, t, q) if swap else Hit(t, u, q))
    return out


def arc_arc(a: GE.Arc, b: GE.Arc, bounded=True) -> list[Hit]:
    dx, dy = b.c[0] - a.c[0], b.c[1] - a.c[1]
    d = math.hypot(dx, dy)
    if d <= tol.LINEAR:
        return []                                            # concéntricos
    if d > a.r + b.r + tol.LINEAR or d < abs(a.r - b.r) - tol.LINEAR:
        return []
    x = (d * d + a.r * a.r - b.r * b.r) / (2 * d)
    h2 = a.r * a.r - x * x
    h = math.sqrt(h2) if h2 > 0 else 0.0
    ux, uy = dx / d, dy / d
    bx, by = a.c[0] + x * ux, a.c[1] + x * uy
    pts = [(bx - h * uy, by + h * ux), (bx + h * uy, by - h * ux)] if h > tol.LINEAR else [(bx, by)]
    out = []
    for p in pts:
        t = _arc_t(a, math.atan2(p[1] - a.c[1], p[0] - a.c[0]), bounded)
        u = _arc_t(b, math.atan2(p[1] - b.c[1], p[0] - b.c[0]), bounded)
        if t is not None and u is not None:
            out.append(Hit(t, u, a.point(t)))
    return out


def _segments(cv: GE.Curve, n: int):
    ts = cv.samples(n)
    pts = [cv.point(t) for t in ts]
    return [(ts[i], ts[i + 1], pts[i], pts[i + 1]) for i in range(n)]


def _overlap(s, r, pad):
    (_, _, p0, p1), (_, _, q0, q1) = s, r
    return not (max(p0[0], p1[0]) + pad < min(q0[0], q1[0]) or max(q0[0], q1[0]) + pad < min(p0[0], p1[0])
                or max(p0[1], p1[1]) + pad < min(q0[1], q1[1]) or max(q0[1], q1[1]) + pad < min(p0[1], p1[1]))


def _near(segs, others):
    """Los tramos que tocan la caja de los otros: los demás no pueden cruzarse. El margen es el más grande de `numeric`."""
    if not segs or not others:
        return []
    pad = 0.25 * max(math.hypot(s[3][0] - s[2][0], s[3][1] - s[2][1]) for g in (segs, others) for s in g) + tol.LINEAR
    xs, ys = ([p[k] for s in others for p in s[2:]] for k in (0, 1))
    box = (0, 0, (min(xs), min(ys)), (max(xs), max(ys)))
    return [s for s in segs if _overlap(s, box, pad)]


def _turning(cv: GE.BSpline) -> float:
    """Lo que gira su polígono de control: la curva nunca gira más (pesos positivos)."""
    P = [(x / w, y / w) for x, y, w in cv.H]
    d = [(q[0] - p[0], q[1] - p[1]) for p, q in zip(P, P[1:]) if math.dist(p, q) > 1e-12]
    return sum(abs(math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1])) for a, b in zip(d, d[1:]))


def _clamp(cv, t):
    if cv.closed:
        span = cv.t1 - cv.t0
        return cv.t0 + (t - cv.t0) % span
    return min(cv.t1, max(cv.t0, t))


def numeric(a: GE.Curve, b: GE.Curve) -> list[Hit]:
    """Cualquier par de curvas acotadas: candidatos por tramos y Newton (Gauss–Newton si se acerca a tangente)."""
    na = max(96, 24 * (len(a.breaks()) + 1))
    nb = max(96, 24 * (len(b.breaks()) + 1))
    sa, sb = _segments(a, na), _segments(b, nb)
    sa, sb = _near(sa, sb), _near(sb, sa)
    out: list[Hit] = []
    for s in sa:
        pad = 0.25 * math.hypot(s[3][0] - s[2][0], s[3][1] - s[2][1]) + tol.LINEAR
        for r in sb:
            if not _overlap(s, r, pad):
                continue
            t, u = (s[0] + s[1]) / 2, (r[0] + r[1]) / 2
            ok = False
            for _ in range(80):
                p, q = a.point(t), b.point(u)
                fx, fy = p[0] - q[0], p[1] - q[1]
                if math.hypot(fx, fy) < tol.SOLVE:
                    ok = True
                    break
                da, db = a.tangent(t), b.tangent(u)
                # F(t, u) = A(t) − B(u); J = [A', −B']
                j11, j12, j21, j22 = da[0], -db[0], da[1], -db[1]
                det = j11 * j22 - j12 * j21
                if abs(det) > 1e-300:
                    dt = (fx * j22 - fy * j12) / det
                    du = (j11 * fy - j21 * fx) / det
                else:                                        # paralelas: bajar la distancia por el gradiente
                    g1 = fx * j11 + fy * j21
                    g2 = fx * j12 + fy * j22
                    n2 = g1 * g1 + g2 * g2
                    if n2 == 0:
                        break
                    k = (fx * fx + fy * fy) / n2 / 2
                    dt, du = k * g1, k * g2
                nt, nu = _clamp(a, t - dt), _clamp(b, u - du)
                if abs(nt - t) < 1e-16 and abs(nu - u) < 1e-16:
                    break
                t, u = nt, nu
            p, q = a.point(t), b.point(u)
            if ok or math.hypot(p[0] - q[0], p[1] - q[1]) <= tol.LINEAR:
                if not any(math.hypot(h.p[0] - p[0], h.p[1] - p[1]) <= tol.LINEAR for h in out):
                    out.append(Hit(t, u, ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)))
    return out


def intersect(a: GE.Curve, b: GE.Curve, bounded: bool = True) -> list[Hit]:
    if isinstance(a, GE.Line) and isinstance(b, GE.Line):
        hits = line_line(a, b, bounded)
    elif isinstance(a, GE.Line) and isinstance(b, GE.Arc):
        hits = line_arc(a, b, bounded)
    elif isinstance(a, GE.Arc) and isinstance(b, GE.Line):
        hits = line_arc(b, a, bounded, swap=True)
    elif isinstance(a, GE.Arc) and isinstance(b, GE.Arc):
        hits = arc_arc(a, b, bounded)
    else:
        hits = numeric(a, b)
    uniq: list[Hit] = []
    for h in hits:
        if not any(math.hypot(h.p[0] - k.p[0], h.p[1] - k.p[1]) <= tol.LINEAR for k in uniq):
            uniq.append(h)
    return sorted(uniq, key=lambda h: h.t1)


def self_intersect(cv: GE.Curve) -> list[Hit]:
    """Cruces de una curva consigo misma (solo B-spline: las demás no se cruzan). Que el final toque el inicio (una
    B-spline cerrada) no es un cruce."""
    if not isinstance(cv, GE.BSpline):
        return []
    if all(h[2] > 0 for h in cv.H) and _turning(cv) < math.pi - 1e-6:
        return []                                            # sin dar media vuelta no se puede volver a pasar por el mismo sitio
    n = max(96, 24 * (len(cv.breaks()) + 1))
    segs = _segments(cv, n)
    out: list[Hit] = []
    span = cv.t1 - cv.t0
    for i, s in enumerate(segs):
        for r in segs[i + 2:]:
            if not _overlap(s, r, tol.LINEAR):
                continue
            for h in numeric(_Window(cv, s[0], s[1]), _Window(cv, r[0], r[1])):
                ends = sorted((h.t1, h.t2))
                closing = abs(ends[0] - cv.t0) <= span * 1e-9 and abs(ends[1] - cv.t1) <= span * 1e-9
                if abs(h.t1 - h.t2) > span * 1e-9 and not closing and not any(
                        math.hypot(h.p[0] - k.p[0], h.p[1] - k.p[1]) <= tol.LINEAR for k in out):
                    out.append(h)
    return out


class _Window(GE.Curve):
    """Un trozo [t0, t1] de una curva, con su mismo parámetro."""

    def __init__(self, cv, t0, t1):
        self.cv, self.t0, self.t1 = cv, t0, t1

    def point(self, t):
        return self.cv.point(t)

    def tangent(self, t):
        return self.cv.tangent(t)


def roots(f, t0: float, t1: float, n: int = 256) -> list[float]:
    """Ceros de f en [t0, t1]: cambios de signo en una malla de n tramos afinados por bisección."""
    out = []
    prev_t, prev_f = t0, f(t0)
    if prev_f == 0:
        out.append(t0)
    for i in range(1, n + 1):
        t = t0 + (t1 - t0) * i / n
        v = f(t)
        if v == 0:
            out.append(t)
        elif prev_f * v < 0:
            a, b, fa = prev_t, t, prev_f
            for _ in range(200):
                m = (a + b) / 2
                fm = f(m)
                if fa * fm <= 0:
                    b = m
                else:
                    a, fa = m, fm
                if b - a <= 1e-15 * max(1.0, abs(a)):
                    break
            out.append((a + b) / 2)
        prev_t, prev_f = t, v
    return out
