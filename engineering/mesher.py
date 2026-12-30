"""De la superficie de una pieza a una malla de tetraedros, y sus caras (D-552). Sin Qt. numpy siempre; pytetwild (fTetWild, MPL 2.0) solo al mallar.

Solo lo carga Engineering y solo dentro de su proceso (`strength`). Unidades: mm."""
from __future__ import annotations

import importlib.util
import os
import sys
import types

import numpy as np

EPS = 5e-4                     # cuánto se puede apartar la malla de la pieza, por la diagonal
THREADS = max(1, min(6, (os.cpu_count() or 4) - 2))
SMOOTH, FLAT = np.cos(np.radians(32)), np.cos(np.radians(.8))


class Open(ValueError):
    """La pieza no encierra un volumen."""


def _tetwild():
    """El mallador sin su `__init__`, que pide PyVista solo para dibujar."""
    if "pytetwild.pytetwild" not in sys.modules:
        spec = importlib.util.find_spec("pytetwild")
        if spec is None:
            raise ImportError("pytetwild")
        home = list(spec.submodule_search_locations)[0]
        pk = types.ModuleType("pytetwild")
        pk.__path__, pk.__spec__ = [home], spec
        sys.modules["pytetwild"] = pk
        if os.name == "nt" and os.path.isdir(home + ".libs"):
            os.add_dll_directory(home + ".libs")
    import pytetwild.pytetwild as T
    return T


def weld(pos, tri) -> tuple[np.ndarray, np.ndarray]:
    """Los puntos repetidos, uno; fuera los triángulos sin área."""
    pos, tri = np.asarray(pos, float), np.asarray(tri, np.int64).reshape(-1, 3)
    size = float(np.ptp(pos, axis=0).max()) or 1.0
    _k, first, same = np.unique(np.round(pos / (size * 1e-6)), axis=0, return_index=True, return_inverse=True)
    tri = same.reshape(-1)[tri]
    tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])]
    return pos[first], tri


def closed(tri) -> bool:
    """Cada borde, dos veces y en los dos sentidos."""
    e = np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    a, na = np.unique(e, axis=0, return_counts=True)
    return len(tri) > 3 and bool((na == 1).all()) and len(np.unique(np.vstack([a, a[:, ::-1]]), axis=0)) == len(a)


def volume(pos, tri) -> float:
    a, b, c = (pos[tri[:, k]] for k in range(3))
    return float(np.einsum("ij,ij->", np.cross(a, b), c) / 6)


def normals(pos, tri) -> tuple[np.ndarray, np.ndarray]:
    n = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    a = np.linalg.norm(n, axis=1)
    return n / np.maximum(a, 1e-30)[:, None], a / 2


