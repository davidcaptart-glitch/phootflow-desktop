"""Las curvas del croquis que no resuelve `forms.solve` (la elipse y la curva libre), sin Qt: qué cambia al tirar de ellas y cómo siguen a lo que tienen al lado.

El solucionador mueve puntos y radios. Los ejes de una elipse y los polos de una B-spline van aquí, y con dos reglas: **un contorno cerrado no se abre** y **lo que
era tangente lo sigue siendo**. Donde un tramo se une con otro, o con la línea de al lado, el polo y sus vecinos se mueven juntos o solo a lo largo de la tangente.
"""
from __future__ import annotations

import math

import numpy as np

from sketch2d import geom as GE
from sketch2d import model as M
from sketch2d import tol
from sketch2d.spline import _basis

SAME = 2 * tol.LINEAR                                          # mm: dos extremos que son el mismo
SMOOTH = 2e-3                                                  # rad: menos de esto entre dos tangentes no es una esquina
TIP = 0.08                                                     # tan cerca de una punta suelta, se tira de la punta
WHOLE = {"ellipse": "un arco de elipse", "bspline": "una curva libre"}


class Stuck(ValueError):
    """No puede ir ahí, y por qué."""


# ---------------------------------------------------------------------------------------------- extremos
def ends(sk: dict, e: dict) -> list:
    """[(punto, tangente)] del principio y del final; vacío si da la vuelta entera."""
    if e["type"] in ("point", "circle"):
        return []
    c = GE.curve(sk, e)
    return [] if c.closed else [(tuple(map(float, c.point(t))), tuple(map(float, c.tangent(t)))) for t in (c.t0, c.t1)]


def _near(p, q) -> bool:
    return abs(p[0] - q[0]) <= SAME and abs(p[1] - q[1]) <= SAME


def _smooth(u, v) -> bool:
    n = math.hypot(*u) * math.hypot(*v)
    return n > 1e-18 and abs(u[0] * v[1] - u[1] * v[0]) <= SMOOTH * n


def links(sk: dict, only: str = "") -> list:
    """Dónde se toca una elipse o una curva libre con otra cosa: [(curva, extremo 0/1, la otra, su extremo, ¿tangentes?)]."""
    soft = [e for e in sk["entities"] if e["type"] in WHOLE and (not only or e["id"] == only)]
    if not soft:
        return []
    every, out = [(e, k, *q) for e in sk["entities"] for k, q in enumerate(ends(sk, e))], []
    for e, k, p, u in every:
        if e in soft:
            out += [(e["id"], k, f["id"], j, _smooth(u, v)) for f, j, q, v in every if f["id"] != e["id"] and _near(p, q)]
    return out


def opened(sk: dict, was: list) -> str:
    """La primera unión de `was` (`links`) que ya no se toca: la curva que no ha podido seguir."""
    at = {}

    def end(i, k):
        if i not in at:
            at[i] = ends(sk, M.get(sk, i))
        return at[i][k][0]
    return next((M.get(sk, a)["type"] for a, j, b, k, _s in was if math.dist(end(a, j), end(b, k)) > 1e-5), "")


def follow(was: dict, now: dict) -> None:
    """Las puntas de cada curva libre de `now` van detrás del punto en el que estaban en `was`, con su tangente."""
    soft = [e for e in now["entities"] if e["type"] == "bspline"]
    if not soft:
        return
    new = {e["id"]: e["p"] for e in now["entities"] if e["type"] == "point"}
    old = [(e["p"], new[e["id"]]) for e in was["entities"] if e["type"] == "point"]
    moved = [(p, (q[0] - p[0], q[1] - p[1])) for p, q in old if math.dist(p, q) > 1e-12]
    if not moved:
        return
    for e in soft:
        P = M.get(was, e["id"])["poles"]
        d = [next((v for p, v in moved if _near(p, q)), (0.0, 0.0)) for q in (P[0], P[-1])]
        if d == [(0.0, 0.0)] * 2:
            continue
        n = len(P)
        if _near(P[0], P[-1]) or math.dist(*d) < 1e-12:        # las dos puntas igual: entera, sin deformarse
            D = [d[0]] * n
        else:
            side = 2 if n >= 4 else 1
            D = [d[0] if i < side else d[1] if i >= n - side else (0.0, 0.0) for i in range(n)]
            if n == 3:
                D[1] = ((d[0][0] + d[1][0]) / 2, (d[0][1] + d[1][1]) / 2)
        e["poles"] = [[p[0] + v[0], p[1] + v[1]] for p, v in zip(P, D)]


