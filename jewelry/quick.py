"""El anillo dibujado al momento (sin Qt ni OCCT): las mismas medidas que la receta (`rings.build`), pieza a pieza y sin unirlas.

El motor tarda segundos en hacer el sólido; esto, milésimas. Es **para mirar mientras se elige**: el peso, los archivos y si la pieza sale o no los dice siempre
el sólido de verdad (`make.Job`). Cada trozo sabe qué es (`PARTS`; los de un grupo de gemas, «prongs@g1»), y `kinds` lo dice también de la malla del motor: así se colorea lo que tiene un aviso.
"""
from __future__ import annotations

import math

import numpy as np

from . import gems as G
from . import hand as HD
from . import heads as H
from . import rings as R

PARTS = ("band", "prongs", "rails", "bezel", "beads")
CREASE = math.cos(math.radians(38))


def _arc(cx: float, cy: float, r: float, a: float, b: float, n: int) -> list[tuple[float, float]]:
    return [(cx + r * math.cos(t), cy + r * math.sin(t)) for t in np.linspace(a, b, n)]


def _lathe(profile, turns: int = 128, open_: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Gira un perfil cerrado [(a lo largo del eje, distancia al eje)] alrededor de X. (puntos, triángulos, normales hacia fuera). `open_` = sin la cara que lo cierra."""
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
    if open_:                                                 # la que va del último punto al primero
        gone = np.flatnonzero((np.abs(p - np.array(profile[-1], float)).sum(axis=1) < 1e-9) & (np.abs(q - np.array(profile[0], float)).sum(axis=1) < 1e-9)
                              | (np.abs(q - np.array(profile[-1], float)).sum(axis=1) < 1e-9) & (np.abs(p - np.array(profile[0], float)).sum(axis=1) < 1e-9))
        keep = np.setdiff1d(np.arange(len(p)), gone).repeat(2) * 2 + np.tile([0, 1], len(p) - len(gone))
        flat, side = flat[keep], side[keep]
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


def _band(v: dict, kind: str, rows: list | None = None) -> tuple:
    """El aro. `rows` = las hileras que lleva, [(ángulos, sus medidas)]: donde va una gema se abre su hueco."""
    w, lo, hi = v["aro_ancho"] / 2, v["aro_dentro"], v["aro_fuera"]

    def bow(c, r, z, down=False):                                         # el lomo, de un canto al otro
        a = math.atan2(z - c, w)
        return _arc(0, c, r, a, math.pi - a if not down else -math.pi - a, 24)
    if kind == "flat":
        prof, out = [(-w, lo), (w, lo)], [(w, hi), (-w, hi)]
    elif kind == "half_round":
        prof, out = [(-w, lo), (w, lo)], bow(hi - v["curva"], v["curva"], lo + v["canto"])
    else:
        prof, out = bow(lo + v["curva"], v["curva"], lo + v["lomo"], True)[::-1], bow(hi - v["curva"], v["curva"], hi - v["lomo"])
    if not rows:
        return _to(ALONG_Y, _lathe(prof + out if kind != "comfort" else out + prof, 180))
    flat = kind == "flat"
    c = 0.0 if flat else hi - v["curva"]

    def top(y):                                                           # el alto del lomo a esa distancia del centro
        return np.full_like(y, hi) if flat else c + np.sqrt(np.maximum(v["curva"] ** 2 - y * y, 0))

    def skin(angle, y) -> tuple[np.ndarray, np.ndarray]:
        h, a = top(y), np.radians(angle)
        n = np.stack([np.zeros_like(y), np.ones_like(y)] if flat else [y / v["curva"], (h - c) / v["curva"]], axis=-1)
        return np.stack([h * np.sin(a), y, h * np.cos(a)], axis=-1), np.stack([n[..., 1] * np.sin(a), n[..., 0], n[..., 1] * np.cos(a)], axis=-1)

    def sheet(pos, nrm) -> tuple:                                         # una malla de filas y columnas, mirando hacia donde dicen sus normales
        m, k = pos.shape[:2]
        i = (np.arange(m - 1)[:, None] * k + np.arange(k - 1)).reshape(-1)
        tri = np.concatenate([np.stack([i, i + 1, i + k + 1], axis=1), np.stack([i, i + k + 1, i + k], axis=1)])
        p, q = pos.reshape(-1, 3), nrm.reshape(-1, 3)
        f = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
        if np.einsum("ij,ij->i", f, q[tri].sum(axis=1)).sum() < 0:
            tri = tri[:, ::-1]
        return p, tri, q
    bits = [_to(ALONG_Y, _lathe([out[-1], *prof, out[0]] if kind != "comfort" else [out[-1], *prof, out[0]], 180, open_=True))]
    free, ys = [], np.array([p[0] for p in out]) if not flat else np.linspace(-w, w, 9)
    for angles, r in rows:
        free += [((a - r["paso"] / 2) % 360, r["paso"]) for a in angles]
    free.sort()
    for i, (a, long) in enumerate(free):                                  # entre una gema y la siguiente, el aro sigue liso
        end = a + long
        gap = (free[(i + 1) % len(free)][0] - end) % 360 if len(free) > 1 else 360 - long
        if 1e-6 < gap < 360 - 1e-6:
            t = np.linspace(end, end + gap, max(2, math.ceil(gap / 2) + 1))
            bits.append(sheet(*skin(*np.meshgrid(t, ys, indexing="ij"))))
    t = np.linspace(0, 2 * math.pi, 49)
    for angles, r in rows:
        rad, half = min(r["piedra"] / 2, 0.97 * w), math.radians(r["paso"] / 2)
        x, y = rad * np.cos(t), rad * np.sin(t)
        k = 1 / np.maximum(np.abs(np.cos(t)), np.abs(np.sin(t)))
        u0, u1, y1 = np.degrees(np.arctan2(x, top(y))), np.degrees(half) * np.cos(t) * k, w * np.sin(t) * k
        for a in angles:
            f = np.linspace(0, 1, 6)[:, None]
            bits.append(sheet(*skin(a + u0 + f * (u1 - u0), y + f * (y1 - y))))
            rim = np.stack([x, y, np.sqrt(np.maximum(top(y) ** 2 - x * x, 0))], axis=1)
            low = np.stack([x, y, np.full(49, min(r["alto"] - r["filetin"] / 2, rim[:, 2].min() - 0.02))], axis=1)
            tip = np.array([[0, 0, low[0, 2] - r["culata"]]]) + 0.02 * np.stack([np.cos(t), np.sin(t), 0 * t], axis=1)
            m, inn = G.turn(a), np.stack([-np.cos(t), -np.sin(t), 0 * t], axis=1)
            up = inn * 0.75 + [0, 0, 0.66]
            bits += [sheet(np.stack([rim, low]) @ m, np.stack([inn, inn]) @ m), sheet(np.stack([low, tip]) @ m, np.stack([up, up]) @ m)]
    return _join(bits)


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


def _rail_at(v: dict) -> list[tuple[float, float]]:
    """(radio, alto) de los aros de galería."""
    out = [(v["pie_x"], v["base"])]
    if v["alto"] - v["base"] > 2.2 * v["garra"] + v["filetin"]:
        z = v["base"] + 0.55 * (v["alto"] - v["base"])
        out.append((v["codo_x"] - (v["codo_z"] - z) / math.tan(math.radians(v["inclina"])), z))
    return out


def _rails(v: dict) -> list:
    r = v["galeria"] / 2 + v["pulido"]
    return [_to(ALONG_Z, _lathe(_arc(z, x, r, 0, 2 * math.pi, 17)[:-1], 72)) for x, z in _rail_at(v)]


def _beads(ring: dict, g: dict, r: dict, cast: dict | None) -> list[tuple[float, float]]:
    """[(ángulo, y)] de los granos de una hilera."""
    at = G.spread(ring, g, r)
    runs = [at] if G.many(ring, g) == g["count"] else [at[:len(at) // 2], at[len(at) // 2:]]
    return [(a, s * r["lado"]) for run in runs for a in [run[0] - r["paso"] / 2, *(x + r["paso"] / 2 for x in run)] for s in (1, -1)]


def _bead(r: dict, cast: dict | None) -> tuple[float, float, float]:
    """(de, a, radio) de un grano, a lo largo del eje de su gema."""
    return r["alto"] - r["grano"], r["alto"] + r["filetin"] / 2 + 0.5 * r["grano"] + (r["de_mas"] if cast else 0), r["grano"] + r["pulido"]


def _head(v: dict, kind: str, cast: dict | None) -> dict:
    """Un engaste de pie sobre su eje."""
    if kind == "bezel":
        return {"bezel": _bezel(v, cast)}
    pts, rad = _axes(v, cast)
    rods = [_rod(a, b, rad if i == 0 else 0.95 * rad) for i, (a, b) in enumerate(zip(pts, pts[1:]))]
    return {"prongs": _join(_around(_join(rods), int(v["garras"]), v["giro"])), "rails": _join(_rails(v))}


def _rows(r: dict, v: dict) -> list[tuple[dict, list[float], dict]]:
    pre = G.prefixes(r)
    return [(g, G.spread(r, g, x), x) for g in r["groups"] if g["kind"] == "row" for x in [H.Names({}, pre[g["id"]]).local(v)]]


def mesh(ring: dict, cast: dict | None = None) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """{trozo: (puntos, triángulos, normales)} en mm, en los ejes del anillo."""
    r = R.clean(ring)
    v = R.values(r, cast)
    rows = _rows(r, v)
    out = {"band": _band(v, r["band"]["type"], [(a, x) for _g, a, x in rows])}
    if r["stone"]:
        out.update(_head(v, r["setting"]["type"], cast))
    pre = G.prefixes(r)
    for g in r["groups"]:
        x = H.Names({}, pre[g["id"]]).local(v)
        if g["kind"] == "sides":
            for k, m in _head(x, g["setting"]["type"], cast).items():
                out[f"{k}@{g['id']}"] = _join([_to(G.turn(a), m) for a in G.spread(r, g, x)])
        else:
            lo, hi, rad = _bead(x, cast)
            one = _rod((0, lo), (0, hi), rad)
            out[f"beads@{g['id']}"] = _join([_to(G.turn(a), one, np.array([0, y, 0]) @ G.turn(a)) for a, y in _beads(r, g, x, cast)])
    for k in [k for k in out if k != "band"]:                             # donde va el dedo no hay metal: lo que asoma se esconde dentro del aro
        pos = out[k][0]
        d = np.hypot(pos[:, 0], pos[:, 2])
        bad = (d < v["aro_dentro"] + 0.02) & (np.abs(pos[:, 1]) < v["aro_ancho"] / 2)
        k2 = (v["aro_dentro"] + 0.05) / np.maximum(d[bad], 1e-9)
        pos[bad, 0] *= k2
        pos[bad, 2] *= k2
    return out


def names(ring: dict) -> list[str]:
    """Los trozos que puede tener esa joya, en el orden de `kinds`."""
    r = R.clean(ring)
    return [*PARTS[:4], *(f"{k}@{g['id']}" for g in r["groups"] for k in (PARTS[1:4] if g["kind"] == "sides" else PARTS[4:]))]


def kinds(ring: dict, cast: dict | None, pos: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Qué es cada triángulo de la malla del motor: índice en `names(ring)`."""
    r = R.clean(ring)
    v, every, n = R.values(r, cast), pos[tri].mean(axis=1), names(r)
    out = np.zeros(len(tri), np.int8)
    head = (np.hypot(every[:, 0], every[:, 2]) > v["aro_fuera"] + 2e-3) | (np.abs(every[:, 1]) > v["aro_ancho"] / 2 + 2e-3)
    items = G.placed(r, v)
    if not items:
        return out
    ang = np.degrees(np.arctan2(every[:, 0], every[:, 2]))                # cada triángulo, de la gema que tiene más cerca
    near = np.argmin([np.abs((ang - p["angle"] + 180) % 360 - 180) * v["aro_fuera"] - 40 * H.reach(p["stone"], p["setting"]) for p in items], axis=0)
    for i, p in enumerate(items):
        mine, tail, x = head & (near == i), "@" + p["id"] if p["id"] else "", p["v"]
        kind = p["setting"]["type"]
        if kind != "prongs":
            out[mine] = n.index({"bezel": "bezel", "beads": "beads"}[kind] + tail)
            continue
        out[mine], c = n.index("rails" + tail), every @ G.turn(p["angle"]).T
        pts, rad = _axes(x, cast)
        for k in range(int(x["garras"])):
            a = 2 * math.pi * k / x["garras"] + math.radians(x["giro"])
            u = np.array([math.cos(a), math.sin(a), 0.0])
            for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
                p0, p1 = u * x0 + [0, 0, z0], u * x1 + [0, 0, z1]
                d = p1 - p0
                s = np.clip((c - p0) @ d / (d @ d), 0, 1)
                out[mine & (np.linalg.norm(c - p0 - s[:, None] * d, axis=1) < rad * 1.04 + 0.01)] = n.index("prongs" + tail)
    return out


def _soften(corner: np.ndarray, f: np.ndarray, area: np.ndarray, tri: np.ndarray, n: int) -> None:
    """En los puntos de un canto, cada esquina solo se alisa con las caras que miran como ella: si no, el brillo sale con dientes."""
    sharp = np.zeros(n, bool)
    sharp[tri[np.einsum("ijk,ik->ij", corner, f) < 0.97]] = True
    c = np.nonzero(sharp[tri.reshape(-1)])[0]                    # las esquinas (cara*3 + lado) de esos puntos, juntas por punto
    if not len(c):
        return
    c = c[np.argsort(tri.reshape(-1)[c], kind="stable")]
    at = tri.reshape(-1)[c]
    first = np.nonzero(np.r_[True, at[1:] != at[:-1]])[0]
    many = np.diff(np.r_[first, len(c)])
    out = np.zeros((len(c), 3))
    start, size = np.repeat(first, many), np.repeat(many, many)
    for k in range(int(many.max())):                           # la k-ésima cara de su punto
        i = np.nonzero(size > k)[0]
        a, b = c[i] // 3, c[start[i] + k] // 3
        w = np.where(np.einsum("ij,ij->i", f[a], f[b]) > CREASE, area[b], 0)
        out[i] += f[b] * w[:, None]
    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-300)
    corner.reshape(-1, 3)[c] = out


