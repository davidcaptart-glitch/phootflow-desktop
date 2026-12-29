"""Formas básicas para empezar sin dibujo: mallas cerradas y de triángulos parejos, listas para esculpir (sin Qt).

    m = shape("capsule", 60)              # {"pos", "tri", "side", "mask"}, centrada y con 60 mm de alto

Las redondas salen de su perfil, en anillos con tantos puntos como pide su vuelta; el cubo, de seis caras. Los cantos vivos llevan un
redondeo pequeño: sin él, la luz se vería mal en ellos y los pinceles los romperían.
"""
from __future__ import annotations

import math

import numpy as np

from . import mesh as M

SHAPES = {"sphere": "Esfera", "cube": "Cubo", "cylinder": "Cilindro", "capsule": "Cápsula", "cone": "Cono", "ring": "Aro", "slab": "Losa"}
EDGE = 0.05                               # el redondeo de los cantos, respecto al ancho


def shape(kind: str, size: float, triangles: int = 20_000) -> dict:
    """La forma, con `size` mm en su lado mayor y unos `triangles` triángulos."""
    if kind not in SHAPES or not size > 0:
        raise ValueError(kind)
    p, t = _make(kind, 0.05)                                       # una de prueba dice cuánta superficie tiene
    area = float(np.linalg.norm(M.face_normals(p, t), axis=1).sum() / 2)
    p, t = _make(kind, math.sqrt(area * 4 / math.sqrt(3) / max(triangles, 200)))
    if M.volume(p, t) < 0:
        t = t[:, ::-1]
    p = p - (p.min(axis=0) + p.max(axis=0)) / 2
    p = p * (size / float(np.ptp(p, axis=0).max()))
    return {"pos": p, "tri": t, "side": np.zeros(len(t), np.uint8), "mask": np.zeros(len(p))}


def _make(kind: str, h: float) -> tuple[np.ndarray, np.ndarray]:
    if kind == "cube":
        return _box((1.0, 1.0, 1.0), EDGE, h)
    if kind == "slab":
        return _box((1.0, 0.18, 1.0), EDGE / 2, h)
    if kind == "ring":
        return _ring(0.375, 0.125, h)
    r, e = 0.5, EDGE
    if kind == "sphere":
        line = _arc(0, 0, r, -90, 90)
    elif kind == "capsule":
        line = _arc(0, -0.5, r, -90, 0) + _arc(0, 0.5, r, 0, 90)
    elif kind == "cylinder":
        line = [(0, -r)] + _arc(r - e, -r + e, e, -90, 0) + _arc(r - e, r - e, e, 0, 90) + [(0, r)]
    else:                                                              # cono: la falda, tangente a los dos redondeos
        up = 90 - math.degrees(math.atan2(1.0, r))
        line = [(0, -r)] + _arc(r - e * 1.6, -r + e, e, -90, up) + _arc(0, r - e * 1.4, e, up, 90)
    return _turned(line, h)


def _arc(x: float, y: float, r: float, a: float, b: float) -> list[tuple]:
    return [(x + r * math.cos(k), y + r * math.sin(k)) for k in np.radians(np.linspace(a, b, max(4, round(abs(b - a) / 3))))]


def _turned(line, h: float) -> tuple[np.ndarray, np.ndarray]:
    """El perfil (radio, alto) dado la vuelta: un polo abajo, anillos y otro polo arriba."""
    q = np.array(line, float)
    q[0, 0] = q[-1, 0] = 0.0
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
    at = np.linspace(0, s[-1], max(4, round(s[-1] / (h * 0.87))) + 1)
    r, y = np.interp(at, s, q[:, 0]), np.interp(at, s, q[:, 1])
    pos, tri, before, n = [[(0.0, y[0], 0.0)]], [], (0, 1, 0.0), 1
    for k in range(1, len(at)):
        m = 1 if k == len(at) - 1 else max(6, round(2 * math.pi * r[k] / h))
        turn = (k % 2) * math.pi / m                                  # cada anillo, a medio paso del anterior
        a = turn + np.arange(m) * 2 * math.pi / m
        pos.append(np.column_stack([r[k] * np.cos(a), np.full(m, y[k]), r[k] * np.sin(a)]) if m > 1 else [(0.0, y[k], 0.0)])
        tri += _zip(*before, n, m, turn)
        before, n = (n, m, turn), n + m
    return np.vstack(pos), np.array(tri, np.int64)


