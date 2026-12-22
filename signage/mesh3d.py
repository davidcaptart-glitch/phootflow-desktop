"""SIGNAGE STUDIO · Vehículo en 3D (sin Qt salvo las texturas): la malla sale de la ficha, nunca al revés.

Mundo del visor (como FASHION: el frente mira a +Z): **X = izquierda del vehículo, Y = arriba, Z = hacia delante**,
en mm, origen en el suelo y entre ejes (el de la ficha). Así las cámaras de la ficha (`yaw` 90 = lado izquierdo) valen
tal cual en `render3d.Camera`.

- **Paramétricos** (`build`): el cuerpo es la intersección del perfil lateral con la anchura que dan el frontal, la
  trasera y la planta (techo) a cada altura y en cada punto del largo. Cada panel lateral se triangula en su cara y se
  levanta a su anchura; el resto de la piel (techo, frontal, trasera, bajos) se barre a lo ancho desde el contorno del
  perfil y cada triángulo va a la cara de su normal dominante y al panel de esa cara que lo contiene (§4 del
  documento: arte proyectado por cara, la esquina entre caras queda como costura). Ruedas y retrovisores son piezas
  aparte que nunca reciben arte.
- **Importados** (`from_model`): glTF/OBJ de `render3d.loaders`, nombres `panel:<id>`, `glass:<id>`,
  `obstacle:<id>`, `wheel:<id>`, `trim:<id>` (§7); lo demás es decoración sin rotular. glTF en metros con +X adelante,
  +Y arriba; la escala se comprueba contra la ficha (±1 %) y, si no cuadra, se dice.

Toda pieza lleva `uv` = mm de su cara (`proj`) y `face`. La vista 3D es **solo una vista**: nada de producción sale de
aquí.
"""
from __future__ import annotations

import math
import os

import numpy as np

from signage import parametric as P

FACES3D = ("left", "right", "front", "rear", "top")
TYRE_W = (180.0, 330.0)            # ancho de la rueda en la vista (no es una medida del vehículo)
MAX_EDGE = 220.0                   # mm: lado máximo de los triángulos de los laterales
STRIP_STEP = 90.0                  # mm: paso a lo largo del contorno del perfil
SCALE_TOL = 0.01                   # ±1 % contra la ficha (§7)
SMOOTH_DEG = 35.0                  # el contorno se suaviza en las esquinas de menos de este ángulo
EPS = 0.05                         # mm: a qué lado de una arista se mira la anchura (los escalones son exactos)


# ---------------------------------------------------------------------------------------------- caras ↔ mundo
def to_world(face: str, u, v, depth):
    """(u, v) de una cara y la profundidad hacia fuera de esa cara → (X, Y, Z) del mundo."""
    u, v, d = np.asarray(u, float), np.asarray(v, float), np.asarray(depth, float)
    if face == "left":
        return np.stack([d, v, -u], -1)
    if face == "right":
        return np.stack([-d, v, u], -1)
    if face == "front":
        return np.stack([u, v, d], -1)
    if face == "rear":
        return np.stack([-u, v, -d], -1)
    if face == "top":
        return np.stack([-u, d, v], -1)
    raise ValueError(face)


def to_face(face: str, P3) -> np.ndarray:
    """(X, Y, Z) del mundo → (u, v) en mm de la cara."""
    P3 = np.asarray(P3, float)
    X, Y, Z = P3[..., 0], P3[..., 1], P3[..., 2]
    if face == "left":
        return np.stack([-Z, Y], -1)
    if face == "right":
        return np.stack([Z, Y], -1)
    if face == "front":
        return np.stack([X, Y], -1)
    if face == "rear":
        return np.stack([-X, Y], -1)
    if face == "top":
        return np.stack([-X, Z], -1)
    raise ValueError(face)


def dominant_face(n) -> str:
    """Cara de una normal del mundo (la dominante; los bajos, None)."""
    x, y, z = (float(c) for c in n)
    a = max(abs(x), abs(y), abs(z))
    if a == abs(y):
        return "top" if y > 0 else None
    if a == abs(x):
        return "left" if x > 0 else "right"
    return "front" if z > 0 else "rear"


# ---------------------------------------------------------------------------------------------- 2D
def _clean(poly) -> list[tuple[float, float]]:
    out = []
    for x, y in poly:
        if not out or abs(out[-1][0] - x) > 1e-6 or abs(out[-1][1] - y) > 1e-6:
            out.append((float(x), float(y)))
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) < 1e-6 and abs(out[0][1] - out[-1][1]) < 1e-6:
        out.pop()
    return out


