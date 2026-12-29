"""Más, menos u otros triángulos para la misma forma: subdividir, reducir y remallar (numpy + OpenCV, sin Qt).

    subdivide(m)            # cada triángulo, cuatro; los puntos que había no se mueven
    reduce(m, 5000)         # quita primero lo que menos se nota
    remesh(m, 20000)        # malla nueva y pareja sobre la misma superficie

`m` es una malla de `doc.Model`: "pos", "rest", "mask" por punto y "side" (y "uvc", si trae textura propia) por triángulo; "skin", lo pintado (`skin.Skin`). Devuelven
otra, siempre **cerrada**, con lo esculpido, la máscara, las caras y la textura llevados a los puntos nuevos; la de entrada no cambia.

- Reducir solo junta los dos extremos de un lado cuando la malla sigue siendo la misma superficie (condición del enlace), y nunca si
  algún triángulo se daría la vuelta. Lo tapado por la máscara se queda como está.
- Remallar mira la figura en una rejilla de cubos —dentro o fuera, votado en los tres ejes— y saca su piel con tetraedros, que cierra
  siempre. Por eso también arregla una malla con agujeros o que se atraviesa. A cambio, lo más fino que un cubo se puede perder:
  `lost` dice cuánto se ha separado de la de antes.
"""
from __future__ import annotations

import itertools
import math

import cv2
import numpy as np

from . import mesh as M
from . import skin as SK
from .progress import beat, tick

MAX_CELLS = 48_000_000
MIN_TRIS = 4


# ------------------------------------------------------------------ dónde cae un punto
def soup(p: np.ndarray, t: np.ndarray, h: float, limit: int = 6_000_000) -> tuple[np.ndarray, np.ndarray]:
    """(triángulos sueltos de lado ≤ h, de cuál sale cada uno)."""
    tri, own = p[t], np.arange(len(t))
    out, who = [], []
    while len(tri):
        ln = np.stack([np.sum((tri[:, (k + 1) % 3] - tri[:, k]) ** 2, axis=1) for k in range(3)], axis=1)
        k = ln.argmax(axis=1)
        ok = ln[np.arange(len(k)), k] <= h * h
        out.append(tri[ok])
        who.append(own[ok])
        tri, own, k = tri[~ok], own[~ok], k[~ok]
        if sum(map(len, out)) + 2 * len(tri) > limit:
            raise ValueError("La malla es demasiado grande para ese detalle")
        i = np.arange(len(tri))
        a, b, c = tri[i, k], tri[i, (k + 1) % 3], tri[i, (k + 2) % 3]
        mid = (a + b) / 2
        tri = np.concatenate([np.stack([a, mid, c], axis=1), np.stack([mid, b, c], axis=1)])
        own = np.concatenate([own, own])
    return np.concatenate(out), np.concatenate(who)


