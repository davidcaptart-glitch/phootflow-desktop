"""FASHION · Pattern Engine: piezas de patrón 2D en mm (sin Qt).

Cada pieza es un dict:

    {"id", "name", "draft", "role", "edges": [(nombre, ndarray Nx2 en mm), ...], ...parámetros de su mapeo 3D}

Los bordes van en orden antihorario y la pieza está dibujada **vista desde fuera** (x a la derecha, y hacia
arriba). Así, lo que se coloque en ella se ve al derecho en la prenda. Las coordenadas son las de la propia
pieza: en el delantero y la espalda, `y = 0` es el bajo y `y = length` la altura del punto del hombro en el cuello
(HPS); `x = 0` es el centro.

Los patrones salen de fórmulas de patronaje paramétricas (bloque de cuerpo, manga montada con la copa ajustada a
la sisa, bandas de rib, cuello polo, capucha de dos piezas, aplicaciones) con las medidas de cada talla. Sin
márgenes de costura en la geometría: el margen es un dato de la pieza (`seam_allowance`), y la línea dibujada es
la de costura, que es la que manda en 2D y en 3D.
"""
from __future__ import annotations

import math

import numpy as np

# ------------------------------------------------------------------ geometría básica

def bezier(p0, p1, p2, p3, n: int = 32) -> np.ndarray:
    t = np.linspace(0.0, 1.0, n)[:, None]
    p0, p1, p2, p3 = (np.asarray(p, float) for p in (p0, p1, p2, p3))
    return ((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * p1 + 3 * (1 - t) * (t ** 2) * p2 + (t ** 3) * p3


def length(pl: np.ndarray) -> float:
    pl = np.asarray(pl, float)
    return float(np.sum(np.linalg.norm(np.diff(pl, axis=0), axis=1))) if len(pl) > 1 else 0.0


def cumlen(pl: np.ndarray) -> np.ndarray:
    pl = np.asarray(pl, float)
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pl, axis=0), axis=1))])


def resample(pl: np.ndarray, spacing: float) -> np.ndarray:
    """Puntos equiespaciados a lo largo de la polilínea (conserva los extremos)."""
    pl = np.asarray(pl, float)
    s = cumlen(pl)
    total = s[-1]
    if total <= 1e-9:
        return pl[:1].copy()
    n = max(1, int(math.ceil(total / spacing)))
    t = np.linspace(0.0, total, n + 1)
    return np.stack([np.interp(t, s, pl[:, k]) for k in range(pl.shape[1])], axis=1)


def at_fraction(pl: np.ndarray, f) -> np.ndarray:
    """Punto(s) a la fracción `f` (0..1) de la longitud de la polilínea."""
    pl = np.asarray(pl, float)
    s = cumlen(pl)
    t = np.clip(np.asarray(f, float), 0.0, 1.0) * s[-1]
    return np.stack([np.interp(t, s, pl[:, k]) for k in range(pl.shape[1])], axis=-1)


def outline(piece: dict) -> np.ndarray:
    """Contorno cerrado de la pieza (sin repetir los vértices de unión entre bordes)."""
    pts = []
    for _, e in piece["edges"]:
        pts.append(np.asarray(e, float)[:-1])
    return np.concatenate(pts, axis=0)


