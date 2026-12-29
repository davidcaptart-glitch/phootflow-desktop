"""Colocar las piezas de un ensamblaje según sus uniones (§6.16): propio y pequeño, con NumPy; sin Qt ni OCCT.

`solve(poses, fixed, joints)` → `Report`. Cada unión une dos extremos `End` (un punto y una dirección de una pieza, en sus ejes):

- `fixed`: la segunda se queda respecto a la primera como estaba (`rel`).
- `faces`: caras planas enfrentadas, la segunda a `value` mm por delante de la primera; con `flip`, mirando las dos al mismo lado.
- `axes`: los dos ejes en línea, mirando al mismo lado; con `flip`, al contrario.
- `angle`: las dos direcciones forman `value` grados. Con `turn` (el eje de la bisagra, en la primera pieza) el ángulo tiene sentido,
  y −90 es hacia el otro lado; sin él, va de 0 a 180.
- `gear`: dos engranajes (`forms.gearing.mesh`): la distancia, el plano y los dientes encajados, siempre en el hueco más cercano. Con `side`, además, hacia dónde queda.

Se parte de lo que está quieto y se coloca cada pieza respecto a las ya puestas, moviéndola lo mínimo desde donde está. Si hay
uniones en círculo y así no sale, se mueven todas a la vez. Lo que no se puede cumplir no se fuerza: `clash` dice qué unión sobra, con
cuáles choca (el grupo más pequeño que no puede ser) y cuánto le falta; las demás se cumplen. `free` = lo que aún se mueve cada pieza.
"""
from __future__ import annotations

import cmath
import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

TOL = 1e-4                       # mm: una décima de micra. Lo que puede faltar para dar por cumplida una unión
AIM = 1e-10                      # hasta donde se sigue afinando
RANK = 1e-6
ITERS = 80
_H = 1e-30


@dataclass
class Joint:
    id: str
    type: str
    a: str
    b: str
    pa: tuple = (0.0, 0.0, 0.0)          # el punto y la dirección del extremo, en los ejes de su pieza
    na: tuple = (0.0, 0.0, 1.0)
    pb: tuple = (0.0, 0.0, 0.0)
    nb: tuple = (0.0, 0.0, 1.0)
    value: float = 0.0
    flip: bool = False
    turn: tuple | None = None
    rel: list | None = None              # 3 × 4
    xa: tuple | None = None              # en un engrane: hacia dónde mira un diente de cada una
    xb: tuple | None = None
    mesh: dict | None = None
    side: tuple | None = None            # en los ejes del ensamblaje


@dataclass
class Clash:
    joint: str
    with_: list[str]
    mm: float
    deg: float


@dataclass
class Report:
    poses: dict[str, np.ndarray]
    clash: list[Clash] = field(default_factory=list)
    free: dict[str, dict] = field(default_factory=dict)      # pieza → {n, slide, turn, text}; las que no se mueven, n = 0
    extra: list[str] = field(default_factory=list)           # uniones que se cumplen, pero no añaden nada a las anteriores
    dof: int = 0
    loose: list[list[str]] = field(default_factory=list)     # grupos sin ninguna pieza quieta: se mueven enteros


# ---------------------------------------------------------------------------------------------- cuentas (valen con complejos)
def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _side(p, a, k=1.0):
    """p + a · k"""
    return p[0] + a[0] * k, p[1] + a[1] * k, p[2] + a[2] * k


def _flat(n, t):
    """Lo de `n` que no va por `t`, con largo 1."""
    v = _side(n, t, -_dot(n, t))
    s = cmath.sqrt(_dot(v, v))
    return None if abs(s) < 1e-6 else (v[0] / s, v[1] / s, v[2] / s)


def _locals(j: Joint) -> tuple[list, list, list, list]:
    """(puntos de a, direcciones de a, puntos de b, direcciones de b)"""
    if j.type == "fixed":
        m = j.rel
        return ([(m[3], m[7], m[11])], [(m[0], m[4], m[8]), (m[1], m[5], m[9])], [(0.0, 0.0, 0.0)], [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])
    if j.type == "gear":
        return [j.pa], [j.na, j.xa], [j.pb], [j.nb, j.xb]
    return [j.pa], [j.na] + ([j.turn] if j.turn else []), [j.pb], [j.nb]


