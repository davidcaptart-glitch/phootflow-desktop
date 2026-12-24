"""El anillo dibujado al momento (sin Qt ni OCCT): las mismas medidas que la receta (`rings.build`), pieza a pieza y sin unirlas.

El motor tarda segundos en hacer el sólido; esto, milésimas. Es **para mirar mientras se elige**: el peso, los archivos y si la pieza sale o no los dice siempre
el sólido de verdad (`make.Job`). Cada trozo sabe qué es (`PARTS`), y `kinds` lo dice también de la malla del motor: así se colorea lo que tiene un aviso.
"""
from __future__ import annotations

import math

import numpy as np

from forms import doc as D

from . import rings as R

PARTS = ("band", "prongs", "rails", "bezel")
CREASE = math.cos(math.radians(38))


def _arc(cx: float, cy: float, r: float, a: float, b: float, n: int) -> list[tuple[float, float]]:
    return [(cx + r * math.cos(t), cy + r * math.sin(t)) for t in np.linspace(a, b, n)]


def _lathe(profile, turns: int = 128) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Gira un perfil cerrado [(a lo largo del eje, distancia al eje)] alrededor de X. (puntos, triángulos, normales hacia fuera)."""
    p = np.array(profile, float)
    p = p[np.linalg.norm(p - np.roll(p, 1, axis=0), axis=1) > 1e-9]
    q = np.roll(p, -1, axis=0)
    if float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum()) < 0:
        p = p[::-1]
        q = np.roll(p, -1, axis=0)
    d = q - p
    n = np.stack([d[:, 1], -d[:, 0]], axis=1) / np.linalg.norm(d, axis=1, keepdims=True)
    before, after = np.roll(n, 1, axis=0), np.roll(n, -1, axis=0)

    def soft(a, b):
        s = np.where(((a * b).sum(axis=1) > CREASE)[:, None], a + b, a)
        return s / np.linalg.norm(s, axis=1, keepdims=True)
    flat, side = np.stack([p, q], axis=1).reshape(-1, 2), np.stack([soft(n, before), soft(n, after)], axis=1).reshape(-1, 2)
    t = np.arange(turns + 1) * 2 * math.pi / turns
    c, s = np.cos(t)[:, None], np.sin(t)[:, None]
    ring = lambda v: np.stack([np.broadcast_to(v[:, 0], (turns + 1, len(v))), v[:, 1] * c, v[:, 1] * s], axis=2).reshape(-1, 3)  # noqa: E731
    m = len(flat)
    i = (np.arange(turns)[:, None] * m + np.arange(0, m, 2)).reshape(-1)
    tri = np.concatenate([np.stack([i, i + m, i + m + 1], axis=1), np.stack([i, i + m + 1, i + 1], axis=1)])
    pos, nrm = ring(flat), ring(side)
    a, b, e = (pos[tri[:, k]] for k in range(3))
    f = np.cross(b - a, e - a)
    tri = tri[np.linalg.norm(f, axis=1) > 1e-12]
    a, b, e = (pos[tri[:, k]] for k in range(3))
    if np.einsum("ij,ij->i", np.cross(b - a, e - a), nrm[tri[:, 0]] + nrm[tri[:, 1]] + nrm[tri[:, 2]]).sum() < 0:
        tri = tri[:, ::-1]
    return pos, tri, nrm


def _to(m: np.ndarray, x, at=(0.0, 0.0, 0.0)):
    """La misma pieza con otros ejes: `m` = sus tres ejes nuevos en filas."""
    pos, tri, nrm = x
    flip = np.linalg.det(m) < 0
    return pos @ m + np.asarray(at, float), tri[:, ::-1] if flip else tri, nrm @ m


ALONG_Y = np.array([[0, 1.0, 0], [0, 0, 1.0], [1.0, 0, 0]])                # el dedo
ALONG_Z = np.array([[0, 0, 1.0], [1.0, 0, 0], [0, 1.0, 0]])                # el eje de la piedra


def _rod(p0, p1, r: float) -> tuple:
    """Una varilla de puntas redondas en el plano XZ."""
    a, b = np.array([p0[0], 0, p0[1]], float), np.array([p1[0], 0, p1[1]], float)
    k = float(np.linalg.norm(b - a))
    d = (b - a) / max(k, 1e-12)
    prof = _arc(0, 0, r, math.pi, math.pi / 2, 7) + _arc(k, 0, r, math.pi / 2, 0, 7)
    y = np.array([0, 1.0, 0])
    return _to(np.stack([d, y, np.cross(d, y)]), _lathe(prof, 24), a)


def _join(xs) -> tuple:
    n, pos, tri, nrm = 0, [], [], []
    for p, t, m in xs:
        pos.append(p)
        tri.append(t + n)
        nrm.append(m)
        n += len(p)
    return np.concatenate(pos), np.concatenate(tri), np.concatenate(nrm)


def _around(x, count: int, turn: float) -> list:
    out = []
    for k in range(count):
        a = 2 * math.pi * k / count + math.radians(turn)
        out.append(_to(np.array([[math.cos(a), math.sin(a), 0], [-math.sin(a), math.cos(a), 0], [0, 0, 1.0]]), x))
    return out


def _band(v: dict, kind: str) -> tuple:
    w, lo, hi = v["aro_ancho"] / 2, v["aro_dentro"], v["aro_fuera"]

    def bow(c, r, z, down=False):                                         # el lomo, de un canto al otro
        a = math.atan2(z - c, w)
        return _arc(0, c, r, a, math.pi - a if not down else -math.pi - a, 24)
    if kind == "flat":
        prof = [(-w, lo), (w, lo), (w, hi), (-w, hi)]
    elif kind == "half_round":
        prof = [(-w, lo), (w, lo), *bow(hi - v["curva"], v["curva"], lo + v["canto"])]
    else:
        prof = [*bow(hi - v["curva"], v["curva"], hi - v["lomo"]), *bow(lo + v["curva"], v["curva"], lo + v["lomo"], True)[::-1]]
    return _to(ALONG_Y, _lathe(prof, 180))


def _tall(v: dict) -> tuple[float, float]:
    return v["alto"] - v["filetin"] / 2, v["alto"] + v["filetin"] / 2


def _bezel(v: dict, cast: dict | None) -> tuple:
    w, lip, (low, up) = v["piedra"] / 2, v["apoyo"], _tall(v)
    out, inner = w + v["pared"] + v["pulido"], w - lip
    prof = [(v["base"], inner), (v["base"], out), (v["borde"], out)]
    z1 = low - v["culata"] * lip / w
    if not cast:
        prof += [(v["borde"], inner), (up + lip * v["corona"] / ((v["piedra"] - v["tabla"]) / 2), inner), (up, w), (low, w)]
    elif cast["seat"] == "cut":
        prof += [(v["borde"], w), (low, w)]
    else:
        prof += [(v["borde"], inner)]
        z1 = v["base"]
    if z1 > v["base"] + 1e-6:
        prof.append((z1, inner))
    return _to(ALONG_Z, _lathe(prof, 96))


def _axes(v: dict, cast: dict | None) -> tuple[list, float]:
    """La garra que está sobre X: sus puntos, del pie a la punta, y su radio."""
    pts, a = [(v["pie_x"], v["base"]), (v["codo_x"], v["codo_z"])], math.radians(v["inclina"])
    if cast:
        k = v["punta"] + v["de_mas"]
        pts[1] = (v["codo_x"] + k * math.cos(a), v["codo_z"] + k * math.sin(a))
    elif v["punta"] > 0.1 * v["garra"]:
        half = (v["piedra"] - v["tabla"]) / 2
        pts.append((v["codo_x"] - v["punta"] * half / v["bisel"], v["codo_z"] + v["punta"] * v["corona"] / v["bisel"]))
    return pts, v["garra"] / 2 + v["pulido"]


def _rails(v: dict) -> list:
    r, out = v["galeria"] / 2 + v["pulido"], [(v["pie_x"], v["base"])]
    if v["alto"] - v["base"] > 2.2 * v["garra"] + v["filetin"]:
        z = v["base"] + 0.55 * (v["alto"] - v["base"])
        out.append((v["codo_x"] - (v["codo_z"] - z) / math.tan(math.radians(v["inclina"])), z))
    return [_to(ALONG_Z, _lathe(_arc(z, x, r, 0, 2 * math.pi, 17)[:-1], 72)) for x, z in out]


def mesh(ring: dict, cast: dict | None = None) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """{trozo: (puntos, triángulos, normales)} en mm, en los ejes del anillo."""
    r = R.clean(ring)
    v = D.values(R.build(r, cast=cast))
    out = {"band": _band(v, r["band"]["type"])}
    kind = r["setting"]["type"]
    if kind == "bezel":
        out["bezel"] = _bezel(v, cast)
    elif kind == "prongs":
        pts, rad = _axes(v, cast)
        rods = [_rod(a, b, rad if i == 0 else 0.95 * rad) for i, (a, b) in enumerate(zip(pts, pts[1:]))]
        out["prongs"] = _join(_around(_join(rods), int(v["garras"]), v["giro"]))
        out["rails"] = _join(_rails(v))
    for k in [k for k in out if k != "band"]:                             # donde va el dedo no hay metal: lo que asoma se esconde dentro del aro
        pos = out[k][0]
        d = np.hypot(pos[:, 0], pos[:, 2])
        bad = (d < v["aro_dentro"] + 0.02) & (pos[:, 2] > 0) & (np.abs(pos[:, 1]) < v["aro_ancho"] / 2)
        k2 = (v["aro_dentro"] + 0.05) / np.maximum(d[bad], 1e-9)
        pos[bad, 0] *= k2
        pos[bad, 2] *= k2
    return out


def kinds(ring: dict, cast: dict | None, pos: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Qué es cada triángulo de la malla del motor: índice en `PARTS`."""
    r = R.clean(ring)
    v, c = D.values(R.build(r, cast=cast)), pos[tri].mean(axis=1)
    out = np.zeros(len(tri), np.int8)
    head = (np.hypot(c[:, 0], c[:, 2]) > v["aro_fuera"] + 2e-3) | (np.abs(c[:, 1]) > v["aro_ancho"] / 2 + 2e-3)
    if r["setting"]["type"] == "bezel":
        out[head] = PARTS.index("bezel")
    elif r["setting"]["type"] == "prongs":
        out[head] = PARTS.index("rails")
        pts, rad = _axes(v, cast)
        for k in range(int(v["garras"])):
            a = 2 * math.pi * k / v["garras"] + math.radians(v["giro"])
            u = np.array([math.cos(a), math.sin(a), 0.0])
            for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
                p0, p1 = u * x0 + [0, 0, z0], u * x1 + [0, 0, z1]
                d = p1 - p0
                s = np.clip((c - p0) @ d / (d @ d), 0, 1)
                out[head & (np.linalg.norm(c - p0 - s[:, None] * d, axis=1) < rad * 1.04 + 0.01)] = PARTS.index("prongs")
    return out


