"""La forma por siluetas (numpy y OpenCV, sin Qt): el volumen que cabe en todas a la vez, y las cámaras afinadas contra él.

Las cámaras salen del fondo y quedan un poco corridas respecto del objeto. Se arregla dando vueltas a lo mismo: volumen, mirar en cada
foto si su borde cae donde el de la silueta, mover la cámara lo justo y otra vez.

**Lo que no puede ver:** los huecos hacia dentro. El interior de una taza sale macizo.
"""
from __future__ import annotations

from dataclasses import replace

import cv2
import numpy as np

from scan.cameras import Axes, Shot

FAR = 1e3
SEEN = 0.4                                   # parte de las fotos que tienen que ver un punto para que pueda haber objeto en él
HOLD, HOLD_F = 150.0, 300.0                  # px por cada 100 % que se mueve la cámara o cambia el objetivo
CHUNK = 30000                                # cv2.remap no admite más filas


def sample(img: np.ndarray, x, y) -> np.ndarray:
    """El valor de la imagen en (x, y) de la foto, con el borde repetido fuera."""
    x, y = np.asarray(x, np.float32).ravel() - 0.5, np.asarray(y, np.float32).ravel() - 0.5
    return np.concatenate([cv2.remap(img, x[k:k + CHUNK, None], y[k:k + CHUNK, None], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[:, 0]
                           for k in range(0, len(x), CHUNK)] or [np.zeros(0, np.float32)])


def grid(lo, hi, step: float) -> list[np.ndarray]:
    return [np.arange(a, b + step / 2, step) for a, b in zip(lo, hi)]


def points(ax) -> np.ndarray:
    return np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)


def field(shots: list[Shot], sd: dict, axes: Axes, ax, skip: int = 0, cancelled=None) -> np.ndarray:
    """Distancia al borde en unidades del modelo, positiva dentro. `skip`: cuántas siluetas pueden decir que no (una máscara mala no
    puede llevarse un trozo del objeto)."""
    G = points(ax)
    X, best, seen = axes.world(G), np.full((len(G), skip + 1), FAR, np.float32), np.zeros(len(G), np.int16)
    for s in shots:
        if cancelled is not None:
            cancelled()
        x, y, z = s.project(X)
        e = (sample(sd[s.name], x, y) * z / s.f).astype(np.float32)
        out = (x < 1) | (y < 1) | (x > s.size[0] - 1) | (y > s.size[1] - 1) | (z <= 0)
        e[out] = FAR                                                                         # lo que esa foto no ve, no lo decide
        seen += ~out
        for k in range(skip + 1):                                                            # entra en su sitio entre las peores
            now = best[:, k].copy()
            best[:, k] = np.minimum(now, e)
            e = np.maximum(now, e)
    out = best[:, skip]
    out[(out >= FAR) | (seen < SEEN * len(shots))] = -FAR
    return out.reshape([len(a) for a in ax])


def solid(V: np.ndarray, ax, step: float, table: bool) -> np.ndarray:
    """El volumen listo para sacar su superficie: cerrado por los lados y, si hay mesa, sin nada por debajo de ella."""
    V = np.clip(V, -4 * step, 4 * step)
    if table:
        V = np.minimum(V, ax[2][None, None, :])
    for k in range(3):
        np.moveaxis(V, k, 0)[[0, -1]] = -4 * step
    return V