# ------------------------------------------------------------------ la cara que se toca
def face(pos, tri, seed: int) -> np.ndarray:
    """Los triángulos de la cara de la pieza a la que pertenece ese: el plano entero o, si es curva (un agujero, un redondeo), la curva entera."""
    n, area = normals(pos, tri)
    e = np.sort(np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    who = np.tile(np.arange(len(tri)), 3)
    order = np.lexsort((e[:, 1], e[:, 0]))
    e, who = e[order], who[order]
    twin = (e[:-1] == e[1:]).all(axis=1)
    a, b = who[:-1][twin], who[1:][twin]
    near: list[list[int]] = [[] for _ in tri]
    for i, j in zip(a.tolist(), b.tolist()):
        near[i].append(j)
        near[j].append(i)

    def plane(s: int) -> list[int]:
        got, go = {s}, [s]
        while go:
            for j in near[go.pop()]:
                if j not in got and n[j] @ n[s] > FLAT:
                    got.add(j)
                    go.append(j)
        return sorted(got)
    strips: dict[int, tuple[list[int], float]] = {}

    def strip(s: int):
        """(sus triángulos, su ancho): una curva es una fila de tiras planas parecidas; un plano grande no es una de ellas."""
        if s not in strips:
            t = plane(s)
            p = pos[np.unique(tri[t])]
            box = np.linalg.svd(p - p.mean(0), compute_uv=False)
            v = t, float(area[t].sum()), float(box[1]) if len(box) > 1 else 0.0
            for k in t:
                strips[k] = v
        return strips[s]
    got, go = set(strip(seed)[0]), [seed]
    while go:
        s = go.pop()
        ts, size, _w = strip(s)
        for t in ts:
            for j in near[t]:
                if j in got or n[j] @ n[t] < SMOOTH:
                    continue
                tj, sj, _x = strip(j)
                if max(size, sj) > 3.5 * min(size, sj):
                    continue
                got.update(tj)
                go.append(j)
    return np.array(sorted(got))


def corners(pos, tri) -> np.ndarray:
    """(k, 2, 3): las aristas vivas hacia dentro. En ellas la tensión de un cálculo elástico crece sin fin al afinar: su cifra no significa nada."""
    n, _a = normals(pos, tri)
    e = np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    who, tip = np.tile(np.arange(len(tri)), 3), np.concatenate([tri[:, 2], tri[:, 0], tri[:, 1]])
    e = np.sort(e, axis=1)
    o = np.lexsort((e[:, 1], e[:, 0]))
    e, who, tip = e[o], who[o], tip[o]
    k = np.flatnonzero((e[:-1] == e[1:]).all(1))
    a, b = who[k], who[k + 1]
    sharp = np.einsum("ij,ij->i", n[a], n[b]) < SMOOTH
    inward = np.einsum("ij,ij->i", pos[tip[k + 1]] - pos[e[k, 0]], n[a]) > 0
    return pos[e[k[sharp & inward]]]


def to_lines(p, lines) -> float:
    """De un punto al tramo más cercano."""
    if not len(lines):
        return np.inf
    a, d = lines[:, 0], lines[:, 1] - lines[:, 0]
    t = np.clip(np.einsum("ij,ij->i", p - a, d) / np.maximum((d ** 2).sum(1), 1e-30), 0, 1)
    return float(np.linalg.norm(p - a - t[:, None] * d, axis=1).min())


def _distance(p: np.ndarray, a, b, c) -> np.ndarray:
    """De cada punto (n, 3) al triángulo más cercano de los dados: distancia y cuál."""
    ab, ac = b - a, c - a
    nn = np.cross(ab, ac)
    ll = np.maximum((nn ** 2).sum(1), 1e-30)
    best, who = np.full(len(p), np.inf), np.zeros(len(p), int)
    for i in range(0, len(p), 2000):
        q = p[i:i + 2000, None, :] - a[None]
        w = np.einsum("ijk,jk->ij", np.cross(ab[None], q), nn) / ll
        v = np.einsum("ijk,jk->ij", np.cross(q, ac[None]), nn) / ll
        d = np.where((v >= 0) & (w >= 0) & (v + w <= 1), np.abs(np.einsum("ijk,jk->ij", q, nn)) / np.sqrt(ll), np.inf)
        for o, x in ((a, ab), (a, ac), (b, c - b)):
            r = p[i:i + 2000, None, :] - o[None]
            t = np.clip(np.einsum("ijk,jk->ij", r, x) / np.maximum((x ** 2).sum(1), 1e-30), 0, 1)
            d = np.minimum(d, np.linalg.norm(r - t[..., None] * x[None], axis=2))
        k = d.argmin(1)
        best[i:i + 2000], who[i:i + 2000] = d[np.arange(len(k)), k], k
    return best, who


def on_faces(points, out_normals, pos, tri, chosen, tol: float) -> np.ndarray:
    """Qué caras de la malla (su centro y hacia dónde miran) caen sobre los triángulos elegidos de la pieza."""
    t = tri[np.asarray(chosen, int)]
    a, b, c = (pos[t[:, k]] for k in range(3))
    lo, hi = pos[np.unique(t)].min(0) - tol, pos[np.unique(t)].max(0) + tol
    near = np.flatnonzero(((points >= lo) & (points <= hi)).all(1))
    d, k = _distance(points[near], a, b, c)
    n, _a = normals(pos, t)
    return near[(d <= tol) & (np.einsum("ij,ij->i", n[k], out_normals[near]) > .7)]


# ------------------------------------------------------------------ la malla
def tets(pos, tri, edge: float, eps: float = EPS) -> tuple[np.ndarray, np.ndarray]:
    """(puntos, tetraedros) con lados de unos `edge` mm. `Open` si la pieza no está cerrada."""
    pos, tri = weld(pos, tri)
    vol = volume(pos, tri)
    if not closed(tri) or abs(vol) < 1e-9:
        raise Open("La pieza no está cerrada: tiene huecos o caras sueltas.")
    if vol < 0:
        tri = tri[:, ::-1]
    p, t = _tetwild().tetrahedralize(np.ascontiguousarray(pos), np.ascontiguousarray(tri.astype(np.int32)), edge_length_abs=float(edge), epsilon=eps, num_threads=THREADS, quiet=True)
    p, t = np.asarray(p, float), np.asarray(t, np.int64)
    v = np.einsum("ij,ij->i", np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), p[t[:, 3]] - p[t[:, 0]]) / 6
    t[v < 0] = t[v < 0][:, [0, 2, 1, 3]]
    t = t[np.abs(v) > 1e-12 * edge ** 3]
    used, back = np.unique(t, return_inverse=True)
    p, t = p[used], back.reshape(-1, 4)
    if not len(t) or abs(np.abs(v).sum() / abs(vol) - 1) > .02:
        raise RuntimeError("La malla no tiene el volumen de la pieza.")
    return _settle(p, t, pos, tri, eps * float(np.linalg.norm(np.ptp(pos, axis=0)))), t