def between(na, nb, t=None) -> float:
    """Los grados que hay entre dos direcciones; con `t`, alrededor de él y con signo."""
    if t:
        x, y = _flat(na, t), _flat(nb, t)
        if x and y:
            return math.degrees(math.atan2(complex(_dot(_cross(x, y), t)).real, complex(_dot(x, y)).real))
    c = _cross(na, nb)
    return math.degrees(math.atan2(math.sqrt(_dot(c, c)), _dot(na, nb)))


def _ang(x, y, n):
    """De `x` a `y` alrededor de `n`, en radianes. Vale con el paso complejo: lo imaginario es su derivada."""
    c, s = complex(_dot(x, y)), complex(_dot(_cross(x, y), n))
    q = c.real ** 2 + s.real ** 2
    return complex(math.atan2(s.real, c.real), (c.real * s.imag - s.real * c.imag) / q) if q > 1e-18 else 0.0


def _toward(j: Joint, PA, DA, PB, DB) -> tuple:
    """Hacia dónde queda la segunda rueda desde la primera."""
    kind, na, nb = j.mesh["kind"], DA[0], DB[0]
    if kind == "rack":
        return _cross(DB[1], nb)
    if kind == "wheel":
        return _cross(na, nb)
    if kind == "bevel":
        return -nb[0], -nb[1], -nb[2]
    return _flat(_side(PB[0], PA[0], -1.0), na) or DA[1]


def _geared(j: Joint, PA, DA, PB, DB, L: float) -> list:
    g, (na, xa), (nb, xb) = j.mesh, DA, DB
    kind, w, u = g["kind"], _side(PB[0], PA[0], -1.0), _toward(j, PA, DA, PB, DB)
    ta = _ang(xa, u, na)
    if kind in ("spur", "rack"):
        r = [*(L * c for c in _side(nb, na, -1.0)), _dot(w, na), _dot(w, u) - g["d"]]
    elif kind == "wheel":
        r = [L * _dot(na, nb), *_side(_side(_side(w, nb, g["hb"]), na, -g["ha"]), u, -g["d"])]
    else:
        r = [L * _dot(na, nb), *_side(_side(w, nb, g["hb"]), na, -g["ha"])]
    if kind == "rack":
        p, k = 2 * _dot(w, xb) / g["m"] + g["za"] * ta - g["c"], g["m"] / 2
    else:
        p, k = g["zb"] * _ang((-na[0], -na[1], -na[2]) if kind == "bevel" else (-u[0], -u[1], -u[2]), xb, nb) + g["k"] * ta + g["c"] - math.pi, L / g["zb"]
    r.append(k * (p - math.tau * round(complex(p).real / math.tau)))
    if j.side:
        v = _flat(j.side, na)
        r.append(L * _ang(v, u, na) if v else 0.0)
    return r


def beside(j: Joint, A: np.ndarray, B: np.ndarray) -> np.ndarray | None:
    """El sitio de la segunda rueda con la primera en `A`: por su lado, y con los dientes en el hueco más cercano a como está en `B`."""
    g = j.mesh
    pa, na, xa = np.array(_put(A.tolist(), j.pa)), np.array(_turn(A.tolist(), j.na)), np.array(_turn(A.tolist(), j.xa))
    now = _toward(j, [tuple(pa)], [tuple(na), tuple(xa)], [_put(B.tolist(), j.pb)], [_turn(B.tolist(), j.nb), _turn(B.tolist(), j.xb)])
    u = _flat(j.side or now, tuple(na))
    if u is None:
        return None
    u = np.array([complex(c).real for c in u])
    ta = complex(_ang(xa, u, na)).real
    nb = {"wheel": np.cross(u, na), "bevel": -u}.get(g["kind"], na)
    if g["kind"] == "rack":
        xb, step = np.cross(na, u), math.pi * g["m"]
        s, was = (g["c"] - g["za"] * ta) * g["m"] / 2, float((np.array(_put(B.tolist(), j.pb)) - pa) @ xb)
        o = pa + u * g["d"] + xb * (s + step * round((was - s) / step))
    else:
        ref, step = -na if g["kind"] == "bevel" else -u, math.tau / g["zb"]
        t, was = (math.pi - g["k"] * ta - g["c"]) / g["zb"], complex(_ang(ref, _turn(B.tolist(), j.xb), nb)).real
        xb = _exp(nb * (t + step * round((was - t) / step))) @ ref
        o = pa + na * g.get("ha", 0.0) - nb * g.get("hb", 0.0) + u * g["d"]
    nl, xl = np.array(j.nb, float), np.array(j.xb, float)
    R = np.column_stack([xb, np.cross(nb, xb), nb]) @ np.column_stack([xl, np.cross(nl, xl), nl]).T
    return np.column_stack([R, o - R @ np.array(j.pb, float)])


