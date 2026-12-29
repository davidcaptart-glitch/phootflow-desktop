"""Geometría de una pieza leída, en mm (numpy, sin OCCT): evaluar superficies y curvas con sus parámetros de origen.

Superficies y curvas son dicts sencillos (se escriben en JSON). Los parámetros son los del archivo salvo las longitudes, ya
en mm. `normal` es la natural (dP/du × dP/dv). Sirve para dos cosas: sacar puntos exactos de las curvas que el archivo solo
describe como cruce de dos superficies, y comprobar que cada arista está de verdad en sus dos caras.
"""
from __future__ import annotations

import numpy as np

EPS = 1e-12


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), EPS)


def _axes(s):
    a, x = np.array(s["axis"]), np.array(s["x"])
    return np.array(s["p"]), a, x, np.cross(a, x)


# ------------------------------------------------------------------------------------------------------- B-splines
def _basis(knots, deg: int, t):
    """Las `deg`+1 funciones que cuentan en cada `t` y el índice de la primera (Cox–de Boor)."""
    n = len(knots) - deg - 1
    t = np.clip(t, knots[deg], knots[n])
    k = np.clip(np.searchsorted(knots, t, side="right") - 1, deg, n - 1)
    out = np.zeros((len(t), deg + 1))
    out[:, 0] = 1.0
    for d in range(1, deg + 1):
        old, saved = out.copy(), np.zeros(len(t))
        for r in range(d):
            hi, lo = knots[k + r + 1], knots[k + 1 - d + r]
            w = old[:, r] / np.where(hi > lo, hi - lo, 1.0)
            out[:, r] = saved + (hi - t) * w
            saved = (t - lo) * w
        out[:, d] = saved
    return out, k - deg


def flat_knots(c) -> np.ndarray:
    return np.repeat(np.asarray(c["knots"], float), c["mults"])


def spline_points(c, t):
    """Puntos de una B-spline (racional si trae pesos), de la dimensión que sean sus polos."""
    b, first = _basis(flat_knots(c), c["degree"], np.atleast_1d(np.asarray(t, float)))
    poles = np.asarray(c["poles"], float)
    w = np.asarray(c["weights"], float) if c.get("weights") else np.ones(len(poles))
    h = np.column_stack([poles * w[:, None], w])
    p = np.einsum("ij,ijk->ik", b, h[first[:, None] + np.arange(c["degree"] + 1)])
    return p[:, :-1] / p[:, -1:]


def _solve(rows, first, rhs):
    """Resuelve el sistema de una interpolación: la matriz es una banda estrecha y no necesita cambiar filas de sitio."""
    n, w = len(rows), rows.shape[1]
    a, x = np.zeros((n, 2 * w + 1)), np.array(rhs, float)       # a[i, j - i + w] = elemento (i, j)
    a[np.arange(n)[:, None], first[:, None] + np.arange(w) - np.arange(n)[:, None] + w] = rows
    for i in range(n):
        for j in range(i + 1, min(i + w, n)):
            f = a[j, i - j + w] / a[i, w]
            if f:
                k = min(w, n - i)
                a[j, i - j + w:i - j + w + k] -= f * a[i, w:w + k]
                x[j] -= f * x[i]
    for i in range(n - 1, -1, -1):
        k = min(w, n - 1 - i)
        x[i] = (x[i] - a[i, w + 1:w + 1 + k] @ x[i + 1:i + 1 + k]) / a[i, w]
    return x


def interpolate(points, params=None):
    """La B-spline cúbica que pasa por los puntos (nudos «not-a-knot»); admite cualquier dimensión."""
    p = np.asarray(points, float)
    n = len(p)
    if params is None:
        params = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1))])
    t = np.asarray(params, float)
    deg = min(3, n - 1)
    inner = t[2:-2] if deg == 3 else t[1:-1] if deg == 1 else t[:0]
    flat = np.concatenate([[t[0]] * (deg + 1), inner, [t[-1]] * (deg + 1)])
    b, first = _basis(flat, deg, t)
    poles = _solve(b, first, p)
    knots = np.concatenate([[t[0]], inner, [t[-1]]])
    return {"degree": deg, "poles": poles, "knots": knots, "mults": [deg + 1] + [1] * len(inner) + [deg + 1]}


# --------------------------------------------------------------------------------------------------------- curvas
def curve_points(c, t):
    t = np.atleast_1d(np.asarray(t, float))[:, None]
    k = c["type"]
    if k == "line":
        return np.array(c["p"]) + t * np.array(c["d"])
    if k in ("circle", "ellipse"):
        p, _, x, y = _axes(c)
        return p + c["r"] * np.cos(t) * x + c.get("r2", c["r"]) * np.sin(t) * y
    if k == "bspline":
        return spline_points(c, t[:, 0])
    raise ValueError(k)


