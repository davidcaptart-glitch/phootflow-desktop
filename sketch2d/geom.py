"""Cada entidad del croquis como curva exacta, sin Qt.

`curve(sk, ent)` → objeto con `t0`, `t1` (dominio), `point(t)`, `tangent(t)` (derivada respecto a t), `length()`,
`bbox()`, `nearest(p)` → (t, punto, distancia) y `closed`. Parámetros:
- línea: t ∈ [0, 1] de `a` a `b`;
- círculo: t ∈ [0, 1] = ángulo 2πt desde +x, antihorario;
- arco: t ∈ [0, 1] = de `s` a `e` en su sentido (`ccw`);
- elipse: su parámetro angular t ∈ [t0, t1] (antihorario; t1 < t0 da la vuelta por 2π);
- B-spline: su dominio de nudos [u_p, u_n], racional si tiene pesos (de Boor en coordenadas homogéneas).

Lo analítico es exacto en forma cerrada (longitud y caja de línea, arco y círculo; caja de la elipse). Longitud de
elipse y B-spline: Gauss–Legendre adaptativo a 1e-12 relativo. Punto más cercano: exacto en línea, arco y círculo;
en elipse y B-spline, muestreo + Newton a `tol.SOLVE`.
"""
from __future__ import annotations

import math

from . import model as M
from . import tol

# Gauss–Legendre de 5 puntos en [-1, 1]
_GL = ((0.0, 0.5688888888888889), (-0.5384693101056831, 0.47862867049936647),
       (0.5384693101056831, 0.47862867049936647), (-0.906179845938664, 0.23692688505618908),
       (0.906179845938664, 0.23692688505618908))


def _gl(f, a: float, b: float) -> float:
    h, m = (b - a) / 2, (a + b) / 2
    return h * sum(w * f(m + h * x) for x, w in _GL)


def _integrate(f, a: float, b: float, rel: float = 1e-12, depth: int = 0, floor: float = 0.0) -> float:
    """`floor` = error absoluto que ya vale: sin él, una integral que da casi cero no llega nunca a su error relativo y se parte
    sin fin. Quien integra algo que cambia de signo tiene que darlo."""
    whole = _gl(f, a, b)
    m = (a + b) / 2
    left, right = _gl(f, a, m), _gl(f, m, b)
    if depth > 40 or abs(left + right - whole) <= max(rel * abs(whole), floor, 1e-300):
        return left + right
    return _integrate(f, a, m, rel, depth + 1, floor) + _integrate(f, m, b, rel, depth + 1, floor)


