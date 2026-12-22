"""Aristas y caras de una malla (numpy, sin Qt): lo que hace que un sólido se lea como tal y se elija por caras.

Los vértices se sueldan por posición antes de mirar los vecinos: una malla de caja con 24 puntos tiene 12 aristas.
Si la primitiva trae `face` (la cara del sólido de la que sale cada triángulo, FORMS) manda eso; si no, el ángulo.
"""
from __future__ import annotations

import numpy as np

CREASE = 30.0                    # grados: a partir de aquí la arista se dibuja
FLAT = 1.0                       # grados: dos triángulos con menos son la misma cara


def weld(pos: np.ndarray, tol: float | None = None) -> np.ndarray:
    """Para cada vértice, el número del punto que ocupa (los que coinciden, el mismo)."""
    if not len(pos):
        return np.zeros(0, np.int64)
    if tol is None:
        tol = max(float(np.ptp(pos, axis=0).max()) * 1e-6, 1e-9)
    _, inv = np.unique(np.round((pos - pos.min(axis=0)) / tol).astype(np.int64), axis=0, return_inverse=True)
    return inv.reshape(-1)


def adjacency(p: dict, w: np.ndarray | None = None):
    """(aristas (e, 2) en puntos soldados, vértices (e, 2) de la malla, triángulo por lado (h), arista por lado (h),
    cuántos triángulos toca cada arista)."""
    w = weld(p["pos"]) if w is None else w
    t = p["tri"]
    a, b = t[:, [0, 1, 2]].reshape(-1), t[:, [1, 2, 0]].reshape(-1)
    wa, wb = w[a], w[b]
    ok = wa != wb
    key = np.stack([np.minimum(wa, wb), np.maximum(wa, wb)], -1)[ok]
    tri = np.repeat(np.arange(len(t)), 3)[ok]
    if not len(key):
        z = np.zeros((0, 2), np.int64)
        return z, z, np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros(0, np.int64)
    e, first, inv, cnt = np.unique(key, axis=0, return_index=True, return_inverse=True, return_counts=True)
    return e, np.stack([a[ok][first], b[ok][first]], -1), tri, inv.reshape(-1), cnt


def _pairs(tri: np.ndarray, inv: np.ndarray, cnt: np.ndarray):
    """(aristas de dos triángulos, el primero, el segundo)."""
    order = np.argsort(inv, kind="stable")
    start = np.concatenate([[0], np.cumsum(cnt)[:-1]]) if len(cnt) else np.zeros(0, np.int64)
    two = np.nonzero(cnt == 2)[0]
    return two, tri[order[start[two]]], tri[order[start[two] + 1]]


def _normals(p: dict) -> np.ndarray:
    a, b, c = (p["pos"][p["tri"][:, k]] for k in range(3))
    n = np.cross(b - a, c - a)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)


def feature_edges(p: dict, angle: float = CREASE) -> np.ndarray:
    """(m, 2, 3): los segmentos que se dibujan — bordes, esquinas de más de `angle` y límites entre caras."""
    e, v, tri, inv, cnt = adjacency(p)
    show = cnt != 2
    two, t0, t1 = _pairs(tri, inv, cnt)
    if len(two):
        if "face" in p:
            show[two] = p["face"][t0] != p["face"][t1]
        else:
            n = _normals(p)
            show[two] = np.sum(n[t0] * n[t1], axis=1) < np.cos(np.radians(angle))
    return p["pos"][v[show]]


def all_edges(p: dict) -> np.ndarray:
    """(m, 2, 3): todas, para la vista de alambre."""
    return p["pos"][adjacency(p)[1]]


def turning(p: dict) -> np.ndarray:
    """(m, 4, 3): las aristas entre dos triángulos de la misma cara curva (dos puntos y las normales de los dos). Son contorno cuando,
    desde donde se mira, un triángulo da la cara y el otro la espalda; lo decide el sombreador en cada imagen."""
    _e, v, tri, inv, cnt = adjacency(p)
    two, t0, t1 = _pairs(tri, inv, cnt)
    n = _normals(p)
    on = np.linalg.norm(n[t0] - n[t1], axis=1) > 1e-6
    if "face" in p:
        on &= p["face"][t0] == p["face"][t1]
    return np.concatenate([p["pos"][v[two[on]]], n[t0[on]][:, None], n[t1[on]][:, None]], 1)


def is_closed(p: dict) -> bool:
    """¿Encierra un volumen? Cada arista tiene exactamente dos triángulos y la recorren en sentidos contrarios."""
    w, t = weld(p["pos"]), p["tri"]
    if not len(t):
        return False
    a, b = w[t[:, [0, 1, 2]].reshape(-1)], w[t[:, [1, 2, 0]].reshape(-1)]
    ok = a != b
    a, b = a[ok], b[ok]
    n = int(w.max()) + 1
    fwd, back = np.sort(a * n + b), np.sort(b * n + a)
    return bool(len(np.unique(fwd)) == len(fwd) and np.array_equal(fwd, back))


def volume(p: dict) -> float:
    """mm³ (solo tiene sentido si `is_closed`)."""
    a, b, c = (p["pos"][p["tri"][:, k]] for k in range(3))
    return float(abs(np.sum(a * np.cross(b, c))) / 6)


def face_groups(p: dict, angle: float = FLAT) -> np.ndarray:
    """Un número de cara por triángulo: el que traiga la malla o, si no, los planos que forman sus vecinos."""
    if "face" in p:
        return p["face"]
    lab = np.arange(len(p["tri"]))
    _e, _v, tri, inv, cnt = adjacency(p)
    two, t0, t1 = _pairs(tri, inv, cnt)
    if len(two):
        n = _normals(p)
        same = np.sum(n[t0] * n[t1], axis=1) >= np.cos(np.radians(angle))
        t0, t1 = t0[same], t1[same]
        while True:                                   # la etiqueta más baja se propaga, con saltos al representante
            m = np.minimum(lab[t0], lab[t1])
            new = lab.copy()
            np.minimum.at(new, lab[t0], m)
            np.minimum.at(new, lab[t1], m)
            new = np.minimum(new, new[new])
            new = new[new]
            if np.array_equal(new, lab):
                break
            lab = new
    return np.unique(lab, return_inverse=True)[1].reshape(-1)