def triangulate(poly) -> list[tuple[int, int, int]]:
    """Recorte de orejas de un polígono simple; índices sobre `_clean(poly)` en sentido antihorario."""
    pts = _clean(poly)
    n = len(pts)
    if n < 3:
        return []
    idx = list(range(n))
    if P.area(pts) < 0:
        idx.reverse()

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        return cross(a, b, p) >= -1e-9 and cross(b, c, p) >= -1e-9 and cross(c, a, p) >= -1e-9

    tris, guard = [], 0
    while len(idx) > 3 and guard < 10 * n * n:
        guard += 1
        m = len(idx)
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            a, b, c = pts[i0], pts[i1], pts[i2]
            cr = cross(a, b, c)
            if cr <= 1e-9:
                if abs(cr) <= 1e-9:            # colineal: se quita el punto sin triángulo
                    idx.pop(k)
                    break
                continue
            if any(inside(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            break
        else:
            break
    if len(idx) == 3:
        a, b, c = (pts[i] for i in idx)
        if abs(cross(a, b, c)) > 1e-9:
            tris.append(tuple(idx))
    return tris


def _subdivide(a, b, c, maxlen):
    """Bisección del lado más largo hasta que ninguno pase de `maxlen` (no explota con triángulos muy finos)."""
    out, stack = [], [tuple(np.asarray(x, float) for x in (a, b, c))]
    while stack:
        a, b, c = stack.pop()
        la, lb, lc = np.linalg.norm(b - c), np.linalg.norm(c - a), np.linalg.norm(a - b)
        m = max(la, lb, lc)
        if m <= maxlen or len(out) > 20000:
            out.append((a, b, c))
        elif m == lc:
            mid = (a + b) / 2
            stack += [(a, mid, c), (mid, b, c)]
        elif m == la:
            mid = (b + c) / 2
            stack += [(a, b, mid), (a, mid, c)]
        else:
            mid = (c + a) / 2
            stack += [(a, b, mid), (mid, b, c)]
    return out


def points_in(poly, pts) -> np.ndarray:
    """`point_in` para muchos puntos a la vez (numpy)."""
    pts = np.asarray(pts, float)
    x, y = pts[:, 0], pts[:, 1]
    inside = np.zeros(len(pts), bool)
    for i in range(len(poly)):
        (x0, y0), (x1, y1) = poly[i - 1], poly[i]
        if y0 == y1:
            continue
        crosses = (y0 > y) != (y1 > y)
        xi = x0 + (x1 - x0) * (y - y0) / (y1 - y0)
        inside ^= crosses & (x < xi)
    return inside


def _cuts(poly, y: float) -> list[float]:
    """Cortes de la horizontal `y` con un contorno."""
    xs = []
    for i in range(len(poly)):
        (x0, y0), (x1, y1) = poly[i - 1], poly[i]
        if (y0 > y) != (y1 > y):
            xs.append(x0 + (x1 - x0) * (y - y0) / (y1 - y0))
    return xs


def _half_table(poly, lo: float, hi: float, step: float = 10.0):
    """Semiancho del contorno a cada altura; fuera de él, el del borde más cercano (sin rampas a cero que doblen las
    normales en el borde). Los vértices van por los dos lados, así un escalón es un escalón y no una rampa."""
    vy = np.array(sorted({float(y) for _, y in poly}))
    ys = np.unique(np.concatenate([np.arange(lo, hi + step, step), vy - EPS / 4, vy + EPS / 4]))
    hs = np.array([max((abs(x) for x in _cuts(poly, y)), default=0.0) for y in ys])
    ok = np.nonzero(hs > 1)[0]
    if len(ok):
        hs[:ok[0]] = hs[ok[0]]
        hs[ok[-1] + 1:] = hs[ok[-1]]
    return ys, hs


# ---------------------------------------------------------------------------------------------- paramétricos
class _Width:
    """Semiancho del cuerpo a la altura y y en la posición z (mm): frontal y trasera mezclados a lo largo, y la planta."""

    def __init__(self, v: dict, zmin: float, zmax: float, ymax: float):
        f, r, t = (v["faces"].get(k, {}).get("outline_mm") for k in ("front", "rear", "top"))
        W = float(v["dims_mm"].get("width") or 2000.0)
        self.yf, self.hf = _half_table(f, -10, ymax + 10) if f else (np.array([0, ymax]), np.array([W / 2] * 2))
        self.yr, self.hr = _half_table(r, -10, ymax + 10) if r else (self.yf, self.hf)
        if t:
            self.zt, self.ht = _half_table(t, zmin - 10, zmax + 10)
        else:
            self.zt, self.ht = np.array([zmin, zmax]), np.array([W / 2] * 2)
        self.zmin, self.zmax = zmin, zmax
        self.ybreaks = sorted({round(float(y), 3) for poly in (f, r) if poly for _, y in poly})
        self.zbreaks = sorted({round(float(z), 3) for _, z in (t or [])})
        L = zmax - zmin
        self.z0, self.z1 = zmin + 0.45 * L, zmax - 0.04 * L

    def __call__(self, y, z):
        y, z = np.asarray(y, float), np.asarray(z, float)
        hf = np.interp(y, self.yf, self.hf)
        hr = np.interp(y, self.yr, self.hr)
        hf = np.where(hf > 1, hf, hr)
        hr = np.where(hr > 1, hr, hf)
        t = np.clip((z - self.z0) / max(self.z1 - self.z0, 1.0), 0.0, 1.0)
        t = t * t * (3 - 2 * t)
        w = hr + (hf - hr) * t
        ht = np.interp(z, self.zt, self.ht)
        w = np.where(ht > 1, np.minimum(w, ht), w)
        return np.maximum(w, 40.0)

    def normal(self, y, z, sign: float, e: float = 0.5):
        dy = (self(y + e, z) - self(y - e, z)) / (2 * e)
        dz = (self(y, z + e) - self(y, z - e)) / (2 * e)
        n = np.stack([np.full_like(np.asarray(dy, float), sign), -sign * dy, -sign * dz], -1)
        return n / np.linalg.norm(n, axis=-1, keepdims=True)


class _Pieces:
    def __init__(self):
        self.p: dict[str, dict] = {}

    def add(self, pid, tris_pos, tris_nrm, tris_uv, face, shading, name=None, printable=False):
        if not len(tris_pos):
            return
        d = self.p.setdefault(pid, {"pos": [], "nrm": [], "uv": [], "face": face, "shading": shading,
                                    "name": name or pid, "printable": printable})
        d["pos"].append(np.asarray(tris_pos, float).reshape(-1, 3))
        d["nrm"].append(np.asarray(tris_nrm, float).reshape(-1, 3))
        d["uv"].append(np.asarray(tris_uv, float).reshape(-1, 2))

    def done(self) -> dict:
        out = {}
        for pid, d in self.p.items():
            pos = np.vstack(d["pos"])
            out[pid] = {"pos": pos, "nrm": np.vstack(d["nrm"]), "uv": np.vstack(d["uv"]),
                        "tri": np.arange(len(pos)).reshape(-1, 3), "face": d["face"], "shading": d["shading"],
                        "name": d["name"], "printable": d["printable"]}
        return out


def _cells(poly, width: "_Width", face: str) -> list:
    """El panel partido en celdas por las alturas y posiciones donde cambia la anchura (chaflanes del frontal, la
    trasera y la planta): dentro de cada celda la anchura varía de forma lineal y la piel queda lisa."""
    b = P.bbox(poly)
    ys = sorted({b[1], b[3], *[y for y in width.ybreaks if b[1] < y < b[3]]})
    zs = sorted({-x if face == "left" else x for x in width.zbreaks})
    us = sorted({b[0], b[2], *[(-z if face == "left" else z) for z in zs if b[0] < (-z if face == "left" else z) < b[2]]})
    if len(ys) == 2 and len(us) == 2:
        return [poly]
    out = []
    for y0, y1 in zip(ys, ys[1:]):
        for u0, u1 in zip(us, us[1:]):
            c = P.clip_rect(poly, u0, y0, u1, y1)
            if len(c) >= 3 and abs(P.area(c)) > 1.0:
                out.append(c)
    return out


def _towards(uv: np.ndarray, c: np.ndarray, d: float) -> np.ndarray:
    """Los puntos `uv` movidos `d` mm hacia `c` en cada eje (sin pasarse): el lado de la arista que toca a la celda."""
    return uv + np.clip(c - uv, -d, d)


def _side(v: dict, face: str, width: _Width, pcs: _Pieces) -> None:
    sign = 1.0 if face == "left" else -1.0
    for pid, pn in v["panels"].items():
        if pn["face"] != face:
            continue
        for cell in _cells(pn["poly_mm"], width, face):
            pts = _clean(cell)
            tris = [t for i0, i1, i2 in triangulate(pts) for t in _subdivide(pts[i0], pts[i1], pts[i2], MAX_EDGE)]
            if not tris:
                continue
            uv = np.array(tris, float)                   # (m, 3, 2)
            b = P.bbox(cell)
            c = np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])
            zs = -1.0 if face == "left" else 1.0
            q = _towards(uv, c, EPS)
            w = width(q[..., 1], q[..., 0] * zs)
            q = _towards(uv, c, 1.0)                     # la normal, de este lado de la arista
            pcs.add(pid, to_world(face, uv[..., 0], uv[..., 1], w), width.normal(q[..., 1], q[..., 0] * zs, sign), uv,
                    face, "paint", pn.get("name"), pn.get("printable", True))