# ---------------------------------------------------------------------------------------------- la elipse
class EllipseGrip:
    """Se tira de un eje: el que queda más cerca de donde se coge. El centro y el giro no cambian."""

    def __init__(self, sk: dict, e: dict, at=None):
        self.c = c = GE.curve(sk, e)
        self.eid = e["id"]
        self.u = c.nearest(at)[0] if at is not None else c.t0 if not c.closed else 0.0
        cs, sn = math.cos(self.u), math.sin(self.u)
        self.axis = 0 if abs(cs) >= abs(sn) else 1
        self.k = cs if self.axis == 0 else sn
        a = math.hypot(*c.M)
        self.size = (a, a * e["ratio"])
        self.dir = tuple(v / self.size[self.axis] for v in (c.M if self.axis == 0 else c.m))
        self.lead = {"type": "axis", "of": [self.eid], "dir": self.dir}

    def pulled(self, a, p) -> float:
        """Lo que crece el semieje al llevar el ratón de `a` a `p`: lo cogido va justo debajo."""
        return ((p[0] - a[0]) * self.dir[0] + (p[1] - a[1]) * self.dir[1]) / self.k

    def put(self, e: dict, t: float) -> None:
        """Deja `e` con ese semieje `t` mm más largo."""
        s = list(self.size)
        s[self.axis] += t
        if s[self.axis] < 1e-3:
            raise Stuck("La elipse se quedaría sin tamaño")
        ux, uy = self.c.M[0] / self.size[0], self.c.M[1] / self.size[0]
        t0, t1 = self.c.t0, self.c.t1
        if s[1] > s[0]:                                        # el que era menor pasa a ser el mayor
            s, (ux, uy) = s[::-1], (-uy, ux)
            t0, t1 = t0 - math.pi / 2, t1 - math.pi / 2
        turn = 0.0 if self.c.closed else math.floor(t0 / tol.TAU) * tol.TAU
        e.update(major=[ux * s[0], uy * s[0]], ratio=min(1.0, s[1] / s[0]), t0=0.0 if self.c.closed else t0 - turn, t1=tol.TAU if self.c.closed else t1 - turn)

    def grip(self, sk: dict) -> tuple:
        """Dónde está ahora lo cogido."""
        e = M.get(sk, self.eid)
        c, a = M.xy(sk, e["c"]), axis_of(e, self.dir) / 2
        s = list(self.size)
        s[self.axis] = a
        v = [(self.c.M[i] / self.size[0] * s[0] * math.cos(self.u) + self.c.m[i] / self.size[1] * s[1] * math.sin(self.u)) for i in (0, 1)]
        return c[0] + v[0], c[1] + v[1]


def axis_of(e: dict, d) -> float:
    """El eje de la elipse que va en la dirección `d`, entero."""
    a = math.hypot(*e["major"])
    along = abs(e["major"][0] * d[0] + e["major"][1] * d[1]) / a
    return 2 * a * (1.0 if along > 0.707 else e["ratio"])


