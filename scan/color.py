"""El color de las fotos sobre la malla (numpy y OpenCV, sin Qt): cada cuadrilátero, un trocito de una sola imagen.

Manda la foto que lo mira de frente. Antes se iguala la claridad de unas fotos con otras (el móvil cambia la exposición solo); lo que no
ve ninguna toma el color de lo de al lado y se dice cuánto es.
"""
from __future__ import annotations

import cv2
import numpy as np

from scan.cameras import Axes, Shot
from scan.hull import CHUNK

TILE = 5                                     # px por lado de cada cuadrilátero
SHARPNESS = 4                                # cuánto manda la foto más de frente
LEAST = 0.15                                 # coseno: más de lado que eso, el color sale estirado


def _look(img, x, y) -> np.ndarray:
    x, y = np.asarray(x, np.float32).ravel() - 0.5, np.asarray(y, np.float32).ravel() - 0.5
    return np.concatenate([cv2.remap(img, x[k:k + CHUNK, None], y[k:k + CHUNK, None], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[:, 0]
                           for k in range(0, len(x), CHUNK)]).astype(np.float32)


def _facing(s: Shot, W, c, n, step: float, sd) -> np.ndarray:
    """Cuánto ve esa foto cada cuadrilátero: 0 si está de espaldas, tapado, fuera o pegado al borde."""
    e = s.eye - c
    cos = (e * n).sum(1) / np.linalg.norm(e, axis=1)
    x, y, z = s.project(c)
    # lo que hay delante: un mapa de distancias tan basto como hace falta para que no queden agujeros entre los puntos
    a = min(1.0, float(np.median(z)) / (s.f * step * 1.2))
    w, h = int(s.size[0] * a) + 3, int(s.size[1] * a) + 3
    px, py, pz = s.project(W)
    i, j = (px * a).astype(int) + 1, (py * a).astype(int) + 1
    ok = (i >= 0) & (j >= 0) & (i < w) & (j < h)
    depth = np.full((h, w), 1e9, np.float32)
    np.minimum.at(depth, (j[ok], i[ok]), pz[ok].astype(np.float32))
    depth = cv2.erode(depth, np.ones((3, 3), np.uint8))
    i, j = np.clip((x * a).astype(int) + 1, 0, w - 1), np.clip((y * a).astype(int) + 1, 0, h - 1)
    free = z < depth[j, i] + step * (2.5 + 2.0 / np.maximum(cos, LEAST))
    good = (cos > LEAST) & free & (x > 4) & (y > 4) & (x < s.size[0] - 4) & (y < s.size[1] - 4)
    good &= _look(sd, x, y) > 2
    return np.where(good, cos, 0.0)


def _spread(v: np.ndarray, seen: np.ndarray, Q: np.ndarray, n: int) -> np.ndarray:
    """Lo no visto toma el color de sus vecinos, de fuera hacia dentro."""
    v, done = v.copy(), seen.copy()
    while done.any() and not done.all():
        w = np.bincount(Q[done].ravel(), minlength=n)
        at = np.stack([np.bincount(Q[done].ravel(), np.repeat(v[done, k], 4), n) for k in range(3)], 1) / np.maximum(w, 1)[:, None]
        k = np.nonzero(~done)[0]
        c = w[Q[k]]
        near = c.sum(1) > 0
        if not near.any():
            break
        k, c = k[near], (c[near] > 0).astype(float)
        v[k] = (at[Q[k]] * c[..., None]).sum(1) / c.sum(1)[:, None]
        done[k] = True
    return v


def paint(shots: list[Shot], photos, sd: dict, axes: Axes, P, Q, N, step: float, tile: int = TILE, cancelled=None, under=None) -> dict:
    """`photos(nombre)` → RGB del tamaño de la foto. Devuelve {"image", "uv" (por esquina de cada cuadrilátero), "unseen" 0..1, "gain"}.
    `under`: la base apoyada, que no cuenta como sin ver."""
    W, nw = axes.world(P), N @ axes.B
    c = W[Q].mean(1)
    n = nw[Q].mean(1)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    area = np.linalg.norm(np.cross(W[Q[:, 2]] - W[Q[:, 0]], W[Q[:, 3]] - W[Q[:, 1]]), axis=1) / 2
    face, look = {}, {}
    for s in shots:
        if cancelled is not None:
            cancelled()
        face[s.name] = _facing(s, W, c, n, step, sd[s.name])
        x, y, _z = s.project(c)
        look[s.name] = np.log(_look(photos(s.name), x, y) + 4)
    # la claridad de cada foto, respecto del acuerdo entre todas
    names = [s.name for s in shots]
    F, L = np.stack([face[k] for k in names]), np.stack([look[k] for k in names])
    gain = np.zeros((len(names), 3))
    for _ in range(8):
        w = F ** 2
        mean = ((L + gain[:, None]) * w[..., None]).sum(0) / np.maximum(w.sum(0), 1e-9)[:, None]
        for i in range(len(names)):
            ok = (F[i] > 0.3) & ((F > 0.3).sum(0) > 1)
            if ok.sum() > 50:
                gain[i] = np.median(mean[ok] - L[i][ok], 0)
        gain -= np.median(gain, 0)
    t = (np.arange(tile) / (tile - 1))
    v, u = np.meshgrid(t, t, indexing="ij")
    bar = np.stack([(1 - u) * (1 - v), u * (1 - v), u * v, (1 - u) * v], -1).reshape(-1, 4)
    top = F.max(0)
    num, den = np.zeros((len(Q), tile * tile, 3), np.float32), np.zeros(len(Q), np.float32)
    for i, s in enumerate(shots):
        if cancelled is not None:
            cancelled()
        k = np.nonzero(F[i] > 0.6 * top)[0]                                                  # solo las que lo ven casi tan bien como la mejor
        k = k[top[k] > 0]
        if not len(k):
            continue
        x, y, _z = s.project(np.einsum("kc,qcd->qkd", bar, W[Q[k]]))
        got = np.log(_look(photos(s.name), x, y) + 4).reshape(len(k), -1, 3) + gain[i].astype(np.float32)
        w = (F[i][k] ** SHARPNESS).astype(np.float32)
        num[k] += got * w[:, None, None]
        den[k] += w
    seen = den > 0
    col = np.exp(num / np.maximum(den, 1e-9)[:, None, None]) - 4
    if seen.any() and not seen.all():
        flat = _spread(np.median(col, 1), seen, Q, len(P))
        col[~seen] = flat[~seen][:, None]
    side = int(np.ceil(np.sqrt(len(Q))))
    r, q = np.divmod(np.arange(len(Q)), side)
    im = np.zeros((side * tile, side * tile, 3), np.uint8)
    col = np.clip(np.round(col), 0, 255).astype(np.uint8).reshape(len(Q), tile, tile, 3)
    for a in range(tile):
        for b in range(tile):
            im[r * tile + a, q * tile + b] = col[:, a, b]
    corner = np.array([[0, 0], [1, 0], [1, 1], [0, 1]]) * (tile - 1) + 0.5
    uv = (np.stack([q, r], -1)[:, None] * tile + corner[None]) / (side * tile)
    return {"image": im, "uv": uv, "unseen": float(area[~seen & ~(under if under is not None else np.zeros(len(Q), bool))].sum() / max(area.sum(), 1e-12)), "gain": dict(zip(names, gain))}