def _steps(v: dict, width: _Width, pcs: _Pieces) -> None:
    """Las paredes de los escalones de anchura (cabina → caja, bajos de la caja), que ninguna cara dibuja."""
    prof = [(-u, w) for u, w in _clean(v["faces"]["left"]["outline_mm"])]       # (z, y)
    z0, y0, z1, y1 = P.bbox(prof)
    tp, tn = [], []

    def grid(lo, hi, breaks):
        g = sorted({lo, hi, *[b for b in breaks if lo < b < hi]})
        return [(a, b) for a, b in zip(g, g[1:]) if b - a > 1.0]

    def wall(p, a, b, along_y: bool):
        """Escalón en z = p (along_y) o en y = p, entre a y b del otro eje."""
        t = np.array([a + min(1.0, (b - a) / 4), b - min(1.0, (b - a) / 4)])
        mid = (a + b) / 2
        near = [(p - 1, mid), (p + 1, mid)] if along_y else [(mid, p - 1), (mid, p + 1)]
        if not points_in(prof, near).all():
            return
        lo, hi = ((width(t, np.full(2, p - EPS)), width(t, np.full(2, p + EPS))) if along_y
                  else (width(np.full(2, p - EPS), t), width(np.full(2, p + EPS), t)))
        if np.max(np.abs(hi - lo)) < 1.0:
            return
        s = 1.0 if np.mean(lo - hi) > 0 else -1.0                    # mira hacia el lado estrecho
        nrm = (0.0, 0.0, s) if along_y else (0.0, s, 0.0)
        for sx in (1.0, -1.0):
            q = [((sx * w, e, p) if along_y else (sx * w, p, e))
                 for w, e in ((lo[0], a), (hi[0], a), (hi[1], b), (lo[1], b))]
            for tri in ((0, 1, 2), (0, 2, 3)):
                tp.append([q[k] for k in tri])
                tn.append([nrm] * 3)

    pz, py = {round(z, 3) for z, _ in prof}, {round(y, 3) for _, y in prof}
    for z in width.zbreaks:
        for a, b in grid(y0, y1, {*width.ybreaks, *py}):
            wall(z, a, b, True)
    for y in width.ybreaks:
        for a, b in grid(z0, z1, {*width.zbreaks, *pz}):
            wall(y, a, b, False)
    if tp:
        pcs.add("body_steps", tp, tn, np.zeros((len(tp), 3, 2)), None, "paint", "Carrocería")


