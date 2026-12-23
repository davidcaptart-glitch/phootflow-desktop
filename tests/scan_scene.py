"""Un objeto inventado y sus fotos, para probar el escaneo sabiendo la verdad: un bote ovalado de 95 mm con un asa maciza, sobre una mesa.

El objeto no tiene azul y el fondo sí: `net` hace de modelo de recorte sin serlo."""
import os

import cv2
import numpy as np

from scan import hull as H
from scan import surface as SF
from scan.cameras import Shot

HIGH, RX, RY, HANDLE = 95.0, 40.0, 33.0, 64.0            # mm; el asa llega a x = 64
SIZE, FOCAL = (720, 900), 1000.0


def solid(step=1.6):
    ax = H.grid((-46, -40, -4), (70, 40, 101), step)
    x, y, z = np.meshgrid(*ax, indexing="ij")
    r = np.hypot(x / RX, y / RY)
    body = np.minimum((1 - r) * RY, np.minimum(z, HIGH - z))
    ear = np.minimum(np.minimum(x - 20, HANDLE - x), np.minimum(8 - np.abs(y), np.minimum(z - 28, 72 - z)))
    P, Q = SF.nets(np.maximum(body, ear), ax)
    return P, Q


def paint(P):
    """Color según el sitio: bandas y manchas, siempre sin azul."""
    a = np.arctan2(P[:, 1], P[:, 0])
    r = 140 + 60 * np.sin(5 * a) * np.sin(P[:, 2] / 9)
    g = 120 + 70 * np.cos(P[:, 2] / 14 + a)
    return np.stack([r, g, np.zeros(len(P))], 1)


def look(eye, at, name="", f=FOCAL):
    z = np.asarray(at, float) - eye
    z /= np.linalg.norm(z)
    x = np.cross(z, [0, 0, 1.0])
    x /= np.linalg.norm(x)
    R = np.array([x, np.cross(z, x), z])
    return Shot(name, SIZE, f, (SIZE[0] / 2, SIZE[1] / 2), (0.0, 0.0), R, -R @ np.asarray(eye, float))


def ring(n=30, seed=3):
    """Tres vueltas a distinta altura, a pulso."""
    g, out = np.random.default_rng(seed), []
    for i in range(n):
        el, a = np.radians((12, 35, 62)[i % 3] + g.uniform(-3, 3)), 2 * np.pi * i / n * 3 + g.uniform(-0.1, 0.1) + (i % 3) * 0.35
        d = g.uniform(300, 340)
        eye = [d * np.cos(el) * np.cos(a), d * np.cos(el) * np.sin(a), 45 + d * np.sin(el)]
        out.append(look(eye, [8 + g.uniform(-6, 6), g.uniform(-6, 6), 45 + g.uniform(-6, 6)], f"{i + 1:04d}.jpg"))
    return out


def photo(s, P, Q, light=1.0, decoy=False):
    im = np.zeros((SIZE[1], SIZE[0], 3), np.uint8)
    im[:] = (90, 90, 230)
    if decoy:                                                                                # otra cosa más grande abajo: engaña al recorte
        im[-190:] = (150, 100, 0)
    x, y, z = s.project(P)
    n = np.cross(P[Q[:, 2]] - P[Q[:, 0]], P[Q[:, 3]] - P[Q[:, 1]])
    c = P[Q].mean(1)
    k = np.nonzero(((s.eye - c) * n).sum(1) > 0)[0]
    k = k[np.argsort(-z[Q[k]].mean(1))]
    col = np.clip(paint(c) * light, 0, 255)
    xy = np.round((np.stack([x, y], 1)[Q] - 0.5) * 16).astype(np.int32)
    for i in k:
        cv2.fillConvexPoly(im, xy[i], col[i].tolist(), cv2.LINE_8, 4)
    return im


def net(rgb):
    return (cv2.GaussianBlur(rgb[..., 2], (3, 3), 0) < 110).astype(np.float32)


class World:
    """Las unidades y los ejes de COLMAP: cualquiera menos los del objeto."""

    def __init__(self, seed=5):
        g = np.random.default_rng(seed)
        self.A, self.b, self.k = np.linalg.qr(g.normal(size=(3, 3)))[0], g.normal(size=3), 0.0137
        if np.linalg.det(self.A) < 0:
            self.A[0] *= -1

    def points(self, X):
        return np.asarray(X) @ self.A.T * self.k + self.b

    def shot(self, s):
        R = s.R @ self.A.T
        return R, s.t * self.k - R @ self.b


def quat(R):
    w, v = np.linalg.eigh(np.array([[R[0, 0] - R[1, 1] - R[2, 2], 0, 0, 0], [R[0, 1] + R[1, 0], R[1, 1] - R[0, 0] - R[2, 2], 0, 0],
                                    [R[0, 2] + R[2, 0], R[1, 2] + R[2, 1], R[2, 2] - R[0, 0] - R[1, 1], 0],
                                    [R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1], np.trace(R)]]) / 3)
    x, y, z, q = v[:, -1]
    return np.array([q, x, y, z])


def write(folder, shots, world, seed=7, off_deg=0.35, off_mm=1.0, table=True):
    """Lo que dejaría COLMAP: las cámaras un poco corridas y la mesa llena de puntos."""
    g = np.random.default_rng(seed)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "cameras.txt"), "w", encoding="utf-8") as f:
        f.write(f"# cámaras\n1 SIMPLE_RADIAL {SIZE[0]} {SIZE[1]} {FOCAL} {SIZE[0] / 2} {SIZE[1] / 2} 0\n")
    with open(os.path.join(folder, "images.txt"), "w") as f:
        f.write("# fotos\n")
        for i, s in enumerate(shots):
            e = s.eye + g.normal(size=3) * off_mm
            R = cv2.Rodrigues(np.radians(g.normal(size=3) * off_deg))[0] @ s.R
            R, t = world.shot(Shot(s.name, s.size, s.f, s.c, s.k, R, -R @ e))
            f.write(" ".join(map(str, [i + 1, *quat(R), *t, 1, s.name])) + "\n\n")
    n = 2600 if table else 0                                                                 # el bote está sobre un libro; alrededor, la mesa, 14 mm más abajo y con más puntos
    X = np.c_[g.uniform(-230, 230, (n, 2)), g.normal(size=n) * 0.15]
    X[np.hypot(X[:, 0], X[:, 1]) > 120, 2] -= 14
    X = np.r_[X[np.hypot(X[:, 0], X[:, 1]) > 70], g.uniform((-300, -300, 0), (300, 300, 200), (60, 3))]
    with open(os.path.join(folder, "points3D.txt"), "w") as f:
        for i, p in enumerate(world.points(X)):
            f.write(" ".join(map(str, [i + 1, *p, 90, 90, 90, 0.6, 1, 1, 2, 1, 3, 1, 4, 1])) + "\n")


def save(folder, lights=None, decoys=(), n=30):
    """Las fotos en el disco; devuelve (rutas, cámaras de verdad)."""
    P, Q = solid()
    shots, paths = ring(n), []
    os.makedirs(folder, exist_ok=True)
    for i, s in enumerate(shots):
        im = photo(s, P, Q, 1.0 if lights is None else lights[i], i in decoys)
        p = os.path.join(folder, f"foto ñ {i + 1:02d}.png")
        cv2.imencode(".png", im[..., ::-1])[1].tofile(p)
        paths.append(p)
    return paths, shots