def _settle(p, t, pos, tri, tol) -> np.ndarray:
    """Los puntos de fuera, a la superficie de verdad: el mallador los deja a un pelo de ella."""
    n, _a = normals(pos, tri)
    flat = np.unique(np.round(np.c_[n, np.einsum("ij,ij->i", n, pos[tri[:, 0]]) / max(tol, 1e-12) / 50], 3), axis=0, return_index=True)[1]
    if len(flat) > 400:                               # una pieza con mucha curva: la diferencia no se nota y costaría mucho
        return p
    f = np.sort(np.vstack([t[:, [0, 1, 2]], t[:, [0, 1, 3]], t[:, [0, 2, 3]], t[:, [1, 2, 3]]]), axis=1)
    u, c = np.unique(f, axis=0, return_counts=True)
    out = np.unique(u[c == 1])
    q = p.copy()
    for _ in range(3):                                # en una arista, a los dos planos; en una esquina, a los tres
        for k in flat:
            d = (q[out] - pos[tri[k, 0]]) @ n[k]
            on = np.abs(d) < 1.5 * tol
            if on.any():
                same = np.flatnonzero((n @ n[k] > 1 - 1e-9) & (np.abs((pos[tri[:, 0]] - pos[tri[k, 0]]) @ n[k]) < tol * .01))
                w = np.flatnonzero(on)
                dist, _w = _distance(q[out[w]], *(pos[tri[same, j]] for j in range(3)))
                w = w[dist < 1.5 * tol]
                q[out[w]] -= d[w, None] * n[k]
    a = np.einsum("ij,ij->i", np.cross(q[t[:, 1]] - q[t[:, 0]], q[t[:, 2]] - q[t[:, 0]]), q[t[:, 3]] - q[t[:, 0]])
    b = np.einsum("ij,ij->i", np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), p[t[:, 3]] - p[t[:, 0]])
    bad = np.unique(t[a < .2 * b])                    # si aplasta algún tetraedro, esos puntos se quedan como estaban
    q[bad] = p[bad]
    return q