def _outline_zy(v: dict, width: _Width) -> list[tuple[float, float]]:
    """Perfil lateral en (z, y) del mundo, antihorario, con los tramos partidos a ≤ STRIP_STEP y donde cambia la
    anchura."""
    pts = [(-u, w) for u, w in _clean(v["faces"]["left"]["outline_mm"])]
    if P.area(pts) < 0:
        pts.reverse()
    out = []
    for i in range(len(pts)):
        a, b = np.array(pts[i]), np.array(pts[(i + 1) % len(pts)])
        n = max(1, int(math.ceil(np.linalg.norm(b - a) / STRIP_STEP)))
        ts = {k / n for k in range(n)}
        for axis, brk in ((0, width.zbreaks), (1, width.ybreaks)):
            d = b[axis] - a[axis]
            if abs(d) > 1e-6:
                ts |= {t for t in ((q - a[axis]) / d for q in brk) if 1e-6 < t < 1 - 1e-6}
        out += [tuple(a + (b - a) * t) for t in sorted(ts)]
    return out


def _skin(v: dict, width: _Width, pcs: _Pieces) -> None:
    """La piel barrida a lo ancho desde el contorno del perfil: techo, frontal, trasera y bajos."""
    pts = np.array(_outline_zy(v, width))
    prof = [tuple(q) for q in pts]
    n = len(pts)
    seg = np.roll(pts, -1, axis=0) - pts
    seg_n = np.stack([seg[:, 1], -seg[:, 0]], -1)          # hacia fuera en un contorno antihorario (z, y)
    seg_n /= np.maximum(np.linalg.norm(seg_n, axis=1, keepdims=True), 1e-9)
    # normal suavizada en cada vértice si la esquina es suave
    vert_n = []
    for i in range(n):
        a, b = seg_n[i - 1], seg_n[i]
        ang = math.degrees(math.acos(float(np.clip(np.dot(a, b), -1, 1))))
        vert_n.append(((a + b) / np.linalg.norm(a + b)) if ang < SMOOTH_DEG and np.linalg.norm(a + b) > 1e-6 else None)
    M = 10
    tri_p, tri_n, tri_face = [], [], []
    for i in range(n):
        j = (i + 1) % n
        (z0, y0), (z1, y1) = pts[i], pts[j]
        c = (pts[i] + pts[j]) / 2
        inn = seg_n[i] * EPS                             # hacia dentro del perfil: en una pared, su lado
        (qz0, qy0), (qz1, qy1) = _towards(pts[i], c, EPS) - inn, _towards(pts[j], c, EPS) - inn
        w0, w1 = float(width(qy0, qz0)), float(width(qy1, qz1))
        nz, ny = seg_n[i]
        n0 = vert_n[i] if vert_n[i] is not None else seg_n[i]
        n1 = vert_n[j] if vert_n[j] is not None else seg_n[i]
        face = dominant_face((0.0, ny, nz))
        hide = 0.0                                       # semiancho tapado por otra parte (caja tras la cabina)
        if face in ("front", "rear"):
            sg = 1.0 if face == "front" else -1.0
            ahead = [z for z in _cuts(prof, c[1]) if (z - c[0]) * sg > 1.0]
            if ahead:
                hide = float(width(c[1], np.linspace(min(ahead), max(ahead), 9)).max())
        ts = np.linspace(0, 1, M + 1)
        w = min(w0, w1)
        if 0 < hide < w - 1:                             # columnas justo en el borde de lo tapado
            ts = np.union1d(ts, [0.5 - hide / w / 2, 0.5 + hide / w / 2])
        xa, xb = -w0 + 2 * w0 * ts, -w1 + 2 * w1 * ts
        for k in range(len(ts) - 1):
            quad = [(xa[k], y0, z0), (xb[k], y1, z1), (xb[k + 1], y1, z1), (xa[k + 1], y0, z0)]
            nq = [(0.0, n0[1], n0[0]), (0.0, n1[1], n1[0]), (0.0, n1[1], n1[0]), (0.0, n0[1], n0[0])]
            for tri in ((0, 1, 2), (0, 2, 3)):
                tri_p.append([quad[q] for q in tri])
                tri_n.append([nq[q] for q in tri])
                tri_face.append("covered" if abs(sum(quad[q][0] for q in tri)) / 3 < hide else face)
    tri_p, tri_n = np.array(tri_p, float), np.array(tri_n, float)
    tri_face = np.array([f or "" for f in tri_face])
    under = tri_face == ""
    pcs.add("underbody", tri_p[under], tri_n[under], np.zeros((int(under.sum()), 3, 2)), None, "plastic", "Bajos")
    cov = tri_face == "covered"
    pcs.add("body_steps", tri_p[cov], tri_n[cov], np.zeros((int(cov.sum()), 3, 2)), None, "paint", "Carrocería")
    for face in ("top", "front", "rear", "left", "right"):
        sel = np.nonzero(tri_face == face)[0]
        if not len(sel):
            continue
        uv = to_face(face, tri_p[sel])
        cen = uv.mean(axis=1)
        owner = np.full(len(sel), "", dtype=object)
        for pid, pn in v["panels"].items():
            if pn["face"] != face:
                continue
            hit = (owner == "") & points_in(pn["poly_mm"], cen)
            owner[hit] = pid
        for pid in set(owner):
            k = owner == pid
            pn = v["panels"].get(pid) if pid else None
            pcs.add(pid or f"body_{face}", tri_p[sel][k], tri_n[sel][k], uv[k], face, "paint",
                    (pn or {}).get("name") or "Carrocería", bool(pn and pn.get("printable", True)))