def on_triangle(q: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Coordenadas baricéntricas del punto del triángulo más cercano a `q`."""
    ab, ac = b - a, c - a

    def dot(x, y):
        return np.einsum("ij,ij->i", x, y)

    def frac(x, y):
        return np.clip(x / np.where(np.abs(y) < 1e-300, 1.0, y), 0, 1)
    ap, bp, cp = q - a, q - b, q - c
    d1, d2, d3, d4, d5, d6 = dot(ab, ap), dot(ac, ap), dot(ab, bp), dot(ac, bp), dot(ab, cp), dot(ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    s = np.where(np.abs(va + vb + vc) < 1e-300, 1.0, va + vb + vc)
    v, w = vb / s, vc / s
    todo = np.ones(len(q), bool)
    zero, one = np.zeros(len(q)), np.ones(len(q))
    for hit, x, y in (((d1 <= 0) & (d2 <= 0), zero, zero), ((d3 >= 0) & (d4 <= d3), one, zero), ((d6 >= 0) & (d5 <= d6), zero, one),
                      ((vc <= 0) & (d1 >= 0) & (d3 <= 0), frac(d1, d1 - d3), zero),
                      ((vb <= 0) & (d2 >= 0) & (d6 <= 0), zero, frac(d2, d2 - d6)),
                      ((va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0), 1 - (r := frac(d4 - d3, (d4 - d3) + (d5 - d6))), r)):
        k = hit & todo
        v[k], w[k] = x[k], y[k]
        todo &= ~hit
    return np.column_stack([1 - v - w, v, w])


class Surface:
    """La malla de antes, para preguntarle qué hay en cada sitio."""

    def __init__(self, p: np.ndarray, t: np.ndarray, h: float):
        self.p, self.t, self.h = np.asarray(p, float), t, h
        self.tri, self.own = soup(self.p, t, 1.5 * h)
        n = M.face_normals(self.p, t)
        self.n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
        self.org = self.p.mean(axis=0)
        self.ix = cv2.flann.Index((self.tri.mean(axis=1) - self.org).astype(np.float32), {"algorithm": 1, "trees": 2})

    def at(self, q: np.ndarray, normals=None, k: int = 6) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(triángulo, baricéntricas en él, distancia) de lo más cercano. Con `normals`, lo que mira hacia otro lado cuenta como más lejos."""
        q = np.asarray(q, float)
        k = min(k, len(self.tri))
        tri, bar, dist = np.empty(len(q), np.int64), np.empty((len(q), 3)), np.empty(len(q))
        for s in range(0, len(q), 60_000):
            beat()
            x = q[s:s + 60_000]
            i, _d = self.ix.knnSearch((x - self.org).astype(np.float32), k, params={"checks": 48})
            i, y = i.reshape(-1), np.repeat(x, k, axis=0)
            c = self.tri[i]
            b = on_triangle(y, c[:, 0], c[:, 1], c[:, 2])
            f = np.einsum("ij,ijk->ik", b, c)
            d2 = np.sum((f - y) ** 2, axis=1)
            cost = d2.copy()
            if normals is not None:
                cost += np.clip(0.3 - np.sum(self.n[self.own[i]] * np.repeat(normals[s:s + 60_000], k, axis=0), axis=1), 0, None) * self.h ** 2
            best = cost.reshape(-1, k).argmin(axis=1) + np.arange(len(x)) * k
            tri[s:s + 60_000], dist[s:s + 60_000] = self.own[i[best]], np.sqrt(d2[best])
            bar[s:s + 60_000] = self._bary(tri[s:s + 60_000], f[best])
        return tri, bar, dist

    def _bary(self, tri, x) -> np.ndarray:
        """Baricéntricas en el plano del triángulo entero (sirven también un poco fuera de él)."""
        a, b, c = (self.p[self.t[tri, k]] for k in range(3))
        u, v, w = b - a, c - a, x - a
        uu, uv, vv = np.sum(u * u, axis=1), np.sum(u * v, axis=1), np.sum(v * v, axis=1)
        wu, wv = np.sum(w * u, axis=1), np.sum(w * v, axis=1)
        d = uu * vv - uv * uv
        ok = d > 1e-24 * np.maximum(uu * vv, 1e-300)
        d = np.where(ok, d, 1.0)
        s, r = np.where(ok, (vv * wu - uv * wv) / d, 0.0), np.where(ok, (uu * wv - uv * wu) / d, 0.0)
        return np.column_stack([1 - s - r, s, r])

    def take(self, value: np.ndarray, tri, bar) -> np.ndarray:
        v = value[self.t[tri]]
        return np.einsum("ij,ij...->i...", bar, v)


def _corners(sf: Surface, uvc: np.ndarray, p: np.ndarray, t: np.ndarray) -> np.ndarray:
    """La textura en las esquinas de otros triángulos. Las tres se leen del mismo triángulo de antes, el que hay en su centro, para que
    ninguno quede a caballo entre dos trozos de la textura; la del triángulo que toca cada esquina, que es exacta, solo si se parece."""
    n = M.face_normals(p, t)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
    mid = p[t].mean(axis=1)
    f, _b, _d = sf.at(mid, n)
    out = np.stack([np.einsum("ij,ijk->ik", sf._bary(f, p[t[:, k]]), uvc[f]) for k in range(3)], axis=1)
    span = np.ptp(out, axis=1).max(axis=1) + 1e-6
    for k in range(3):
        q = p[t[:, k]]
        g, b, _d = sf.at(q + (mid - q) * 0.02, n)
        near = np.einsum("ij,ijk->ik", sf._bary(g, q), uvc[g])
        out[:, k] = np.where((np.abs(near - out[:, k]).max(axis=1) < span)[:, None], near, out[:, k])
    return out


# ------------------------------------------------------------------ subdividir
def _edge_ids(t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(los lados, el de cada triángulo entre su esquina k y la siguiente)."""
    n = int(t.max()) + 1
    e = np.sort(np.stack([t, np.roll(t, -1, axis=1)], axis=2).reshape(-1, 2), axis=1)
    u, inv = np.unique(e[:, 0].astype(np.int64) * n + e[:, 1], return_inverse=True)
    return np.column_stack([u // n, u % n]), inv.reshape(-1, 3)


def split_long(pos: np.ndarray, tri: np.ndarray, long, rounds: int = 16) -> tuple[np.ndarray, np.ndarray]:
    """Parte por la mitad las aristas que diga `long(puntos, aristas)`, sin mover la superficie ni abrir juntas: la misma arista se parte igual en las dos caras
    que la comparten."""
    for _ in range(rounds):
        e = np.sort(np.stack([tri, np.roll(tri, -1, axis=1)], axis=2), axis=2).reshape(-1, 2)
        n = len(pos)
        u, inv = np.unique(e[:, 0].astype(np.int64) * n + e[:, 1], return_inverse=True)
        u = np.column_stack([u // n, u % n])
        cutting = long(pos, u)
        if not cutting.any():
            break
        at = np.full(len(u), -1, np.int64)
        at[cutting] = n + np.arange(int(cutting.sum()))
        pos = np.vstack([pos, (pos[u[cutting, 0]] + pos[u[cutting, 1]]) / 2])
        mid = at[inv.reshape(-1)].reshape(-1, 3)              # el punto medio de ab, bc y ca, o -1
        many, out = (mid >= 0).sum(axis=1), [tri[(mid < 0).all(axis=1)]]
        t, m = tri[many == 3], mid[many == 3]
        out += [np.c_[t[:, 0], m[:, 0], m[:, 2]], np.c_[m[:, 0], t[:, 1], m[:, 1]], np.c_[m[:, 2], m[:, 1], t[:, 2]], m]
        for k in range(3):                                    # girados para que la partida (o la entera) quede en ab
            r = [k, (k + 1) % 3, (k + 2) % 3]
            one = (many == 1) & (mid[:, k] >= 0)
            t, m = tri[one][:, r], mid[one][:, r]
            out += [np.c_[t[:, 0], m[:, 0], t[:, 2]], np.c_[m[:, 0], t[:, 1], t[:, 2]]]
            two = (many == 2) & (mid[:, k] < 0)
            t, m = tri[two][:, r], mid[two][:, r]
            out += [np.c_[m[:, 2], m[:, 1], t[:, 2]], np.c_[t[:, 0], t[:, 1], m[:, 1]], np.c_[t[:, 0], m[:, 1], m[:, 2]]]
        tri = np.vstack(out)
    return pos, tri


def subdivide(m: dict) -> dict:
    """Cada triángulo en cuatro. El punto nuevo sigue la curva de la superficie; en una arista viva se queda en el medio."""
    p, t = np.asarray(m["pos"], float), m["tri"]
    e, of = _edge_ids(t)
    a, b = e.T
    fn = M.face_normals(p, t)
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-300)
    vn = M.normals(p, t)
    turn = np.ones(len(p))                                # lo que más se aparta una cara de la normal de su punto
    for k in range(3):
        np.minimum.at(turn, t[:, k], np.sum(fn * vn[t[:, k]], axis=1))
    c, s = np.cos(np.radians([42, 28]))
    soft = np.clip((np.minimum(turn[a], turn[b]) - c) / (s - c), 0, 1)
    d = p[b] - p[a]
    bend = (np.sum(d * vn[b], axis=1)[:, None] * vn[b] - np.sum(d * vn[a], axis=1)[:, None] * vn[a]) / 8
    n = len(p)
    tick(0.5)
    out = {"pos": np.vstack([p, (p[a] + p[b]) / 2 + bend * soft[:, None]]),
           "rest": np.vstack([m["rest"], (m["rest"][a] + m["rest"][b]) / 2]),
           "mask": np.concatenate([m["mask"], (m["mask"][a] + m["mask"][b]) / 2])}
    A, B, C = t.T
    x, y, z = (of + n).T
    out["tri"] = np.stack([A, x, z, x, B, y, z, y, C, x, y, z], axis=1).reshape(-1, 3)
    out["side"] = np.repeat(m["side"], 4)
    if m.get("patch") is not None:
        out["patch"] = np.repeat(m["patch"], 4)

    def split(c):                                         # el mismo corte, en la textura
        A, B, C = (c[:, k] for k in range(3))
        x, y, z = (A + B) / 2, (B + C) / 2, (C + A) / 2
        return np.stack([A, x, z, x, B, y, z, y, C, x, y, z], axis=1).reshape(-1, 3, 2)
    if m.get("uvc") is not None:
        out["uvc"] = split(m["uvc"])
    if m.get("skin") is not None:
        out["skin"] = SK.Skin(split(m["skin"].uvc), m["skin"].w, m["skin"].h, m["skin"].px.copy())
    return out


# ------------------------------------------------------------------ reducir
def _quadrics(p, t, side, uvc) -> np.ndarray:
    """Por punto, la suma de los planos de sus caras (y paredes en las líneas donde cambia la cara o la textura)."""
    n = M.face_normals(p, t)
    a2 = np.linalg.norm(n, axis=1)
    n = n / np.maximum(a2, 1e-300)[:, None]

    def planes(n, at, w):
        v = np.column_stack([n, -np.sum(n * at, axis=1)])
        return np.stack([v[:, i] * v[:, j] * w for i in range(4) for j in range(i, 4)], axis=1)
    q = planes(n, p[t[:, 0]], a2)
    who, val = [t[:, k] for k in range(3)], [q] * 3
    e, of = _edge_ids(t)
    lo, hi = np.full(len(e), 255), np.zeros(len(e), np.int64)
    np.minimum.at(lo, of.reshape(-1), np.repeat(side.astype(np.int64), 3))
    np.maximum.at(hi, of.reshape(-1), np.repeat(side.astype(np.int64), 3))
    line = lo != hi
    if uvc is not None:
        for up in (0, 1):                                 # la textura de cada punta del lado, vista desde sus dos caras
            x = np.where((t < np.roll(t, -1, axis=1))[..., None] == bool(up), uvc, np.roll(uvc, -1, axis=1)).reshape(-1, 2)
            for c in range(2):
                lo, hi = np.full(len(e), np.inf), np.full(len(e), -np.inf)
                np.minimum.at(lo, of.reshape(-1), x[:, c])
                np.maximum.at(hi, of.reshape(-1), x[:, c])
                line |= hi - lo > 1e-5
    f, k = np.nonzero(line[of])
    if len(f):
        a, b = p[t[f, k]], p[t[f, (k + 1) % 3]]
        w = np.cross(b - a, n[f])
        ln = np.linalg.norm(w, axis=1)
        q = planes(w / np.maximum(ln, 1e-300)[:, None], a, 2 * ln ** 2)
        who += [t[f, k], t[f, (k + 1) % 3]]
        val += [q, q]
    who, val = np.concatenate(who), np.concatenate(val)
    return np.stack([np.bincount(who, val[:, j], len(p)) for j in range(10)], axis=1)


def _error(q: np.ndarray, x: np.ndarray) -> np.ndarray:
    v = np.column_stack([x, np.ones(len(x))])
    out, k = np.zeros(len(x)), 0
    for i in range(4):
        for j in range(i, 4):
            out += q[:, k] * v[:, i] * v[:, j] * (1 if i == j else 2)
            k += 1
    return np.maximum(out, 0)


def _safe(p, t, n, rings, a, b, new) -> np.ndarray:
    """¿Se pueden juntar `a` y `b` en `new` sin romper la superficie ni dar la vuelta a ningún triángulo?"""
    m = len(a)
    who, near = [], []
    for v in (a, b):
        q, cnt, _at = rings.verts(v)
        who.append(np.repeat(np.arange(m), cnt))
        near.append(q)
    key = np.sort(np.concatenate(who) * n + np.concatenate(near))
    twice = key[1:][key[1:] == key[:-1]] // n
    ok = np.bincount(twice, minlength=m) == 2             # la condición del enlace: solo los dos triángulos del lado
    for v, w in ((a, b), (b, a)):
        f, cnt, _at = rings.tris(v)
        i = np.repeat(np.arange(m), cnt)
        c = t[f]
        keep = (c != w[i][:, None]).all(axis=1)
        i, c = i[keep], c[keep]
        x = p[c]
        old = np.cross(x[:, 1] - x[:, 0], x[:, 2] - x[:, 0])
        x[c == v[i][:, None]] = new[i]
        u = [x[:, (k + 1) % 3] - x[:, k] for k in range(3)]
        now = np.cross(u[0], -u[2])
        la, lb = np.linalg.norm(old, axis=1), np.linalg.norm(now, axis=1)
        shape = lb / np.maximum(sum(np.sum(k * k, axis=1) for k in u), 1e-300)       # 0,29 en uno perfecto
        bad = (np.sum(old * now, axis=1) < 0.5 * la * lb) | (shape < 0.02)
        ok &= np.bincount(i[bad], minlength=m) == 0
    return ok


def _apart(n, a, b, u, v) -> np.ndarray:
    """De los lados (u, v), en su orden, los que se pueden juntar a la vez: ninguno toca a otro ni a un vecino suyo."""
    got, left, off = [], np.arange(len(u)), np.zeros(n, bool)
    for _ in range(6):
        lead = np.full(n, len(u))                         # de cada punto, el primero que lo toca…
        np.minimum.at(lead, u[left], left)
        np.minimum.at(lead, v[left], left)
        far = lead.copy()                                 # … o que toca a un vecino
        np.minimum.at(far, a, lead[b])
        np.minimum.at(far, b, lead[a])
        win = left[(far[u[left]] == left) & (far[v[left]] == left)]
        if not len(win):
            break
        got.append(win)
        off[u[win]] = off[v[win]] = True
        near = off.copy()
        near[a[off[b]]] = near[b[off[a]]] = True
        left = left[~(near[u[left]] | near[v[left]])]
    return np.sort(np.concatenate(got)) if got else left[:0]


def reduce(m: dict, target: int, even: bool = False) -> dict:  # noqa: A001
    """Hasta `target` triángulos (o los menos que se pueda sin romper nada). `even`: por el largo del lado, para dejarla pareja."""
    org = np.asarray(m["pos"], float).mean(axis=0)
    p, t = np.asarray(m["pos"], float) - org, m["tri"].astype(np.int64)
    at = np.column_stack([m["rest"], m["mask"]]).astype(float)
    side, uvc, held = m["side"], m.get("uvc"), m["mask"] > 0.5
    target, start, wide = max(int(target), MIN_TRIS), len(t), 0.25
    q, rng = _quadrics(p, t, side, uvc), np.random.default_rng(1)
    size = max(float(np.ptp(p, axis=0).max()), 1e-9)
    far = surface_area(p, t) / math.sqrt(3) / target if even else math.inf          # (medio lado de los que se piden)²: más, estropea la forma
    while len(t) > target:
        tick(min(0.95, (start - len(t)) / max(start - target, 1)))
        n, e = len(p), M.edges(t)
        a, b = e.T
        d2 = np.sum((p[a] - p[b]) ** 2, axis=1)
        qq = q[a] + q[b]
        err = np.stack([_error(qq, x) for x in (p[a], (p[a] + p[b]) / 2, p[b])], axis=1)
        if even:                                          # la forma manda en dónde se juntan; el largo, en cuáles
            best = np.where(err.min(axis=1) < 1e-6 * d2 * d2, 1, err.argmin(axis=1))
            off = err[np.arange(len(e)), best]
            cost = np.where(off > far * (qq[:, 0] + qq[:, 4] + qq[:, 7]), np.inf, d2 + off / np.maximum(d2, 1e-300))
        else:
            err += (1e-6 * d2 * d2)[:, None]              # en lo llano, primero los lados cortos
            best = err.argmin(axis=1)
            cost = err[np.arange(len(e)), best]
        cost = np.where(held[a] | held[b], np.inf, cost)
        need = (len(t) - target + 1) // 2
        k = min(len(e), max(64, int(wide * len(e))))
        pick = np.argpartition(cost, k - 1)[:k] if k < len(e) else np.arange(len(e))
        pick = pick[np.isfinite(cost[pick])]
        s = best[pick] / 2.0
        new = p[a[pick]] * (1 - s)[:, None] + p[b[pick]] * s[:, None]
        ok = _safe(p, t, n, M.Rings(t, n), a[pick], b[pick], new)
        pick, s, new = pick[ok], s[ok], new[ok]
        order = np.argsort(cost[pick] * (1 + rng.random(len(pick))), kind="stable")      # un poco al azar: así caben más a la vez
        pick, s, new = pick[order], s[order], new[order]
        go = _apart(n, a, b, a[pick], b[pick])[:need]
        if not len(go):
            if wide >= 1:
                break
            wide = 1.0
            continue
        x, y, s, new = a[pick[go]], b[pick[go]], s[go][:, None], new[go]
        p[x], at[x], q[x] = new, at[x] * (1 - s) + at[y] * s, q[x] + q[y]
        to = np.arange(n)
        to[y] = x
        t = to[t]
        keep = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])
        t, side = t[keep], side[keep]
        live = np.ones(n, bool)
        live[y] = False
        at_, p, q, held = np.cumsum(live) - 1, p[live], q[live], held[live]
        at, t = at[live], at_[t]
        if len(go) < 0.002 * len(e):
            wide = min(1.0, wide * 2)
    out = {"pos": p + org, "rest": at[:, :3], "mask": np.clip(at[:, 3], 0, 1), "tri": t, "side": side}
    if m.get("skin") is not None and (skin := SK.carry(m["skin"], m["pos"], m["tri"], out["pos"], out["tri"])):
        out["skin"] = skin
    if uvc is not None:
        old = Surface(m["pos"], m["tri"], size / 100)
        out["uvc"] = _corners(old, uvc, out["pos"], t)
    return out


# ------------------------------------------------------------------ remallar
_BITS = np.array(list(itertools.product((0, 1), repeat=3)))
_PATHS = []                                               # los 6 tetraedros del cubo: caminos de (0,0,0) a (1,1,1)
for _o in itertools.permutations(range(3)):
    _v = [np.zeros(3, int)]
    for _ax in _o:
        _v.append(_v[-1] + np.eye(3, dtype=int)[_ax])
    _PATHS.append(_v)


def _table() -> list[dict]:
    """Por tetraedro y por qué esquinas están dentro: los triángulos de la piel, cada punto como (esquina, esquina), mirando hacia fuera."""
    out = []
    for path in _PATHS:
        row = {}
        for mask in range(1, 15):
            ins = [i for i in range(4) if mask >> i & 1]
            ext = [i for i in range(4) if not mask >> i & 1]
            if len(ins) == 2:
                (a, b), (c, d) = ins, ext
                tris = [((a, c), (a, d), (b, d)), ((a, c), (b, d), (b, c))]
            else:
                one, rest = (ins[0], ext) if len(ins) == 1 else (ext[0], ins)
                tris = [tuple((one, r) for r in rest)]
            way = np.mean([path[i] for i in ext], axis=0) - np.mean([path[i] for i in ins], axis=0)
            good = []
            for tr in tris:
                x = [(path[i] + path[j]) / 2 for i, j in tr]
                tr = tuple((min(i, j), max(i, j)) for i, j in tr)
                good.append(tr if np.cross(x[1] - x[0], x[2] - x[0]) @ way > 0 else tr[::-1])
            row[mask] = good
        out.append(row)
    return out


_SKIN = _table()


def _inside(p: np.ndarray, t: np.ndarray, org: np.ndarray, v: float, dim, wound: bool) -> np.ndarray:
    """De cada punto de la rejilla, si está dentro: tres pasadas de rayos, una por eje, y gana la mayoría."""
    votes = np.zeros(dim, np.uint8)
    g = (p - org) / v
    for ax in range(3):
        tick(0.05 + 0.1 * ax)
        u, w = (ax + 1) % 3, (ax + 2) % 3
        q = g[t]
        flat = q[:, :, [u, w]]
        lo, hi = np.ceil(flat.min(axis=1)).astype(np.int64), np.floor(flat.max(axis=1)).astype(np.int64)
        cnt = np.clip(hi - lo + 1, 0, None)
        num = cnt.prod(axis=1)
        turn = np.zeros((dim[u], dim[w], dim[ax] + 1), np.int16)
        ids = np.nonzero(num)[0]
        ends = np.searchsorted(np.cumsum(num[ids]), np.arange(4_000_000, num.sum() + 4_000_000, 4_000_000), "right")
        for part in np.split(ids, np.unique(ends[ends < len(ids)])):
            f = np.repeat(part, num[part])
            k = np.arange(len(f)) - np.repeat(np.cumsum(num[part]) - num[part], num[part])
            x, y = lo[f, 0] + k // cnt[f, 1], lo[f, 1] + k % cnt[f, 1]
            c = q[f]
            e = [(c[:, (i + 1) % 3, u] - c[:, i, u]) * (y - c[:, i, w]) - (c[:, (i + 1) % 3, w] - c[:, i, w]) * (x - c[:, i, u]) for i in range(3)]
            up = (e[0] > 0) & (e[1] > 0) & (e[2] > 0)
            hit = up | (e[0] < 0) & (e[1] < 0) & (e[2] < 0)
            x, y, up, c = x[hit], y[hit], up[hit], c[hit]
            e = [k[hit] for k in e]
            z = (e[1] * c[:, 0, ax] + e[2] * c[:, 1, ax] + e[0] * c[:, 2, ax]) / (e[0] + e[1] + e[2])
            np.add.at(turn, (x, y, np.clip(np.ceil(z), 0, dim[ax]).astype(np.int64)), np.where(up, -1, 1) if wound else 1)
        turn = np.cumsum(turn, axis=2, dtype=np.int16)[:, :, :-1]
        votes += np.moveaxis((turn > 0) if wound else (turn & 1).astype(bool), (0, 1, 2), (u, w, ax))
    return votes >= 2


def _tetra(ins: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(punto de la rejilla de una punta, el de la otra, triángulos): los lados que cruzan de dentro a fuera."""
    dim = ins.shape
    cells = np.zeros(tuple(d - 1 for d in dim), np.uint8)
    for x, y, z in _BITS:
        cells += ins[x:dim[0] - 1 + x, y:dim[1] - 1 + y, z:dim[2] - 1 + z]
    cell = np.argwhere((cells > 0) & (cells < 8))
    mul = np.array([dim[1] * dim[2], dim[2], 1])
    base, flat = cell @ mul, ins.reshape(-1)
    lows, highs = [], []
    for path, table in zip(_PATHS, _SKIN):
        at = np.stack([base + x @ mul for x in path], axis=1)
        mask = flat[at] @ np.array([1, 2, 4, 8])
        for k, tris in table.items():
            c = at[mask == k]
            for tr in tris if len(c) else ():
                lows.append(c[:, [i for i, _j in tr]])
                highs.append(c[:, [j for _i, j in tr]])
    lows, highs = np.concatenate(lows), np.concatenate(highs)
    big = int(np.prod(dim, dtype=np.int64))
    key, inv = np.unique(lows.astype(np.int64) * big + highs, return_inverse=True)
    return key // big, key % big, inv.reshape(-1, 3)


def skin(p: np.ndarray, t: np.ndarray, v: float, sf: Surface | None = None, wound: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """La piel de la figura mirada en cubos de lado `v`: cerrada siempre, aunque la de entrada tenga agujeros o se atraviese."""
    lo, size = p.min(axis=0), np.ptp(p, axis=0)
    dim = tuple((np.ceil(size / v).astype(int) + 4).tolist())
    if np.prod(dim, dtype=float) > MAX_CELLS:
        raise ValueError("La malla es demasiado grande para ese detalle")
    org = lo - v * np.array([1.3713, 1.2937, 1.4171])     # ningún punto de la rejilla cae justo en una cara recta
    ins = _inside(p, t, org, v, dim, wound)
    if not ins.any():
        raise ValueError("La figura no tiene nada dentro a ese tamaño: sube los triángulos")
    tick(0.4)
    a, b, tri = _tetra(ins)

    def place(i):
        return org + v * np.column_stack(np.unravel_index(i, dim))
    ids, back = np.unique(np.concatenate([a, b]), return_inverse=True)
    sf = sf or Surface(p, t, v)
    d = np.minimum(sf.at(place(ids), k=4)[2], 2 * v)[back.reshape(-1)]
    da, db = d[:len(a)], d[len(a):]
    s = np.clip(da / np.maximum(da + db, 1e-300), 0.03, 0.97)[:, None]
    tick(0.55)
    return place(a) * (1 - s) + place(b) * s, tri


def level(f: np.ndarray, org, v: float) -> tuple[np.ndarray, np.ndarray]:
    """La piel de un campo mirado en una rejilla de lado `v`: donde `f` pasa de positivo (dentro) a negativo. Cerrada siempre."""
    f = np.pad(f, 1, constant_values=-1.0)
    a, b, tri = _tetra(f > 0)
    u, w = f.reshape(-1)[a].astype(float), f.reshape(-1)[b].astype(float)
    s = np.clip(u / (u - w), 0.03, 0.97)[:, None]
    x, y = (np.column_stack(np.unravel_index(i, f.shape)) for i in (a, b))
    return np.asarray(org, float) + v * (x * (1 - s) + y * s - 1), tri


def _settle(p, t, sf: Surface, near: float, rounds: int = 3) -> np.ndarray:
    """Reparte los puntos sobre la superficie y los devuelve a ella."""
    e = M.edges(t)
    deg = np.maximum(np.bincount(e.reshape(-1), minlength=len(p)), 1)[:, None]
    for k in range(rounds):
        for _ in range(3):
            mean = np.stack([np.bincount(e[:, 0], p[e[:, 1], j], len(p)) + np.bincount(e[:, 1], p[e[:, 0], j], len(p)) for j in range(3)], axis=1) / deg
            n = M.normals(p, t)
            d = mean - p
            p = p + 0.6 * (d - n * np.sum(d * n, axis=1, keepdims=True))
        f, b, d = sf.at(p, M.normals(p, t))
        q = sf.take(sf.p, f, b)
        ok = d < near
        new = np.where(ok[:, None], q, p)
        old = M.face_normals(p, t)
        for _ in range(8):                                # ninguno se da la vuelta al volver
            now = M.face_normals(new, t)
            bad = np.sum(old * now, axis=1) < 0.2 * np.linalg.norm(old, axis=1) * np.linalg.norm(now, axis=1)
            if not bad.any():
                break
            i = np.unique(t[bad])
            new[i] = p[i]
        p = new
        tick(0.8 + 0.05 * k)
    return p


def _uncross(p, t, rounds: int = 12) -> np.ndarray:
    """Alisa solo donde unos triángulos atraviesan a otros: pasa al tapar un agujero, donde no hay superficie a la que volver."""
    best, least, e = p, None, None
    for k in range(rounds):
        bad = M.self_cuts(p, t)
        if least is None or len(bad) < least:
            best, least = p, len(bad)
        if not len(bad):
            break
        if e is None:
            e = M.edges(t)
            deg = np.maximum(np.bincount(e.reshape(-1), minlength=len(p)), 1)[:, None]
        on = np.zeros(len(p), bool)
        on[t[bad.reshape(-1)]] = True
        for _ in range(1 + k // 3):                       # si no basta, un poco más alrededor
            near = on[e].any(axis=1)
            on[e[near].reshape(-1)] = True
        mean = np.stack([np.bincount(e[:, 0], p[e[:, 1], j], len(p)) + np.bincount(e[:, 1], p[e[:, 0], j], len(p)) for j in range(3)], axis=1) / deg
        p = np.where(on[:, None], (p + mean) / 2, p)
    return best


def surface_area(p, t) -> float:
    return float(np.linalg.norm(M.face_normals(p, t), axis=1).sum() / 2)


def remesh(m: dict, target: int, wound: bool = True) -> tuple[dict, float]:
    """(malla nueva de unos `target` triángulos parejos, lo más que se ha separado de la de antes en mm)."""
    p, t = np.asarray(m["pos"], float), m["tri"]
    area = surface_area(p, t)
    h = float(np.sqrt(area * 4 / np.sqrt(3) / max(target, 200)))
    v = max(0.75 * h, (float(np.prod(np.ptp(p, axis=0) + 6 * h)) / (MAX_CELLS * 0.8)) ** (1 / 3))
    sf = Surface(p, t, h)
    q, s = skin(p, t, v, sf, wound)
    q, s = _no_dust(q, s)
    q, s = even(q, s, sf, v, target)
    out = {"pos": q, "tri": s, **carried(sf, m, q, s)}
    return out, _lost(p, t, Surface(q, s, h), v, wound)


def _lost(p, t, new: Surface, v: float, wound: bool) -> float:
    """Lo que había y ya no: de los puntos de antes a la superficie nueva. Con `wound`, los que estaban dentro de otra parte
    no cuentan: ahí ya no hay piel, y no se veía."""
    at = np.unique(t)
    d = new.at(p[at])[2]
    far = np.nonzero(d > 0.1 * v)[0]
    if wound and len(far):
        i = at[far]
        d[far[buried(p, t, p[i] + M.normals(p, t)[i] * 0.02 * v)]] = 0
    return float(d.max())


def buried(p, t, x) -> np.ndarray:
    """Qué puntos de `x` están dentro de la malla: un rayo por eje, y gana la mayoría."""
    votes = np.zeros(len(x), np.uint8)
    x = x + np.ptp(p, axis=0).max() * 1e-6 * np.array([0.37, 0.61, 0.83])      # en el plano de simetría, el rayo daría justo en un lado
    n = int(np.clip(np.sqrt(len(t) / 2), 1, 512))
    for ax in range(3):
        uw = [(ax + 1) % 3, (ax + 2) % 3]
        q, y = p[t], x[:, uw]
        lo = p[:, uw].min(axis=0)
        cell = np.maximum(np.ptp(p[:, uw], axis=0) / n, 1e-12)
        a, b = (np.clip((f(q[:, :, uw], axis=1) - lo) / cell, 0, n - 1).astype(np.int64) for f in (np.min, np.max))
        w = b - a + 1
        num = w.prod(axis=1)
        f = np.repeat(np.arange(len(t)), num)                          # cada triángulo, en las casillas que toca
        k = np.arange(len(f)) - np.repeat(np.cumsum(num) - num, num)
        box = (a[f, 0] + k // w[f, 1]) * n + a[f, 1] + k % w[f, 1]
        order = np.argsort(box, kind="stable")
        box, f = box[order], f[order]
        g = np.floor((y - lo) / cell).astype(np.int64)
        inside = ((g >= 0) & (g < n)).all(axis=1)
        mine = np.where(inside, g[:, 0] * n + g[:, 1], -1)
        i0, i1 = np.searchsorted(box, mine, "left"), np.searchsorted(box, mine, "right")
        turn, num = np.zeros(len(x)), i1 - i0
        ends = np.searchsorted(np.cumsum(num), np.arange(2_000_000, num.sum() + 2_000_000, 2_000_000), "right")
        for part in np.split(np.arange(len(x)), np.unique(ends[ends < len(x)])):
            beat()
            r = np.repeat(part, num[part])
            c = q[f[i0[r] + np.arange(len(r)) - np.repeat(np.cumsum(num[part]) - num[part], num[part])]]
            e = [(c[:, (j + 1) % 3, uw[0]] - c[:, j, uw[0]]) * (y[r, 1] - c[:, j, uw[1]])
                 - (c[:, (j + 1) % 3, uw[1]] - c[:, j, uw[1]]) * (y[r, 0] - c[:, j, uw[0]]) for j in range(3)]
            up = (e[0] > 0) & (e[1] > 0) & (e[2] > 0)
            hit = up | (e[0] < 0) & (e[1] < 0) & (e[2] < 0)
            r, up, c, e = r[hit], up[hit], c[hit], [j[hit] for j in e]
            z = (e[1] * c[:, 0, ax] + e[2] * c[:, 1, ax] + e[0] * c[:, 2, ax]) / (e[0] + e[1] + e[2])
            np.add.at(turn, r, np.where(z > x[r, ax], np.where(up, 1, -1), 0))
        votes += turn > 0
    return votes >= 2


def even(q, s, sf: Surface, v: float, target: int) -> tuple[np.ndarray, np.ndarray]:
    """La piel sacada con cubos de lado `v`, con unos `target` triángulos parejos sobre la superficie `sf`."""
    if len(s) > target:
        q = _settle(q, s, sf, 2 * v, 1)                   # los cubos dejan astillas en lo que va derecho con ellos: así, ninguna
        r = {"pos": q, "rest": q, "mask": np.zeros(len(q)), "tri": s, "side": np.zeros(len(s), np.uint8)}
        r = reduce(r, target, even=True)
        q, s = r["pos"], r["tri"]
    q = _settle(q, s, sf, 2 * v)
    return _uncross(q, s), s


def _no_dust(p, t) -> tuple[np.ndarray, np.ndarray]:
    """Sin las motas que quedan al partirse algo más fino que un cubo."""
    n, lab = M.components(t, len(p))
    if n == 1:
        return p, t
    of = lab[t[:, 0]]
    size = np.bincount(of, minlength=n)
    keep = size >= max(60, 0.002 * size.max())
    t = t[keep[of]]
    ids, inv = np.unique(t, return_inverse=True)
    return p[ids], inv.reshape(-1, 3)


def carried(sf: Surface, m: dict, p: np.ndarray, t: np.ndarray) -> dict:
    """Lo que llevaba la malla de antes, en los puntos y triángulos de otra que tiene la misma forma."""
    f, b, _d = sf.at(p, M.normals(p, t))
    b = np.clip(b, 0, 1)
    b /= b.sum(axis=1, keepdims=True)
    n = M.face_normals(p, t)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
    move = sf.take(m["pos"] - m["rest"], f, b)            # así lo no esculpido sigue sin esculpir
    out = {"rest": p - move, "mask": np.clip(sf.take(m["mask"], f, b), 0, 1), "side": m["side"][sf.at(p[t].mean(axis=1), n)[0]]}
    if m.get("skin") is not None and (skin := SK.carry(m["skin"], m["pos"], m["tri"], p, t)):
        out["skin"] = skin
    if m.get("uvc") is not None:
        out["uvc"] = _corners(sf, m["uvc"], p, t)
    return out
