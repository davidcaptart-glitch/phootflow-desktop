"""FASHION · malla 3D generada DESDE el patrón 2D (sin Qt; numpy + OpenCV).

Lo central de FASHION: el 3D y el patrón no son dos modelos que haya que casar. Cada pieza de patrón se
triangula en su plano y cada vértice guarda **su pieza y sus coordenadas en mm dentro de ella** (`uv`). Después
se lleva al espacio con una función propia de su tipo de pieza:

- Delantero y espalda (`_torso`): sección elíptica por altura (semiperímetro = ancho de la pieza, recorrido por
  longitud de arco) y pliegue del hombro hacia la costura. Los costados y los hombros de las dos piezas caen en
  los mismos puntos por construcción.
- Mangas (`_sleeve`): superficie entre la sisa 3D (los bordes ya colocados del cuerpo) y el bajo de la manga a lo
  largo del brazo; cada columna de la manga va a la fracción de la copa que le toca, así que la copa se cose
  justo en la sisa.
- Bandas (cuello, puños, cintura y cuello polo) sobre el contorno 3D de la costura a la que van cosidas.
- Capucha: superficie de Coons entre medio escote, borde de la cara y costura central, llevada a un elipsoide.
- Aplicaciones (tapeta, bolsillo, etiqueta): en las coordenadas de su pieza base, separadas unos mm de ella.

Unidades: mm. Ejes: Y arriba, Z hacia delante (cámara frontal en +Z), X hacia la izquierda de quien la lleva.
`seam_report` mide si cada costura casa (distancia de cada vértice al borde con el que se cose) y `distortion`
cuánto se estira cada pieza: la correspondencia 2D/3D se comprueba en las pruebas, no se supone.
"""
from __future__ import annotations

import math
import zlib

import cv2
import numpy as np

import fashion_garments as FG
import fashion_pattern as P

SPACING = 7.5

# ------------------------------------------------------------------ triangulación en el plano


class _Sdf:
    """Distancia con signo al contorno (positiva dentro): aproximada con una trama de 0,5 mm y exacta
    (`pointPolygonTest`) solo para los puntos que quedan cerca del umbral."""
    PX = 0.5

    def __init__(self, poly: np.ndarray):
        self.poly = poly.astype(np.float32)
        self.o = self.poly.min(axis=0) - 4.0
        wh = np.ceil((self.poly.max(axis=0) + 4.0 - self.o) / self.PX).astype(int) + 1
        mask = np.zeros((wh[1], wh[0]), np.uint8)
        cv2.fillPoly(mask, [np.round((self.poly - self.o) / self.PX * 4).astype(np.int32)], 255, cv2.LINE_8, 2)
        din = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
        dout = cv2.distanceTransform(255 - mask, cv2.DIST_L2, 5)
        self.d = (din - dout) * self.PX

    def above(self, q: np.ndarray, thr: float) -> np.ndarray:
        q = np.asarray(q, float).reshape(-1, 2)
        ij = np.round((q - self.o) / self.PX).astype(int)
        h, w = self.d.shape
        inb = (ij[:, 0] >= 0) & (ij[:, 0] < w) & (ij[:, 1] >= 0) & (ij[:, 1] < h)
        approx = np.full(len(q), -1e9)
        approx[inb] = self.d[ij[inb, 1], ij[inb, 0]]
        out = approx > thr
        near = np.abs(approx - thr) < 1.5
        for i in np.nonzero(near)[0]:
            out[i] = cv2.pointPolygonTest(self.poly, (float(q[i, 0]), float(q[i, 1])), True) > thr
        return out


def triangulate(piece: dict, spacing: float = SPACING) -> dict:
    """Vértices (borde primero, en orden) y triángulos antihorarios de la pieza. `edge_idx[nombre]` da los
    índices de cada borde en su orden (con los dos extremos)."""
    edges = piece["edges"]
    bpts, edge_idx = [], {}
    for name, e in edges:
        r = P.resample(e, spacing)
        start = sum(len(b) for b in bpts)
        bpts.append(r[:-1])
        edge_idx[name] = list(range(start, start + len(r)))
    boundary = np.concatenate(bpts, axis=0)
    nb = len(boundary)
    for name in edge_idx:               # el último índice de cada borde es el primero del siguiente
        edge_idx[name] = [i % nb for i in edge_idx[name]]
    poly = boundary.astype(np.float32)
    x0, y0 = poly.min(axis=0)
    x1, y1 = poly.max(axis=0)
    sdf = _Sdf(poly)
    dy = spacing * 0.866
    ys = np.arange(y0 + dy / 2, y1, dy)
    gx, gy = [], []
    for row, y in enumerate(ys):
        xs = np.arange(x0 + spacing / 2 + (spacing / 2 if row % 2 else 0.0), x1, spacing)
        gx.append(xs)
        gy.append(np.full(len(xs), y))
    grid = np.stack([np.concatenate(gx), np.concatenate(gy)], axis=1) if gx else np.zeros((0, 2))
    inner = grid[sdf.above(grid, 0.45 * spacing)]
    pts = np.concatenate([boundary, np.array(inner, float).reshape(-1, 2)], axis=0).astype(np.float32)
    shift = -pts.min(axis=0) + 8.0
    sp = pts + shift
    w, h = sp.max(axis=0) + 8.0
    sub = cv2.Subdiv2D((0, 0, int(math.ceil(w)) + 2, int(math.ceil(h)) + 2))
    kx = np.round(sp.astype(np.float64) * 100).astype(np.int64)
    keys = kx[:, 0] * 10_000_000 + kx[:, 1]
    _, first = np.unique(keys, return_index=True)
    first = np.sort(first)
    for i in first:
        sub.insert((float(sp[i, 0]), float(sp[i, 1])))
    order = np.argsort(keys[first])
    ksorted = keys[first][order]
    tl = sub.getTriangleList().reshape(-1, 2)
    tk = np.round(tl.astype(np.float32).astype(np.float64) * 100).astype(np.int64)
    tk = tk[:, 0] * 10_000_000 + tk[:, 1]
    pos_ = np.clip(np.searchsorted(ksorted, tk), 0, len(ksorted) - 1)
    found = ksorted[pos_] == tk
    ids = np.where(found, first[order][pos_], -1).reshape(-1, 3)
    tris = ids[(ids >= 0).all(axis=1)]
    tris = np.array(tris, np.int64).reshape(-1, 3)
    pts = pts.astype(float)
    # fuera los triángulos que se salen de la pieza (escotes y sisas son cóncavos)
    pa, pb, pc = pts[tris[:, 0]], pts[tris[:, 1]], pts[tris[:, 2]]
    ok = np.ones(len(tris), bool)
    for q in ((pa + pb + pc) / 3, (pa + pb) / 2, (pb + pc) / 2, (pc + pa) / 2):
        ok &= sdf.above(q, -0.05)
    ar = (pb[:, 0] - pa[:, 0]) * (pc[:, 1] - pa[:, 1]) - (pb[:, 1] - pa[:, 1]) * (pc[:, 0] - pa[:, 0])
    ok &= np.abs(ar) > 1e-6
    t = tris[ok]
    flip = ar[ok] < 0
    t[flip] = t[flip][:, [0, 2, 1]]
    keep = t
    return {"uv": pts, "tri": np.array(keep, np.int64).reshape(-1, 3), "edge_idx": edge_idx, "nb": nb}


