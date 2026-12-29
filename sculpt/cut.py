"""Separar una zona de una parte, y unir o restar partes (numpy, sin Qt).

    split(m)                    # (lo tapado con la máscara, lo demás): dos mallas cerradas que encajan por el corte
    peel(m, 2.0)                # lo tapado, como una pieza de 2 mm de grosor puesta encima; la de antes no cambia
    combine(model, a, b, "cut") # una sola piel: las dos partes juntas, una menos la otra o lo que comparten; «split», los dos trozos
    seam(m, n)                  # por dónde se cortan dos partes, para verlo antes

Unir y restar salen con las aristas exactas (`sculpt.exact`). Sin esa librería, o si se pide, rehacen la malla con triángulos parejos (`merge`): el
borde del corte queda limpio, con la finura de esos triángulos.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from print3d.check import _loops

from . import doc as D
from . import exact as EX
from . import mesh as M
from . import place as PL
from . import remesh as RM
from . import skin as SK
from .progress import tick

OPS = {"add": "Unir", "cut": "Restar", "common": "Quedarse con lo común", "split": "Partir"}
THIN = "Ahí no queda un trozo entero, solo una lámina: usa «Sacar con grosor»"


# ------------------------------------------------------------------ una zona
def _field(m: dict, rounds: int = 3) -> np.ndarray:
    """La máscara, un poco alisada: el corte no va en dientes de sierra."""
    e, f = M.edges(m["tri"]), m["mask"].astype(float) - 0.5
    deg = np.maximum(np.bincount(e.reshape(-1), minlength=len(f)), 1)
    for _ in range(rounds):
        f = 0.5 * f + 0.5 * (np.bincount(e[:, 0], f[e[:, 1]], len(f)) + np.bincount(e[:, 1], f[e[:, 0]], len(f))) / deg
    f[np.abs(f) < 1e-6] = 1e-6
    return f


def _along(m: dict, f: np.ndarray) -> tuple[dict, np.ndarray]:
    """La misma malla con aristas justo donde `f` cambia de signo, y de qué lado cae cada triángulo."""
    t = m["tri"]
    e = np.sort(np.stack([t, np.roll(t, -1, axis=1)], axis=2), axis=2).reshape(-1, 2)
    n = len(f)
    u, inv = np.unique(e[:, 0].astype(np.int64) * n + e[:, 1], return_inverse=True)
    u = np.column_stack([u // n, u % n])
    cross = (f[u[:, 0]] > 0) != (f[u[:, 1]] > 0)
    a, b = u[cross].T
    w = np.clip(f[a] / (f[a] - f[b]), 0.08, 0.92)[:, None]
    at = np.full(len(u), -1, np.int64)
    at[cross] = n + np.arange(len(a))
    mid = at[inv.reshape(-1)].reshape(-1, 3)
    out = {k: np.concatenate([m[k], m[k][a] * (1 - (w if m[k].ndim > 1 else w[:, 0])) + m[k][b] * (w if m[k].ndim > 1 else w[:, 0])]) for k in ("pos", "rest", "mask")}
    whole = (mid < 0).all(axis=1)
    tri, own, side = [t[whole]], [np.nonzero(whole)[0]], [f[t[whole][:, 0]] > 0]
    for k in range(3):                                                # la esquina k, sola a su lado
        r = [k, (k + 1) % 3, (k + 2) % 3]
        one = (mid[:, k] >= 0) & (mid[:, (k + 2) % 3] >= 0)
        i, v, x, y = np.nonzero(one)[0], t[one][:, r], mid[one][:, k], mid[one][:, (k + 2) % 3]
        s = f[v[:, 0]] > 0
        tri += [np.c_[v[:, 0], x, y], np.c_[x, v[:, 1], v[:, 2]], np.c_[x, v[:, 2], y]]
        own += [i, i, i]
        side += [s, ~s, ~s]
    out["tri"], own = np.vstack(tri), np.concatenate(own)
    out["side"] = m["side"][own]
    if m.get("patch") is not None:
        out["patch"] = m["patch"][own]
    if m.get("uvc") is not None:                                      # dónde cae cada esquina nueva en su triángulo de antes
        p, q = out["pos"][out["tri"]], m["pos"][t[own]]
        bar = np.stack([_bary(p[:, k], q) for k in range(3)], axis=1)
        out["uvc"] = np.einsum("ijk,ikl->ijl", bar, np.asarray(m["uvc"], float)[own])
    return out, np.concatenate(side)


def _bary(x: np.ndarray, q: np.ndarray) -> np.ndarray:
    a, u, v = q[:, 0], q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
    w = x - a
    uu, uv, vv, wu, wv = (np.einsum("ij,ij->i", g, h) for g, h in ((u, u), (u, v), (v, v), (w, u), (w, v)))
    d = np.maximum(uu * vv - uv * uv, 1e-300)
    s, r = np.clip((vv * wu - uv * wv) / d, 0, 1), np.clip((uu * wv - uv * wu) / d, 0, 1)
    return np.column_stack([1 - s - r, s, r])


def _net(flat: np.ndarray, h: float) -> tuple[np.ndarray, np.ndarray] | None:
    """Triángulos parejos que llenan ese borde plano, sin tocarlo. (puntos de dentro, triángulos), o None si alguno no encaja."""
    n, lo, size = len(flat), flat.min(axis=0), np.ptp(flat, axis=0)
    a, b = flat, np.roll(flat, -1, axis=0)
    nx, ny = (np.arange(int(k) + 2) for k in size / (h * np.array([1, math.sqrt(3) / 2])))
    if len(nx) * len(ny) > 200_000:
        return None
    x, y = np.meshgrid(nx, ny)
    g = lo + h * np.column_stack([(x + 0.5 * (y % 2)).reshape(-1), (y * math.sqrt(3) / 2).reshape(-1)])
    k = 1000.0 / max(float(size.max()), 1e-12)
    poly = ((flat - lo) * k + 10).astype(np.float32)
    far = np.array([cv2.pointPolygonTest(poly, (float(u), float(v)), True) for u, v in (g - lo) * k + 10])
    g = g[far > 0.6 * h * k]
    q = np.vstack([poly, ((g - lo) * k + 10).astype(np.float32)])
    at = {tuple(v): i for i, v in enumerate(q.tolist())}
    if len(at) != len(q):
        return None
    net = cv2.Subdiv2D((0, 0, 1021, 1021))
    net.insert(q.tolist())
    t = np.array([[at.get((r[i], r[i + 1]), -1) for i in (0, 2, 4)] for r in net.getTriangleList().tolist()], np.int64).reshape(-1, 3)
    t = t[(t >= 0).all(axis=1)]
    r = q[t].astype(float)
    u, v = r[:, 1] - r[:, 0], r[:, 2] - r[:, 0]
    area = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    t[area < 0] = t[area < 0][:, ::-1]
    mid = r.mean(axis=1).astype(np.float32)
    t = t[np.array([cv2.pointPolygonTest(poly, (float(u), float(v)), False) > 0 for u, v in mid], bool)]
    if len(t) != 2 * len(g) + n - 2:
        return None
    e = np.sort(np.stack([t, np.roll(t, -1, axis=1)], axis=2), axis=2).reshape(-1, 2)
    u, c = np.unique(e, axis=0, return_counts=True)
    rim = np.unique(np.sort(np.stack([np.arange(n), np.roll(np.arange(n), -1)], 1), axis=1), axis=0)
    return (g, t) if np.array_equal(u[c == 1], rim) and c.max() == 2 else None


def _lid(p: np.ndarray, h: float) -> tuple[np.ndarray, np.ndarray]:
    """La cara que tapa ese borde: lisa, con triángulos del tamaño `h`. (puntos nuevos, triángulos sobre borde + nuevos)."""
    from signage.mesh3d import triangulate
    n, c = len(p), p.mean(axis=0)
    up = np.cross(p - c, np.roll(p, -1, axis=0) - c).sum(axis=0)
    up /= max(float(np.linalg.norm(up)), 1e-300)
    x = np.cross(up, np.eye(3)[np.argmin(np.abs(up))])
    x /= np.linalg.norm(x)
    flat = np.stack([(p - c) @ x, (p - c) @ np.cross(up, x)], 1)
    if (net := _net(flat, h)) is not None:
        pos, tri = np.vstack([p, c + net[0][:, :1] * x + net[0][:, 1:] * np.cross(up, x)]), net[1]
        return _taut(pos, tri, n, h), tri
    k = 1.0 / max(float(np.ptp(flat, axis=0).max()), 1e-12)
    ears = triangulate(flat * k * 100) if n <= 1500 else []
    if len(ears) == n - 2:
        pos, tri = p, np.array(ears)
    else:                                                             # mirado de frente se cruza consigo mismo: desde el centro
        pos, tri = np.vstack([p, c]), np.stack([np.full(n, n), np.arange(n), np.roll(np.arange(n), -1)], 1)
    rim = set(map(tuple, np.sort(np.stack([np.arange(n), np.roll(np.arange(n), -1)], 1), axis=1).tolist()))

    def long(q, e):
        far = np.linalg.norm(q[e[:, 0]] - q[e[:, 1]], axis=1) > 1.6 * h
        lip = (e < n).all(axis=1)
        far[lip] &= np.array([tuple(z) not in rim for z in e[lip].tolist()], bool)
        return far
    pos, tri = RM.split_long(pos, tri, long, 10)
    return _taut(pos, tri, n, h), tri


def _taut(pos: np.ndarray, tri: np.ndarray, n: int, h: float) -> np.ndarray:
    """Los puntos de dentro, tensos como una pompa: la tapa sigue el borde aunque no sea plano."""
    if len(pos) > n:
        e = M.edges(tri)
        deg = np.maximum(np.bincount(e.reshape(-1), minlength=len(pos)), 1)[:, None]
        pos = pos.copy()
        for _ in range(400):
            mean = np.stack([np.bincount(e[:, 0], pos[e[:, 1], j], len(pos)) + np.bincount(e[:, 1], pos[e[:, 0], j], len(pos)) for j in range(3)], axis=1) / deg
            step = mean[n:] - pos[n:]
            pos[n:] += step
            if np.abs(step).max() < 1e-3 * h:
                break
    return pos[n:]


def _close(m: dict, keep: np.ndarray, h: float, lids: dict) -> dict:
    """Esos triángulos, con el corte tapado. La tapa de un lado es la misma que la del otro."""
    tri = m["tri"][keep]
    rings = _loops(tri, len(m["pos"]))
    if rings is None or not rings:
        raise ValueError("La zona tapada no se puede separar por ahí: repasa su borde con la máscara")
    pos, rest, tris, n, faces = [m["pos"]], [m["rest"]], [tri], len(m["pos"]), 0
    for r in rings:
        key = frozenset(r.tolist())
        if key not in lids:
            lids[key] = r, *_lid(m["pos"][r], h)
        r0, new, t = lids[key]
        ids = np.concatenate([r0, n + np.arange(len(new))])
        same = (np.roll(r0, -int(np.nonzero(r0 == r[0])[0][0]))[1] == r[1])
        tris.append(ids[t] if same else ids[t][:, ::-1])
        pos.append(new)
        rest.append(new)
        n += len(new)
        faces += len(t)
    out = {"pos": np.vstack(pos), "rest": np.vstack(rest), "tri": np.vstack(tris), "mask": np.concatenate([m["mask"], np.zeros(n - len(m["mask"]))]),
           "side": np.concatenate([m["side"][keep], np.zeros(faces, np.uint8)])}
    if m.get("patch") is not None:
        k = m["patch"][keep]
        out["patch"] = np.concatenate([k, np.full(faces, min(255, int(k.max()) + 1), np.uint8)])
    if m.get("uvc") is not None:                                      # la tapa, del color del borde
        first = np.zeros((len(m["pos"]), 2))
        first[m["tri"].reshape(-1)] = m["uvc"].reshape(-1, 2)
        ring = np.concatenate(rings)
        c = first[ring].mean(axis=0)
        out["uvc"] = np.concatenate([m["uvc"][keep], np.broadcast_to(c, (faces, 3, 2))])
    ids, inv = np.unique(out["tri"], return_inverse=True)
    out["tri"] = inv.reshape(-1, 3)
    for k in ("pos", "rest", "mask"):
        out[k] = out[k][ids]
    return out


def _edge(m: dict) -> float:
    e = M.edges(m["tri"])
    return max(float(np.linalg.norm(m["pos"][e[:, 0]] - m["pos"][e[:, 1]], axis=1).mean()), 1e-9)


def _zone(m: dict) -> tuple[dict, np.ndarray]:
    f = _field(m)
    if not (f > 0).any():
        raise ValueError("Pinta antes con la máscara la zona que quieres separar")
    if (f > 0).all():
        raise ValueError("Está tapada la parte entera: deja sin tapar lo que se queda")
    return _along(m, f)


def split(m: dict) -> tuple[dict, dict]:
    """(lo tapado, lo demás), cada uno cerrado con la misma tapa. Sin máscara ya: se ha usado."""
    q, side = _zone(m)
    h, lids = _edge(m), {}
    a, b = _close(q, side, h, lids), _close(q, ~side, h, lids)
    size = np.ptp(m["pos"], axis=0).max()
    for x in (a, b):
        x["mask"][:] = 0
        if M.volume(x["pos"], x["tri"]) < 2e-4 * size * RM.surface_area(x["pos"], x["tri"]):
            raise ValueError(THIN)
        if m.get("skin") is not None and (k := SK.carry(m["skin"], m["pos"], m["tri"], x["pos"], x["tri"])):
            x["skin"] = k
    return a, b


def peel(m: dict, thick: float) -> dict:
    """Lo tapado, como una pieza de ese grosor puesta encima (una prenda, una placa, una máscara)."""
    q, side = _zone(m)
    tri = q["tri"][side]
    ids, inv = np.unique(tri, return_inverse=True)
    t, p, n = inv.reshape(-1, 3), q["pos"][ids], len(ids)
    nor = M.normals(q["pos"], q["tri"])[ids]
    e = M.edges(t)
    deg = np.maximum(np.bincount(e.reshape(-1), minlength=n), 1)[:, None]
    reach = max(1, min(60, int((thick / _edge(m)) ** 2)))             # cuanto más gorda, más suave por dentro de los pliegues
    for _ in range(reach):
        nor = nor + np.stack([np.bincount(e[:, 0], nor[e[:, 1], j], n) + np.bincount(e[:, 1], nor[e[:, 0], j], n) for j in range(3)], axis=1) / deg
        nor /= np.maximum(np.linalg.norm(nor, axis=1, keepdims=True), 1e-300)
    rings = _loops(t, n)
    if not rings:
        raise ValueError("La zona tapada no se puede sacar así: repasa su borde con la máscara")
    walls = []
    for r in rings:                                                   # `r` recorre la cara que falta: la pared va de fuera a dentro
        s = np.roll(r, -1)
        walls += [np.c_[r, s, s + n], np.c_[r, s + n, r + n]]
    pos = np.vstack([p + thick * nor, p - 0.1 * thick * nor])         # un pelo metida, para que no quede aire
    tri = np.vstack([t, t[:, ::-1] + n, *walls])
    out = {"pos": pos, "tri": tri, "mask": np.zeros(2 * n), "side": np.zeros(len(tri), np.uint8)}
    out["pos"] = RM._uncross(pos, tri, 8)
    out["rest"] = out["pos"].copy()
    return out


# ------------------------------------------------------------------ dos partes
def _hidden(p, t, other: dict) -> np.ndarray:
    """Los triángulos que quedan del todo dentro de la otra."""
    return RM.buried(other["pos"], other["tri"], p)[t].all(axis=1)


def seam(m: dict, n: dict, steps: int = 7) -> np.ndarray:
    """Por dónde la superficie de `n` atraviesa la de `m`: tramos (k, 2, 3)."""
    out = []
    p, t = n["pos"], n["tri"]
    lo, hi = m["pos"].min(axis=0), m["pos"].max(axis=0)
    near = ((p[t].max(axis=1) >= lo) & (p[t].min(axis=1) <= hi)).all(axis=1)
    if not near.any():
        return np.zeros((0, 2, 3))
    t = t[near]
    use = np.unique(t)
    ins = np.zeros(len(p), bool)
    ins[use] = RM.buried(m["pos"], m["tri"], p[use])
    t = t[ins[t].any(axis=1) & ~ins[t].all(axis=1)]
    if not len(t):
        return np.zeros((0, 2, 3))
    s = ins[t]
    k = np.where(s.sum(axis=1) == 1, s.argmax(axis=1), (~s).argmax(axis=1))          # la esquina que está sola a su lado
    i = np.arange(len(t))
    for j in (1, 2):
        a, b = p[t[i, k]].copy(), p[t[i, (k + j) % 3]].copy()
        lone = ins[t[i, k]]
        for _ in range(steps):
            c = (a + b) / 2
            same = RM.buried(m["pos"], m["tri"], c) == lone
            a[same], b[~same] = c[same], c[~same]
        out.append((a + b) / 2)
    return np.stack(out, axis=1)


def touching(m: dict, n: dict) -> tuple[np.ndarray, bool]:
    """(por dónde se cortan, ¿se tocan o está una dentro de la otra?)."""
    s = seam(m, n)
    if len(s):
        return s, True
    one = [bool(RM.buried(x["pos"], x["tri"], y["pos"][y["tri"][:1, 0]])[0]) for x, y in ((m, n), (n, m))]
    return s, any(one)


def _joined(a: dict, b: dict, flip: bool) -> dict:
    """Las dos en una sola lista de triángulos; `flip`, la segunda vuelta del revés."""
    n = len(a["pos"])
    return {"pos": np.vstack([a["pos"], b["pos"]]), "rest": np.vstack([a["rest"], b["pos"] if flip else b["rest"]]),
            "mask": np.concatenate([a["mask"], b["mask"] * (0 if flip else 1)]), "side": np.concatenate([a["side"], b["side"]]),
            "tri": np.vstack([a["tri"], (b["tri"][:, ::-1] if flip else b["tri"]) + n])}


def merge(a: dict, b: dict, op: str, target: int | None = None) -> tuple[dict, dict, np.ndarray]:
    """(malla nueva, las dos de antes sin lo que ya no se ve, de cuál era cada triángulo de esas). `op`: `OPS`."""
    ha, hb = _hidden(a["pos"], a["tri"], b), _hidden(b["pos"], b["tri"], a)
    keep = np.concatenate([~ha if op != "common" else ~_out(a, b), ~hb if op == "add" else ~_out(b, a)])
    m = _joined(a, b, op == "cut")
    ref = {**m, "tri": m["tri"][keep], "side": m["side"][keep]}
    of = np.repeat([0, 1], [len(a["tri"]), len(b["tri"])])[keep]
    p, t = ref["pos"], ref["tri"]
    area = RM.surface_area(p, t)
    if target is None:                                                # tan fina como eran las dos
        target = int(np.clip(1.1 * len(t), 4000, 1_500_000))
    h = math.sqrt(area * 4 / math.sqrt(3) / max(target, 200))
    box = p if op == "add" else a["pos"]
    lo, size = box.min(axis=0), np.ptp(box, axis=0)
    v = max(0.75 * h, (float(np.prod(size + 6 * h)) / (RM.MAX_CELLS * 0.8)) ** (1 / 3))
    dim = tuple((np.ceil(size / v).astype(int) + 4).tolist())
    org = lo - v * np.array([1.3713, 1.2937, 1.4171])
    x, y = (_filled(k, org, v, dim) for k in (a, b))
    tick(0.35)
    ins = x | y if op == "add" else x & ~y if op == "cut" else x & y
    if not ins.any():
        raise ValueError("No queda nada: una tapa del todo a la otra" if op == "cut" else "Esas partes no se tocan")
    if op == "cut" and np.array_equal(ins, x):
        raise ValueError("No se tocan: mete una parte en la otra y vuelve a probar")
    sf = RM.Surface(p, t, h)
    u, w, tri = RM._tetra(ins)

    def place(i):
        return org + v * np.column_stack(np.unravel_index(i, dim))
    ids, back = np.unique(np.concatenate([u, w]), return_inverse=True)
    d = np.minimum(sf.at(place(ids), k=4)[2], 2 * v)[back.reshape(-1)]
    du, dw = d[:len(u)], d[len(u):]
    s = np.clip(du / np.maximum(du + dw, 1e-300), 0.03, 0.97)[:, None]
    tick(0.5)
    q, s = RM._no_dust(place(u) * (1 - s) + place(w) * s, tri)
    q, s = RM.even(q, s, sf, v, target)
    q, s = _crisp(q, s, ref, of, np.concatenate([seam(a, b), seam(b, a)]), h)
    return {"pos": q, "tri": s, **{k: x for k, x in RM.carried(sf, ref, q, s).items() if k in ("rest", "mask", "side")}}, ref, of


def _crisp(p, t, ref: dict, of: np.ndarray, lines: np.ndarray, h: float) -> tuple[np.ndarray, np.ndarray]:
    """El canto donde se encuentran las dos, vivo: con aristas justo por la línea del corte."""
    if not len(lines) or of.all() or not of.any():
        return p, t
    d = [RM.Surface(ref["pos"], ref["tri"][of == k], h).at(p, k=4)[2] for k in (0, 1)]
    f = d[1] - d[0]
    k = np.arange(8) / 7                                              # la línea, en puntos seguidos
    dots = (lines[:, :1] * (1 - k[None, :, None]) + lines[:, 1:] * k[None, :, None]).reshape(-1, 3)
    org = dots.mean(axis=0)
    ix = cv2.flann.Index((dots - org).astype(np.float32), {"algorithm": 1, "trees": 2})

    def near(x):
        return dots[ix.knnSearch((x - org).astype(np.float32), 1, params={"checks": 64})[0].reshape(-1)]
    m = {"pos": p, "rest": p, "mask": np.zeros(len(p)), "tri": t, "side": np.zeros(len(t), np.uint8)}
    # los que ya casi están en la línea se apartan un poco por su cara: así no quedan astillas al partir
    to = near(p)
    far = np.linalg.norm(p - to, axis=1)
    f = np.where(np.abs(f) < 1e-9 * h, 1e-9 * h, f)
    f = np.where((far < 0.15 * h) & (np.abs(f) < 0.15 * h), np.sign(f) * 0.15 * h, f)
    q, _side = _along(m, f)
    x, s, n = q["pos"], q["tri"], len(p)
    if len(x) > n:
        to = near(x[n:])
        ok = np.linalg.norm(to - x[n:], axis=1) < 1.2 * h
        x[n:] = np.where(ok[:, None], to, x[n:])
        x = _loose(x, s, n, ref, of, d, h)
    if len(M.self_cuts(x, s)):
        x = RM._uncross(x, s, 6)
    return x, s


def _loose(x, s, n: int, ref: dict, of: np.ndarray, d: list, h: float) -> np.ndarray:
    """Con el canto quieto, los de al lado se reparten cada uno por su cara: sin mellas ni triángulos aplastados."""
    e = M.edges(s)
    by = np.zeros(len(x), bool)
    by[n:] = True
    for _ in range(2):
        by[e[by[e].any(axis=1)].reshape(-1)] = True
    move = by.copy()
    move[n:] = False
    ids = np.nonzero(move)[0]
    own = d[1][ids] < d[0][ids]
    sf = [RM.Surface(ref["pos"], ref["tri"][of == k], h) for k in (0, 1)]
    deg = np.maximum(np.bincount(e.reshape(-1), minlength=len(x)), 1)[:, None]
    for _ in range(4):
        mean = np.stack([np.bincount(e[:, 0], x[e[:, 1], j], len(x)) + np.bincount(e[:, 1], x[e[:, 0], j], len(x)) for j in range(3)], axis=1) / deg
        new = x.copy()
        new[ids] = mean[ids]
        for k in (0, 1):
            i = ids[own == bool(k)]
            if len(i):
                g, bar, _d = sf[k].at(new[i], k=4)
                bar = np.clip(bar, 0, 1)
                new[i] = sf[k].take(sf[k].p, g, bar / bar.sum(axis=1, keepdims=True))
        old, now = M.face_normals(x, s), M.face_normals(new, s)
        bad = np.sum(old * now, axis=1) < 0
        new[np.unique(s[bad])] = x[np.unique(s[bad])]
        x = new
    return x


def _out(a: dict, b: dict) -> np.ndarray:
    """Los triángulos de `a` que quedan del todo fuera de `b`."""
    return ~RM.buried(b["pos"], b["tri"], a["pos"])[a["tri"]].any(axis=1)


def _filled(m: dict, org, v: float, dim) -> np.ndarray:
    """De cada punto de la rejilla, si está dentro de `m`; lo de `m` que se sale de la rejilla también cuenta."""
    lo, hi = m["pos"].min(axis=0), m["pos"].max(axis=0)
    a = np.minimum(np.floor((lo - org) / v).astype(int) - 1, 0)
    b = np.maximum(np.ceil((hi - org) / v).astype(int) + 2, dim)
    big = tuple((b - a).tolist())
    if np.prod(big, dtype=float) > 6 * RM.MAX_CELLS:
        raise ValueError("Una parte es enorme al lado de la otra: acércalas de tamaño")
    f = RM._inside(m["pos"], m["tri"], org + a * v, v, big, True)
    return f[tuple(slice(-i, -i + n) for i, n in zip(a, dim))]


def _look(model, pid: str) -> tuple:
    p = D.get(model.doc, pid)
    return p["color"], SK.seen(model, pid) is not None or bool(model.paint(pid)[0])


def _made(model, a: str, b: str, op: str, exact: bool, wear: str) -> dict:
    """La malla de `op`, con su piel si hace falta. `wear` = «cut»: la cara del corte lleva el color de `a`, no el de la otra."""
    ma, mb = model.mesh(a), model.mesh(b)
    (ca, wa), (cb, wb) = _look(model, a), _look(model, b)
    if exact:
        for m, i in ((ma, a), (mb, b)):
            if why := EX.why(m):
                raise ValueError(f"«{D.get(model.doc, i)['name']}» {why}. Quita «Aristas exactas» para hacerlo con triángulos parejos")
        tick(0.2)
        m, *src = EX.merge(ma, mb, op)
        tick(0.6)
    else:
        m, *src = merge(ma, mb, op)
    if wear == "cut" and wa or wear != "cut" and (wa or wb or ca != cb):
        m["skin"] = _dyed(model, (a, b), m, *src, wear, (wa, wb or ca != cb), exact)
    return m


def combine(model, a: str, b: str, op: str, keep: bool = False, exact: bool | None = None) -> bool:
    """`a` pasa a ser las dos juntas, ella menos la otra o lo común; con «split», ella menos la otra, y el trozo que falta en una parte nueva
    que encaja. `keep`: la otra se queda como estaba. `exact`: con sus aristas justas; None = si se puede. ¿Ha dejado de salir de su dibujo?"""
    if a == b:
        raise ValueError("Elige dos partes distintas")
    pa, pb = D.get(model.doc, a), D.get(model.doc, b)
    exact = EX.available() if exact is None else exact and EX.available()
    m = _made(model, a, b, "cut" if op == "split" else op, exact, "cut" if op == "split" else op)
    bit = _made(model, a, b, "common", exact, "cut") if op == "split" else None
    baked = not pa["own"]
    on = {p["id"]: p["on"] for p in model.doc["parts"]}
    pa["tex"], pa["box"], pa["paint"], pa["mirror"] = None, None, "color", None
    model.set_mesh(a, m, {"kind": "model"})
    pa["rings"] = D._frame(np.vstack([m["pos"], m["pos"].min(axis=0) + 0.01]))
    if bit is not None:
        _beside(model, pa, bit, "trozo")
    if not keep:
        for q in model.doc["parts"]:
            if on.get(q["id"]) == b and q["id"] != a:                     # lo que iba encima de ella, ahora va en la nueva
                q["on"] = a
        model.remove(b)
    return baked


def _dyed(model, ids: tuple, m: dict, ref, of: np.ndarray, op: str, paint: tuple, exact: bool = False) -> SK.Skin:
    """La piel de la nueva con los colores que tenía cada una. Con `exact` se sabe de qué triángulo sale cada uno: `ref` = de cuál, `of` = cuál."""
    k = SK.density(RM.surface_area(m["pos"], m["tri"]))
    out = SK.Skin(*SK.lay(m["pos"], m["tri"], k))
    parts = [model.mesh(i) for i in ids]
    if exact:
        src = ref
    else:
        sf = [RM.Surface(x["pos"], x["tri"], _edge(x) * 1.5) for x in parts]
        whole = RM.Surface(ref["pos"], ref["tri"], _edge(m) * 1.5)
        n = M.face_normals(m["pos"], m["tri"])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
        src = of[whole.at(m["pos"][m["tri"]].mean(axis=1), n)[0]]
    flat = out.px.reshape(-1, 4)
    for j, x in enumerate(parts):
        if not paint[j] or op == "cut" and j:
            continue
        faces = np.nonzero(src == j)[0]
        for i in range(0, len(faces), 20_000):
            tick(0.9)
            f, to, b = out.of(faces[i:i + 20_000])
            if not len(f):
                continue
            at = np.einsum("ij,ijk->ik", b, m["pos"][m["tri"][f]])
            g, bar, _d = (of[f], _bary(at, x["pos"][x["tri"][of[f]]]), 0) if exact else sf[j].at(at, n[f], k=3)
            bar = np.clip(bar, 0, 1)
            flat[to] = np.column_stack([255 * SK.rgb_at(model, ids[j], g, bar / bar.sum(axis=1, keepdims=True)), np.full(len(to), 255.0)]).round().clip(0, 255)
    return out


# ------------------------------------------------------------------ en la figura
def apart(model, pid: str, thick: float | None = None) -> str:
    """La zona tapada de esa parte, en una parte nueva justo delante: el trozo o, con `thick`, una pieza de ese grosor. Devuelve su id."""
    p = D.get(model.doc, pid)
    m = PL.with_uv(model, p, model.mesh(pid))
    if thick is None:
        a, b = split(m)
        own = None
        if (p["own"] or {}).get("curves"):
            own = {"kind": "model"}
        model.set_mesh(pid, b, own)
    else:
        a = peel(m, thick)
    return _beside(model, p, a, "zona" if thick is None else "encima", thick is not None)


def _beside(model, p: dict, m: dict, what: str, bare: bool = False) -> str:
    """Esa malla, en una parte nueva justo delante de `p` y como ella. `bare`: sin su dibujo encima. Devuelve su id."""
    import copy
    q = copy.deepcopy(p)
    names, base = {x["name"] for x in model.doc["parts"]}, f"{p['name']} · {what}"
    name, n = base, 1
    while name in names:
        n += 1
        name = f"{base} {n}"
    q.update(id=D.new_id(), name=name[:200], own={"kind": "model"}, mirror=None, link=None, seat="plane", on=None)
    if bare:
        q.update(tex=None, box=None, paint="color")
    q["rings"] = D._frame(np.vstack([m["pos"], m["pos"].min(axis=0) + 0.01]))
    model.doc["parts"].insert(model.doc["parts"].index(p) + 1, q)
    model.set_mesh(q["id"], m, q["own"])
    return q["id"]