class Curve:
    """Base: lo numérico que vale para cualquier curva (las analíticas lo sustituyen por su forma cerrada)."""
    t0, t1, closed = 0.0, 1.0, False

    def point(self, t: float) -> tuple[float, float]:
        raise NotImplementedError

    def tangent(self, t: float) -> tuple[float, float]:
        raise NotImplementedError

    def ends(self):
        return self.point(self.t0), self.point(self.t1)

    def samples(self, n: int = 64) -> list[float]:
        return [self.t0 + (self.t1 - self.t0) * i / n for i in range(n + 1)]

    def length(self, a: float | None = None, b: float | None = None) -> float:
        a = self.t0 if a is None else a
        b = self.t1 if b is None else b
        cuts = sorted({a, b} | {t for t in self.breaks() if a < t < b})
        return sum(_integrate(lambda t: math.hypot(*self.tangent(t)), x, y) for x, y in zip(cuts, cuts[1:]))

    def breaks(self) -> list[float]:
        """Parámetros donde la curva puede no ser suave (nudos de una B-spline)."""
        return []

    def nearest(self, p) -> tuple[float, tuple[float, float], float]:
        px, py = float(p[0]), float(p[1])
        best = None
        for t in self.samples(max(64, 16 * (len(self.breaks()) + 1))):
            q = self.point(t)
            d = math.hypot(q[0] - px, q[1] - py)
            if best is None or d < best[2]:
                best = (t, q, d)
        t = best[0]
        h = (self.t1 - self.t0) * 1e-7
        for _ in range(60):                      # Newton sobre f(t) = (C(t) − p) · C'(t)
            q, d1 = self.point(t), self.tangent(t)
            d1b, d1a = self.tangent(min(self.t1, t + h)), self.tangent(max(self.t0, t - h))
            span = min(self.t1, t + h) - max(self.t0, t - h)
            d2 = ((d1b[0] - d1a[0]) / span, (d1b[1] - d1a[1]) / span)
            f = (q[0] - px) * d1[0] + (q[1] - py) * d1[1]
            fp = d1[0] ** 2 + d1[1] ** 2 + (q[0] - px) * d2[0] + (q[1] - py) * d2[1]
            if fp == 0:
                break
            nt = min(self.t1, max(self.t0, t - f / fp))
            moved = math.hypot(*self.tangent(t)) * abs(nt - t)
            t = nt
            if moved < tol.SOLVE:
                break
        q = self.point(t)
        cand = [(t, q, math.hypot(q[0] - px, q[1] - py))]
        if not self.closed:
            for te in (self.t0, self.t1):
                e = self.point(te)
                cand.append((te, e, math.hypot(e[0] - px, e[1] - py)))
        return min(cand, key=lambda c: c[2])

    def bbox(self) -> tuple[float, float, float, float]:
        """Caja exacta: extremos + ceros de la derivada en cada eje (biseción hasta `tol.SOLVE`)."""
        ts = self.samples(max(128, 32 * (len(self.breaks()) + 1)))
        xs, ys = [], []
        for t in (self.t0, self.t1):
            x, y = self.point(t)
            xs.append(x)
            ys.append(y)
        for axis, acc in ((0, xs), (1, ys)):
            prev_t, prev_d = ts[0], self.tangent(ts[0])[axis]
            for t in ts[1:]:
                d = self.tangent(t)[axis]
                if prev_d == 0:
                    acc.append(self.point(prev_t)[axis])
                elif prev_d * d < 0:
                    a, b, da = prev_t, t, prev_d
                    for _ in range(200):
                        m = (a + b) / 2
                        dm = self.tangent(m)[axis]
                        if da * dm <= 0:
                            b = m
                        else:
                            a, da = m, dm
                        if b - a < 1e-15 * max(1.0, abs(b)):
                            break
                    acc.append(self.point((a + b) / 2)[axis])
                prev_t, prev_d = t, d
        return min(xs), min(ys), max(xs), max(ys)


class Line(Curve):
    def __init__(self, a, b):
        self.a, self.b = (float(a[0]), float(a[1])), (float(b[0]), float(b[1]))

    def point(self, t):
        return self.a[0] + t * (self.b[0] - self.a[0]), self.a[1] + t * (self.b[1] - self.a[1])

    def tangent(self, t):
        return self.b[0] - self.a[0], self.b[1] - self.a[1]

    def length(self, a=None, b=None):
        a = 0.0 if a is None else a
        b = 1.0 if b is None else b
        return math.hypot(*self.tangent(0)) * abs(b - a)

    def bbox(self):
        return (min(self.a[0], self.b[0]), min(self.a[1], self.b[1]), max(self.a[0], self.b[0]),
                max(self.a[1], self.b[1]))

    def nearest(self, p):
        dx, dy = self.tangent(0)
        L2 = dx * dx + dy * dy
        t = min(1.0, max(0.0, ((p[0] - self.a[0]) * dx + (p[1] - self.a[1]) * dy) / L2))
        q = self.point(t)
        return t, q, math.hypot(q[0] - p[0], q[1] - p[1])


