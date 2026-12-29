"""Solucionador de restricciones y cotas del croquis (`sketch2d`), propio y pequeño, con NumPy (§6.10).

`solve(sk, values)` → (croquis nuevo, `Report`). Mueve puntos y radios lo mínimo (Gauss–Newton de norma mínima) hasta
cumplir las restricciones y las cotas que mandan (`driving`). Si no puede, **devuelve el croquis de entrada** y dice por
qué: nunca queda a medias. Un cambio grande se hace por pasos, para que la forma no salte a otra solución (un punto
al otro lado de una recta). `Report.redundant` = las que sobran (se deducen de las anteriores), `conflict` = las que
no se pueden cumplir a la vez y `free` = los puntos que aún se pueden mover (lo que falta por acotar).

Las derivadas son exactas (paso complejo). Los ejes de una elipse no se mueven; una curva libre solo sigue a los puntos en los que acaba (`sketch_curves.follow`).
"""
from __future__ import annotations

import cmath
import copy
import math
from dataclasses import dataclass, field

import numpy as np

from sketch2d import model as M

from . import params as PA
from . import sketch_curves as SC

TOL = 1e-9                       # mm: lo que puede faltar para dar por cumplida una restricción
RANK = 1e-7
STEPS, ITERS = 24, 60
DIMS = {"linear": "distance", "aligned": "distance", "horizontal": "distance_x", "vertical": "distance_y",
        "radius": "radius", "diameter": "diameter", "angle": "angle"}
_H = 1e-30


@dataclass
class Report:
    ok: bool = True
    message: str = ""
    dof: int = 0
    free: list[str] = field(default_factory=list)          # puntos y círculos que aún se mueven
    loose: list[str] = field(default_factory=list)         # líneas que aún se pueden ir de su sitio (alargarse no cuenta), círculos y arcos
    redundant: list[str] = field(default_factory=list)
    conflict: list[str] = field(default_factory=list)
    iterations: int = 0


class _Eq:
    __slots__ = ("id", "vars", "fn", "target", "start")

    def __init__(self, cid, vars_, fn, target=None, start=None):
        self.id, self.vars, self.fn, self.target, self.start = cid, vars_, fn, target, start


def _len(x, y):
    return cmath.sqrt(x * x + y * y)


def follows(a, now: float) -> bool:
    """¿Sigue el punto donde lo dejó su cuenta?"""
    return abs(a[1] - now) < 1e-6