def _miss(j: Joint, PA, DA, PB, DB, L: float) -> list:
    """Lo que falta para cumplirla: en mm, y las direcciones por `L` para que cuenten como mm."""
    if j.type == "fixed":
        d = _side(PB[0], PA[0], -1.0)
        return [*d, *(L * c for x, y in zip(DA, DB) for c in _side(y, x, -1.0))]
    if j.type == "gear":
        return _geared(j, PA, DA, PB, DB, L)
    na, nb, w = DA[0], DB[0], _side(PB[0], PA[0], -1.0)
    if j.type == "faces":
        return [*(L * c for c in _side(nb, na, -1.0 if j.flip else 1.0)), _dot(w, na) - j.value]
    if j.type == "axes":
        return [*(L * c for c in _side(nb, na, 1.0 if j.flip else -1.0)), *_side(w, na, -_dot(w, na))]
    v = math.radians(j.value)
    if j.turn:
        t = DA[1]
        x, y = _flat(na, t), _flat(nb, t)
        if x and y:
            return [L * (_dot(_cross(x, y), t) * math.cos(v) - _dot(x, y) * math.sin(v))]
    if abs(math.sin(v)) < 1e-6:
        return [L * c for c in _side(nb, na, -math.cos(v))]
    return [L * (_dot(na, nb) - math.cos(v)) / math.sin(v)]


def _behind(j: Joint, DA, DB) -> bool:
    """El ángulo cuadra, pero por el lado contrario (a media vuelta)."""
    if j.type != "angle" or not j.turn:
        return False
    x, y, v = _flat(DA[0], DA[1]), _flat(DB[0], DA[1]), math.radians(j.value)
    return bool(x and y) and (_dot(x, y) * math.cos(v) + _dot(_cross(x, y), DA[1]) * math.sin(v)).real < 0


def _put(M, p):
    return tuple(M[i][0] * p[0] + M[i][1] * p[1] + M[i][2] * p[2] + M[i][3] for i in range(3))


def _turn(M, d):
    return tuple(M[i][0] * d[0] + M[i][1] * d[1] + M[i][2] * d[2] for i in range(3))


def _exp(w) -> np.ndarray:
    a = float(np.linalg.norm(w))
    if a < 1e-300:
        return np.eye(3)
    k = np.array([[0, -w[2], w[1]], [w[2], 0, -w[0]], [-w[1], w[0], 0]]) / a
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * (k @ k)


def _square(R: np.ndarray) -> np.ndarray:
    u, _, vt = np.linalg.svd(R)
    return u @ vt