def area(poly: np.ndarray) -> float:
    x, y = poly[:, 0], poly[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def bbox(piece: dict) -> tuple[float, float, float, float]:
    o = outline(piece)
    return float(o[:, 0].min()), float(o[:, 1].min()), float(o[:, 0].max()), float(o[:, 1].max())


def edge(piece: dict, name: str) -> np.ndarray:
    for n, e in piece["edges"]:
        if n == name:
            return e
    raise KeyError(f"{piece['id']}: no tiene el borde {name}")


def rect_edges(w: float, h: float, x0: float = 0.0, y0: float = 0.0,
               names=("bottom", "right", "top", "left")) -> list:
    a, b, c, d = (x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)
    return [(names[0], np.array([a, b], float)), (names[1], np.array([b, c], float)),
            (names[2], np.array([c, d], float)), (names[3], np.array([d, a], float))]


# ------------------------------------------------------------------ cuerpo (delantero y espalda)

def half_width(m: dict, y):
    """Semiancho del cuerpo (en el patrón) a la altura `y`: del bajo a la sisa con el entallado de la prenda."""
    y = np.asarray(y, float)
    hw_c, hw_h = m["chest"] / 4.0, m.get("hem", m["chest"]) / 4.0
    y_ua = m["length"] - m["armhole"]
    t = np.clip(y / max(y_ua, 1.0), 0.0, 1.0)
    w = t * t * (3 - 2 * t)              # entallado suave
    return np.where(y >= y_ua, hw_c, hw_h + (hw_c - hw_h) * w)


def shoulder_y(m: dict, x):
    """Altura de la línea de hombro prolongada en `x` (para el pliegue del hombro en 3D)."""
    x = np.abs(np.asarray(x, float))
    nw, sh, L = m["neck_w"] / 2.0, m["shoulder"] / 2.0, m["length"]
    slope = m["slope"] / max(sh - nw, 1.0)
    return np.where(x <= nw, L, L - (x - nw) * slope)


def _neckline(m: dict, side: str, n: int = 40) -> np.ndarray:
    """De (nw/2, L) a (−nw/2, L) pasando por el centro (escote delantero o trasero)."""
    nw, L = m["neck_w"] / 2.0, m["length"]
    style = m.get("neck_style", "crew") if side == "front" else "crew"
    drop = m["neck_front"] if side == "front" else m["neck_back"]
    if style == "v":
        half = bezier((nw, L), (nw * 0.75, L - drop * 0.35), (nw * 0.25, L - drop * 0.8), (0.0, L - drop), n // 2)
    else:
        phi = np.linspace(0.0, math.pi / 2, n // 2)
        half = np.stack([nw * np.cos(phi), L - drop * np.sin(phi)], axis=1)
    other = half[::-1][1:] * np.array([-1.0, 1.0])
    return np.concatenate([half, other], axis=0)


def _armhole(m: dict, n: int = 32) -> np.ndarray:
    """Sisa derecha de la pieza: de la axila (hw, y_ua) al punto del hombro (sh/2, L − caída)."""
    hw = m["chest"] / 4.0
    sh = m["shoulder"] / 2.0
    L = m["length"]
    y_ua, y_sh = L - m["armhole"], L - m["slope"]
    dx = hw - sh
    return bezier((hw, y_ua), (sh + 0.25 * dx, y_ua), (sh, y_ua + 0.42 * (y_sh - y_ua)), (sh, y_sh), n)


def bodice(m: dict, side: str, pid: str, name: str) -> dict:
    L = m["length"]
    y_ua = L - m["armhole"]
    ys = np.linspace(0.0, y_ua, 24)
    hw = half_width(m, ys)
    side_r = np.stack([hw, ys], axis=1)
    arm_r = _armhole(m)
    nw, sh = m["neck_w"] / 2.0, m["shoulder"] / 2.0
    y_sh = L - m["slope"]
    shoulder_r = np.array([(sh, y_sh), (nw, L)], float)
    neck = _neckline(m, side)
    mirror = np.array([-1.0, 1.0])
    shoulder_l = (shoulder_r * mirror)[::-1]
    arm_l = (arm_r * mirror)[::-1]
    side_l = (side_r * mirror)[::-1]
    hem = np.array([(-float(hw[0]), 0.0), (float(hw[0]), 0.0)])
    return {"id": pid, "name": name, "draft": "bodice", "role": side,
            "edges": [("hem", hem), ("side_r", side_r), ("armhole_r", arm_r), ("shoulder_r", shoulder_r),
                      ("neck", neck), ("shoulder_l", shoulder_l), ("armhole_l", arm_l), ("side_l", side_l)]}


# ------------------------------------------------------------------ manga montada

def _bell(u):
    """Forma de la copa: 0 en los extremos (u = ±1), 1 arriba."""
    u = np.clip(np.asarray(u, float), -1.0, 1.0)
    return ((1.0 + np.cos(math.pi * u)) / 2.0) ** 0.85


def cap_curve(hw_b: float, y_ua: float, ch: float, n: int = 61) -> np.ndarray:
    x = np.linspace(-hw_b, hw_b, n)
    return np.stack([x, y_ua + ch * _bell(x / hw_b)], axis=1)


def solve_cap(hw_b: float, target: float) -> float:
    """Altura de copa cuya curva mide `target` (la sisa del cuerpo): así la costura casa sin fruncir."""
    lo, hi = 5.0, 400.0
    if length(cap_curve(hw_b, 0.0, lo)) >= target:
        return lo
    for _ in range(50):
        mid = (lo + hi) / 2
        if length(cap_curve(hw_b, 0.0, mid)) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def sleeve(m: dict, side: str, pid: str, name: str, armhole_len: float) -> dict:
    hw_b, hw_h = m["bicep"] / 2.0, m["sleeve_hem"] / 2.0
    ch = solve_cap(hw_b, armhole_len * (1.0 + m.get("cap_ease", 0.0)))
    y_ua = max(30.0, m["sleeve"] - ch)
    cap = cap_curve(hw_b, y_ua, ch)[::-1]                    # de derecha a izquierda (antihorario)
    under_r = np.array([(hw_h, 0.0), (hw_b, y_ua)])
    under_l = np.array([(-hw_b, y_ua), (-hw_h, 0.0)])
    hem = np.array([(-hw_h, 0.0), (hw_h, 0.0)])
    return {"id": pid, "name": name, "draft": "sleeve", "role": side, "cap_h": ch, "y_ua": y_ua,
            "hw_b": hw_b, "hw_h": hw_h, "sleeve_len": y_ua + ch,
            "edges": [("hem", hem), ("under_r", under_r), ("cap", cap), ("under_l", under_l)]}


def sleeve_column(piece: dict, x, y):
    """(t, f) de un punto de la manga: t = fracción a lo largo de la copa (de x− a x+), f = 0 en el bajo y 1 en la
    copa. Es la parametrización con la que la manga se cose a la sisa en 3D."""
    hw_b, hw_h, y_ua, ch = piece["hw_b"], piece["hw_h"], piece["y_ua"], piece["cap_h"]
    x, y = np.asarray(x, float), np.asarray(y, float)
    hw_y = np.where(y >= y_ua, hw_b, hw_h + (hw_b - hw_h) * np.clip(y / y_ua, 0.0, 1.0))
    xn = np.clip(x / hw_y, -1.0, 1.0)
    cap = cap_curve(hw_b, y_ua, ch, 241)
    s = cumlen(cap)
    s = s / s[-1]
    t = np.interp(xn * hw_b, cap[:, 0], s)
    y_cap = y_ua + ch * _bell(xn)
    f = np.clip(y / np.maximum(y_cap, 1e-6), 0.0, 1.0)
    return t, f


# ------------------------------------------------------------------ bandas, cuello, capucha, aplicaciones

def band(pid: str, name: str, w: float, h: float, role: str, **extra) -> dict:
    d = {"id": pid, "name": name, "draft": "band", "role": role, "w": w, "h": h,
         "edges": rect_edges(w, h, names=("bottom", "end_r", "top", "end_l"))}
    d.update(extra)
    return d


def hood(m: dict, side: str, pid: str, name: str) -> dict:
    """Media capucha. Se dibuja vista desde fuera: la izquierda con la cara a la izquierda (x = 0) y la nuca a la
    derecha; la derecha, en espejo."""
    H, D, nb = m["hood_h"], m["hood_d"], m["hood_neck"]
    face = np.array([(0.0, H), (0.0, 0.0)])
    neck = np.array([(0.0, 0.0), (nb, 0.0)])
    seam = np.concatenate([bezier((nb, 0.0), (D * 1.02, 0.18 * H), (D * 1.06, 0.52 * H), (D * 0.86, 0.78 * H), 24),
                           bezier((D * 0.86, 0.78 * H), (D * 0.66, 0.97 * H), (D * 0.32, 1.0 * H), (0.0, H), 24)[1:]])
    edges = [("neck", neck), ("seam", seam), ("face", face)]
    if side == "right":
        # espejo: se invierte cada borde y su orden para seguir en sentido antihorario
        edges = _ccw([(n, (e * np.array([-1.0, 1.0]))[::-1]) for n, e in edges[::-1]])
    return {"id": pid, "name": name, "draft": "hood", "role": side, "H": H, "D": D, "nb": nb, "edges": edges}


def _ccw(edges: list) -> list:
    poly = np.concatenate([np.asarray(e, float)[:-1] for _, e in edges])
    if area(poly) < 0:
        edges = [(n, np.asarray(e, float)[::-1]) for n, e in edges[::-1]]
    return edges


def seam_x_at(piece: dict, y):
    """x del borde trasero/superior de la capucha a la altura `y` (|x|, para las dos mitades)."""
    s = np.abs(edge(piece, "seam"))
    order = np.argsort(s[:, 1])
    return np.interp(np.asarray(y, float), s[order, 1], s[order, 0])


def patch(pid: str, name: str, poly, host: str, role: str = "patch", inside: bool = False, **extra) -> dict:
    """Pieza aplicada sobre otra (tapeta, bolsillo, etiqueta): su contorno va en coordenadas de la pieza base."""
    poly = np.asarray(poly, float)
    if area(poly) < 0:
        poly = poly[::-1]
    n = len(poly)
    edges = [(f"e{i}", np.array([poly[i], poly[(i + 1) % n]])) for i in range(n)]
    d = {"id": pid, "name": name, "draft": "patch", "role": role, "host": host, "inside": inside, "edges": edges}
    d.update(extra)
    return d