class _System:
    def __init__(self, sk: dict, values: dict):
        self.sk, self.values = sk, values
        self.ents = {e["id"]: e for e in sk["entities"]}
        self.idx: dict[tuple, int] = {}
        x = []
        for e in sk["entities"]:
            if e["type"] == "point":
                for k in (0, 1):
                    self.idx[(e["id"], k)] = len(x)
                    x.append(float(e["p"][k]))
            elif e["type"] == "circle":
                self.idx[(e["id"], "r")] = len(x)
                x.append(float(e["r"]))
        self.x = np.array(x, float)
        self.eqs: list[_Eq] = []
        for e in sk["entities"]:                             # el fin de un arco sigue a su radio
            if e["type"] == "arc":
                c, s, t = self.p(e["c"]), self.p(e["s"]), self.p(e["e"])
                self.eqs.append(_Eq(e["id"], c + s + t, lambda a, b, p, q, u, v: _len(p - a, q - b)
                                    - _len(u - a, v - b)))
        for c in sk["constraints"]:
            if c.get("driving", True):
                self.add(c["id"], c["type"], c["of"], c.get("value"), c.get("at"))
        for d in sk["dims"]:
            if d.get("driving"):
                if d["type"] not in DIMS:
                    raise PA.ParamError(f"{d['id']}: una cota de tipo «{d['type']}» no puede mandar todavía")
                self.add(d["id"], DIMS[d["type"]], d["of"], d["value"])

    def p(self, pid) -> list[int]:
        return [self.idx[(pid, 0)], self.idx[(pid, 1)]]

    def _at(self, i) -> float:
        return float(self.x[i])

    def where(self, a, now: float) -> float:
        """Lo que da la cuenta de un punto fijo ([cuenta, lo que daba]); si lo han movido después, se queda donde está."""
        return PA.number(a[0], self.values) if follows(a, now) else now

    def line(self, e) -> list[int]:
        return self.p(e["a"]) + self.p(e["b"])

    def round_(self, e):
        """(centro, variables del radio, función del radio) de un círculo o un arco."""
        if e["type"] == "circle":
            return self.p(e["c"]), [self.idx[(e["id"], "r")]], lambda r: r
        return self.p(e["c"]), self.p(e["c"]) + self.p(e["s"]), lambda a, b, u, v: _len(u - a, v - b)

    def put(self, cid, vars_, fn, target=None):
        start = None
        if target is not None:
            start = fn(*[complex(self._at(i)) for i in vars_]).real
        self.eqs.append(_Eq(cid, vars_, fn, target, start))

    def add(self, cid, kind, of, value, at=None) -> None:
        E = [self.ents[i] for i in of]
        T = [e["type"] for e in E]
        val = PA.number(value, self.values) if value is not None else None
        bad = PA.ParamError(f"{cid}: «{kind}» no se puede aplicar a eso")
        rounds = ("circle", "arc")

        def need():
            if val is None:
                raise PA.ParamError(f"{cid}: falta el valor")
            return val

        def side(vars_, fn):
            return 1.0 if fn(*[complex(self._at(i)) for i in vars_]).real >= 0 else -1.0

        def off_line(px, py, ax, ay, bx, by):                # distancia con signo de un punto a una recta
            return ((bx - ax) * (py - ay) - (by - ay) * (px - ax)) / _len(bx - ax, by - ay)

        if kind == "fixed":
            for e in E:
                if at and e["type"] == "point":                  # su sitio sigue a una cuenta con parámetros
                    for k, i in enumerate(self.p(e["id"])):
                        self.put(cid, [i], lambda v, to=self._at(i) if str(k) not in at else self.where(at[str(k)], self._at(i)): v - to)
                    continue
                pts = [e["id"]] if e["type"] == "point" else [e[k] for k in M.POINT_REFS.get(e["type"], ())]
                for i in [i for q in pts for i in self.p(q)] + ([self.idx[(e["id"], "r")]]
                                                               if e["type"] == "circle" else []):
                    self.put(cid, [i], lambda v, k=self._at(i): v - k)
        elif kind == "coincident" and T == ["point", "point"]:
            a, b = self.p(of[0]), self.p(of[1])
            for k in (0, 1):
                self.put(cid, [a[k], b[k]], lambda u, v: u - v)
        elif kind == "concentric" and all(t in (*rounds, "ellipse", "point") for t in T) and len(E) == 2:
            a, b = (self.p(e["id"] if e["type"] == "point" else e["c"]) for e in E)
            for k in (0, 1):
                self.put(cid, [a[k], b[k]], lambda u, v: u - v)
        elif kind in ("horizontal", "vertical") and (T == ["line"] or T == ["point", "point"]):
            v = self.line(E[0]) if T == ["line"] else self.p(of[0]) + self.p(of[1])
            k = 1 if kind == "horizontal" else 0
            self.put(cid, [v[k], v[k + 2]], lambda a, b: a - b)
        elif kind == "midpoint" and sorted(T) == ["line", "point"]:
            q, ln = (E[0], E[1]) if T[0] == "point" else (E[1], E[0])
            v = self.line(ln)
            for k in (0, 1):
                self.put(cid, [self.p(q["id"])[k], v[k], v[k + 2]], lambda m, a, b: m - (a + b) / 2)
        elif kind == "point_on" and T[0] == "point" and len(E) == 2:
            q = self.p(of[0])
            if T[1] == "line":
                self.put(cid, q + self.line(E[1]), off_line)
            elif T[1] in rounds:
                c, rv, rf = self.round_(E[1])
                self.put(cid, q + c + rv, lambda x, y, a, b, *r: _len(x - a, y - b) - rf(*r))
            else:
                raise bad
        elif kind in ("parallel", "perpendicular") and T == ["line", "line"]:
            par = kind == "parallel"

            def fn(ax, ay, bx, by, cx, cy, dx, dy):
                u, v, p, q = bx - ax, by - ay, dx - cx, dy - cy
                return ((u * q - v * p) if par else (u * p + v * q)) / _len(u, v)
            self.put(cid, self.line(E[0]) + self.line(E[1]), fn)
        elif kind == "tangent" and len(E) == 2 and set(T) <= {"line", *rounds} and T != ["line", "line"]:
            if T[1] == "line":
                E, T = E[::-1], T[::-1]
            c, rv, rf = self.round_(E[1])
            if T[0] == "line":
                shared = [q for q in (E[0]["a"], E[0]["b"]) if E[1]["type"] == "arc" and q in (E[1]["s"], E[1]["e"])]
                if shared:                                   # se tocan en su extremo: radio perpendicular a la recta
                    self.put(cid, self.p(shared[0]) + c + self.line(E[0]), lambda x, y, a, b, ax, ay, bx, by:
                             ((x - a) * (bx - ax) + (y - b) * (by - ay)) / _len(bx - ax, by - ay))
                else:
                    s = side(c + self.line(E[0]), off_line)
                    self.put(cid, c + self.line(E[0]) + rv, lambda a, b, ax, ay, bx, by, *r:
                             s * off_line(a, b, ax, ay, bx, by) - rf(*r))
            else:
                c0, rv0, rf0 = self.round_(E[0])
                ends = [set((e["s"], e["e"])) if e["type"] == "arc" else set() for e in E]
                shared = sorted(ends[0] & ends[1])
                n0 = len(rv0)
                if shared:
                    self.put(cid, self.p(shared[0]) + c0 + c, lambda x, y, a, b, u, v:
                             ((x - a) * (y - v) - (y - b) * (x - u)) / _len(x - a, y - b))
                else:
                    d = math.dist([self._at(i) for i in c0], [self._at(i) for i in c])
                    r0 = rf0(*[complex(self._at(i)) for i in rv0]).real
                    r1 = rf(*[complex(self._at(i)) for i in rv]).real
                    inner = abs(d - abs(r0 - r1)) < abs(d - (r0 + r1))
                    sg = (1.0 if r0 >= r1 else -1.0) if inner else 0.0

                    def fn2(a, b, u, v, *r):
                        ra, rb = rf0(*r[:n0]), rf(*r[n0:])
                        return _len(u - a, v - b) - (sg * (ra - rb) if sg else ra + rb)
                    self.put(cid, c0 + c + rv0 + rv, fn2)
        elif kind == "equal" and T == ["line", "line"]:
            self.put(cid, self.line(E[0]) + self.line(E[1]), lambda a, b, c, d, e, f, g, h:
                     _len(c - a, d - b) - _len(g - e, h - f))
        elif kind == "equal" and len(E) == 2 and all(t in rounds for t in T):
            (_, va, fa), (_, vb, fb) = self.round_(E[0]), self.round_(E[1])
            self.put(cid, va + vb, lambda *r, n=len(va): fa(*r[:n]) - fb(*r[n:]))
        elif kind == "symmetric" and T == ["point", "point", "line"]:
            v = self.p(of[0]) + self.p(of[1]) + self.line(E[2])
            self.put(cid, v, lambda x, y, u, w, ax, ay, bx, by: off_line((x + u) / 2, (y + w) / 2, ax, ay, bx, by))
            self.put(cid, v, lambda x, y, u, w, ax, ay, bx, by:
                     ((u - x) * (bx - ax) + (w - y) * (by - ay)) / _len(bx - ax, by - ay))
        elif kind in ("radius", "diameter") and len(E) == 1 and T[0] in rounds:
            _, rv, rf = self.round_(E[0])
            if need() <= 0:
                raise PA.ParamError("el radio tiene que ser mayor que cero")
            self.put(cid, rv, rf, val if kind == "radius" else val / 2)
        elif kind == "angle" and T == ["line", "line"]:
            v = self.line(E[0]) + self.line(E[1])
            size = max(1.0, *(math.dist((self._at(i), self._at(i + 1)), (self._at(j), self._at(j + 1)))
                              for i, j in ((v[0], v[2]), (v[4], v[6]))))
            now = math.atan2(*self._cross_dot(v))
            s = 1.0 if now >= 0 else -1.0
            self.eqs.append(_Eq(cid, v, _Angle(s, size), need() * size, abs(now) * size))
        elif kind in ("distance", "length", "distance_x", "distance_y"):
            pts = ([of[0], of[1]] if T == ["point", "point"] else [E[0]["a"], E[0]["b"]] if T == ["line"] else None)
            if pts:
                v = self.p(pts[0]) + self.p(pts[1])
                if kind in ("distance_x", "distance_y"):
                    k = 0 if kind == "distance_x" else 1
                    s = 1.0 if self._at(v[k + 2]) >= self._at(v[k]) else -1.0
                    self.put(cid, [v[k], v[k + 2]], lambda a, b: s * (b - a), need())
                else:
                    if need() <= 0:
                        raise PA.ParamError("la distancia tiene que ser mayor que cero")
                    self.put(cid, v, lambda a, b, c, d: _len(c - a, d - b), val)
            elif kind == "distance" and sorted(T) == ["line", "point"] or kind == "distance" and T == ["line", "line"]:
                a, ln = (E[0], E[1]) if T[1] == "line" else (E[1], E[0])
                v = self.p(a["id"] if a["type"] == "point" else a["a"]) + self.line(ln)
                s = side(v, off_line)
                self.put(cid, v, lambda *q: s * off_line(*q), need())
            else:
                raise bad
        else:
            raise bad

    def _cross_dot(self, v):
        ax, ay, bx, by, cx, cy, dx, dy = (self._at(i) for i in v)
        u, w, p, q = bx - ax, by - ay, dx - cx, dy - cy
        return u * q - w * p, u * p + w * q

    # --- cálculo
    def evaluate(self, x, f: float):
        m, n = len(self.eqs), len(x)
        r, J = np.zeros(m), np.zeros((m, n))
        X = x.tolist()
        for i, q in enumerate(self.eqs):
            tgt = 0.0 if q.target is None else q.start + (q.target - q.start) * f
            if isinstance(q.fn, _Angle):
                r[i], g = q.fn([X[j] for j in q.vars])
                for j, d in zip(q.vars, g):
                    J[i, j] += d
                r[i] -= tgt
                continue
            a = [X[j] for j in q.vars]
            for k, j in enumerate(q.vars):
                a[k] = complex(X[j], _H)
                v = q.fn(*a)
                a[k] = X[j]
                J[i, j] += v.imag / _H
            r[i] = (q.fn(*a)).real - tgt
        return r, J

    def newton(self, x, f):
        """Hasta cumplir todo en el paso `f`: (x, cumple, vueltas, J)."""
        r, J = self.evaluate(x, f)
        err = np.abs(r).max(initial=0.0)
        it = 0
        while err > TOL * 0.1 and it < ITERS:
            it += 1
            dx = _step(J, r)
            k = 1.0
            while True:
                x2 = x + k * dx
                try:
                    r2, J2 = self.evaluate(x2, f)
                    e2 = np.abs(r2).max(initial=0.0)
                except ZeroDivisionError:
                    e2 = math.inf
                if e2 < err or k < 1e-3:
                    break
                k /= 2
            if not e2 < err:
                break
            gain, x, r, J, err = err - e2, x2, r2, J2, e2
            if gain < 1e-3 * err and err > TOL:
                break
        return x, err <= TOL, it, J, r