class Arc(Curve):
    """Arco de circunferencia (o el círculo entero, `closed`) de ángulo a0 con barrido `sweep` (con signo)."""

    def __init__(self, c, r: float, a0: float, sweep: float, closed: bool = False):
        self.c, self.r, self.a0, self.sweep, self.closed = (float(c[0]), float(c[1])), float(r), a0, sweep, closed

    def angle(self, t):
        return self.a0 + t * self.sweep

    def point(self, t):
        a = self.angle(t)
        return self.c[0] + self.r * math.cos(a), self.c[1] + self.r * math.sin(a)

    def tangent(self, t):
        a = self.angle(t)
        k = self.r * self.sweep
        return -k * math.sin(a), k * math.cos(a)

    def length(self, a=None, b=None):
        a = 0.0 if a is None else a
        b = 1.0 if b is None else b
        return self.r * abs(self.sweep) * abs(b - a)

    def param_of_angle(self, ang: float) -> float | None:
        """t del ángulo `ang` si cae en el arco (None si no)."""
        if self.closed:
            return (ang - self.a0) % tol.TAU / tol.TAU
        d = (ang - self.a0) % tol.TAU if self.sweep > 0 else (self.a0 - ang) % tol.TAU
        t = d / abs(self.sweep)
        if t <= 1 + tol.ANGULAR:
            return min(1.0, t)
        if tol.TAU - d <= tol.ANGULAR:          # justo antes del inicio
            return 0.0
        return None

    def bbox(self):
        pts = [self.point(0), self.point(1)]
        for k in range(4):
            t = self.param_of_angle(k * math.pi / 2)
            if t is not None:
                pts.append(self.point(t))
        return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))

    def nearest(self, p):
        ang = math.atan2(p[1] - self.c[1], p[0] - self.c[0])
        cand = []
        t = self.param_of_angle(ang)
        if t is not None:
            cand.append(t)
        if not self.closed:
            cand += [0.0, 1.0]
        best = None
        for t in cand:
            q = self.point(t)
            d = math.hypot(q[0] - p[0], q[1] - p[1])
            if best is None or d < best[2]:
                best = (t, q, d)
        return best


class Ellipse(Curve):
    def __init__(self, c, major, ratio: float, t0: float, t1: float):
        self.c = (float(c[0]), float(c[1]))
        self.M = (float(major[0]), float(major[1]))
        self.m = (-self.M[1] * ratio, self.M[0] * ratio)       # semieje menor: el mayor girado 90°, escalado
        self.t0 = float(t0)
        t1 = float(t1)
        if t1 <= self.t0:                                     # las vueltas que falten, de golpe: con un número enorme, de una en una no acaba
            t1 += math.floor((self.t0 - t1) / tol.TAU) * tol.TAU
            if t1 <= self.t0:
                t1 += tol.TAU
        self.t1 = t1
        self.closed = abs((self.t1 - self.t0) - tol.TAU) <= tol.ANGULAR

    def point(self, t):
        ct, st = math.cos(t), math.sin(t)
        return self.c[0] + self.M[0] * ct + self.m[0] * st, self.c[1] + self.M[1] * ct + self.m[1] * st

    def tangent(self, t):
        ct, st = math.cos(t), math.sin(t)
        return -self.M[0] * st + self.m[0] * ct, -self.M[1] * st + self.m[1] * ct

    def bbox(self):
        pts = [self.point(self.t0), self.point(self.t1)]
        for axis in (0, 1):
            base = math.atan2(self.m[axis], self.M[axis])        # derivada del eje = 0
            for k in range(-2, 4):
                t = base + k * math.pi
                if self.t0 - tol.ANGULAR <= t <= self.t1 + tol.ANGULAR:
                    pts.append(self.point(t))
        return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