def shade(pos: np.ndarray, tri: np.ndarray, kind: np.ndarray) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """La malla del motor como la de `mesh`: por trozos, lisa donde lo es y viva en los cantos."""
    f = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    vn = np.zeros_like(pos)
    for j in range(3):
        for c in range(3):
            vn[:, c] += np.bincount(tri[:, j], f[:, c], len(pos))
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-300)
    f = f / np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-300)
    corner = np.where((np.einsum("ijk,ik->ij", vn[tri], f) < CREASE)[:, :, None], f[:, None, :], vn[tri])
    out = {}
    for i, k in enumerate(PARTS):
        on = kind == i
        if on.any():
            out[k] = (pos[tri[on]].reshape(-1, 3), np.arange(3 * int(on.sum())).reshape(-1, 3), corner[on].reshape(-1, 3))
    return out


def spots(ring: dict) -> dict[str, tuple[float, float, float]]:
    """Dónde enseñar cada aviso (`checks`), en los ejes del anillo."""
    r = R.clean(ring)
    v = D.values(R.build(r))
    a = math.radians(12)
    out = {"band": (v["aro_fuera"] * math.cos(a), 0.0, v["aro_fuera"] * math.sin(a))}
    if not r["stone"]:
        return out
    out["culet"] = out["air"] = (0.0, 0.0, v["alto"] - v["filetin"] / 2 - v["culata"])
    if r["setting"]["type"] == "bezel":
        out["wall"] = (0.0, -(v["piedra"] / 2 + v["pared"]), (v["base"] + v["borde"]) / 2)
        return out
    pts, _r = _axes(v, None)
    n = int(v["garras"])
    front = min((2 * math.pi * k / n + math.radians(v["giro"]) for k in range(n)), key=lambda t: math.sin(t) + 0.2 * math.cos(t))
    at = lambda x, z: (x * math.cos(front), x * math.sin(front), z)  # noqa: E731
    (x0, z0), (x1, z1) = pts[:2]
    out["prong"], out["seat"], out["cover"] = at((x0 + x1) / 2, (z0 + z1) / 2), at(x1, z1), at(*pts[-1])
    side = front + math.pi / n
    out["gap"] = (x0 * math.cos(side), x0 * math.sin(side), z0)
    return out