class _Angle:
    """Ángulo entre dos líneas × un largo (para que pese como los mm), con su derivada."""

    def __init__(self, sign, size):
        self.s, self.size = sign, size

    def __call__(self, v):
        ax, ay, bx, by, cx, cy, dx, dy = v
        u, w, p, q = bx - ax, by - ay, dx - cx, dy - cy
        a = math.atan2(self.s * (u * q - w * p), u * p + w * q)
        if a < -math.pi / 2:
            a += 2 * math.pi
        l1, l2, k = u * u + w * w, p * p + q * q, self.s * self.size
        g1, g2 = (w / l1 * k, -u / l1 * k), (-q / l2 * k, p / l2 * k)      # d/d(u, w) y d/d(p, q)
        return a * self.size, [-g1[0], -g1[1], g1[0], g1[1], -g2[0], -g2[1], g2[0], g2[1]]


def _rank(J, r=None):
    """Ortogonaliza por orden: la base, las que no añaden nada a las anteriores y, con `r`, las coordenadas del paso
    de norma mínima que las cumple. (Sin `np.linalg.solve`: con el equipo ocupado, sus hilos tardan cien veces más.)"""
    Q = np.zeros_like(J)
    y = np.zeros(len(J))
    n, extra = 0, []
    for i, row in enumerate(J):
        size = math.sqrt(float(row @ row))
        v, k = row, np.zeros(n)
        for _ in range(2):
            c = Q[:n] @ v
            v = v - c @ Q[:n]
            k += c
        left = math.sqrt(float(v @ v))
        if left <= RANK * max(size, 1e-12) or size < 1e-12:
            extra.append(i)
            continue
        Q[n] = v / left
        if r is not None:
            y[n] = (-r[i] - float(k @ y[:n])) / left
        n += 1
    return Q[:n], extra, y[:n]