class BSpline(Curve):
    def __init__(self, degree: int, poles, knots, weights=None):
        self.p = int(degree)
        self.knots = [float(k) for k in knots]
        w = weights or [1.0] * len(poles)
        self.H = [(float(x) * wi, float(y) * wi, float(wi)) for (x, y), wi in zip(poles, w)]   # homogéneas
        self.rational = weights is not None
        self.t0, self.t1 = self.knots[self.p], self.knots[len(poles)]
        self.closed = False
        # derivada (grado p − 1) de las homogéneas
        p, U = self.p, self.knots
        self.dH = []
        for i in range(len(self.H) - 1):
            den = U[i + p + 1] - U[i + 1]
            k = p / den if den > 0 else 0.0
            self.dH.append(tuple(k * (b - a) for a, b in zip(self.H[i], self.H[i + 1])))
        self.dknots = U[1:-1]

    def breaks(self):
        return sorted({u for u in self.knots if self.t0 < u < self.t1})

    @staticmethod
    def _span(U, p, n, t):
        if t >= U[n]:
            k = n - 1
            while k > p and U[k] == U[k + 1]:
                k -= 1
            return k
        lo, hi = p, n
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if U[mid] <= t:
                lo = mid
            else:
                hi = mid
        return lo

    @classmethod
    def _deboor(cls, H, U, p, t):
        n = len(H)
        if p == 0:
            k = cls._span(U, 0, n, t)
            return H[k]
        k = cls._span(U, p, n, t)
        d = [list(H[j + k - p]) for j in range(p + 1)]
        for r in range(1, p + 1):
            for j in range(p, r - 1, -1):
                i = j + k - p
                den = U[i + p - r + 1] - U[i]
                a = (t - U[i]) / den if den > 0 else 0.0
                d[j] = [(1 - a) * x0 + a * x1 for x0, x1 in zip(d[j - 1], d[j])]
        return d[p]

    def _h(self, t):
        return self._deboor(self.H, self.knots, self.p, min(self.t1, max(self.t0, t)))

    def point(self, t):
        x, y, w = self._h(t)
        return x / w, y / w

    def tangent(self, t):
        t = min(self.t1, max(self.t0, t))
        x, y, w = self._deboor(self.H, self.knots, self.p, t)
        dx, dy, dw = self._deboor(self.dH, self.dknots, self.p - 1, t)
        cx, cy = x / w, y / w
        return (dx - dw * cx) / w, (dy - dw * cy) / w


def curve(sk: dict, ent: dict) -> Curve:
    t = ent["type"]
    if t == "line":
        return Line(M.xy(sk, ent["a"]), M.xy(sk, ent["b"]))
    if t == "circle":
        return Arc(M.xy(sk, ent["c"]), ent["r"], 0.0, tol.TAU, closed=True)
    if t == "arc":
        c, s, e = M.xy(sk, ent["c"]), M.xy(sk, ent["s"]), M.xy(sk, ent["e"])
        a0 = math.atan2(s[1] - c[1], s[0] - c[0])
        a1 = math.atan2(e[1] - c[1], e[0] - c[0])
        sweep = (a1 - a0) % tol.TAU if ent.get("ccw", True) else -((a0 - a1) % tol.TAU)
        return Arc(c, math.hypot(s[0] - c[0], s[1] - c[1]), a0, sweep)
    if t == "ellipse":
        return Ellipse(M.xy(sk, ent["c"]), ent["major"], ent["ratio"], ent.get("t0", 0.0),
                       ent.get("t1", tol.TAU))
    if t == "bspline":
        return BSpline(ent["degree"], ent["poles"], ent["knots"], ent.get("weights"))
    raise ValueError(f"«{t}» no es una curva")


def bbox(sk: dict, include_construction: bool = False) -> tuple[float, float, float, float] | None:
    """Caja de todo el croquis (sin lo de construcción, salvo que se pida)."""
    boxes = [curve(sk, e).bbox() for e in M.curves(sk, include_construction)]
    used = M.used_points(sk)
    boxes += [(x, y, x, y) for e in sk["entities"] if e["type"] == "point"
              and (include_construction or not e.get("construction")) and e["id"] not in used
              for x, y in [e["p"]]]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
