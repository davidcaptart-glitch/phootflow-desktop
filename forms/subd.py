"""Las formas que se estiran (D-555): una malla de control de cuadriláteros y la superficie suave que sale de ella (sin Qt ni OCCT, con numpy).

Se guarda la malla (`cage` = {"v": puntos en mm, "f": cuadriláteros}); lo demás se rehace. La superficie es la de Catmull–Clark: con los bordes abiertos y las
esquinas de una plancha en su sitio. `Net` prepara una vez lo que depende de cómo se unen los puntos; tirar de la forma es **lineal**, así que mientras se arrastra
solo se suma (`Pull`). Al soltar, `patches` da cada cuadrilátero como superficie cúbica exacta, y `forms.occt_free` las cose.
"""
from __future__ import annotations

import functools
import math

import numpy as np

LEVEL = 3                        # cada cuadrilátero, en 8 × 8 a la vista
N = 2 ** LEVEL + 1
SHAPES = {"plate": "Plancha", "tube": "Tubo", "ball": "Bola", "box": "Caja redondeada"}
MAX_FACES = 600
FINISH = ("", "solid", "wall")   # abierta, maciza o con grosor


class Net:
    """Lo que depende solo de los cuadriláteros: cómo se parten y qué puntos rodean a cada uno."""

    def __init__(self, faces, n: int, levels: int = LEVEL):
        self.n, self.levels, self.steps = n, levels, []
        q = np.asarray(faces, np.int64).reshape(-1, 4)
        self.faces = len(q)
        for _ in range(levels):
            s = _Step(q, n)
            self.steps.append(s)
            q, n = s.q, s.n + len(s.q0) + len(s.e)
        self.q, self.m = q, n                                   # los cuadriláteros y puntos que se ven
        self.end = _Step(q, n)
        self.tri = np.vstack([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
        self.around = _around(q.reshape(-1), np.repeat(np.arange(len(q)), 4), n, len(q))
        row = _grid(levels)                                     # el sitio de cada esquina de cada hijo en la rejilla de su cuadrilátero
        k = 2 ** levels
        g = np.zeros((self.faces, k + 1, k + 1), np.int64)
        g[:, row[..., 0], row[..., 1]] = q.reshape(self.faces, -1, 4)
        self.grid = g
        self.rims = _rims(q)
        self.cage_rims = _rims(np.asarray(faces, np.int64).reshape(-1, 4))

    def surface(self, v) -> np.ndarray:
        """Los puntos de la superficie (los que se ven), exactos: el límite de partir sin fin."""
        v = np.asarray(v, float)
        for s in self.steps:
            v = s.split(v)
        return self.end.limit(v)

    def normals(self, p: np.ndarray) -> np.ndarray:
        a, b, c, d = (p[self.q[:, i]] for i in range(4))
        f = np.zeros((len(self.q) + 1, 3))
        f[:-1] = np.cross(c - a, d - b)
        n = f[self.around].sum(1)
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


@functools.lru_cache(maxsize=8)
def _net(raw: bytes, n: int) -> Net:
    return Net(np.frombuffer(raw, np.int64), n)


def net(cage: dict) -> Net:
    return _net(np.asarray(cage["f"], np.int64).tobytes(), len(cage["v"]))


def _around(who, what, n: int, blank: int) -> np.ndarray:
    """Por cada punto, sus vecinos en una fila; lo que sobra apunta a `blank`, una fila de ceros."""
    order = np.argsort(who, kind="stable")
    who, what = who[order], what[order]
    count = np.bincount(who, minlength=n)
    first = np.r_[0, np.cumsum(count)[:-1]]
    out = np.full((n, max(int(count.max()), 1)), blank, np.int64)
    out[who, np.arange(len(who)) - first[who]] = what
    return out


class _Step:
    """Partir una vez. Los puntos nuevos: los de antes, uno por cuadrilátero y uno por lado."""

    def __init__(self, q: np.ndarray, n: int):
        self.q0, self.n, m = q, n, len(q)
        side = np.stack([q, np.roll(q, -1, 1)], 2).reshape(-1, 2)
        key = np.sort(side, 1)
        self.e, inv, count = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        inv = inv.reshape(m, 4)
        self.open = count == 1
        self.ef = _around(inv.reshape(-1), np.repeat(np.arange(m), 4), len(self.e), m)[:, :2]
        self.vf = _around(q.reshape(-1), np.repeat(np.arange(m), 4), n, m)
        self.ve = _around(self.e.reshape(-1), np.repeat(np.arange(len(self.e)), 2), n, len(self.e))
        self.k = np.maximum(np.bincount(q.reshape(-1), minlength=n), 1)[:, None].astype(float)
        rim = self.e[self.open]
        self.rim = np.unique(rim)
        self.near = _around(rim.reshape(-1), rim[:, ::-1].reshape(-1), n, n)[self.rim][:, :2] if len(rim) else np.zeros((0, 2), int)
        self.fixed = self.rim[self.k[self.rim, 0] == 1]          # la esquina de una plancha no se redondea
        mid = n + m + inv
        self.q = np.stack([np.stack([q[:, i], mid[:, i], n + np.arange(m), mid[:, i - 1]], 1) for i in range(4)], 1).reshape(-1, 4)

    def split(self, v: np.ndarray) -> np.ndarray:
        z = np.zeros((1, 3))
        f = np.vstack([v[self.q0].mean(1), z])
        mid = v[self.e].mean(1)
        e = np.where(self.open[:, None], mid, mid / 2 + f[self.ef].sum(1) / 4)
        k = self.k
        p = (k - 3) / k * v + (f[self.vf].sum(1) + 2 * np.vstack([mid, z])[self.ve].sum(1)) / k ** 2
        p[self.rim] = .75 * v[self.rim] + .125 * v[self.near].sum(1) if len(self.rim) else 0
        p[self.fixed] = v[self.fixed]
        return np.vstack([p, f[:-1], e])

    def limit(self, v: np.ndarray) -> np.ndarray:
        z = np.zeros((1, 3))
        k = self.k
        sides = np.vstack([v[self.e].sum(1), z])[self.ve].sum(1) - k * v
        far = np.vstack([v[self.q0].sum(1), z])[self.vf].sum(1) - k * v - 2 * sides
        p = (k * k * v + 4 * sides + far) / (k * (k + 5))
        p[self.rim] = (4 * v[self.rim] + v[self.near].sum(1)) / 6 if len(self.rim) else 0
        p[self.fixed] = v[self.fixed]
        return p


@functools.lru_cache(maxsize=4)
def _grid(levels: int) -> np.ndarray:
    """(4^n, 4, 2): fila y columna de cada esquina de cada nieto. El hijo `i` empieza en la esquina `i` de su madre, girado `i` cuartos."""
    out = np.array([[[0, 0], [0, 1], [1, 1], [1, 0]]])
    for lv in range(levels):
        h, kids = 2 ** lv, []
        for i in range(4):
            g = out
            for _ in range(i):
                g = np.stack([g[..., 1], h - g[..., 0]], -1)
            kids.append(g + np.array([(0, 0), (0, h), (h, h), (h, 0)][i]))
        out = np.concatenate(kids)
    return out


def _rims(q: np.ndarray) -> list[np.ndarray]:
    """Los bordes abiertos, cada uno en orden."""
    side = np.stack([q, np.roll(q, -1, 1)], 2).reshape(-1, 2)
    key = np.sort(side, 1)
    _, inv, count = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    go = {int(a): int(b) for a, b in side[count[inv.reshape(-1)] == 1]}
    out = []
    while go:
        a, b = go.popitem()
        loop = [a]
        while b != a and b in go:
            loop.append(b)
            b = go.pop(b)
        out.append(np.array(loop))
    return out


# ------------------------------------------------------------------ formas de partida
def _pack(v, f) -> dict:
    return {"v": np.round(np.asarray(v, float), 6).tolist(), "f": np.asarray(f, int).tolist()}


def _box(steps) -> tuple[np.ndarray, list]:
    """Una caja de −1 a 1 con sus puntos en `steps` (uno por eje), mirando hacia fuera."""
    ix, v, f = {}, [], []
    a, b, c = steps

    def p(i, j, k):
        if (i, j, k) not in ix:
            ix[i, j, k] = len(v)
            v.append([a[i], b[j], c[k]])
        return ix[i, j, k]
    x, y, z = len(a) - 1, len(b) - 1, len(c) - 1
    for i in range(x):
        for j in range(y):
            f += [[p(i, j, 0), p(i, j + 1, 0), p(i + 1, j + 1, 0), p(i + 1, j, 0)], [p(i, j, z), p(i + 1, j, z), p(i + 1, j + 1, z), p(i, j + 1, z)]]
    for i in range(x):
        for k in range(z):
            f += [[p(i, 0, k), p(i + 1, 0, k), p(i + 1, 0, k + 1), p(i, 0, k + 1)], [p(i, y, k), p(i, y, k + 1), p(i + 1, y, k + 1), p(i + 1, y, k)]]
    for j in range(y):
        for k in range(z):
            f += [[p(0, j, k), p(0, j, k + 1), p(0, j + 1, k + 1), p(0, j + 1, k)], [p(x, j, k), p(x, j + 1, k), p(x, j + 1, k + 1), p(x, j, k + 1)]]
    return np.array(v, float), f


def fitted(cage: dict, size) -> dict:
    """La misma forma, para que la superficie (no la malla) mida `size` y se apoye en z = 0. Un 0 o un None deja ese eje como está."""
    v, n = np.array(cage["v"], float), net(cage)
    for _ in range(3):
        p = n.surface(v)
        lo, hi = p.min(0), p.max(0)
        k = np.array([s / (h - a) if s and h - a > 1e-9 else 1.0 for s, a, h in zip(size, lo, hi)])
        v = (v - (lo + hi) / 2 * (1, 1, 0) - lo * (0, 0, 1)) * k
    return _pack(v, cage["f"])


def start(shape: str) -> dict:
    """La malla de una forma de partida."""
    if shape == "plate":
        t = np.linspace(-60, 60, 7)
        v = [[x, y, 0.0] for y in t for x in t]
        return _pack(v, [[r * 7 + c, r * 7 + c + 1, r * 7 + c + 8, r * 7 + c + 7] for r in range(6) for c in range(6)])
    if shape == "tube":
        return tube([0, 12, 28, 50, 72, 94, 116, 138, 150, 160], 34.0)
    if shape == "ball":
        t = np.tan(np.linspace(-1, 1, 5) * math.pi / 4)
        v, f = _box((t, t, t))
        v *= 40 / np.linalg.norm(v, axis=1, keepdims=True)
        n = Net(f, len(v))
        side = np.arange(len(v))                                # cada punto de la malla sigue siendo el primero de los que se ven
        for _ in range(30):
            v *= 40 / np.linalg.norm(n.surface(v)[side], axis=1, keepdims=True)
        return _pack(v + (0, 0, 40), f)
    if shape == "box":
        size = (100.0, 70.0, 50.0)
        v, f = _box([np.array([-1, -1 + 26 / s, 0, 1 - 26 / s, 1]) for s in size])
        return fitted(_pack(v * np.array(size) / 2, f), size)
    raise ValueError(f"No conozco la forma «{shape}»")


def tube(heights, radius: float, sides: int = 12) -> dict:
    """Un tubo con el fondo cerrado y la boca abierta."""
    m, s, v, f = sides, sides // 4, [], []
    r = radius * 6 / (4 + 2 * math.cos(2 * math.pi / m))       # la superficie pasa por dentro de sus puntos
    for z in heights:
        v += [[r * math.cos(a), r * math.sin(a), z] for a in (2 * math.pi * (i + .5) / m + math.pi for i in range(m))]
    for k in range(len(heights) - 1):
        f += [[k * m + i, k * m + (i + 1) % m, (k + 1) * m + (i + 1) % m, (k + 1) * m + i] for i in range(m)]
    g = {}
    for i in range(s):
        g[0, i], g[i, s], g[s, s - i], g[s - i, 0] = i, s + i, 2 * s + i, 3 * s + i
    for a in range(1, s):
        for b in range(1, s):
            g[a, b] = len(v)
            x, y = 2 * b / s - 1, 2 * a / s - 1                 # de cuadrado a círculo
            p = np.array([-x * math.sqrt(1 - y * y / 2), -y * math.sqrt(1 - x * x / 2)]) @ np.array([[1, 1], [-1, 1]]) / math.sqrt(2)
            v.append([*(p * r * .92), heights[0]])
    f += [[g[a, b], g[a + 1, b], g[a + 1, b + 1], g[a, b + 1]] for a in range(s) for b in range(s)]
    return _pack(v, f)


def clean(cage) -> dict:
    """La malla de un archivo, si vale. ValueError si no."""
    v, f = np.asarray(cage["v"], float), np.asarray(cage["f"])
    if v.ndim != 2 or v.shape[1] != 3 or not len(v) or not np.isfinite(v).all() or np.abs(v).max() > 1e5:
        raise ValueError("Los puntos de la forma no valen")
    if f.ndim != 2 or f.shape[1] != 4 or not 0 < len(f) <= MAX_FACES or f.dtype.kind != "i" or f.min() < 0 or f.max() >= len(v):
        raise ValueError("La malla de la forma no vale")
    side = np.stack([f, np.roll(f, -1, 1)], 2).reshape(-1, 2)
    if len(np.unique(side, axis=0)) < len(side) or len(np.unique(f)) < len(v):
        raise ValueError("La malla de la forma no vale")
    return {"v": v.tolist(), "f": f.tolist()}


# ------------------------------------------------------------------ estirar
def fall(d: np.ndarray, reach: float, flat: float = 0.0) -> np.ndarray:
    """Cuánto acompaña lo que está a `d` mm: del todo hasta `flat` y suave hasta `reach` más allá."""
    t = np.clip((d - flat) / max(reach, 1e-9), 0, 1)
    return (1 - t * t) ** 2


class Pull:
    """Un tirón. `at` = el punto de la superficie que se ha cogido; `rim` = el borde abierto entero, o None. `to(d)` = la malla y lo que se ve con ese punto llevado
    `d` mm: solo sumas, porque la superficie depende de sus puntos de forma lineal."""

    def __init__(self, cage: dict, at, reach: float, flat: float = 0.0, rim: int | None = None, sym: str = ""):
        self.cage, self.net = cage, net(cage)
        self.v0 = v = np.array(cage["v"], float)
        self.p0 = p = self.net.surface(v)
        self.at, self.sym = np.array(at, float), sym
        self.i = i = int(np.argmin(((p - self.at) ** 2).sum(1)))
        self.at = p[i]
        r = np.hypot(v[:, 0], v[:, 1])
        ra = math.hypot(*self.at[:2])
        loop = self.net.cage_rims[rim] if rim is not None else None

        def away(q):
            if loop is not None:                                # lo que hay hasta el borde, por el camino más corto
                a, b = v[loop], np.roll(v[loop], -1, 0)
                ab = b - a
                t = np.clip(((v[:, None] - a) * ab).sum(2) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
                return np.linalg.norm(v[:, None] - a - t[..., None] * ab, axis=2).min(1)
            if sym == "turn":
                return np.hypot(r - ra, v[:, 2] - self.at[2])
            return np.linalg.norm(v - q, axis=1)
        d = away(self.at)
        reach = max(reach, 1.6 * float(d.min() - flat), 1e-3)   # «Solo esto» mueve al menos lo que tiene más cerca
        w = fall(d, reach, flat)
        if sym == "turn":
            u = np.zeros_like(v)
            u[:, :2] = v[:, :2] / max(ra, 1e-9) if ra > 1e-6 else 0
            near = np.minimum(1.0, 1.0 / np.maximum(r / max(ra, 1e-9), 1e-9))[:, None]
            fields = [u * near * w[:, None], w[:, None] * (0, 0, 1.0)]
            out = np.array([*self.at[:2], 0]) / ra if ra > 1e-6 else np.zeros(3)
            self.ways = np.array([out, (0, 0, 1.0)])
        else:
            fields = [w[:, None] * e for e in np.eye(3)]
            if sym == "x" and loop is None:
                w2 = fall(away(self.at * (-1, 1, 1)), reach, flat)
                fields = [f + w2[:, None] * e * (-1 if k == 0 else 1) for k, (f, e) in enumerate(zip(fields, np.eye(3)))]
                if abs(self.at[0]) < 1e-3:                      # justo en medio: no se separa de su mitad
                    fields[0] = np.zeros_like(v)
            self.ways = np.eye(3)
        self.fields = np.array(fields)
        self.moves = np.array([self.net.surface(f) for f in fields])
        got = self.moves[:, i] @ self.ways.T                    # cuánto se mueve el punto cogido con cada uno
        self.back = np.linalg.pinv(got.T, rcond=.05)

    def amounts(self, d) -> np.ndarray:
        return self.back @ (self.ways @ np.asarray(d, float))

    def surface(self, d) -> np.ndarray:
        return self.p0 + np.tensordot(self.amounts(d), self.moves, 1)

    def to(self, d) -> dict:
        return {"v": np.round(self.v0 + np.tensordot(self.amounts(d), self.fields, 1), 6).tolist(), "f": self.cage["f"]}

    def spot(self, d) -> np.ndarray:
        """Dónde queda de verdad el punto cogido (con simetría, no siempre donde está el ratón)."""
        return self.surface(d)[self.i]


# ------------------------------------------------------------------ lo exacto
@functools.lru_cache(maxsize=2)
def _spline(n: int) -> tuple[np.ndarray, np.ndarray]:
    """(de `n` muestras seguidas a los `n` + 2 polos de una cúbica que pasa por ellas; de sus muestras a los 4 polos de un solo tramo)."""
    k, m = np.r_[[0] * 4, range(1, n - 1), [n - 1] * 4].astype(float), n + 2

    def basis(x):
        b = np.array([1.0 if k[i] <= x < k[i + 1] or x == k[-1] and k[i] < k[i + 1] == x else 0.0 for i in range(len(k) - 1)])
        for p in range(1, 4):
            b = np.array([(b[i] * (x - k[i]) / (k[i + p] - k[i]) if k[i + p] > k[i] else 0)
                          + (b[i + 1] * (k[i + p + 1] - x) / (k[i + p + 1] - k[i + 1]) if k[i + p + 1] > k[i + 1] else 0) for i in range(len(b) - 1)])
        return b
    a, b = np.zeros((m, m)), np.zeros((m, n))
    for i in range(n):
        a[i] = basis(float(i))
        b[i, i] = 1
    c = np.array([-25, 48, -36, 16, -3]) / 12
    a[n, :2], b[n, :5] = (-3, 3), c
    a[n + 1, -2:], b[n + 1, -5:] = (-3, 3), -c[::-1]
    t = np.linspace(0, 1, n)
    bez = np.array([(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3]).T
    return np.linalg.solve(a, b), np.linalg.pinv(bez)


def _cubic(p: np.ndarray) -> list:
    """Las muestras (cara, fila, columna) como superficies cúbicas que miran hacia fuera: 4 × 4 polos si bastan; si no, 11 × 11."""
    many, one = _spline(N)
    t = np.linspace(0, 1, N)
    bez = np.array([(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3]).T
    few = np.einsum("ai,fjik,bj->fabk", one, p, one)
    off = np.abs(np.einsum("ia,fabk,jb->fjik", bez, few, bez) - p).max((1, 2, 3))
    full = np.einsum("ai,fjik,bj->fabk", many, p, many)
    return [(few if off[i] < 1e-7 else full)[i] for i in range(len(p))]


def _rows(patches) -> list:
    return [np.round(q, 9).tolist() for q in patches]


def patches(cage: dict) -> list:
    """Cada cuadrilátero como superficie cúbica exacta. Casi todos son de una pieza; junto a los puntos especiales, no."""
    n = net(cage)
    return _rows(_cubic(n.surface(cage["v"])[n.grid]))


def _true_normals(n: Net, p: np.ndarray) -> np.ndarray:
    """Hacia fuera en cada punto, de las derivadas de la superficie; la misma para los trozos que se juntan en él, y así no se abre nada al darle grosor."""
    many, _one = _spline(N)
    k, m = np.r_[[0] * 4, range(1, N - 1), [N - 1] * 4].astype(float), N + 2
    slope = np.zeros((m - 1, m))                                # de los polos a los de su derivada
    for i in range(m - 1):
        w = 3 / (k[i + 4] - k[i + 1])
        slope[i, i], slope[i, i + 1] = -w, w
    kk = k[1:-1]

    def basis2(x):
        b = np.array([1.0 if kk[i] <= x < kk[i + 1] or x == kk[-1] and kk[i] < kk[i + 1] == x else 0.0 for i in range(len(kk) - 1)])
        for q in (1, 2):
            b = np.array([(b[i] * (x - kk[i]) / (kk[i + q] - kk[i]) if kk[i + q] > kk[i] else 0)
                          + (b[i + 1] * (kk[i + q + 1] - x) / (kk[i + q + 1] - kk[i + 1]) if kk[i + q + 1] > kk[i + 1] else 0) for i in range(len(b) - 1)])
        return b
    d = np.array([basis2(float(i)) for i in range(N)]) @ slope @ many
    g = p[n.grid]
    up = np.cross(np.einsum("cj,fijk->fick", d, g), np.einsum("ri,fijk->frjk", d, g))
    up /= np.maximum(np.linalg.norm(up, axis=3, keepdims=True), 1e-12)
    out = np.zeros_like(p)
    np.add.at(out, n.grid.reshape(-1), up.reshape(-1, 3))
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def wall(cage: dict, thickness: float, out: bool = False) -> dict:
    """Las superficies de la forma con grosor: {patches, inner (mirando al otro lado), rims (el canto de cada boca)}."""
    n = net(cage)
    p = n.surface(cage["v"])
    q = p + _true_normals(n, p) * (thickness if out else -thickness)
    one, two = _cubic(p[n.grid]), _cubic(q[n.grid])
    sides = {}
    for i, f in enumerate(cage["f"]):
        for k in range(4):
            sides[f[k], f[(k + 1) % 4]] = (i, k)
    many, _one = _spline(N)

    def side(x, i, k):                                          # las muestras de un lado, de su primera esquina a la segunda
        g = n.grid[i]
        return many @ x[[g[0], g[:, -1], g[-1, ::-1], g[::-1, 0]][k]]
    strips = []
    for loop in n.cage_rims:
        a = loop.tolist()
        for x, y in zip(a, a[1:] + a[:1]):
            i, k = sides[x, y]
            strips.append(np.array([side(p, i, k), side(q, i, k)]))
    return {"patches": _rows(one), "inner": _rows(x.transpose(1, 0, 2) for x in two), "rims": _rows(strips)}


def _enclosed(p, tri) -> float:
    a, b, c = (p[tri[:, k]] for k in range(3))
    return float((a * np.cross(b, c)).sum() / 6)


def area(p, tri) -> float:
    return float(np.linalg.norm(np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]]), axis=1).sum() / 2)


def expected(cage: dict, finish: str = "", thickness: float = 0.0, out: bool = False) -> dict:
    """Lo que tiene que dar el sólido, contado aparte sobre lo que se ve: {area, volume}. El motor a veces dice «válido» y se ha comido material."""
    n = net(cage)
    p = n.surface(cage["v"])
    got = {"area": area(p, n.tri), "rims": len(n.rims)}
    if finish == "solid":
        v = _enclosed(p, n.tri)
        for loop in n.rims:                                     # la tapa, en abanico desde su centro
            q, mid = p[loop], p[loop].mean(0)
            v -= float((q * np.cross(np.roll(q, -1, 0), mid)).sum() / 6)
        got["volume"] = v
    elif finish == "wall":
        nrm = _true_normals(n, p)
        q = p + nrm * (thickness if out else -thickness)
        v = _enclosed(p, n.tri) - _enclosed(q, n.tri)
        for loop in n.rims:
            a, b = loop, np.roll(loop, -1)
            strip = np.vstack([p, q])
            k = len(p)
            v += _enclosed(strip, np.vstack([np.c_[b, a, a + k], np.c_[b, a + k, b + k]]))
        got["volume"] = abs(v)
    return got


def thickest(cage: dict, out: bool = False, most: float = 1000.0) -> tuple[float, list | None]:
    """(el grosor que cabe, dónde se acaba): más allá, las caras paralelas se darían la vuelta en la curva más cerrada."""
    n = net(cage)
    p = n.surface(cage["v"])
    nrm = _true_normals(n, p) * (1 if out else -1)
    a, b, c = (n.tri[:, k] for k in range(3))
    u, v, du, dv = p[b] - p[a], p[c] - p[a], nrm[b] - nrm[a], nrm[c] - nrm[a]
    up = np.cross(u, v)
    size = np.maximum((up * up).sum(1), 1e-18)                  # lo que le queda a cada triángulo es una parábola en el grosor
    k0, k1, k2 = 1.0, ((np.cross(du, v) + np.cross(u, dv)) * up).sum(1) / size, (np.cross(du, dv) * up).sum(1) / size
    with np.errstate(divide="ignore", invalid="ignore"):
        root = np.sqrt(np.maximum(k1 * k1 - 4 * k2 * k0, 0))
        t = np.where(np.abs(k2) < 1e-12, -k0 / k1, np.minimum(*(np.where(x > 0, x, np.inf) for x in ((-k1 - root) / (2 * k2), (-k1 + root) / (2 * k2)))))
    t = np.where((t > 0) & (k1 * k1 - 4 * k2 >= 0), t, np.inf)
    i = int(np.argmin(t))
    return (float(t[i]), p[n.tri[i]].mean(0).tolist()) if t[i] < most else (most, None)


def crossing(cage: dict) -> list | None:
    """Dónde se ha doblado sobre sí misma la superficie de tanto tirar (una arista viva hacia atrás), o None."""
    n = net(cage)
    p = n.surface(cage["v"])
    a, b, c, d = (p[n.q[:, i]] for i in range(4))
    f = np.cross(c - a, d - b)
    f /= np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-12)
    key = np.sort(np.stack([n.q, np.roll(n.q, -1, 1)], 2).reshape(-1, 2), 1)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    pair = _around(inv.reshape(-1), np.repeat(np.arange(len(n.q)), 4), int(inv.max()) + 1, len(n.q))
    pair = pair[(pair < len(n.q)).all(1)] if pair.shape[1] == 2 else pair[:0]
    if not len(pair):
        return None
    dot = (f[pair[:, 0]] * f[pair[:, 1]]).sum(1)
    k = int(np.argmin(dot))
    return p[n.q[pair[k, 0]]].mean(0).tolist() if dot[k] < -.2 else None


def sizes(cage: dict, sym: str = "") -> dict:
    """Lo que se lee al lado: ancho, fondo y alto; y con la simetría «Alrededor», el diámetro de cada boca."""
    n = net(cage)
    p = n.surface(cage["v"])
    out = {"box": (p.max(0) - p.min(0)).tolist()}
    if sym == "turn":
        out["mouths"] = [2 * float(np.hypot(p[x, 0], p[x, 1]).mean()) for x in n.rims]
    return out


# ------------------------------------------------------------------ para la receta
def resolve(f: dict, vals: dict) -> dict:
    """Lo que necesita el motor de una operación «free»."""
    from . import params as PA
    cage = clean(f.get("cage") or {})
    way, op = f.get("finish") or "", f.get("op", "new")
    if way not in FINISH or op not in ("new", "add", "cut"):
        raise ValueError("Esta versión no conoce cómo acaba esta forma")
    if op != "new" and not way:
        raise ValueError("Está abierta: hazla maciza o dale grosor antes de sumarla o cortarla")
    at = crossing(cage)
    if at:
        e = ValueError("Aquí la forma se dobla sobre sí misma: afloja ese tirón")
        e.where = at
        raise e
    s = {"op": op, "finish": way}
    n = net(cage)
    if way == "solid" and n.rims:
        p = n.surface(cage["v"])
        lo, hi = p.min(0), p.max(0)
        if len(n.rims) > 6 or abs(expected(cage, "solid")["volume"]) < 1e-4 * float(np.linalg.norm(hi - lo)) ** 3:
            raise ValueError("Una plancha no encierra nada: dale grosor")
    if way == "wall":
        s["thickness"], s["out"] = PA.number(f.get("thickness", 2), vals), bool(f.get("out"))
        if s["thickness"] <= 0:
            raise ValueError("El grosor tiene que ser mayor que cero")
        most, at = thickest(cage, s["out"])
        if s["thickness"] > most * .98:
            cab = math.floor(most * 9.5) / 10
            e = ValueError(f"Aquí la curva es muy cerrada: caben como mucho {cab:g} mm".replace(".", ",") if cab >= .1 else "Aquí la curva es demasiado cerrada para darle grosor")
            e.where, e.info = at, {"most": cab}
            raise e
    if way == "wall":
        s.update(wall(cage, s["thickness"], s["out"]))
    else:
        s["patches"] = patches(cage)
    s["expect"] = expected(cage, way, s.get("thickness", 0.0), s.get("out", False))
    return s