# ------------------------------------------------------------------ elipse con recorrido por longitud de arco

_ELL = {}


def _ellipse_table(k: float):
    """Elipse unidad (a = 1, b = k), media parte delantera θ ∈ [−π/2, π/2]: fracción de arco → θ."""
    key = round(k, 4)
    if key not in _ELL:
        th = np.linspace(-math.pi / 2, math.pi / 2, 721)
        pts = np.stack([np.sin(th), k * np.cos(th)], axis=1)
        s = P.cumlen(pts)
        _ELL[key] = (s / s[-1], th, s[-1])
    return _ELL[key]


# ------------------------------------------------------------------ cuerpo


class Body:
    """Medidas y funciones del cuerpo de la prenda (delantero y espalda)."""

    def __init__(self, m: dict, aspect: float):
        self.m = m
        self.k = aspect
        self.frac, self.theta, self.half_unit = _ellipse_table(aspect)
        self.y_ua = m["length"] - m["armhole"]
        # el pliegue del hombro no puede ser más corto que la profundidad que recorre, o estira la tela
        a_c = (m["chest"] / 2.0) / self.half_unit
        self.fold_d = max(0.5 * m["armhole"], 1.35 * a_c * aspect)

    def map(self, xy: np.ndarray, side: str, scale: float = 1.0) -> np.ndarray:
        x, y = xy[:, 0], xy[:, 1]
        hw = P.half_width(self.m, y)
        a = (2.0 * hw) / self.half_unit             # semiperímetro de la elipse = 2·hw (el ancho de la pieza)
        fr = np.clip((x + hw) / (2.0 * hw), 0.0, 1.0)
        th = np.interp(fr, self.frac, self.theta)
        d = np.maximum(P.shoulder_y(self.m, x) - y, 0.0)
        fold = np.sin(0.5 * math.pi * np.clip(d / self.fold_d, 0.0, 1.0))
        s = 1.0 if side == "front" else -1.0
        X = s * a * np.sin(th) * scale
        Z = s * a * self.k * np.cos(th) * fold * scale
        return np.stack([X, y, Z], axis=1)


# ------------------------------------------------------------------ utilidades 3D


def _unit(v):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def _closed(pl: np.ndarray) -> np.ndarray:
    return pl if np.allclose(pl[0], pl[-1]) else np.concatenate([pl, pl[:1]], axis=0)


def _loop_at(loop: np.ndarray, t) -> np.ndarray:
    return P.at_fraction(loop, np.mod(np.asarray(t, float), 1.0 + 1e-12))


def _polyline_dist(pts: np.ndarray, pl: np.ndarray) -> np.ndarray:
    """Distancia de cada punto a la polilínea 3D."""
    a, b = pl[:-1], pl[1:]
    ab = b - a
    L2 = np.maximum(np.sum(ab * ab, axis=1), 1e-12)
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        t = np.clip(np.sum((p - a) * ab, axis=1) / L2, 0.0, 1.0)
        q = a + ab * t[:, None]
        out[i] = float(np.min(np.linalg.norm(q - p, axis=1)))
    return out


def _newell(loop: np.ndarray) -> np.ndarray:
    """Normal del plano medio de un contorno cerrado (método de Newell)."""
    p, q = loop[:-1], np.roll(loop[:-1], -1, axis=0)
    n = np.array([np.sum((p[:, 1] - q[:, 1]) * (p[:, 2] + q[:, 2])), np.sum((p[:, 2] - q[:, 2]) * (p[:, 0] + q[:, 0])),
                  np.sum((p[:, 0] - q[:, 0]) * (p[:, 1] + q[:, 1]))])
    return _unit(n)