def _step(J, r):
    Q, _, y = _rank(J, r)
    return y @ Q


def _uniq(seq):
    return list(dict.fromkeys(seq))


def run(s, rep: Report):
    """Cumple las ecuaciones de `s` (`_System` o quien herede de él) desde `s.x`: (x, ¿cumple?, J, lo que falta en cada una). Un cambio grande,
    por pasos. Es lo mismo en 2D (`solve`) que en 3D (`forms.weld_sketch`)."""
    jump = max((abs(q.target - q.start) / max(abs(q.start), abs(q.target), 1e-9) for q in s.eqs if q.target is not None), default=0.0)
    steps = 1 if jump < 0.2 else min(STEPS, math.ceil(jump / 0.1))
    x, done, J, r = s.x, False, None, None
    for k in range(1, steps + 1):
        x, done, it, J, r = s.newton(x, k / steps)
        rep.iterations += it
        if not done:
            break
    return x, done, J, r


class _Part:
    """Un trozo del croquis que no tiene nada que ver con lo demás: sus variables y sus ecuaciones. Lo que está suelto entre sí se resuelve por separado."""
    evaluate, newton = _System.evaluate, _System.newton

    def __init__(self, x, eqs, where: dict):
        self.x = x
        self.eqs = [_Eq(q.id, [where[i] for i in q.vars], q.fn, q.target, q.start) for q in eqs]