def _cylinder(c, r, x0, x1, n=36):
    """Cilindro de eje X entre x0 y x1 con tapa en x1 (la de fuera). (pos, nrm) por triángulo."""
    ang = np.linspace(0, 2 * math.pi, n + 1)
    tp, tn = [], []
    cy, cz = c
    for a0, a1 in zip(ang[:-1], ang[1:]):
        p = [(x0, cy + r * math.sin(a0), cz + r * math.cos(a0)), (x1, cy + r * math.sin(a0), cz + r * math.cos(a0)),
             (x1, cy + r * math.sin(a1), cz + r * math.cos(a1)), (x0, cy + r * math.sin(a1), cz + r * math.cos(a1))]
        nn = [(0, math.sin(a0), math.cos(a0))] * 2 + [(0, math.sin(a1), math.cos(a1))] * 2
        for t in ((0, 1, 2), (0, 2, 3)):
            tp.append([p[k] for k in t])
            tn.append([nn[k] for k in t])
    return tp, tn


def _disc(c, r, x, sx, n=36):
    ang = np.linspace(0, 2 * math.pi, n + 1)
    cy, cz = c
    tp = [[(x, cy, cz), (x, cy + r * math.sin(a0), cz + r * math.cos(a0)), (x, cy + r * math.sin(a1), cz + r * math.cos(a1))]
          for a0, a1 in zip(ang[:-1], ang[1:])]
    return tp, [[(sx, 0, 0)] * 3 for _ in tp]