def outline(s: Shot, X: np.ndarray, step: float) -> tuple[np.ndarray, int]:
    """La silueta que daría el volumen en esa foto, a partir de los puntos de su superficie."""
    x, y, z = s.project(X)
    w, h = s.size
    r = int(np.ceil(step * s.f / max(float(np.median(z)), 1e-9))) + 1
    m = np.zeros((h + 2 * r, w + 2 * r), np.uint8)
    i, j = np.floor(x).astype(int) + r, np.floor(y).astype(int) + r
    ok = (i >= 0) & (j >= 0) & (i < w + 2 * r) & (j < h + 2 * r) & (z > 0)
    m[j[ok], i[ok]] = 1
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((2 * r + 1,) * 2, np.uint8))
    full = np.zeros_like(m)                                                                  # sin agujeros de muestreo por dentro
    cs, tree = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    for c, t in zip(cs, tree[0] if tree is not None else ()):
        if t[3] < 0:
            cv2.drawContours(full, [c], -1, 1, -1)
    for c, t in zip(cs, tree[0] if tree is not None else ()):
        if t[3] >= 0 and cv2.contourArea(c) > (2 * r + 1) ** 2:
            cv2.drawContours(full, [c], -1, 0, -1)
    return full[r:r + h, r:r + w], r


def agree(s: Shot, X: np.ndarray, step: float, sd: np.ndarray) -> float:
    """Cuánto coinciden la silueta del volumen y la de la foto, de 0 a 1 (la parte común entre la suma)."""
    m, t = outline(s, X, step)[0] > 0, sd > 0
    return float((m & t).sum() / max((m | t).sum(), 1))


def _least(f, n: int, firm: int, steps: int = 12, soft: float = 2.0) -> np.ndarray:
    """Mínimos cuadrados con Levenberg–Marquardt; un error grande tira menos (`soft`, px), menos en los `firm` últimos, que son lo que ya se
    sabía de la cámara."""
    p, lam, h = np.zeros(n), 1e-3, 1e-5
    cost = lambda r: float((2 * soft * soft * (np.sqrt(1 + (r[:-firm] / soft) ** 2) - 1)).sum() + (r[-firm:] ** 2).sum())   # noqa: E731
    r = f(p)
    c = cost(r)
    for _ in range(steps):
        J = np.stack([(f(p + h * e) - r) / h for e in np.eye(n)], 1)
        w = 1 / np.sqrt(1 + (r / soft) ** 2)
        w[-firm:] = 1
        A, b = J.T @ (J * w[:, None]), J.T @ (r * w)
        for _try in range(5):
            d = -np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-9), b)
            r2 = f(p + d)
            c2 = cost(r2)
            if c2 < c:
                break
            lam *= 6
        else:
            return p
        small = np.abs(d).max() < 1e-6 or c - c2 < 1e-6 * c
        p, r, c, lam = p + d, r2, c2, lam / 4
        if small:
            break
    return p


def fit(s: Shot, X: np.ndarray, step: float, sd: np.ndarray, first: Shot | None = None, rounds: int = 3) -> Shot:
    """La cámara movida lo justo para que el borde del volumen caiga en el de la foto. `X`: puntos de su superficie. No se aleja sin motivo
    de donde la puso COLMAP (`first`): si no, todas juntas podrían irse corriendo y deformar el objeto."""
    C, first = X.mean(0), first or s
    sd = np.asarray(sd, np.float32)
    from scan.masks import distance
    for _ in range(rounds):
        m, r = outline(s, X, step)
        D = distance(m)
        x, y, z = s.project(X)
        d = sample(D, x, y)
        j = np.nonzero((d < r) & (x > 6) & (y > 6) & (x < s.size[0] - 6) & (y < s.size[1] - 6))[0]
        if len(j) < 60:
            return s
        j = j[np.linspace(0, len(j) - 1, min(len(j), 2500)).astype(int)]
        Y, dj, zm, n = X[j], d[j], float(np.median(z[j])), min(len(j), 2500) ** 0.5
        mid = s.R @ C + s.t

        def move(p, s=s, mid=mid, zm=zm) -> Shot:
            R = cv2.Rodrigues(p[:3])[0] @ s.R
            return replace(s, R=R, t=mid + p[3:6] * zm - R @ C, f=s.f * (1 + p[6]))

        def err(p):
            u, v, _z = move(p).project(Y)
            t = move(p)
            return np.r_[sample(sd, u, v) - dj, (t.eye - first.eye) / zm * n * HOLD, (t.f / first.f - 1) * n * HOLD_F]
        s = move(_least(err, 7, 4))
    return s