def shade(pos: np.ndarray, tri: np.ndarray, kind: np.ndarray, names_: list | tuple = PARTS) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """La malla del motor como la de `mesh`: por trozos, lisa donde lo es y viva en los cantos."""
    f = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    vn = np.zeros_like(pos)
    for j in range(3):
        for c in range(3):
            vn[:, c] += np.bincount(tri[:, j], f[:, c], len(pos))
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-300)
    area = np.linalg.norm(f, axis=1)
    f = f / np.maximum(area[:, None], 1e-300)
    corner = vn[tri]
    _soften(corner, f, area, tri, len(pos))
    out = {}
    for i, k in enumerate(names_):
        on = kind == i
        if on.any():
            out[k] = (pos[tri[on]].reshape(-1, 3), np.arange(3 * int(on.sum())).reshape(-1, 3), corner[on].reshape(-1, 3))
    return out


def spots(ring: dict) -> dict[str, tuple[float, float, float]]:
    """Dónde enseñar cada aviso (`checks`), en los ejes del anillo."""
    r = R.clean(ring)
    v = R.values(r)
    a = math.radians(12)
    out = {"band": (v["aro_fuera"] * math.cos(a), 0.0, v["aro_fuera"] * math.sin(a))}
    if r["groups"]:
        side = min(v["aro_ancho"] / 2, 1.0)
        put = lambda deg, z, y=0.0: tuple(np.array([0.0, y, z]) @ G.turn(deg))  # noqa: E731
        for x in G.gaps(r, v):
            out[pair("touch", x)] = put(x["angle"], v["aro_fuera"] + (0.1 if x["a"] == x["b"] else 1.2), -side)
    rows, mine = HD.lines(r), HD.ours(r) if r.get("extra") else []
    for k, items in rows.items():
        g = min(items, key=lambda g: g["under"] if g["under"] is not None else math.inf)
        for code in ("culet", "under", "between"):
            out[f"{code}@{k}"] = tuple(g["o"])
        for j, other in [*rows.items(), *((m["id"], [x for x in mine if x["id"] == m["id"]]) for m in mine)]:
            near = [(HD.apart(a, b), a["o"], b["o"]) for a in items for b in other if a is not b]
            if near:
                _d, a, b = min(near)
                out[f"touch@{j}+{k}"] = tuple((x + y) / 2 for x, y in zip(a, b))
                if j == k:
                    out[f"between@{k}"] = out[f"touch@{k}+{k}"]
    done = set()
    for p in reversed(G.placed(r, v)):                                    # de un grupo, la primera del lado derecho
        if p["id"] in done and p["angle"] <= 0:
            continue
        done.add(p["id"])
        m, tail = G.turn(p["angle"]), "@" + p["id"] if p["id"] else ""
        out.update({k + tail: tuple(np.array(q) @ m) for k, q in _head_spots(p["v"], p["setting"]).items()})
    return out


