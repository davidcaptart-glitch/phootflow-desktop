"""Lo que se le pregunta a una malla: vecinos, normales y si está bien hecha (numpy, sin Qt)."""
from __future__ import annotations

import cv2
import numpy as np

from .progress import beat


def edges(t: np.ndarray) -> np.ndarray:
    """Los lados, una vez cada uno, con el punto menor delante."""
    e = np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    n = int(t.max()) + 1 if len(t) else 1
    k = np.sort(e[:, 0].astype(np.int64) * n + e[:, 1])   # más rápido que `np.unique` en mallas grandes
    k = k[np.diff(k, prepend=-1) != 0]
    return np.column_stack([k // n, k % n])


def _csr(owner: np.ndarray, value: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    order = np.argsort(owner, kind="stable")
    return np.concatenate([[0], np.cumsum(np.bincount(owner, minlength=n))]), value[order]


class Rings:
    """De cada punto, sus triángulos y sus puntos vecinos."""

    def __init__(self, t: np.ndarray, n: int):
        self.n = n
        self.t0, self.tv = _csr(t.reshape(-1), np.repeat(np.arange(len(t)), 3), n)
        self._t, self._e = t, None

    @staticmethod
    def _take(start, value, ids):
        cnt = start[ids + 1] - start[ids]
        at = np.cumsum(cnt) - cnt
        k = np.arange(int(cnt.sum())) - np.repeat(at, cnt) + np.repeat(start[ids], cnt)
        return value[k], cnt, at

    def tris(self, ids):
        """(triángulos seguidos, cuántos de cada punto, dónde empieza cada uno)."""
        return self._take(self.t0, self.tv, ids)

    def verts(self, ids):
        if self._e is None:
            e = edges(self._t)
            self._e = _csr(np.concatenate([e[:, 0], e[:, 1]]), np.concatenate([e[:, 1], e[:, 0]]), self.n)
        return self._take(*self._e, ids)


def no_flips(old: np.ndarray, new: np.ndarray, t: np.ndarray, least: float) -> None:
    """Devuelve a su sitio, en `new`, lo que haría que algún triángulo plano se diera la vuelta."""
    from .net import signed_areas
    for _ in range(20):
        bad = signed_areas(new, t) < np.minimum(least, 0.5 * signed_areas(old, t))
        if not bad.any():
            return
        k = np.unique(t[bad])
        new[k] = old[k]
    new[:] = old


def face_normals(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Sin normalizar: su largo es el doble de la superficie."""
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    u, v = b - a, c - a
    return np.stack([u[:, 1] * v[:, 2] - u[:, 2] * v[:, 1], u[:, 2] * v[:, 0] - u[:, 0] * v[:, 2],
                     u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]], axis=1)


def normals(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    f = face_normals(p, t)
    n = np.stack([sum(np.bincount(t[:, k], f[:, j], len(p)) for k in range(3)) for j in range(3)], axis=1)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)


def parted(m: dict) -> tuple[dict, np.ndarray]:
    """La malla para verla, con la luz partida en las aristas de un corte: el punto donde se encuentran dos trozos de `patch` sale una vez por
    trozo, y así cada cara lleva su normal. (malla, de qué punto sale cada uno). Sin `patch`, la misma."""
    t, n, patch = m["tri"], len(m["pos"]), m.get("patch")
    if patch is None:
        return m, np.arange(n)
    c = np.repeat(patch.astype(np.int64), 3)
    lo, hi = np.full(n, 1 << 16), np.full(n, -1)
    np.minimum.at(lo, t.reshape(-1), c)
    np.maximum.at(hi, t.reshape(-1), c)
    on = np.nonzero((lo != hi)[t.reshape(-1)])[0]
    u, inv = np.unique(t.reshape(-1)[on] * (1 << 16) + c[on], return_inverse=True)
    at = t.reshape(-1).copy()
    at[on] = n + inv.reshape(-1)
    of = np.concatenate([np.arange(n), u >> 16])
    return {**m, "tri": at.reshape(-1, 3), "pos": m["pos"][of]}, of


# ------------------------------------------------------------------ comprobaciones
def closed(t: np.ndarray) -> bool:
    """Cada lado, exactamente dos veces y en sentidos contrarios."""
    if not len(t):
        return False
    n = int(t.max()) + 1
    a, b = t.reshape(-1).astype(np.int64), np.roll(t, -1, axis=1).reshape(-1).astype(np.int64)
    go, back = np.sort(a * n + b), np.sort(b * n + a)
    return bool((np.diff(go) != 0).all() and np.array_equal(go, back) and (a != b).all())


def volume(p: np.ndarray, t: np.ndarray) -> float:
    q = p - p.mean(axis=0)
    return float(np.sum(q[t[:, 0]] * np.cross(q[t[:, 1]], q[t[:, 2]])) / 6)


def genus_holes(t: np.ndarray) -> int:
    """Asas de la malla cerrada entera (un aro tiene una), sumando todos sus trozos: por Euler, V − A + C = 2·trozos − 2·asas."""
    used, inv = np.unique(t, return_inverse=True)
    t = inv.reshape(-1, 3)
    return components(t, len(used))[0] - (len(used) - len(edges(t)) + len(t)) // 2


def components(t: np.ndarray, n: int) -> tuple[int, np.ndarray]:
    """(cuántos trozos, el de cada punto)."""
    e, lab = edges(t), np.arange(n)
    while True:                                           # saltos dobles: pocas vueltas aunque la malla sea larga
        new = lab.copy()
        m = np.minimum(lab[e[:, 0]], lab[e[:, 1]])
        np.minimum.at(new, lab[e[:, 0]], m)
        np.minimum.at(new, lab[e[:, 1]], m)
        new = new[new]
        if np.array_equal(new, lab):
            break
        lab = new
    u, inv = np.unique(lab, return_inverse=True)
    return len(u), inv.reshape(-1)


def near_pairs(lo: np.ndarray, hi: np.ndarray, limit: int = 40_000_000):
    """Parejas (i, j) de cajas que se tocan, por tandas. En dos o tres dimensiones."""
    cell = max(float(np.median((hi - lo).max(axis=1))) * 1.5, 1e-9)
    a, b = np.floor((lo - lo.min(axis=0)) / cell).astype(np.int64), np.floor((hi - lo.min(axis=0)) / cell).astype(np.int64)
    dim, n = b.max(axis=0) + 1, b - a + 1
    cnt = n.prod(axis=1)
    f = np.repeat(np.arange(len(lo)), cnt)
    k = np.arange(len(f)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    key, mul = np.zeros(len(f), np.int64), 1
    for d in range(lo.shape[1]):
        key += (a[f, d] + k % n[f, d]) * mul
        k, mul = k // n[f, d], mul * int(dim[d])
    order = np.argsort(key, kind="stable")
    key, f = key[order], f[order]
    step, total, same = 1, 0, np.arange(len(key))
    while True:                                           # cada uno con el que va `step` puestos detrás en su celda
        same = same[same + step < len(key)]               # si el de `step` ya no era de su celda, los de más atrás tampoco
        same = same[key[same + step] == key[same]]
        if not len(same):
            return
        total += len(same)
        if total > limit:
            raise ValueError("Demasiados triángulos juntos para comprobar los autocortes")
        i, j = f[same], f[same + step]
        ok = ((lo[i] <= hi[j]) & (lo[j] <= hi[i])).all(axis=1)
        if ok.any():                                      # dos cajas que comparten varias celdas salen una vez: en la primera que comparten
            at = np.flatnonzero(ok)
            c, g, m = key[same[at]], np.maximum(a[i[at]], a[j[at]]), 1
            first = np.zeros(len(at), np.int64)
            for d in range(lo.shape[1]):
                first += g[:, d] * m
                m *= int(dim[d])
            ok[at[first != c]] = False
        yield i[ok], j[ok]
        step += 1


def self_cuts(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Parejas de triángulos que se atraviesan. No mira los que comparten un punto ni los que se tocan de plano. Se puede cancelar."""
    p, out = np.asarray(p, float), [np.zeros((0, 2), np.int64)]
    nrm = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
    room = 1e-9 * np.linalg.norm(nrm, axis=1) * max(float(np.ptp(p, axis=0).max()) if len(p) else 0.0, 1e-30)

    def across(u, v):
        """¿`u` tiene puntos a los dos lados del plano de `v`? Si no, ninguno de sus lados lo atraviesa: descarta casi todas las parejas."""
        s = np.einsum("nkd,nd->nk", p[t[u]] - p[t[v, 0]][:, None], nrm[v])
        return (s.min(axis=1) <= room[v]) & (s.max(axis=1) >= -room[v])
    for i, j in near_pairs(p[t].min(axis=1), p[t].max(axis=1)):
        beat()
        ok = ~(t[i][:, :, None] == t[j][:, None, :]).any(axis=(1, 2))
        i, j = i[ok], j[ok]
        hit = np.zeros(len(i), bool)
        for u, v in ((i, j), (j, i)):
            at = np.flatnonzero(across(u, v))
            u, v = u[at], v[at]
            for e in range(3):
                hit[at] |= _pierces(p[t[u, e]], p[t[u, (e + 1) % 3]], p[t[v]])
        out.append(np.column_stack([np.minimum(i, j), np.maximum(i, j)])[hit])
    return np.unique(np.vstack(out), axis=0)


def line_cuts(p: np.ndarray, e: np.ndarray) -> np.ndarray:
    """Tramos del plano que se cruzan con otro sin compartir punta."""
    q, out = p[e], [np.zeros(0, np.int64)]

    def turn(a, b, c):
        return (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    for i, j in near_pairs(q.min(axis=1), q.max(axis=1)):
        ok = ~(e[i][:, :, None] == e[j][:, None, :]).any(axis=(1, 2))
        i, j = i[ok], j[ok]
        a, b, c, d = q[i, 0], q[i, 1], q[j, 0], q[j, 1]
        hit = (turn(a, b, c) * turn(a, b, d) <= 0) & (turn(c, d, a) * turn(c, d, b) <= 0)
        out += [i[hit], j[hit]]
    return np.unique(np.concatenate(out))


def close_points(p: np.ndarray, e: np.ndarray, gap: float) -> tuple[np.ndarray, np.ndarray]:
    """(punto, sitio) de los puntos de `e` que están a menos de `gap` de un tramo que no es suyo."""
    q = p[e]
    who, at = [np.zeros(0, np.int64)], [np.zeros((0, 2))]
    for i, j in near_pairs(q.min(axis=1) - gap / 2, q.max(axis=1) + gap / 2):
        for a, b in ((i, j), (j, i)):
            v = e[a, 0]                                   # en una vuelta cerrada, cada punto empieza un tramo
            ok = (e[b] != v[:, None]).all(axis=1)
            v, s, d = v[ok], p[e[b[ok], 0]], p[e[b[ok], 1]] - p[e[b[ok], 0]]
            t = np.clip(np.sum((p[v] - s) * d, axis=1) / np.maximum(np.sum(d * d, axis=1), 1e-30), 0, 1)
            f = s + d * t[:, None]
            k = np.sum((p[v] - f) ** 2, axis=1) < gap * gap
            who.append(v[k])
            at.append(f[k])
    return np.concatenate(who), np.vstack(at)


def _pierces(a, b, tri) -> np.ndarray:
    """¿El tramo a–b atraviesa el triángulo?"""
    d, v0 = b - a, tri[:, 0]
    e1, e2 = tri[:, 1] - v0, tri[:, 2] - v0
    h = np.cross(d, e2)
    det = np.sum(e1 * h, axis=1)
    ok = np.abs(det) > 1e-14
    f = 1 / np.where(ok, det, 1.0)
    s = a - v0
    u = f * np.sum(s * h, axis=1)
    q = np.cross(s, e1)
    v, w = f * np.sum(d * q, axis=1), f * np.sum(e2 * q, axis=1)
    z = 1e-7                                              # por un lado también cuenta: frente y espalda comparten planta
    return ok & (u > -z) & (v > -z) & (u + v < 1 + z) & (w > z) & (w < 1 - z)


def silhouette(p: np.ndarray, t: np.ndarray, org, q: float, size) -> np.ndarray:
    """La mancha de la malla mirada de frente, en una imagen 0/1 (la misma rejilla que `outline.fill`)."""
    img = np.zeros((size[1], size[0]), np.uint8)
    xy = np.round(((p[:, :2] - org) / q - 0.5) * 256).astype(np.int32)
    front = face_normals(p, t)[:, 2] > 0
    for poly in xy[t[front]]:
        cv2.fillConvexPoly(img, poly, 1, cv2.LINE_8, 8)
    return img


def overlap(a: np.ndarray, b: np.ndarray) -> float:
    """Lo común entre lo total: 1 = la misma mancha."""
    return float((a & b).sum() / max((a | b).sum(), 1))


def report(p: np.ndarray, t: np.ndarray) -> dict:
    """Lo que hace falta saber para dar una parte por buena."""
    n, _lab = components(t, len(p))
    return {"tris": len(t), "points": len(p), "closed": closed(t), "pieces": n, "holes": genus_holes(t),
            "volume": volume(p, t), "cuts": len(self_cuts(p, t))}