def surface_points(s, uv):
    uv = np.atleast_2d(np.asarray(uv, float))
    u, v = uv[:, :1], uv[:, 1:2]
    k = s["type"]
    if k == "revolution":
        p, a = np.array(s["p"]), np.array(s["axis"])
        c = curve_points(s["curve"], u[:, 0])
        z = p + ((c - p) @ a)[:, None] * a
        return z + (c - z) * np.cos(v) + np.cross(a, c - z) * np.sin(v)
    if k == "extrusion":
        return curve_points(s["curve"], u[:, 0]) + v * np.array(s["d"])
    if k == "bspline":
        bu, fu = _basis(np.repeat(s["uknots"], s["umults"]), s["udegree"], u[:, 0])
        bv, fv = _basis(np.repeat(s["vknots"], s["vmults"]), s["vdegree"], v[:, 0])
        pl = np.asarray(s["poles"], float)
        w = np.asarray(s["weights"], float) if s.get("weights") else np.ones(pl.shape[:2])
        h = np.concatenate([pl * w[..., None], w[..., None]], -1)
        g = h[(fu[:, None] + np.arange(s["udegree"] + 1))[:, :, None], (fv[:, None] + np.arange(s["vdegree"] + 1))[:, None, :]]
        q = np.einsum("ij,ik,ijkl->il", bu, bv, g)
        return q[:, :3] / q[:, 3:]
    p, a, x, y = _axes(s)
    if k == "plane":
        return p + u * x + v * y
    e = np.cos(u) * x + np.sin(u) * y
    if k == "cylinder":
        return p + s["r"] * e + v * a
    if k == "cone":
        return p + v * a + (s["r"] + v * s["sin"] / s["cos"]) * e
    if k == "sphere":
        return p + s["r"] * np.cos(v) * e + s["r"] * np.sin(v) * a
    if k == "torus":
        return p + (s["r"] + s["r2"] * np.cos(v)) * e + s["r2"] * np.sin(v) * a
    raise ValueError(k)


ANALYTIC = ("plane", "cylinder", "cone", "sphere", "torus")


def fit(at, breaks, tol: float, most: int) -> tuple[dict, float]:
    """B-spline cúbica de una curva `at(t)`, tramo a tramo con sus puntos y sus tangentes: en `breaks` puede haber una esquina.
    Parte cada tramo hasta quedar a menos de `tol`. Devuelve la curva y el error medido."""
    todo, done, gap = [(a, b) for a, b in zip(breaks, breaks[1:]) if b > a], [], 0.0
    s = np.array([0.25, 0.5, 0.75])
    while todo:
        a, b = np.array(todo).T
        h = b - a
        e = 1e-4 * h
        p = [at(q) for q in (a, a + e, a + 2 * e, b - 2 * e, b - e, b)]
        k = (h / (6 * e))[:, None]                      # la tangente por diferencias hacia dentro del tramo, por un tercio de su largo
        z = np.stack([p[0], p[0] + (4 * p[1] - 3 * p[0] - p[2]) * k, p[5] - (3 * p[5] - 4 * p[4] + p[3]) * k, p[5]], 1)
        w = np.stack([(1 - s) ** 3, 3 * s * (1 - s) ** 2, 3 * s ** 2 * (1 - s), s ** 3], 1)
        real = at((a[:, None] + h[:, None] * s).ravel()).reshape(len(a), 3, 3)
        off = np.linalg.norm(np.einsum("qk,nkd->nqd", w, z) - real, axis=2).max(1)
        full = len(done) + 2 * len(todo) > most
        todo = []
        for i in range(len(a)):
            if off[i] <= tol or full:
                done.append((a[i], b[i], z[i]))
                gap = max(gap, float(off[i]))
            else:
                m = (a[i] + b[i]) / 2
                todo += [(a[i], m), (m, b[i])]
    done.sort(key=lambda q: q[0])
    poles, knots, mults = [done[0][2][0]], [done[0][0]], [4]
    for i, (a, b, z) in enumerate(done):
        poles += [z[1], z[2]]
        knots.append(b)
        last = i == len(done) - 1
        d = 0 if last else np.linalg.norm((z[3] - z[2]) / (b - a) - (done[i + 1][2][1] - done[i + 1][2][0]) / (done[i + 1][1] - b)) * (b - a)
        smooth = not last and d < 1e-7                 # sin esquina, el punto de unión sobra
        if not smooth:
            poles.append(z[3])
        mults.append(4 if last else 2 if smooth else 3)
    return {"degree": 3, "poles": [q.tolist() for q in poles], "weights": None, "knots": [float(k) for k in knots], "mults": mults}, gap


def nearest(c, pts):
    """El parámetro del punto más cercano de una B-spline a cada punto."""
    f = flat_knots(c)
    lo, hi = f[c["degree"]], f[-c["degree"] - 1]
    t = np.linspace(lo, hi, 8 * len(c["poles"]) + 1)
    q = spline_points(c, t)
    t, h = t[[int(np.argmin(np.sum((q - p) ** 2, 1))) for p in pts]], (hi - lo) * 1e-5
    for _ in range(12):
        m = np.clip(t, lo + h, hi - h)
        a, b, d = (spline_points(c, m + k) for k in (-h, 0, h))
        d1, d2 = (d - a) / (2 * h), (a - 2 * b + d) / (h * h)
        g = np.sum((b - pts) * d1, 1)
        step = g / np.maximum(np.sum(d1 * d1, 1) + np.sum((b - pts) * d2, 1), EPS)
        new = np.clip(m - step, lo, hi)
        if np.abs(new - t).max() < 1e-12 * (hi - lo):
            break
        t = new
    return t