def pair(code: str, x: dict) -> str:
    """El nombre de un aviso entre dos grupos («touch@g1+g2»; la central, sin nombre)."""
    return f"{code}@{x['a']}+{x['b']}"


def _head_spots(v: dict, st: dict) -> dict:
    out = {"culet": (0.0, 0.0, v["alto"] - v["filetin"] / 2 - v["culata"])}
    if st["type"] == "beads":
        top = (0.0, 0.0, v["alto"] + v["corona"])
        return {**out, "culet": top, "rim": (0.0, -v["piedra"] / 2, v["alto"]), "between": top, "under": top}
    out["air"] = out["culet"]
    if st["type"] == "bezel":
        return {**out, "wall": (0.0, -(v["piedra"] / 2 + v["pared"]), (v["base"] + v["borde"]) / 2)}
    pts, _r = _axes(v, None)
    n = int(v["garras"])
    front = min((2 * math.pi * k / n + math.radians(v["giro"]) for k in range(n)), key=lambda t: math.sin(t) + 0.2 * math.cos(t))
    at = lambda x, z: (x * math.cos(front), x * math.sin(front), z)  # noqa: E731
    (x0, z0), (x1, z1) = pts[:2]
    out["prong"], out["seat"], out["cover"] = at((x0 + x1) / 2, (z0 + z1) / 2), at(x1, z1), at(*pts[-1])
    side = front + math.pi / n
    out["gap"] = (x0 * math.cos(side), x0 * math.sin(side), z0)
    return out
