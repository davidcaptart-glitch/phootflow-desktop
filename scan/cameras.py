"""Dónde estaba la cámara en cada foto (numpy, sin Qt): leer lo que deja COLMAP, proyectar y poner los ejes del objeto.

La pantalla va como en COLMAP: el centro del primer píxel es (0.5, 0.5). Las unidades son las suyas hasta que se da una medida (`build`).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field, replace

import numpy as np


class ScanError(ValueError):
    """El texto lo dice para el usuario."""


@dataclass(frozen=True)
class Shot:
    """Una foto situada: X_cámara = R·X + t."""
    name: str
    size: tuple[int, int]                    # ancho y alto, px
    f: float
    c: tuple[float, float]
    k: tuple[float, float]
    R: np.ndarray
    t: np.ndarray

    @property
    def eye(self) -> np.ndarray:
        return -self.R.T @ self.t

    def scaled(self, side: int) -> "Shot":
        """La misma foto reducida a `side` px de lado largo."""
        a = side / max(self.size)
        return replace(self, size=(round(self.size[0] * a), round(self.size[1] * a)), f=self.f * a, c=(self.c[0] * a, self.c[1] * a))

    def project(self, X) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(x, y, profundidad) en px de la foto."""
        q = np.asarray(X, float) @ self.R.T + self.t
        z = np.where(np.abs(q[..., 2]) < 1e-12, 1e-12, q[..., 2])
        x, y = q[..., 0] / z, q[..., 1] / z
        r2 = x * x + y * y
        d = 1 + r2 * (self.k[0] + self.k[1] * r2)
        return self.f * x * d + self.c[0], self.f * y * d + self.c[1], q[..., 2]

    def ray(self, x: float, y: float) -> np.ndarray:
        d = self.R.T @ np.array([(x - self.c[0]) / self.f, (y - self.c[1]) / self.f, 1.0])
        return d / np.linalg.norm(d)


@dataclass
class Cameras:
    shots: dict[str, Shot] = field(default_factory=dict)
    points: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    error: np.ndarray = field(default_factory=lambda: np.zeros(0))       # px de cada punto
    seen: np.ndarray = field(default_factory=lambda: np.zeros(0, int))   # en cuántas fotos


def _rows(path: str) -> list[list[str]]:
    if not os.path.isfile(path):
        raise ScanError("No se ha podido situar ninguna cámara.")
    with open(path, encoding="utf-8", errors="replace") as f:
        return [x.split() for x in f if not x.startswith("#")]


def _lens(model: str, p: list[float]) -> tuple[float, tuple, tuple]:
    if model == "SIMPLE_PINHOLE":
        return p[0], (p[1], p[2]), (0.0, 0.0)
    if model == "PINHOLE":
        return (p[0] + p[1]) / 2, (p[2], p[3]), (0.0, 0.0)
    if model == "SIMPLE_RADIAL":
        return p[0], (p[1], p[2]), (p[3], 0.0)
    if model == "RADIAL":
        return p[0], (p[1], p[2]), (p[3], p[4])
    raise ScanError(f"Las cámaras vienen con un tipo de lente que aún no se lee ({model}).")