class _World:
    """Dónde está cada pieza y lo que le falta a cada unión."""

    def __init__(self, poses: dict[str, np.ndarray], joints: list[Joint]):
        self.ends = {j.id: _locals(j) for j in joints}
        far: dict[str, list] = {}
        for j in joints:
            pa, _, pb, _ = self.ends[j.id]
            far.setdefault(j.a, []).extend(pa)
            far.setdefault(j.b, []).extend(pb)
        self.mid = {k: np.mean(v, axis=0) for k, v in far.items()}       # alrededor de aquí gira cada pieza
        size = [float(np.linalg.norm(np.subtract(p, self.mid[k]))) for k, v in far.items() for p in v]
        self.L = min(max([10.0, *size]), 1e4)
        self.poses = poses

    def world(self, j: Joint, poses) -> tuple:
        pa, da, pb, db = self.ends[j.id]
        A, B = poses[j.a].tolist(), poses[j.b].tolist()
        return [_put(A, p) for p in pa], [_turn(A, d) for d in da], [_put(B, p) for p in pb], [_turn(B, d) for d in db]

    def miss(self, js: list[Joint], poses) -> np.ndarray:
        return np.array([complex(x).real for j in js for x in _miss(j, *self.world(j, poses), self.L)])

    def ok(self, js: list[Joint], poses) -> bool:
        for j in js:
            w = self.world(j, poses)
            if max(map(abs, _miss(j, *w, self.L))) > TOL or _behind(j, w[1], w[3]):
                return False
        return True

    def slopes(self, js: list[Joint], poses, who: list[str], weight: dict | None = None) -> tuple[np.ndarray, np.ndarray]:
        """(lo que falta, cuánto cambia al mover y girar las piezas de `who`), con derivadas exactas (paso complejo)."""
        at = {k: 6 * i for i, k in enumerate(who)}
        rows, vals = [], []
        for j in js:
            PA, DA, PB, DB = self.world(j, poses)
            g = (weight or {}).get(j.id, 1.0)
            r = _miss(j, PA, DA, PB, DB, self.L)
            block = np.zeros((len(r), 6 * len(who)))
            for k, first in ((j.a, True), (j.b, False)):
                if k not in at:
                    continue
                c = _put(poses[k].tolist(), self.mid[k])
                P, D = (PA, DA) if first else (PB, DB)
                for n in range(6):
                    e = [0.0, 0.0, 0.0]
                    e[n % 3] = _H if n < 3 else _H / self.L
                    if n < 3:
                        p2, d2 = [_side(p, e, 1j) for p in P], D
                    else:
                        p2 = [_side(p, _cross(e, _side(p, c, -1.0)), 1j) for p in P]
                        d2 = [_side(d, _cross(e, d), 1j) for d in D]
                    s = _miss(j, p2, d2, PB, DB, self.L) if first else _miss(j, PA, DA, p2, d2, self.L)
                    block[:, at[k] + n] = [complex(x).imag / _H for x in s]
            rows.append(g * block)
            vals += [g * complex(x).real for x in r]
        return np.array(vals), np.vstack(rows)

    def step(self, poses, who, x) -> dict:
        out = dict(poses)
        for i, k in enumerate(who):
            M, d = poses[k], x[6 * i:6 * i + 6]
            R = _square(_exp(d[3:] / self.L) @ M[:, :3])
            c = M[:, :3] @ self.mid[k] + M[:, 3] + d[:3]
            out[k] = np.column_stack([R, c - R @ self.mid[k]])
        return out

    def settle(self, js, poses, who, weight=None) -> dict:
        """Levenberg–Marquardt desde donde están: lo más cerca que llega, moviendo lo mínimo."""
        lam, slow = 1e-6, 0
        r, J = self.slopes(js, poses, who, weight)
        for _ in range(ITERS):
            if np.abs(r).max(initial=0) < AIM:
                break
            u, s, vt = np.linalg.svd(J, full_matrices=False)
            for _ in range(12):
                x = -vt.T @ (s / (s * s + lam) * (u.T @ r))
                big = max((np.linalg.norm(x[6 * i + 3:6 * i + 6]) / self.L for i in range(len(who))), default=0)
                if big > 0.7:                                 # de poco en poco: un giro grande de golpe salta a otra solución
                    x *= 0.7 / big
                new = self.step(poses, who, x)
                r2, J2 = self.slopes(js, new, who, weight)
                if r2 @ r2 < r @ r:
                    break
                lam = max(lam * 10, 1e-12)
            else:
                break
            slow = slow + 1 if weight is None and r2 @ r2 > 0.999 * (r @ r) else 0            # se ha quedado en un sitio que no cumple
            done = r @ r - r2 @ r2 < 1e-13 * (r @ r) or np.abs(x).max() < 1e-13 or slow > 4
            poses, r, J, lam = new, r2, J2, max(lam / 10, 1e-15)
            if done:
                break
        return poses

    def solve(self, js, poses, who, kicks: bool = True) -> dict | None:
        """Los sitios que cumplen todas, o None. Si desde aquí no sale (dos caras justo del revés), se prueba girando."""
        if self.ok(js, poses):
            return poses
        for j in js if len(who) == 1 else ():                 # una rueda: su sitio se sabe sin buscarlo
            if j.type == "gear" and j.b == who[0]:
                at = beside(j, poses[j.a], poses[j.b])
                if at is not None and self.ok(js, {**poses, j.b: at}):
                    return {**poses, j.b: at}
        got = self.settle(js, poses, who)
        if self.ok(js, got):
            return got
        best, least = None, math.inf
        for n in range(len(_KICKS) if kicks else 0):
            x = np.zeros(6 * len(who))
            for i in range(len(who)):                          # cada una, un giro distinto
                x[6 * i + 3:6 * i + 6] = np.array(_KICKS[(n + 3 * i) % len(_KICKS)]) * self.L
            got = self.settle(js, self.step(poses, who, x), who)
            if self.ok(js, got):
                far = sum(float(np.linalg.norm(got[q][:, 3] - poses[q][:, 3])) + self.L * float(np.linalg.norm(got[q][:, :3] - poses[q][:, :3])) for q in who)
                if far < least - 1e-6:
                    best, least = got, far
        return best