FREE = ("bspline", "revolution")


def _domain(s):
    if s["type"] == "bspline":
        return (s["uknots"][0], s["uknots"][-1]), (s["vknots"][0], s["vknots"][-1]), len(s["poles"]), len(s["poles"][0]), False
    c = s["curve"]
    if c["type"] == "bspline":
        return (c["knots"][0], c["knots"][-1]), (0.0, 2 * np.pi), len(c["poles"]), 12, True
    return ((0.0, 2 * np.pi), (0.0, 2 * np.pi), 12, 12, True) if c["type"] in ("circle", "ellipse") else None


def _free(s, pts):
    """`signed` de una superficie curva libre: el punto más cercano, por una rejilla y Gauss–Newton. None si no acaba de encontrarlo."""
    dom = _domain(s)
    if dom is None:
        return None
    (u0, u1), (v0, v1), nu, nv, turn = dom
    gu, gv = np.linspace(u0, u1, min(4 * nu, 120)), np.linspace(v0, v1, min(4 * nv, 120))
    grid = np.stack(np.meshgrid(gu, gv, indexing="ij"), -1).reshape(-1, 2)
    q = surface_points(s, grid)
    uv = grid[[int(np.argmin(np.sum((q - p) ** 2, 1))) for p in pts]]
    lo, hi = np.array([u0, -np.inf if turn else v0]), np.array([u1, np.inf if turn else v1])
    h = np.array([u1 - u0, v1 - v0]) * 1e-6
    for _ in range(40):
        m = np.clip(uv, lo + h, hi - h)
        du = (surface_points(s, m + [h[0], 0]) - surface_points(s, m - [h[0], 0])) / (2 * h[0])
        dv = (surface_points(s, m + [0, h[1]]) - surface_points(s, m - [0, h[1]])) / (2 * h[1])
        d = pts - surface_points(s, uv)
        a, b, c = np.sum(du * du, 1), np.sum(du * dv, 1), np.sum(dv * dv, 1)
        e, f = np.sum(d * du, 1), np.sum(d * dv, 1)
        det = np.maximum(a * c - b * b, EPS * (a * c + EPS))
        step = np.stack([(c * e - b * f) / det, (a * f - b * e) / det], 1)
        new = np.clip(uv + step, lo, hi)
        done = np.abs(new - uv).max() < 1e-9 * max(u1 - u0, v1 - v0)     # la derivada numérica no da para más
        uv = new
        if done:
            break
    n = unit(np.cross(du, dv))
    return np.sum((pts - surface_points(s, uv)) * n, 1), n


def signed(s, pts):
    """(distancia con signo, normal hacia fuera) de unos puntos a una superficie de las sencillas; None si no lo es."""
    if s["type"] == "offset":
        got = signed(s["base"], pts)
        return got and (got[0] - s["d"], got[1])
    if s.get("spine"):                  # redondeo de bola: a un radio del camino de su centro
        pts = np.atleast_2d(np.asarray(pts, float))
        d = pts - spline_points(s["spine"], nearest(s["spine"], pts))
        return np.linalg.norm(d, axis=1) - s["ball"], unit(d)
    if s["type"] in FREE:
        return _free(s, np.atleast_2d(np.asarray(pts, float)))
    if s["type"] not in ANALYTIC:
        return None
    pts = np.atleast_2d(np.asarray(pts, float))
    k, p, a = s["type"], np.array(s["p"]), np.array(s["axis"])
    d = pts - p
    if k == "plane":
        return d @ a, np.broadcast_to(a, pts.shape)
    if k == "sphere":
        return np.linalg.norm(d, axis=1) - s["r"], unit(d)
    h = d @ a
    rad = d - h[:, None] * a
    r, e = np.linalg.norm(rad, axis=1), unit(rad)
    if k == "cylinder":
        return r - s["r"], e
    if k == "cone":
        n = s["cos"] * e - s["sin"] * a
        return (r - s["r"]) * s["cos"] - h * s["sin"], n
    q = d - s["r"] * e                  # toro
    return np.linalg.norm(q, axis=1) - s["r2"], unit(q)


def onto_both(s1, s2, pts, steps: int = 30):
    """Lleva unos puntos al cruce de dos superficies sencillas, por el camino más corto (Newton). None si no se puede."""
    p = np.array(pts, float)
    for _ in range(steps):
        a, b = signed(s1, p), signed(s2, p)
        if a is None or b is None:
            return None
        (d1, n1), (d2, n2) = a, b
        g = np.sum(n1 * n2, 1)
        det = np.maximum(1 - g * g, 1e-9)
        k1, k2 = (d1 - g * d2) / det, (d2 - g * d1) / det
        p = p - k1[:, None] * n1 - k2[:, None] * n2
        if max(np.abs(d1).max(), np.abs(d2).max()) < 1e-10:
            break
    return p