def _obstacles(v: dict, width: _Width, pcs: _Pieces) -> None:
    for z in v["zones"]:
        if z["kind"] != "obstacle" or z["face"] not in ("left", "right"):
            continue
        face, sign = z["face"], (1.0 if z["face"] == "left" else -1.0)
        poly = np.array(z["poly_mm"], float)
        if z.get("role") == "wheel":
            cu, cv = poly.mean(axis=0)
            r = float(np.max(np.linalg.norm(poly - (cu, cv), axis=1)))
            zc = -cu if face == "left" else cu
            outer = float(width(cv, zc)) - 25.0
            tw = float(np.clip(0.4 * r, *TYRE_W))
            x0, x1 = sign * (outer - tw), sign * outer
            tp, tn = _cylinder((cv, zc), r, min(x0, x1), max(x0, x1))
            dp, dn = _disc((cv, zc), r, x1, sign)
            pcs.add(z["id"], tp + dp, tn + dn, np.zeros((len(tp) + len(dp), 3, 2)), None, "rubber", z["name"])
            rp, rn = _disc((cv, zc), r * 0.6, x1 + sign * 4.0, sign)
            pcs.add(z["id"] + "_rim", rp, rn, np.zeros((len(rp), 3, 2)), None, "chrome", "Llanta")
        elif z.get("role") == "mirror":
            u0, v0 = poly.min(axis=0)
            u1, v1 = poly.max(axis=0)
            za, zb = sorted((-u0, -u1) if face == "left" else (u0, u1))
            base = float(width((v0 + v1) / 2, (za + zb) / 2))
            xa, xb = sign * base, sign * (base + 170.0)
            lo, hi = np.array([min(xa, xb), v0, za]), np.array([max(xa, xb), v1, zb])
            tp, tn = _box_tris(lo, hi)
            pcs.add(z["id"], tp, tn, np.zeros((len(tp), 3, 2)), None, "plastic", z["name"])


def _box_tris(lo, hi):
    c = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    faces = [((0, 1, 3, 2), (-1, 0, 0)), ((4, 6, 7, 5), (1, 0, 0)), ((0, 4, 5, 1), (0, -1, 0)),
             ((2, 3, 7, 6), (0, 1, 0)), ((0, 2, 6, 4), (0, 0, -1)), ((1, 5, 7, 3), (0, 0, 1))]
    tp, tn = [], []
    for q, nrm in faces:
        for t in ((0, 1, 2), (0, 2, 3)):
            tp.append([c[q[k]] for k in t])
            tn.append([nrm] * 3)
    return tp, tn


def build(v: dict) -> dict:
    """Malla 3D de un vehículo paramétrico (o de cualquier ficha con sus cinco caras)."""
    if not all(f in v.get("faces", {}) for f in ("left", "front", "top")):
        raise ValueError("La ficha no trae las caras que hacen falta para el 3D (lateral, frontal y techo).")
    zy = np.array([(-u, w) for u, w in v["faces"]["left"]["outline_mm"]], float)
    zmin, zmax = float(zy[:, 0].min()), float(zy[:, 0].max())
    ymax = float(zy[:, 1].max())
    width = _Width(v, zmin, zmax, ymax)
    pcs = _Pieces()
    _side(v, "left", width, pcs)
    if "right" in v["faces"]:
        _side(v, "right", width, pcs)
    _skin(v, width, pcs)
    _steps(v, width, pcs)
    _obstacles(v, width, pcs)
    pieces = pcs.done()
    allp = np.vstack([pc["pos"] for pc in pieces.values()])
    return {"pieces": pieces, "bbox": (allp.min(axis=0), allp.max(axis=0)), "floor_y": 0.0, "warnings": [],
            "source": "parametric"}