def _turn(w, x, y, z) -> np.ndarray:
    n = np.sqrt(w * w + x * x + y * y + z * z)
    w, x, y, z = w / n, x / n, y / n, z / n
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def read(folder: str) -> Cameras:
    """La reconstrucción de COLMAP en texto (`cameras.txt`, `images.txt`, `points3D.txt`)."""
    lens = {}
    for r in _rows(os.path.join(folder, "cameras.txt")):
        if r:
            lens[r[0]] = ((int(r[2]), int(r[3])), *_lens(r[1], [float(v) for v in r[4:]]))
    out = Cameras()
    for r in _rows(os.path.join(folder, "images.txt"))[::2]:                                 # la segunda línea de cada foto son sus puntos; puede estar vacía
        if len(r) < 10:
            continue
        size, f, c, k = lens[r[8]]
        name = " ".join(r[9:])
        out.shots[name] = Shot(name, size, f, c, k, _turn(*map(float, r[1:5])), np.array([float(v) for v in r[5:8]]))
    P = [r for r in _rows(os.path.join(folder, "points3D.txt")) if len(r) >= 8]
    if P:
        out.points = np.array([[float(v) for v in r[1:4]] for r in P])
        out.error = np.array([float(r[7]) for r in P])
        out.seen = np.array([(len(r) - 8) // 2 for r in P])
    if not out.shots:
        raise ScanError("No se ha podido situar ninguna cámara.")
    return out


# ------------------------------------------------------------------ los ejes del objeto
@dataclass(frozen=True)
class Axes:
    """Origen sobre la mesa, debajo del objeto; las filas de B son los ejes (Z hacia arriba)."""
    O: np.ndarray
    B: np.ndarray
    reach: float                             # distancia típica de las cámaras
    table: bool                              # hay una superficie plana debajo

    def world(self, X) -> np.ndarray:
        return self.O + np.asarray(X, float) @ self.B

    def local(self, X) -> np.ndarray:
        return (np.asarray(X, float) - self.O) @ self.B.T


def centre(shots, middles) -> np.ndarray:
    """El punto más cercano a los rayos que pasan por el centro de cada silueta, sin hacer caso a las que se van lejos."""
    d = np.array([s.ray(*middles[s.name]) for s in shots])
    Q, E, w = np.eye(3) - d[:, :, None] * d[:, None, :], np.array([s.eye for s in shots]), np.ones(len(shots))
    for _ in range(12):
        A = np.einsum("n,nij->ij", w, Q)
        if np.linalg.cond(A) > 1e6:
            raise ScanError("Las fotos están hechas casi desde el mismo sitio. Hay que dar la vuelta al objeto.")
        O = np.linalg.solve(A, np.einsum("n,nij,nj->i", w, Q, E))
        far = np.linalg.norm(np.einsum("nij,nj->ni", Q, O - E), axis=1)
        w = 1 / np.maximum(far, max(1e-3 * float(np.median(far)), 1e-12))
    return O


def _plane(near, E, r: float, least: float, seed: int, like=None) -> tuple[np.ndarray, np.ndarray] | None:
    """(un punto, la normal hacia las cámaras) del plano con más puntos; con `like`, solo los casi paralelos a esa dirección."""
    g, best, on = np.random.default_rng(seed), None, 0
    tri = near[g.integers(0, len(near), (3000, 3))]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    q = np.linalg.norm(n, axis=1)
    some = near if len(near) < 4000 else near[g.choice(len(near), 4000, False)]
    for a, m, w in zip(tri[:, 0], n, q):
        if w > 1e-9 * r * r:
            m = m / w
            if ((E - a) @ m > 0).mean() not in (0.0, 1.0) or (like is not None and abs(m @ like) < 0.97):   # una mesa tiene todas las cámaras al mismo lado
                continue
            k = int((np.abs((some - a) @ m) < r * 0.003).sum())
            if k > on:
                on, best = k, (a, m)
    if best is None or on < least:
        return None
    a, m = best
    w = near[np.abs((near - a) @ m) < r * 0.004]
    c = w.mean(0)
    up = np.linalg.svd(w - c, full_matrices=False)[2][2]
    return c, up if (E - c).mean(0) @ up > 0 else -up


def _axes(O, up, r: float, table: bool) -> Axes:
    u = np.cross(up, [1.0, 0, 0] if abs(up[0]) < 0.9 else [0, 1.0, 0])
    u /= np.linalg.norm(u)
    return Axes(O, np.array([u, np.cross(up, u), up]), r, table)


def support(cams: Cameras, ax: Axes, middle, radius: float, seed: int = 1) -> Axes:
    """Sobre qué está apoyado el objeto. La superficie con más puntos puede ser la mesa, y el objeto estar encima de un papel, un libro o una
    peana: se mira justo alrededor de él. `middle` y `radius`: su planta, en los ejes de `ax`."""
    if not ax.table:
        return ax
    ok = (cams.error < 1.5) & (cams.seen >= 3)
    L = ax.local(cams.points[ok])
    far = np.hypot(L[:, 0] - middle[0], L[:, 1] - middle[1])
    for wide in (1.7, 2.1, 2.6, 3.2):
        k = (far < wide * radius) & (L[:, 2] < radius * 1.5)
        if k.sum() >= 60:
            E = np.array([s.eye for s in cams.shots.values()])
            got = _plane(cams.points[ok][k], E, ax.reach, max(20, 0.25 * k.sum()), seed, ax.B[2])
            if got:
                O = ax.world([middle[0], middle[1], 0.0])
                return _axes(O - ((O - got[0]) @ got[1]) * got[1], got[1], ax.reach, True)
    return ax


def axes(cams: Cameras, middles: dict, seed: int = 1) -> Axes:
    """Con la mesa si se ve (el plano con más puntos alrededor del objeto); si no, con la dirección media de las cámaras."""
    shots = [s for n, s in cams.shots.items() if n in middles]
    if len(shots) < 3:
        raise ScanError("Hay muy pocas fotos en las que se vea el objeto.")
    O = centre(shots, middles)
    E = np.array([s.eye for s in shots])
    r = float(np.median(np.linalg.norm(E - O, axis=1)))
    near = cams.points[(cams.error < 1.5) & (cams.seen >= 3)] if len(cams.points) else cams.points
    near = near[np.linalg.norm(near - O, axis=1) < r * 0.9]
    got = _plane(near, E, r, max(40, 0.2 * min(len(near), 4000)), seed) if len(near) >= 60 else None
    up = got[1] if got else None
    if got:
        O = O - ((O - got[0]) @ up) * up
    table = up is not None
    if up is None:
        up = (E - O).mean(0)
        up = up / max(np.linalg.norm(up), 1e-12)
    return _axes(O, up, r, table)