def _rot(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Matrices (N×3×3) que giran los vectores unitarios a (3) en b (N×3) por el camino más corto."""
    b = np.atleast_2d(b)
    v = np.cross(a, b)
    c = np.sum(b * a, axis=1)
    K = np.zeros((len(b), 3, 3))
    K[:, 0, 1], K[:, 0, 2], K[:, 1, 0] = -v[:, 2], v[:, 1], v[:, 2]
    K[:, 1, 2], K[:, 2, 0], K[:, 2, 1] = -v[:, 0], -v[:, 1], v[:, 0]
    return np.eye(3)[None] + K + (K @ K) / np.maximum(1.0 + c, 1e-6)[:, None, None]


class _SleeveSweep:
    """Barrido de la manga: eje curvo que sale perpendicular a la sisa (n0) y acaba en la dirección del brazo
    (d); la sección pasa de la forma de la sisa a la del bajo girando con el eje, sin aplastarse."""

    def __init__(self, loop, O, n0, d, D, r):
        self.loop, self.O, self.n0, self.d, self.r = loop, O, n0, d, r
        self.E = O + n0 * (0.06 * D) + d * (0.96 * D)
        k = 0.22 * float(np.linalg.norm(self.E - O))
        self.B = (O, O + n0 * k, self.E - d * k, self.E)
        u0 = (self._rot_g(np.array([1.0])) @ (loop[0] - O))[0]
        self.e1 = _unit(u0 - np.dot(u0, d) * d)
        self.e2 = np.cross(d, self.e1)
        q = (self._rot_g(np.array([1.0])) @ (_loop_at(loop, np.array([0.25]))[0] - O))[0]
        if np.dot(q, self.e2) < 0:
            self.e2 = -self.e2

    def _bez(self, g):
        g = np.asarray(g, float)[:, None]
        p0, p1, p2, p3 = self.B
        pos = (1 - g) ** 3 * p0 + 3 * (1 - g) ** 2 * g * p1 + 3 * (1 - g) * g ** 2 * p2 + g ** 3 * p3
        tan = 3 * (1 - g) ** 2 * (p1 - p0) + 6 * (1 - g) * g * (p2 - p1) + 3 * g ** 2 * (p3 - p2)
        return pos, _unit(tan)

    def _rot_g(self, g):
        _, tan = self._bez(g)
        return _rot(self.n0, tan)

    def ring(self, t):
        t = np.asarray(t, float)[:, None]
        return self.E + self.r * (np.cos(2 * math.pi * t) * self.e1 + np.sin(2 * math.pi * t) * self.e2)

    def at(self, t, g):
        """t: fracción alrededor (la de la copa); g: 0 en la sisa, 1 en el bajo."""
        t, g = np.asarray(t, float), np.asarray(g, float)
        c, tan = self._bez(g)
        Rl = _rot(self.n0, tan)
        Rr = _rot(self.d, tan)
        lo = _loop_at(self.loop, t) - self.O
        ro = self.r * (np.cos(2 * math.pi * t)[:, None] * self.e1 + np.sin(2 * math.pi * t)[:, None] * self.e2)
        a = np.einsum("nij,nj->ni", Rl, lo)
        b = np.einsum("nij,nj->ni", Rr, ro)
        w = (g * g * (3 - 2 * g))[:, None]
        return c + (1 - w) * a + w * b

    def axis_point(self, pts):
        g = np.linspace(0, 1, 64)
        c, _ = self._bez(g)
        dd = np.linalg.norm(pts[:, None, :] - c[None], axis=2)
        return c[np.argmin(dd, axis=1)]


# ------------------------------------------------------------------ caída, arrugas, costuras y oclusión

STIFFNESS = {"fleece": 1.3, "cotton_heavy": 1.15, "cotton": 1.0, "organic_cotton": 1.0, "blend_cvc": 0.95,
             "pique": 0.9, "polyester": 0.8, "sport_knit": 0.75, "sport_mesh": 0.75, "technical": 0.7}


def edge_roles(p: dict, ids: set) -> tuple[list, list]:
    """(bordes cosidos a otra pieza, bordes libres con pespunte visible)."""
    names = [n for n, _ in p["edges"]]
    d, role = p["draft"], p.get("role")
    if d == "bodice":
        sewn = [n for n in names if n != "hem"] + (["hem"] if "hemband" in ids else [])
        return sewn, ([] if "hemband" in ids else ["hem"])
    if d == "sleeve":
        cuffed = ("cuff_l" if role == "left" else "cuff_r") in ids
        return ["cap", "under_l", "under_r"] + (["hem"] if cuffed else []), ([] if cuffed else ["hem"])
    if d == "band":
        if role == "collar":
            return ["bottom"], []
        if role == "neck":
            return ["bottom", "end_l", "end_r"], []
        return ["top", "end_l", "end_r"], []
    if d == "hood":
        return ["neck", "seam"], ["face"]
    if d == "patch":
        return [], ([] if role == "label" else names)
    return names, []


def _edge_dist(uv: np.ndarray, polys: list, px: float = 0.4) -> np.ndarray:
    """Distancia (mm, en el patrón) de cada punto al borde más cercano de la lista (999 si no hay); con una
    trama de `px` mm (error < px)."""
    uv = np.asarray(uv, float)
    if not polys or not len(uv):
        return np.full(len(uv), 999.0)
    allp = np.concatenate([np.asarray(p, float) for p in polys] + [uv])
    o = allp.min(axis=0) - 2.0
    wh = np.ceil((allp.max(axis=0) + 2.0 - o) / px).astype(int) + 1
    img = np.full((wh[1], wh[0]), 255, np.uint8)
    for pl in polys:
        q = np.round((np.asarray(pl, float) - o) / px * 16).astype(np.int32)
        cv2.polylines(img, [q], False, 0, 1, cv2.LINE_8, 4)
    dist = cv2.distanceTransform(img, cv2.DIST_L2, 5) * px
    ij = np.clip(np.round((uv - o) / px).astype(int), 0, [wh[0] - 1, wh[1] - 1])
    return dist[ij[:, 1], ij[:, 0]].astype(float)


def _normal_of(fn, ref, xy, e: float = 0.6) -> np.ndarray:
    p0 = fn(xy)
    dx = fn(xy + [e, 0]) - fn(xy - [e, 0])
    dy = fn(xy + [0, e]) - fn(xy - [0, e])
    n = _unit(np.cross(dx, dy))
    s = np.sign(np.sum(n * (p0 - ref(p0)), axis=1))
    s[s == 0] = 1
    return n * s[:, None], p0


def _displaced(base, ref, sewn: list, hfun, fade_mm: float = 30.0):
    def fn(xy):
        n, p0 = _normal_of(base, ref, xy)
        h = hfun(xy)
        if sewn:
            d = _edge_dist(xy, sewn)
            t = np.clip(d / fade_mm, 0, 1)
            h = h * t * t * (3 - 2 * t)
        return p0 + n * h[:, None]
    return fn


def _ridges(v):
    """Pliegue de tela: crestas más marcadas que los valles."""
    return np.sign(v) * np.abs(v) ** 0.75


def _folds_bodice(xy, m, seed, front: bool) -> np.ndarray:
    rng = np.random.default_rng(seed)
    x, y = xy[:, 0], xy[:, 1]
    L, hw = m["length"], m["chest"] / 4.0
    y_ua = L - m["armhole"]
    yr = np.clip(y / L, 0, 1)
    k = (m["chest"] / 1040.0) ** 0.5
    ph = rng.uniform(0, 2 * math.pi, 6)
    f = (np.sin(2 * math.pi * x / (150 * k) + ph[0] + 0.7 * np.sin(y / 160 + ph[1]))
         + 0.55 * np.sin(2 * math.pi * x / (88 * k) + ph[2] + 0.5 * np.sin(y / 110 + ph[3]))
         + 0.25 * np.sin(2 * math.pi * x / (47 * k) + ph[4]))
    h = 9.0 * (1 - yr) ** 1.3 * _ridges(f / 1.4)
    # pliegues largos de caída desde el pecho hasta el bajo, de anchura irregular
    g = np.sin(2 * math.pi * x / (205 * k) + ph[3] + 1.4 * np.sin(y / 260 + ph[0]) + 0.5 * np.sin(x / 61 + ph[4]))
    h += 5.5 * (1 - yr) ** 0.8 * np.clip(1 - yr * 1.15, 0, 1) ** 0.5 * _ridges(g)
    for sx in (-1.0, 1.0):                       # tirones desde la axila
        dx, dy = x - sx * hw, y - y_ua
        r = np.hypot(dx, dy)
        ang = np.arctan2(dy, dx * sx)
        h += 2.4 * np.exp(-(r / 140) ** 2) * (1 - np.exp(-(r / 30) ** 2)) * np.sin(5 * ang + ph[5])
    # volumen: pecho delante, omóplatos detrás
    yc = L - m["armhole"] * 0.8
    h += (9.0 if front else 5.0) * np.exp(-((y - yc) / (0.32 * L)) ** 2) * np.cos(np.clip(x / hw, -1, 1) * math.pi / 2)
    return h


def _wave(y, lam, ph, wob):
    """Fase irregular: periodo que respira a lo largo de y (los pliegues reales no son equidistantes)."""
    return 2 * math.pi * (y / lam + 0.18 * np.sin(y / (2.7 * lam) + ph) + 0.09 * np.sin(y / (1.3 * lam) + 2 * ph)) + wob


def _folds_sleeve(xy, pc, seed, long: bool) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t, f = P.sleeve_column(pc, xy[:, 0], xy[:, 1])
    y = xy[:, 1]
    ph = rng.uniform(0, 2 * math.pi, 8)
    under = np.exp(-(np.minimum(t, 1 - t) / 0.18) ** 2)       # cara interior (bajo el brazo)
    ang = 2 * math.pi * t
    if long:
        # pliegues de compresión: anillos rotos y torcidos, más juntos y marcados hacia el puño
        tilt = 0.35 * np.sin(ang + ph[0]) + 0.2 * np.sin(2 * ang + ph[1])
        ring = _ridges(np.sin(_wave(y + 40 * tilt, 52.0, ph[2], 0.0)))
        broken = 0.5 + 0.5 * np.sin(ang * 2 + y / 70 + ph[3]) * np.sin(ang * 3 - y / 110 + ph[4])
        amp = 4.2 * (0.25 + 0.75 * (1 - f) ** 1.4) * (0.35 + 0.65 * broken) * (0.7 + 0.3 * under)
        h = amp * ring
        h += 2.4 * under * f * _ridges(np.sin(_wave(y, 34.0, ph[5], 3 * ang)))     # tirones de la axila
    else:
        h = 2.6 * under * f * _ridges(np.sin(_wave(y, 36.0, ph[2], 3 * ang)))
        h += 2.0 * (1 - f) ** 2 * np.sin(5 * ang + ph[3] + 0.6 * np.sin(ang * 2 + ph[6]))
    h += 3.0 * np.sin(math.pi * np.clip(f, 0, 1)) * (1 - under)                  # volumen
    return h


def _folds_hood(xy, pc, seed) -> np.ndarray:
    rng = np.random.default_rng(seed)
    x, y = np.abs(xy[:, 0]), xy[:, 1]
    v = np.clip(y / pc["H"], 0, 1)
    u = np.clip(x / np.maximum(P.seam_x_at(pc, y), 1e-6), 0, 1)
    ph = rng.uniform(0, 2 * math.pi, 2)
    return 3.2 * (1 - v) ** 1.5 * _ridges(np.sin(2 * math.pi * u * 4.5 + ph[0] + 2 * v)) + 2.0 * np.sin(math.pi * u) * v


def _fib_dirs(n: int) -> np.ndarray:
    """Direcciones en el hemisferio +Z con densidad de coseno."""
    i = np.arange(n) + 0.5
    r = np.sqrt(i / n)
    th = math.pi * (1 + 5 ** 0.5) * i
    return np.stack([r * np.cos(th), r * np.sin(th), np.sqrt(1 - r * r)], axis=1)


def ambient_occlusion(mesh: dict, cell: float = 7.0, n_dirs: int = 16) -> None:
    """Oclusión ambiental por vértice, por fuera y por dentro (pc["ao"], V×2; 1 = sin ocluir), con rayos por
    una rejilla de vóxeles de la propia prenda: sombras de contacto bajo los brazos, dentro del cuello, etc."""
    pts = []
    for pc in mesh["pieces"].values():
        P3, t = pc["pos"], pc["tri"]
        pts += [P3, P3[t].mean(axis=1), (P3[t[:, 0]] + P3[t[:, 1]]) / 2, (P3[t[:, 1]] + P3[t[:, 2]]) / 2,
                (P3[t[:, 2]] + P3[t[:, 0]]) / 2]
    allp = np.concatenate(pts)
    lo = allp.min(axis=0) - 300
    dims = np.ceil((allp.max(axis=0) + 300 - lo) / cell).astype(int) + 1
    occ = np.zeros(dims, bool)
    ijk = np.floor((allp - lo) / cell).astype(int)
    occ[ijk[:, 0], ijk[:, 1], ijk[:, 2]] = True
    dirs = _fib_dirs(n_dirs)
    steps = np.array([4.0, 14.0, 28.0, 46.0, 70.0, 105.0, 150.0, 210.0, 290.0])
    wts = 1.0 - np.linspace(0, 0.75, len(steps))
    for pc in mesh["pieces"].values():
        N = pc["nrm"]
        a = np.where(np.abs(N[:, :1]) < 0.9, np.array([[1.0, 0, 0]]), np.array([[0, 1.0, 0]]))
        T1 = _unit(np.cross(N, a))
        T2 = np.cross(N, T1)
        res = []
        for sgn in (1.0, -1.0):
            n = N * sgn
            D = dirs[None, :, 0:1] * T1[:, None] + dirs[None, :, 1:2] * T2[:, None] + dirs[None, :, 2:3] * n[:, None]
            hit = np.zeros(D.shape[:2])
            free = np.ones(D.shape[:2], bool)
            for s_, w in zip(steps, wts):
                q = pc["pos"][:, None, :] + n[:, None, :] * (1.6 * cell) + D * s_
                g = np.floor((q - lo) / cell).astype(int)
                g = np.clip(g, 0, dims - 1)
                h = occ[g[..., 0], g[..., 1], g[..., 2]] & free
                hit += h * w
                free &= ~h
            res.append(1.0 - np.clip(hit.mean(axis=1) * 1.15, 0, 0.85))
        pc["ao"] = np.stack(res, axis=1)


# ------------------------------------------------------------------ construcción


def build(defn: dict, size: str | None = None, spacing: float = SPACING, folds: bool = True,
          finish: bool = True) -> dict:
    """Malla de la prenda: {"pieces": {id: {...}}, "seams": [...], "bbox", "size", "garment"}.

    Cada pieza: name, draft, uv (V×2 mm del patrón), pos (V×3), nrm (V×3), tri (T×3), edge_idx, outline (contorno
    2D), area_mm2."""
    m = FG.measures(defn, size)
    view = defn.get("view", {})
    body = Body(m, float(view.get("aspect", 0.62)))
    pcs = FG.pieces(defn, size)
    byid = {p["id"]: p for p in pcs}
    mesh: dict = {"garment": defn["id"], "size": size or defn.get("base", "M"), "pieces": {}, "seams": [],
                  "measures": m}
    tri = {p["id"]: triangulate(p, spacing) for p in pcs}
    mapfn: dict = {}
    reffn: dict = {}
    ids = set(byid)
    roles = {p["id"]: edge_roles(p, ids) for p in pcs}
    stiff = STIFFNESS.get(defn.get("default_material", "cotton"), 1.0)

    def wrap(p, base, ref, hfun):
        """Caída y arrugas: desplazamiento por la normal que se apaga hacia las costuras (que siguen casando)."""
        if not folds:
            return base
        sewn = [P.edge(p, n) for n in roles[p["id"]][0]]
        seed = zlib.crc32((defn["id"] + p["id"]).encode())
        return _displaced(base, ref, sewn, lambda xy: hfun(xy, seed) * stiff)

    def e3(pid: str, name: str) -> np.ndarray:
        return mesh["pieces"][pid]["pos"][tri[pid]["edge_idx"][name]]

    # 1) cuerpo
    for side in ("front", "back"):
        reffn[side] = (lambda p: np.stack([np.zeros(len(p)), p[:, 1], np.zeros(len(p))], axis=1))
        mapfn[side] = wrap(byid[side], (lambda xy, s=side: body.map(xy, s)), reffn[side],
                           (lambda xy, seed, s=side: _folds_bodice(xy, m, seed, s == "front")))
        _place(mesh, byid[side], tri[side], mapfn[side])
    mesh["seams"] += [("Costado izquierdo", ("front", "side_r"), e3("back", "side_l")),
                      ("Costado derecho", ("front", "side_l"), e3("back", "side_r")),
                      ("Hombro izquierdo", ("front", "shoulder_r"), e3("back", "shoulder_l")),
                      ("Hombro derecho", ("front", "shoulder_l"), e3("back", "shoulder_r"))]

    loops = {
        "arm_left": _closed(np.concatenate([e3("front", "armhole_r"), e3("back", "armhole_l")[1:]])),
        "arm_right": _closed(np.concatenate([e3("back", "armhole_r"), e3("front", "armhole_l")[1:]])),
        "neck": _closed(np.concatenate([e3("front", "neck"), e3("back", "neck")[1:]])),
        "hem": _closed(np.concatenate([e3("front", "hem"), e3("back", "hem")[1:]])),
    }
    neck_c = loops["neck"][:-1].mean(axis=0)

    # 2) mangas
    alpha = math.radians(float(view.get("arm_angle", 45)))
    arms = {}
    for p in pcs:
        if p["draft"] != "sleeve":
            continue
        side = 1.0 if p["role"] == "left" else -1.0
        loop = loops["arm_left" if side > 0 else "arm_right"]
        O = P.resample(loop, 2.0)[:-1].mean(axis=0)
        d = np.array([side * math.cos(alpha), -math.sin(alpha), 0.0])
        n0 = _newell(loop)
        if n0[0] * side < 0:
            n0 = -n0
        r = m["sleeve_hem"] / (2 * math.pi)
        ts = np.linspace(0, 1, 33)[:-1]
        cap = P.cap_curve(p["hw_b"], p["y_ua"], p["cap_h"], 241)
        sc = P.cumlen(cap)
        col = np.interp(ts, sc / sc[-1], cap[:, 1])     # largo de cada columna de la manga en el patrón
        best = None
        for D in np.linspace(0.3, 1.4, 45) * p["sleeve_len"]:
            sw = _SleeveSweep(loop, O, n0, d, D, r)
            g = np.linspace(0, 1, 24)
            tt, gg = np.meshgrid(ts, g)
            pts = sw.at(tt.ravel(), gg.ravel()).reshape(len(g), len(ts), 3)
            L3 = np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=2), axis=0)
            err = float(np.sum((L3 - col) ** 2))
            if best is None or err < best[0]:
                best = (err, sw)
        sw = best[1]
        E = sw.E
        ring = sw.ring

        def smap0(xy, pc=p, sw=sw):
            t, f = P.sleeve_column(pc, xy[:, 0], xy[:, 1])
            return sw.at(t, 1.0 - f)

        reffn[p["id"]] = sw.axis_point
        smap = wrap(p, smap0, sw.axis_point,
                    (lambda xy, seed, pc=p: _folds_sleeve(xy, pc, seed, long=pc["sleeve_len"] > 380)))
        mapfn[p["id"]] = smap
        _place(mesh, p, tri[p["id"]], smap)
        arms[p["role"]] = {"ring": ring, "d": d, "E": E, "r": r, "O": O}
        mesh["seams"].append((f"Copa de {p['name'].lower()}", (p["id"], "cap"), loop))
        mesh["seams"].append((f"Bajo brazo de {p['name'].lower()}", (p["id"], "under_r"), e3(p["id"], "under_l")))
        loops["sleeve_hem_" + p["role"]] = _closed(e3(p["id"], "hem"))

    # 3) bandas, cuello, capucha
    for p in pcs:
        pid = p["id"]
        if p["draft"] != "band":
            continue
        role = p["role"]
        if role == "neck":
            loop, dirv, attach_top, shrink, c = loops["neck"], np.array([0, 1.0, 0]), False, 0.07, neck_c
        elif role == "hem":
            loop, dirv, attach_top = loops["hem"], np.array([0, -1.0, 0]), True
            shrink, c = float(np.clip(1 - p["w"] / max(p.get("hem", p["w"]), 1), 0, 0.3)), None
        elif role == "cuff":
            a = arms[p["side"]]
            loop, dirv, attach_top = loops["sleeve_hem_" + p["side"]], a["d"], True
            shrink, c = float(np.clip(1 - p["w"] / max(p.get("sleeve_hem", p["w"]), 1), 0, 0.4)), a["E"]
        elif role == "collar":
            # el cuello polo empieza y acaba en el centro delantero (la tapeta), no en el hombro
            fn_ = e3("front", "neck")
            k = int(np.argmin(np.abs(fn_[:, 0] - neck_c[0]) + 1e3 * (fn_[:, 2] < neck_c[2])))
            ring = loops["neck"][:-1]
            loop = _closed(np.roll(ring, -k, axis=0))
            dirv, attach_top, shrink, c = np.array([0, 1.0, 0]), False, 0.0, neck_c
        else:
            continue
        fn = _band_fn(p, loop, dirv, attach_top, shrink, c, collar=(role == "collar"))
        mapfn[pid] = fn
        cc = loop[:-1].mean(axis=0) if c is None else c
        reffn[pid] = (lambda pts, cc=cc, dv=dirv: cc + np.outer(np.sum((pts - cc) * dv, axis=1), dv))
        _place(mesh, p, tri[pid], fn)
        _fix_mirror(mesh, p, tri[pid], fn, reffn[pid], flip=lambda xy, w=p["w"]: np.stack([w - xy[:, 0], xy[:, 1]], 1))
        attach = "top" if attach_top else "bottom"
        mesh["seams"].append((f"Costura de {p['name'].lower()}", (pid, attach), loop))
        if role != "collar":                      # el cuello polo queda abierto en la tapeta
            mesh["seams"].append((f"Cierre de {p['name'].lower()}", (pid, "end_r"), e3(pid, "end_l")))

    hoods = [p for p in pcs if p["draft"] == "hood"]
    if hoods:
        _hoods(mesh, hoods, tri, loops["neck"], m, mapfn, reffn, wrap)
        if len(hoods) == 2:
            mesh["seams"].append(("Costura central de la capucha", (hoods[0]["id"], "seam"), e3(hoods[1]["id"], "seam")))

    # 4) aplicaciones sobre su pieza base
    for p in pcs:
        if p["draft"] != "patch":
            continue
        host = p["host"]
        off = -1.6 if p.get("inside") else (2.2 if p["id"] == "pocket" else 1.4)
        fn = _offset_fn(mapfn[host], reffn[host], off)
        mapfn[p["id"]] = fn
        reffn[p["id"]] = reffn[host]
        _place(mesh, p, tri[p["id"]], fn)

    for pid, pc in mesh["pieces"].items():
        pc["piece"] = byid[pid]
        pc["sewn_edges"], pc["stitch_edges"] = roles[pid]
        if pc["draft"] == "patch":
            pc["host"] = byid[pid]["host"]
            pc["offset"] = -1.6 if byid[pid].get("inside") else (2.2 if pid == "pocket" else 1.4)
    mesh["neck_center"] = neck_c
    mesh["loops"] = loops
    mesh["ref"] = reffn
    mesh["view"] = dict(view)
    if finish:
        finalize(mesh)
    return mesh


def finalize(mesh: dict, ao: bool = True) -> None:
    """Normales, distancia a costuras y pespuntes, oclusión y caja (tras construir o tras simular)."""
    for pid, pc in mesh["pieces"].items():
        pc["nrm"] = vertex_normals(pc["pos"], pc["tri"])
        if "edge_d" not in pc:
            p = pc["piece"]
            pc["edge_d"] = np.stack([_edge_dist(pc["uv"], [P.edge(p, n) for n in pc["sewn_edges"]]),
                                     _edge_dist(pc["uv"], [P.edge(p, n) for n in pc["stitch_edges"]])], axis=1)
    if ao:
        ambient_occlusion(mesh)
    allp = np.concatenate([pc["pos"] for pc in mesh["pieces"].values()])
    mesh["bbox"] = (allp.min(axis=0), allp.max(axis=0))


def _place(mesh: dict, piece: dict, t: dict, fn) -> None:
    pos = fn(t["uv"])
    o = P.outline(piece)
    mesh["pieces"][piece["id"]] = {"name": piece["name"], "draft": piece["draft"], "role": piece.get("role"),
                                   "uv": t["uv"], "pos": pos, "tri": t["tri"], "edge_idx": t["edge_idx"],
                                   "outline": o, "area_mm2": abs(P.area(o)), "inside": bool(piece.get("inside")),
                                   "default_material": piece.get("default_material"),
                                   "seam_allowance": piece.get("seam_allowance", 10.0)}


def _orientation(pos, tri, ref_pts) -> float:
    a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    n = np.cross(b - a, c - a)
    cen = (a + b + c) / 3
    return float(np.mean(np.sign(np.sum(n * (cen - ref_pts(cen)), axis=1))))


def _fix_mirror(mesh, piece, t, fn, ref, flip) -> None:
    """Si la pieza quedó vista del revés (el estampado saldría en espejo), recorre su contorno al contrario."""
    pc = mesh["pieces"][piece["id"]]
    if _orientation(pc["pos"], pc["tri"], ref) < 0:
        def fn2(xy, fn=fn, flip=flip):
            return fn(flip(xy))
        pc["pos"] = fn2(t["uv"])
        pc["mapped_flip"] = True


def _band_fn(p: dict, loop: np.ndarray, dirv, attach_top: bool, shrink: float, center, collar: bool = False):
    w, h = p["w"], p["h"]
    c0 = loop[:-1].mean(axis=0) if center is None else np.asarray(center, float)
    dirv = np.asarray(dirv, float)

    def fn(xy):
        t = np.clip(xy[:, 0] / w, 0, 1)
        f = np.clip(((h - xy[:, 1]) if attach_top else xy[:, 1]) / h, 0, 1)
        base = _loop_at(loop, t)
        rad = base - c0
        rad -= np.outer(np.sum(rad * dirv, axis=1), dirv)
        if not collar:
            return base - rad * (shrink * f)[:, None] + np.outer(f * h, dirv)
        # cuello polo: pie (sube) y vuelta (cae por fuera)
        stand = 0.42
        out = _unit(rad)
        fs = np.minimum(f, stand) / stand
        pos = base + np.outer(fs * h * stand, dirv) - rad * (0.05 * fs)[:, None]
        g = np.clip((f - stand) / (1 - stand), 0, 1)
        fold = (g > 0)
        # la vuelta cae por fuera y se tumba sobre los hombros; en el centro delantero se abre en dos picos
        tan = _unit(_loop_at(loop, np.clip(t + 0.004, 0, 1)) - _loop_at(loop, np.clip(t - 0.004, 0, 1)))
        p0 = np.exp(-(t / 0.05) ** 2)
        p1 = np.exp(-((1 - t) / 0.05) ** 2)
        gf = g[fold]
        drop = h * (1 - stand)
        pos[fold] += (out[fold] * (3.0 + drop * 1.05 * gf ** 0.75)[:, None]
                      - np.outer(gf * drop * (0.72 + 0.55 * (p0 + p1)[fold] * gf), dirv)
                      + tan[fold] * ((p0 - p1)[fold] * gf * drop * 0.55)[:, None])
        return pos
    return fn


def _offset_fn(host_fn, host_ref, off: float):
    def fn(xy):
        e = 0.6
        p0 = host_fn(xy)
        dx = host_fn(xy + [e, 0]) - host_fn(xy - [e, 0])
        dy = host_fn(xy + [0, e]) - host_fn(xy - [0, e])
        n = _unit(np.cross(dx, dy))
        s = np.sign(np.sum(n * (p0 - host_ref(p0)), axis=1))
        s[s == 0] = 1
        return p0 + n * (s * off)[:, None]
    return fn


def _hoods(mesh, hoods, tri, neck_loop, m, mapfn, reffn, wrap=None) -> None:
    loop = neck_loop[:-1]
    n = len(loop)
    half = n // 2
    i_cf = int(np.argmin(np.abs(loop[:half, 0])))
    i_cb = half + int(np.argmin(np.abs(loop[half:, 0])))
    left = np.concatenate([loop[:i_cf + 1][::-1], np.concatenate([loop[i_cb:], loop[:1]])[::-1][1:]])
    right = loop[i_cf:i_cb + 1]
    cf, cb = loop[i_cf], loop[i_cb]
    H, D = m["hood_h"], m["hood_d"]
    C = np.array([0.0, max(cf[1], cb[1]) + 0.36 * H, (cf[2] + cb[2]) / 2 - 8.0])
    R = np.array([0.39 * H, 0.47 * H, 0.55 * D])     # semiejes del elipsoide de la capucha

    def ell(phi, eta):
        return C + np.stack([R[0] * np.sin(phi) * np.cos(eta), R[1] * np.sin(eta),
                             R[2] * np.cos(phi) * np.cos(eta)], axis=-1)

    top = ell(np.array(0.0), np.array(math.radians(58)))

    def seam(v):          # plano X = 0, de la nuca a la frente
        v = np.asarray(v, float)
        g = np.radians(-40 + v * (180 - 58 + 40))     # de detrás-abajo, por arriba, a delante
        pts = C + np.stack([np.zeros_like(g), R[1] * np.sin(g), -R[2] * np.cos(g)], axis=-1)
        return pts + ((1 - v) ** 2)[:, None] * (cb - (C + np.array([0, R[1] * math.sin(math.radians(-40)),
                                                                     -R[2] * math.cos(math.radians(-40))])))

    for p in hoods:
        sgn = 1.0 if p["role"] == "left" else -1.0
        N = left if sgn > 0 else right
        f_start = ell(np.array(sgn * math.radians(62)), np.array(math.radians(-38)))

        def face(v, sgn=sgn, f_start=f_start):
            v = np.asarray(v, float)
            phi = sgn * np.radians(62) * (1 - v ** 1.6)
            eta = np.radians(-38 + v * (58 + 38))
            return ell(phi, eta) + ((1 - v) ** 2)[:, None] * (cf - f_start)

        def fn(xy, pc=p, N=N, face=face):
            x, y = np.abs(xy[:, 0]), xy[:, 1]
            v = np.clip(y / pc["H"], 0, 1)
            xs = np.maximum(P.seam_x_at(pc, y), 1e-6)
            u = np.clip(x / xs, 0, 1)
            Nu = P.at_fraction(N, u)
            Fv, Sv = face(v), seam(v)
            F0, S0 = face(np.zeros(1)), seam(np.zeros(1))
            pos = ((1 - u)[:, None] * Fv + u[:, None] * Sv + (1 - v)[:, None] * Nu + v[:, None] * top
                   - ((1 - u) * (1 - v))[:, None] * F0 - (u * (1 - v))[:, None] * S0
                   - ((1 - u) * v)[:, None] * top - (u * v)[:, None] * top)
            # llevar a la superficie del elipsoide (salvo en el escote, que se queda cosido)
            q = (pos - C) / R
            rr = np.linalg.norm(q, axis=1, keepdims=True)
            proj = C + (q / np.maximum(rr, 1e-9)) * R
            w = (np.sin(0.5 * math.pi * np.clip(v / 0.35, 0, 1)) * np.where(u < 1.0, 1.0, 1.0))[:, None]
            # en la costura central no se mueve en X (las dos mitades coinciden)
            out = pos + w * (proj - pos)
            return out

        reffn[p["id"]] = (lambda pts: np.repeat(C[None], len(pts), axis=0))
        if wrap is not None:
            fn = wrap(p, fn, reffn[p["id"]], (lambda xy, seed, pc=p: _folds_hood(xy, pc, seed)))
        mapfn[p["id"]] = fn
        _place(mesh, p, tri[p["id"]], fn)
        mesh["seams"].append((f"Escote de {p['name'].lower()}", (p["id"], "neck"), _closed(neck_loop)))


# ------------------------------------------------------------------ normales, control de calidad


def vertex_normals(pos: np.ndarray, tri: np.ndarray) -> np.ndarray:
    a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    fn = np.cross(b - a, c - a)
    n = np.zeros_like(pos)
    for k in range(3):
        np.add.at(n, tri[:, k], fn)
    return _unit(n)


def seam_report(mesh: dict) -> list[tuple[str, float]]:
    """[(costura, separación máxima en mm)]: cada vértice del borde cosido frente al borde (o contorno) con el que
    se cose."""
    out = []
    for name, (pid, edge), target in mesh["seams"]:
        pc = mesh["pieces"][pid]
        pts = pc["pos"][pc["edge_idx"][edge]]
        out.append((name, float(np.max(_polyline_dist(pts, np.asarray(target, float))))))
    return out


def distortion(mesh: dict) -> dict:
    """{pieza: (mediana, p5, p95)} de la razón área 3D / área del patrón por triángulo (1 = sin estirar)."""
    out = {}
    for pid, pc in mesh["pieces"].items():
        t = pc["tri"]
        u1, u2 = pc["uv"][t[:, 1]] - pc["uv"][t[:, 0]], pc["uv"][t[:, 2]] - pc["uv"][t[:, 0]]
        a2 = 0.5 * np.abs(u1[:, 0] * u2[:, 1] - u1[:, 1] * u2[:, 0])
        P3 = pc["pos"]
        a3 = 0.5 * np.linalg.norm(np.cross(P3[t[:, 1]] - P3[t[:, 0]], P3[t[:, 2]] - P3[t[:, 0]]), axis=1)
        r = a3 / np.maximum(a2, 1e-9)
        out[pid] = (float(np.median(r)), float(np.percentile(r, 5)), float(np.percentile(r, 95)))
    return out


def orientation(mesh: dict) -> dict:
    """{pieza: fracción con la cara buena hacia fuera} (1 = toda; las piezas interiores, como la etiqueta, al
    revés)."""
    return {pid: _orientation(pc["pos"], pc["tri"], mesh["ref"][pid]) for pid, pc in mesh["pieces"].items()}


# ------------------------------------------------------------------ maniquí y suelo


def _grid(nu: int, nv: int) -> np.ndarray:
    idx = np.arange(nu * nv).reshape(nv, nu)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]
    return np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)])


def mannequin(mesh: dict, defn: dict) -> dict:
    """Maniquí neutro (torso, cuello y pie) un poco más estrecho que la prenda: se ve por el cuello y el bajo."""
    m = mesh["measures"]
    body = Body(dict(m, chest=m["chest"] * 0.9, hem=m["chest"] * 0.86), float(defn["view"].get("aspect", 0.62)))
    y_bot = -150.0
    parts = []
    nu, nv = 40, 48
    for side in ("front", "back"):
        u = np.linspace(-1, 1, nu)
        v = np.linspace(y_bot, m["length"] - 4.0, nv)
        uu, vv = np.meshgrid(u, v)
        hw = P.half_width(body.m, np.maximum(vv, 0))
        xy = np.stack([(uu * hw).ravel(), np.minimum(vv.ravel(), P.shoulder_y(m, (uu * hw).ravel()) - 4.0)], 1)
        pos = body.map(xy, side)
        pos[:, 1] -= 6.0
        tri = _grid(nu, nv)
        if side == "back":
            tri = tri[:, ::-1]
        parts.append((pos, tri))
    # cuello
    nc = mesh["neck_center"]
    r = 0.24 * m["neck_w"]
    th = np.linspace(0, 2 * math.pi, 41)
    ys = np.linspace(m["length"] - 70, m["length"] + 60, 6)
    tt, yy = np.meshgrid(th, ys)
    pos = np.stack([r * np.sin(tt).ravel(), yy.ravel(), nc[2] - 8 + r * 0.9 * np.cos(tt).ravel()], 1)
    parts.append((pos, _grid(41, 6)))
    # pie
    fl = y_bot - 420.0
    tt, yy = np.meshgrid(th, np.array([fl, y_bot]))
    pos = np.stack([9 * np.sin(tt).ravel(), yy.ravel(), 9 * np.cos(tt).ravel()], 1)
    parts.append((pos, _grid(41, 2)))
    # tapas (abajo del torso, arriba del cuello) y base
    for cy, rr, rz, up in ((y_bot - 6.0, None, None, False), (m["length"] + 60, r, r * 0.9, True),
                           (fl, 130.0, 130.0, True)):
        if rr is None:
            hw = P.half_width(body.m, 0.0)
            rr = float(2 * hw / body.half_unit)
            rz = rr * body.k
        c = np.array([[0.0, cy, nc[2] - 8 if up and cy > 0 else 0.0]])
        ring = np.stack([rr * np.sin(th[:-1]), np.full(40, cy), c[0, 2] + rz * np.cos(th[:-1])], 1)
        pos = np.concatenate([c, ring])
        tri = np.array([[0, 1 + i, 1 + (i + 1) % 40] for i in range(40)])
        if not up:
            tri = tri[:, ::-1]
        parts.append((pos, tri))
    pos_all, tri_all, off = [], [], 0
    for pos, tri in parts:
        pos_all.append(pos)
        tri_all.append(tri + off)
        off += len(pos)
    pos = np.concatenate(pos_all)
    tri = np.concatenate(tri_all)
    return {"pos": pos, "tri": tri, "nrm": vertex_normals(pos, tri), "floor": fl}


def floor_y(mesh: dict, with_mannequin: bool) -> float:
    return (-150.0 - 420.0) if with_mannequin else float(mesh["bbox"][0][1]) - 90.0


def pick(mesh: dict, origin, direction) -> tuple[str, np.ndarray, float] | None:
    """Rayo contra la prenda (Möller–Trumbore): (pieza, punto en mm de su patrón, distancia) o None."""
    o, dvec = np.asarray(origin, float), _unit(np.asarray(direction, float))
    best = None
    for pid, pc in mesh["pieces"].items():
        P3, t = pc["pos"], pc["tri"]
        v0, v1, v2 = P3[t[:, 0]], P3[t[:, 1]], P3[t[:, 2]]
        e1, e2 = v1 - v0, v2 - v0
        h = np.cross(dvec, e2)
        a = np.sum(e1 * h, axis=1)
        ok = np.abs(a) > 1e-9
        f = np.where(ok, 1.0 / np.where(ok, a, 1.0), 0.0)
        s = o - v0
        u = f * np.sum(s * h, axis=1)
        q = np.cross(s, e1)
        v = f * np.sum(dvec * q, axis=1)
        dist = f * np.sum(e2 * q, axis=1)
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (dist > 1e-6)
        if not np.any(hit):
            continue
        i = int(np.argmin(np.where(hit, dist, np.inf)))
        if best is None or dist[i] < best[2]:
            uv = pc["uv"]
            w0 = 1 - u[i] - v[i]
            pt = w0 * uv[t[i, 0]] + u[i] * uv[t[i, 1]] + v[i] * uv[t[i, 2]]
            best = (pid, pt, float(dist[i]))
    return best
