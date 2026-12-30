"""La cinta sobre el cuerpo que se ve (D-533; sin ventanas): por dónde pasa cada contorno, para pintarlo y para tirar de él.

    of(body)                             # {"arm": puntos (n, 3) en mm, en orden}, en la postura en la que se colocan los tatuajes
    pulled(338, 40.0, 6.0)               # lo que mide el contorno si su borde, a 40 px del centro, se lleva 6 px más afuera
    outline(p, tri, eye)                 # las aristas del perfil de un cuerpo visto desde `eye`: el de partida, en discontinua

Los de brazos y piernas son los del lado izquierdo; el cuerpo cambia los dos a la vez.
"""
from __future__ import annotations

import cv2
import numpy as np

from body3d import fit as FT
from sculpt import mesh as M

SIDES = ("chest", "waist", "hips")           # se tira de ellos por los dos lados


def of(body) -> dict:
    out, s = {}, body.surface
    lo, hi = body.joint("upperleg01.L")[1], body.joint("clavicle.L")[1]
    for k, r in FT.levels(body.map["body"]).items():
        out[k] = _loop(s.p, s.wt, np.array([0.0, lo + (hi - lo) * r, body.joint("upperleg01.L")[2]]), np.array([0.0, 1, 0]))
    for k, (a, z, at) in FT.ROUND.items():
        o, n, e, _t = body._ring(a, z, at)
        out[k] = _hull(e.reshape(-1, 3), o, n)
    return out


def _loop(p, wt, o, n) -> np.ndarray:
    """El corte del torso: la vuelta que rodea su centro, sin los brazos que cuelgan al lado."""
    d = (p[wt] - o) @ n
    t, d = wt[(d.min(1) < 0) & (d.max(1) >= 0)], d[(d.min(1) < 0) & (d.max(1) >= 0)]
    ids, w = np.unique(t, return_inverse=True)
    w = w.reshape(-1, 3)
    _n, of_ = M.components(w, len(ids))
    q = []
    for i, j in ((0, 1), (1, 2), (2, 0)):
        c = (d[:, i] < 0) != (d[:, j] < 0)
        q.append(np.column_stack([p[t[c, i]] + (p[t[c, j]] - p[t[c, i]]) * (d[c, i] / (d[c, i] - d[c, j]))[:, None], of_[w[c, 0]]]))
    q = np.concatenate(q)
    mine = [g for g in (q[q[:, 3] == k, :3] for k in np.unique(q[:, 3])) if g[:, 0].min() < 0 < g[:, 0].max()]
    return _hull(np.concatenate(mine or [q[:, :3]]), o, n)


def _hull(q, o, n) -> np.ndarray:
    a = np.cross(n, [0.0, 0, 1] if abs(n[2]) < 0.9 else [1.0, 0, 0])
    a /= np.linalg.norm(a)
    b = np.cross(n, a)
    return q[cv2.convexHull(np.column_stack([(q - o) @ a, (q - o) @ b]).astype(np.float32), returnPoints=False).ravel()]


def pulled(mm: float, half: float, more: float) -> float:
    return mm * max(0.3, 1 + more / max(half, 4.0))


def edges(tri: np.ndarray) -> np.ndarray:
    """(n, 4): cada arista con los dos triángulos que la comparten."""
    e = np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    f = np.tile(np.arange(len(tri)), 3)
    o = np.lexsort((e[:, 1], e[:, 0]))
    e, f = e[o], f[o]
    k = np.nonzero((e[1:] == e[:-1]).all(1))[0]
    return np.column_stack([e[k], f[k], f[k + 1]])


def outline(p: np.ndarray, tri: np.ndarray, eds: np.ndarray, eye: np.ndarray) -> np.ndarray:
    """(n, 2, 3): las aristas entre lo que mira hacia `eye` y lo que no."""
    a = p[tri[:, 0]]
    f = np.sum(np.cross(p[tri[:, 1]] - a, p[tri[:, 2]] - a) * (eye - a), axis=1) > 0
    return p[eds[f[eds[:, 2]] != f[eds[:, 3]], :2]]