_q = math.pi / 2
_KICKS = [tuple(s * _q * c for c in v) for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1)) for s in (1.02, -0.98)] + [
    (0.62 * _q, 0.7 * _q, 0.8 * _q), (-0.8 * _q, 0.55 * _q, -0.6 * _q), (3.05, 0.1, 0.05), (0.1, 3.05, 0.07)]


# ---------------------------------------------------------------------------------------------- colocar
def _groups(ids, joints, fixed) -> list[list[str]]:
    """Las piezas unidas entre sí. Las quietas no juntan dos grupos."""
    near: dict[str, set] = {k: set() for k in ids}
    for j in joints:
        near[j.a].add(j.b)
        near[j.b].add(j.a)
    out, seen = [], set()
    for k in ids:
        if k in seen or k in fixed:
            continue
        todo, got = [k], []
        seen.add(k)
        while todo:
            x = todo.pop()
            got.append(x)
            for y in sorted(near[x]):
                if y not in seen and y not in fixed:
                    seen.add(y)
                    todo.append(y)
        out.append([x for x in ids if x in got])
    return out


def _place(w: _World, ids, poses, fixed, joints) -> dict | None:
    """Todas en su sitio, o None si no puede ser."""
    if w.ok(joints, poses):
        return poses
    poses = dict(poses)
    for group in _groups(ids, joints, fixed):
        js = [j for j in joints if j.a in group or j.b in group]
        if w.ok(js, poses):
            continue
        still = any(k in fixed for j in js for k in (j.a, j.b))
        put = set(fixed) if still else {group[0]}              # sin nada quieto, manda la primera
        who = [k for k in group if k not in put]
        got, left = dict(poses), list(who)
        while left:
            near = {k: [j for j in js if {j.a, j.b} == {k, *({j.a, j.b} & put)} and {j.a, j.b} & put] for k in left}
            k = max(left, key=lambda x: (len(near[x]), -left.index(x)))
            one = w.solve(near[k], got, [k]) if near[k] else got
            if one is None:
                break
            got = one
            put.add(k)
            left.remove(k)
        if left or not w.ok(js, got):
            if len(who) < 2:
                return None
            got = w.solve(js, got, who, kicks=False) or w.solve(js, poses, who)
            if got is None:
                return None
        poses.update({k: got[k] for k in who})
    return poses if w.ok(joints, poses) else None             # entre dos quietas no hay nada que mover


def _involved(joints: list[Joint], j: Joint, fixed) -> list[Joint]:
    """Las uniones que forman círculo con `j`: las que cuelgan de una sola pieza no pueden chocar con ella."""
    name = lambda k: "" if k in fixed else k  # noqa: E731
    js = [x for x in joints if name(x.a) != name(x.b)]
    while True:
        near: dict[str, set] = {}
        for x in [*js, j]:
            near.setdefault(name(x.a), set()).add(name(x.b))
            near.setdefault(name(x.b), set()).add(name(x.a))
        ends = {name(j.a), name(j.b)}
        left = [x for x in js if all(len(near[k]) > 1 or k in ends for k in (name(x.a), name(x.b)))]
        if len(left) == len(js):
            return left
        js = left