def _parts(s: _System) -> list[tuple[np.ndarray, list[int]]]:
    """[(variables, ecuaciones)] de cada trozo con ecuaciones. Las de un punto, una línea o un círculo van siempre juntas."""
    up = list(range(len(s.x)))

    def top(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i

    def tie(q):
        a = top(q[0])
        for i in q[1:]:
            up[top(i)] = a
    for e in s.sk["entities"]:
        tie([i for p in ([e["id"]] if e["type"] == "point" else [e[k] for k in M.POINT_REFS.get(e["type"], ()) if e.get(k)]) for i in s.p(p)]
            + ([s.idx[(e["id"], "r")]] if e["type"] == "circle" else []) or [0])
    for q in s.eqs:
        tie(q.vars)
    eqs, many = {}, {}
    for k, q in enumerate(s.eqs):
        eqs.setdefault(top(q.vars[0]), []).append(k)
    for i in range(len(up)):
        many.setdefault(top(i), []).append(i)
    return [(np.array(many[t]), ks) for t, ks in eqs.items()]


def _loose(s: _System, x, Q, left) -> list[str]:
    """Las curvas que todavía se mueven: una línea, si alguno de sus extremos puede salirse de ella. `Q(i, j)` = la base en esas dos variables."""
    out = []
    for e in s.sk["entities"]:
        if e["type"] == "line":
            (i, j), (k, m) = s.p(e["a"]), s.p(e["b"])
            n = np.array([-(x[m] - x[j]), x[k] - x[i]])
            n /= max(float(np.hypot(*n)), 1e-12)
            if any(float(n @ n) - float(((Q(a, b) @ n) ** 2).sum()) > 1e-9 for a, b in ((i, j), (k, m))):
                out.append(e["id"])
        elif e["type"] != "point":
            of = [q for r in M.POINT_REFS.get(e["type"], ()) if e.get(r) for q in s.p(e[r])] + ([s.idx[(e["id"], "r")]] if e["type"] == "circle" else [])
            if any(left[q] > 1e-9 for q in of):
                out.append(e["id"])
    return out


def solve(sk: dict, values: dict[str, float] | None = None) -> tuple[dict, Report]:
    rep = Report()
    try:
        s = _System(sk, values or {})
    except (PA.ParamError, KeyError) as e:
        rep.ok, rep.message = False, str(e)
        return sk, rep
    x = s.x
    if s.eqs:
        arcs = {e["id"] for e in sk["entities"] if e["type"] == "arc"}
        x, left, base, spare, bad, rank = s.x.copy(), np.ones(len(s.x)), {}, [], [], 0
        for vs, ks in _parts(s):
            part = _Part(s.x[vs], [s.eqs[k] for k in ks], {int(i): n for n, i in enumerate(vs)})
            y, done, J, r = run(part, rep)
            Q, extra, _ = _rank(J)
            spare += [ks[k] for k in extra]
            if not done:
                bad += [ks[k] for k in extra] + [ks[int(k)] for k in np.nonzero(np.abs(r) > TOL)[0]]
            x[vs], left[vs] = y, 1.0 - (Q * Q).sum(axis=0)
            rank += len(Q)
            base.update({int(i): (Q, n) for n, i in enumerate(vs)})
        if not bad:
            rep.redundant = [i for i in _uniq(s.eqs[k].id for k in sorted(spare)) if i not in arcs]
        else:
            bad = [s.eqs[k].id for k in bad]
            rep.conflict = [i for i in _uniq(bad) if i not in arcs]
            rep.ok = False
            rep.message = "Estas medidas no se pueden cumplir a la vez: " + ", ".join(rep.conflict[:6])
            return sk, rep
        none = (np.zeros((1, 1)), 0)
        rep.loose = _loose(s, x, lambda i, j: (lambda a, b: a[0][:, [a[1], b[1]]])(base.get(i, none), base.get(j, none)), left)
        rep.dof = len(x) - rank
    else:
        left, rep.dof = np.ones(len(x)), len(x)
        rep.loose = [e["id"] for e in sk["entities"] if e["type"] != "point"]
    rep.free = _uniq(k[0] for k, i in s.idx.items() if left[i] > 1e-9)
    out = copy.deepcopy(sk)
    for e in out["entities"]:
        if e["type"] == "point":
            i, j = s.p(e["id"])
            old, e["p"] = e["p"], [float(x[i]), float(x[j])]
            for c in out["constraints"]:
                if c.get("at") and c["type"] == "fixed" and c["of"] == [e["id"]]:
                    c["at"] = {k: [a[0], e["p"][int(k)]] for k, a in c["at"].items() if follows(a, old[int(k)])}
        elif e["type"] == "circle":
            e["r"] = float(x[s.idx[(e["id"], "r")]])
            if e["r"] <= 0:
                rep.ok, rep.message, rep.conflict = False, "Un círculo se queda sin radio", [e["id"]]
                return sk, rep
    SC.follow(sk, out)
    for d in out["dims"]:
        if not d.get("driving"):
            d["value"] = M.measure(out, d)
    return out, rep