def _zip(a0: int, na: int, ta: float, b0: int, nb: int, tb: float) -> list[tuple]:
    """Los triángulos entre dos anillos, avanzando siempre por el que va más atrás."""
    out, i, j = [], 0, 0
    while i < (na if na > 1 else 0) or j < (nb if nb > 1 else 0):
        x = ta + (i + 1) * 2 * math.pi / na if na > 1 and i < na else math.inf
        y = tb + (j + 1) * 2 * math.pi / nb if nb > 1 and j < nb else math.inf
        a, b = a0 + i % na, b0 + j % nb
        if x <= y:
            out.append((a, a0 + (i + 1) % na, b))
            i += 1
        else:
            out.append((a, b0 + (j + 1) % nb, b))
            j += 1
    return out


def _ring(big: float, small: float, h: float) -> tuple[np.ndarray, np.ndarray]:
    n, m = max(12, round(2 * math.pi * big / h)), max(8, round(2 * math.pi * small / h))
    a, b = np.meshgrid(np.arange(n) * 2 * math.pi / n, np.arange(m) * 2 * math.pi / m, indexing="ij")
    r = big + small * np.cos(b)
    p = np.stack([r * np.cos(a), r * np.sin(a), small * np.sin(b)], axis=-1).reshape(-1, 3)
    i, j = (x.reshape(-1) for x in np.meshgrid(np.arange(n), np.arange(m), indexing="ij"))
    v = [(i + x) % n * m + (j + y) % m for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))]
    return p, np.vstack([np.stack([v[0], v[1], v[2]], 1), np.stack([v[0], v[2], v[3]], 1)])


def _box(size, edge: float, h: float) -> tuple[np.ndarray, np.ndarray]:
    """Una caja de seis caras en cuadros, con los cantos redondeados."""
    half = np.array(size) / 2
    n = [max(2, round(s / h)) for s in size]
    pos, tri, at = [], [], 0
    for ax in range(3):
        u, w = (ax + 1) % 3, (ax + 2) % 3
        for way in (-1, 1):
            a, b = np.meshgrid(np.linspace(-half[u], half[u], n[u] + 1), np.linspace(-half[w], half[w], n[w] + 1), indexing="ij")
            p = np.empty((a.size, 3))
            p[:, ax], p[:, u], p[:, w] = way * half[ax], a.reshape(-1), b.reshape(-1)
            i, j = (x.reshape(-1) for x in np.meshgrid(np.arange(n[u]), np.arange(n[w]), indexing="ij"))
            c = [at + (i + x) * (n[w] + 1) + j + y for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))]
            odd = ((i + j) % 2 == 1)[:, None]
            f = np.stack([np.where(odd, np.stack([c[0], c[1], c[3]], 1), np.stack([c[0], c[1], c[2]], 1)),
                          np.where(odd, np.stack([c[1], c[2], c[3]], 1), np.stack([c[0], c[2], c[3]], 1))], 1).reshape(-1, 3)
            pos.append(p)
            tri.append(f if way > 0 else f[:, ::-1])
            at += len(p)
    p, back = np.unique(np.round(np.vstack(pos), 9), axis=0, return_inverse=True)
    t = back.reshape(-1)[np.vstack(tri)]
    inner = np.clip(p, -(half - edge), half - edge)                   # de la caja de dentro, `edge` hacia fuera
    d = p - inner
    return inner + d * (edge / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-12)), t