def _gap(w: _World, j: Joint, poses) -> tuple[float, float]:
    """(mm, grados) que le faltan a la unión."""
    PA, DA, PB, DB = w.world(j, poses)
    r = [complex(x).real for x in _miss(j, PA, DA, PB, DB, 1.0)]
    if j.type == "gear":
        k = {"wheel": (1, 4), "bevel": (1, 4)}.get(j.mesh["kind"], (3, 5))
        return math.sqrt(sum(c * c for c in r[slice(*k)])), math.degrees(max(map(abs, [*r[:k[0]], *r[k[1] + (j.mesh["kind"] == "rack"):]]), default=0.0))
    if j.type == "faces":
        k = 1.0 if j.flip else -1.0
        return abs(r[3]), between(tuple(k * c for c in DA[0]), DB[0])
    if j.type == "axes":
        k = -1.0 if j.flip else 1.0
        return math.sqrt(sum(c * c for c in r[3:])), between(tuple(k * c for c in DA[0]), DB[0])
    if j.type == "fixed":
        return math.sqrt(sum(c * c for c in r[:3])), max(between(a, b) for a, b in zip(DA, DB))
    if j.turn:
        return 0.0, abs((between(DA[0], DB[0], DA[1]) - j.value + 180) % 360 - 180)
    return 0.0, abs(between(DA[0], DB[0]) - j.value)


def solve(poses: dict, fixed, joints: list[Joint], stop: Callable[[], bool] | None = None) -> Report:
    """`poses` = {pieza: 12 números o 3 × 4}, en orden. No cambia lo que recibe. `stop` = cancelar (`InterruptedError`)."""
    now = {k: np.array(m, float).reshape(3, 4) for k, m in poses.items()}
    ids, fixed = list(now), set(fixed)
    w = _World(now, joints)
    out = Report(now)
    got = _place(w, ids, now, fixed, joints)
    good = list(joints)
    if got is None:
        good, got = [], now
        for j in joints:
            if stop and stop():
                raise InterruptedError
            new = _place(w, ids, got, fixed, [*good, j])
            if new is not None:
                good.append(j)
                got = new
                continue
            blame = _involved(good, j, fixed)
            for g in list(blame):                              # se quita cada una: si sin ella tampoco puede ser, no tiene la culpa
                rest = [x for x in blame if x is not g]
                if _place(w, ids, got, fixed, [*rest, j]) is None:
                    blame = rest
            who = [k for k in ids if k not in fixed and any(k in (x.a, x.b) for x in [*blame, j])]
            near = got
            for g in (0.3, 0.03, 1e-3) if who else ():           # lo más cerca que llega sin soltar las otras
                near = w.settle([*blame, j], near, who, {j.id: g})
            out.clash.append(Clash(j.id, [x.id for x in blame], *_gap(w, j, near)))
    out.poses = {k: got[k] if got[k] is now[k] else _tidy(got[k]) for k in ids}
    _freedom(w, ids, fixed, good, out)
    return out


def _tidy(M: np.ndarray) -> np.ndarray:
    """Un −0 o un 1e−17 son un cero mal contado."""
    R = np.where(np.abs(M - np.round(M)) < 1e-12, np.round(M), M)
    return R + 0.0


# ---------------------------------------------------------------------------------------------- lo que queda libre
def _null(A: np.ndarray, n: int) -> np.ndarray:
    if not len(A):
        return np.eye(n)
    _, s, vt = np.linalg.svd(A)
    return vt[int((s > RANK * max(1.0, s[0])).sum()):].T


def _span(A: np.ndarray) -> np.ndarray:
    if not A.size:
        return np.zeros((A.shape[0], 0))
    u, s, _ = np.linalg.svd(A, full_matrices=False)
    return u[:, :int((s > RANK).sum())]