# ---------------------------------------------------------------------------------------------- la curva libre
class SplineGrip:
    """Se tira de un punto de la curva y ella pasa por donde se lleva, moviendo lo mínimo. Las puntas unidas a algo no se mueven, y donde era suave lo sigue siendo."""
    lead = None
    k = 1.0

    def __init__(self, sk: dict, e: dict, at=None):
        self.c = c = GE.curve(sk, e)
        self.eid, self.P = e["id"], np.array(e["poles"], float)
        self.U, self.p, n = [float(k) for k in e["knots"]], int(e["degree"]), len(self.P)
        self.w = np.array(e.get("weights") or [1.0] * n, float)
        got = links(sk, self.eid)
        joined = [[x for x in got if x[1] == k] for k in (0, 1)]
        tips = ends(sk, e)
        loop = _near(tips[0][0], tips[1][0]) and not any(joined)
        self.u = c.nearest(at)[0] if at is not None else (c.t0 + c.t1) / 2
        size = max(c.length(), 1e-9)
        q = c.point(self.u)
        self.tip = next((k for k in (0, 1) if not loop and not joined[k] and math.dist(q, tips[k][0]) < TIP * size), None)
        if self.tip is not None:
            self.u = (c.t0, c.t1)[self.tip]
        elif not loop:                                         # junto a una punta que no se mueve no hay de dónde tirar
            m = 0.06 * (c.t1 - c.t0)
            self.u = min(max(self.u, c.t0 + m), c.t1 - m)
        self.groups, self.slides = self._parts(loop, tips, joined, n)
        N = self._weights(self.u)
        cols = [N[g].sum() * np.eye(2) for g in self.groups] + [(N[i] * d)[:, None] for i, d, _far in self.slides]
        self.A = np.hstack(cols) if cols else np.zeros((2, 0))
        if not cols or np.linalg.norm(self.A) < 1e-9:
            raise Stuck("Esa curva no puede cambiar: la sujetan sus dos extremos")
        self.back = np.linalg.pinv(self.A, rcond=1e-3)
        self.at = tuple(map(float, c.point(self.u)))

    def _weights(self, t) -> np.ndarray:
        """Lo que pesa cada polo en ese punto de la curva."""
        N = np.array([_basis(self.U, self.p, i, t) if self.U[i] <= t <= self.U[i + self.p + 1] else 0.0 for i in range(len(self.P))]) * self.w
        return N / N.sum()

    def _parts(self, loop: bool, tips, joined, n: int) -> tuple[list, list]:
        """Los polos que se mueven juntos, y los que solo corren por su tangente (índice, dirección, lo que hay hasta la punta)."""
        up = list(range(n))

        def top(i):
            while up[i] != i:
                i = up[i]
            return i

        def tie(*q):
            for i in q[1:]:
                up[top(i)] = top(q[0])
        for k in sorted({u for u in self.U if self.c.t0 < u < self.c.t1}):      # donde se unen dos tramos
            i, m = self.U.index(k), self.U.count(k)
            if m >= self.p > 1:
                j = i + m - self.p - 1
                if 0 < j < n - 1 and _smooth(self.P[j] - self.P[j - 1], self.P[j + 1] - self.P[j]):
                    tie(j - 1, j, j + 1)
        hold, slides = set(), []
        at = [[i for i, v in enumerate(self._weights(t)) if v > 1e-12] for t in (self.c.t0, self.c.t1)]
        if loop:
            tie(*at[0], *at[1])
            if n > 4 and _smooth(tips[0][1], tips[1][1]):
                tie(0, 1, n - 2)
        elif self.tip is not None:                             # solo la punta, con su tangente
            mine = {*at[self.tip], *([1, n - 2][self.tip:self.tip + 1] if n >= 4 else [])}
            return [sorted(mine)], []
        else:
            for k in (0, 1):
                hold |= set(at[k])
                if any(x[4] for x in joined[k]) and len(at[k]) == 1 and n >= 4:
                    i, end = (1, 0) if k == 0 else (n - 2, n - 1)
                    d = self.P[i] - self.P[end]
                    far = float(np.linalg.norm(d))
                    if far > 1e-9 and sum(top(q) == top(i) for q in range(n)) == 1:
                        slides.append((i, d / far, far))
                    hold.add(i)
        stuck = {top(i) for i in hold}
        sets: dict[int, list] = {}
        for i in range(n):
            if top(i) not in stuck:
                sets.setdefault(top(i), []).append(i)
        return list(sets.values()), slides

    def pulled(self, a, p) -> tuple:
        return p[0] - a[0], p[1] - a[1]

    def put(self, e: dict, t) -> None:
        """Deja `e` pasando por donde se ha llevado lo cogido, o tan cerca como la dejen sus extremos."""
        v, P = self.back @ np.array(t, float), self.P.copy()
        for k, g in enumerate(self.groups):
            P[g] += v[2 * k:2 * k + 2]
        for (i, d, far), s in zip(self.slides, v[2 * len(self.groups):]):
            if far + s < 0.05 * far:
                raise Stuck("No puede ir más allá: dejaría de ser tangente a lo de al lado")
            P[i] += s * d
        if float(np.ptp(P, axis=0).max()) < 1e-3:
            raise Stuck("La curva se quedaría sin tamaño")
        e["poles"] = P.tolist()

    def grip(self, sk: dict) -> tuple:
        return tuple(map(float, GE.curve(sk, M.get(sk, self.eid)).point(self.u)))


GRIPS = {"ellipse": EllipseGrip, "bspline": SplineGrip}