# ---------------------------------------------------------------------------------------------- importados
KIND_SHADING = {"panel": "paint", "glass": "glass", "wheel": "rubber", "obstacle": "plastic", "trim": "chrome"}


def from_model(v: dict, folder: str) -> dict:
    """Malla 3D desde el .glb/.obj de la ficha (`geometry`), con las piezas por la convención de nombres."""
    from render3d import loaders as RL
    path = os.path.join(folder, v.get("geometry") or "")
    if not v.get("geometry") or not os.path.isfile(path):
        raise ValueError("La ficha no trae su modelo 3D.")
    data = RL.load(path)
    warnings = list(data["skipped"])
    allp = np.vstack([n["pos"] for n in data["nodes"].values()]) if data["nodes"] else np.zeros((1, 3))
    ext = allp.max(axis=0) - allp.min(axis=0)
    L = float(v["dims_mm"].get("length") or 0)
    if path.lower().endswith(".glb"):
        scale = 1000.0
    else:                               # OBJ: la unidad no viene en el archivo; se elige la que cuadra con el largo
        scale = min((1.0, 10.0, 1000.0), key=lambda s: abs(ext[0] * s - L) if L else (0 if s == 1.0 else 1))
    pieces, warn_scale = {}, []
    for name, nd in data["nodes"].items():
        p = nd["pos"] * scale
        Pw = np.stack([-p[:, 2], p[:, 1], p[:, 0]], -1)        # glTF: X adelante, Z derecha → mundo: X izquierda
        kind, _, ident = name.partition(":")
        if not ident or kind not in KIND_SHADING:
            kind, ident = "decor", name
        nrm = (np.stack([-nd["nrm"][:, 2], nd["nrm"][:, 1], nd["nrm"][:, 0]], -1) if nd["nrm"] is not None
               else RL.vertex_normals(Pw, nd["tri"]))
        if kind in ("panel", "glass"):
            face = (v["panels"].get(ident) or {}).get("face") or dominant_face(nrm.mean(axis=0)) or "top"
            uv = to_face(face, Pw)
        else:
            face, uv = None, np.zeros((len(Pw), 2))
        pn = v["panels"].get(ident) or {}
        pieces[ident if ident not in pieces else name] = {
            "pos": Pw, "nrm": nrm, "uv": uv, "tri": nd["tri"], "face": face,
            "shading": KIND_SHADING.get(kind, "paint"), "name": pn.get("name") or ident,
            "printable": kind == "panel" and bool(pn.get("printable", True))}
    if not pieces:
        raise ValueError("El modelo no tiene mallas que se puedan cargar.")
    allw = np.vstack([pc["pos"] for pc in pieces.values()])
    lo, hi = allw.min(axis=0), allw.max(axis=0)
    got = {"length": hi[2] - lo[2], "width": hi[0] - lo[0], "height": hi[1] - lo[1]}
    for k, val in got.items():
        ref = v["dims_mm"].get(k)
        if ref and abs(val - ref) > SCALE_TOL * ref:
            warn_scale.append(f"{k}: modelo {val:.0f} mm, ficha {ref:.0f} mm")
    if warn_scale:
        warnings.append("La escala del modelo no coincide con la ficha (±1 %): " + "; ".join(warn_scale)
                        + ". No vale como medido.")
    return {"pieces": pieces, "bbox": (lo, hi), "floor_y": float(lo[1]), "warnings": warnings, "source": "model",
            "scale_ok": not warn_scale}


def vehicle_mesh(v: dict, folder: str | None = None) -> dict:
    """La malla de cualquier ficha: el modelo si lo trae; si no, construida desde sus caras."""
    if v.get("origin") != "parametric" and v.get("geometry") and folder:
        return from_model(v, folder)
    return build(v)


# ---------------------------------------------------------------------------------------------- texturas
MAT_LAMP = ("headlight", "taillight", "lamp", "light")
MAT_PLATE = ("plate",)


def _zone_channel(z: dict) -> int | None:
    """0 cristal, 1 faro/piloto, 2 plástico negro, 3 matrícula; None = nada (restringidas, obstáculos)."""
    if z["kind"] == "glass":
        return 0
    if z["kind"] != "no_print":
        return None
    zid = z["id"]
    if any(zid.startswith(k) for k in MAT_PLATE):
        return 3
    if any(zid.startswith(k) for k in MAT_LAMP):
        return 1
    if zid.startswith(("destination",)):
        return 1
    if zid.startswith(("door",)):           # contorno de puerta de autobús: no es un material distinto
        return None
    return 2