def _freedom(w: _World, ids, fixed, joints, out: Report) -> None:
    for k in ids:
        if k in fixed:
            out.free[k] = {"n": 0, "slide": [], "turn": [], "text": "Está quieta"}
    for group in _groups(ids, joints, fixed):
        js = [j for j in joints if j.a in group or j.b in group]
        if not js:
            out.free[group[0]] = {"n": 6, "slide": [], "turn": [], "text": "Libre del todo: no tiene ninguna unión"}
            out.dof += 6
            continue
        still = any(k in fixed for j in js for k in (j.a, j.b))
        who = group if still else group[1:]
        if not still:
            out.loose.append(group)
            out.dof += 6
            out.free[group[0]] = {"n": 0, "slide": [], "turn": [], "text": "Manda en su grupo: las demás se colocan respecto a ella"}
        _, J = w.slopes(js, out.poses, who)
        N = _null(J, 6 * len(who))
        out.dof += N.shape[1]
        rank = at = 0
        for j in js:                                          # las que no añaden nada a las de antes
            at += len(_miss(j, *w.world(j, out.poses), w.L))
            s = np.linalg.svd(J[:at], compute_uv=False)
            now = int((s > RANK * max(1.0, s[0])).sum())
            if now == rank:
                out.extra.append(j.id)
            rank = now
        for i, k in enumerate(who):
            out.free[k] = _motion(_span(N[6 * i:6 * i + 6]), out.poses[k][:, :3] @ w.mid[k] + out.poses[k][:, 3], w.L)


def _motion(B: np.ndarray, c: np.ndarray, L: float) -> dict:
    """Cómo se puede mover, a partir de sus movimientos pequeños (desplazarse, y girar alrededor de `c`)."""
    n = B.shape[1]
    if n == 0:
        return {"n": 0, "slide": [], "turn": [], "text": "No se mueve"}
    W = B[3:] / L
    T = _span(B[:3] @ _null(B[3:], n))                        # lo que se desliza sin girar
    slides, turns = [_nice(T[:, i]) for i in range(T.shape[1])], []
    R = _span(B[3:])
    mixed = False
    for i in range(R.shape[1]):
        x = np.linalg.lstsq(W, R[:, i], rcond=1e-9)[0]
        v, o = B[:3] @ x, R[:, i]
        v = v - T @ (T.T @ v)
        mixed |= abs(v @ o) > 1e-6 * L
        turns.append({"p": (c + np.cross(o, v)).tolist(), "d": _nice(o)})
    return {"n": n, "slide": slides, "turn": turns, "text": _words(n, slides, turns, mixed)}


def _nice(v: np.ndarray) -> list[float]:
    v = v / np.linalg.norm(v)
    v = v * (1 if v[np.argmax(np.abs(v) > 1e-9)] > 0 else -1)
    return (np.where(np.abs(v - np.round(v)) < 1e-9, np.round(v), v) + 0.0).tolist()


def _along(d) -> str:
    k = [i for i in range(3) if abs(abs(d[i]) - 1) < 1e-9]
    return f"en {'XYZ'[k[0]]}" if k else "en una dirección"


def _words(n: int, slides, turns, mixed: bool) -> str:
    s, t = len(slides), len(turns)
    if n == 6:
        return "Libre del todo"
    if mixed:
        return "Avanza a la vez que gira" if n == 1 else f"Aún se mueve de {n} maneras"
    along = t == 1 and s and abs(abs(np.dot(turns[0]["d"], slides[0])) - 1) < 1e-6
    if t == 1 and s == 1 and along:
        return "Gira alrededor de su eje y se desliza por él"
    if t == 1 and s == 2 and all(abs(np.dot(turns[0]["d"], d)) < 1e-6 for d in slides):
        return "Se desliza por la cara y gira sobre ella"
    slide = ("", f"se desliza {_along(slides[0])}" if s else "", "se desliza por un plano", "se desliza en cualquier dirección")[s]
    turn = ("", "gira alrededor de un eje", "gira alrededor de dos ejes", "gira en cualquier dirección")[t]
    text = " y ".join(x for x in (turn, slide) if x)
    return text[0].upper() + text[1:]