def material_mask(v: dict, face: str, px_per_mm: float = 0.25) -> tuple[np.ndarray, tuple]:
    """Máscara RGBA (uint8) de la cara: R cristal, G faros, B plástico negro, A matrícula; y su rectángulo."""
    import cv2
    u0, v0, u1, v1 = (float(x) for x in v["faces"][face]["rect_mm"])
    W, H = max(1, round((u1 - u0) * px_per_mm)), max(1, round((v1 - v0) * px_per_mm))
    img = np.zeros((H, W, 4), np.uint8)
    for z in v["zones"]:
        if z["face"] != face:
            continue
        ch = _zone_channel(z)
        if ch is None:
            continue
        pts = np.array([[(u - u0) * px_per_mm, (v1 - w) * px_per_mm] for u, w in z["poly_mm"]], np.float32)
        layer = np.ascontiguousarray(img[:, :, ch])
        cv2.fillPoly(layer, [np.round(pts * 4).astype(np.int32)], 255, lineType=cv2.LINE_AA, shift=2)
        img[:, :, ch] = layer
    return img, (u0, v0, u1, v1)


def face_textures(v: dict, sheets: dict, px_per_mm: float = 0.3) -> dict:
    """{cara: {"art": QImage | None, "mat": QImage, "rect"}} para `render3d.surface`. `sheets` = {cara: diseño de
    la lámina o None}. El arte se pinta sin el color de fondo (lo pone la pintura de la carrocería) y sin guías."""
    from PySide6.QtGui import QImage
    import graphics_engine as G
    from signage import sheet as SH
    out, cache = {}, G.ImageCache()
    for face in FACES3D:
        if face not in v["faces"]:
            continue
        mask, rect = material_mask(v, face)
        h, w = mask.shape[:2]
        mimg = QImage(mask.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
        art = None
        d = sheets.get(face)
        if d is not None and SH.art_elements(d):
            ou, ov1 = d.get("signage", {}).get("origin") or (rect[0], rect[3])
            art = SH.render_face(dict(d, bg="#00000000"), v, face, px_per_mm, guides=False, cache=cache)
            out[face] = {"art": art, "mat": mimg,
                         "rect": (float(ou), float(ov1) - float(d["h"]), float(ou) + float(d["w"]), float(ov1)),
                         "mat_rect": rect}
            continue
        out[face] = {"art": None, "mat": mimg, "rect": rect}
    return out


def split_faces(tex: dict) -> dict:
    """La máscara y el arte pueden tener rectángulos distintos (lámina antigua): el pintor recibe un rectángulo por
    cara, así que la máscara se recoloca en el del arte."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    out = {}
    for face, t in tex.items():
        if "mat_rect" not in t or tuple(t["mat_rect"]) == tuple(t["rect"]):
            out[face] = {"art": t["art"], "mat": t["mat"], "rect": t["rect"]}
            continue
        r, mr = t["rect"], t["mat_rect"]
        k = t["mat"].width() / max(mr[2] - mr[0], 1.0)
        img = QImage(max(1, round((r[2] - r[0]) * k)), max(1, round((r[3] - r[1]) * k)), QImage.Format_RGBA8888)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.drawImage(QRectF((mr[0] - r[0]) * k, (r[3] - mr[3]) * k, (mr[2] - mr[0]) * k, (mr[3] - mr[1]) * k), t["mat"])
        p.end()
        out[face] = {"art": t["art"], "mat": img, "rect": r}
    return out


def body_color(sheets: dict, variant: dict | None) -> str:
    for d in sheets.values():
        if d and isinstance(d.get("bg"), str) and len(d["bg"]) == 7:
            return d["bg"]
    c = (variant or {}).get("base_color") or ""
    return c if len(c) == 7 and c.startswith("#") else "#F2F2F0"


def views(v: dict, bbox) -> dict:
    """Cámaras: las de la ficha primero (con su nombre) y después las de siempre que falten."""
    from render3d.surface import default_views
    names = {"three_quarter_front_l": "Tres cuartos delantero", "side_l": "Lado izquierdo",
             "three_quarter_rear_r": "Tres cuartos trasero"}
    out = {}
    for k, c in (v.get("cameras") or {}).items():
        if isinstance(c, dict):
            out[k] = {"yaw": float(c.get("yaw", 35)), "pitch": float(c.get("pitch", 8)),
                      "fov": float(c.get("fov", 30)), "name": c.get("name") or names.get(k, k)}
    for k, c in default_views(bbox).items():
        if k not in out and not (k == "left" and "side_l" in out):
            out[k] = c
    return out
