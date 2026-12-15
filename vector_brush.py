"""VECTOR: pincel vectorial (sin Qt), con la soltura de dibujo de un programa de cómic: presión, estabilizador,
afilado de los extremos y plumilla de caligrafía. Código propio.

Un trazo de pincel es un nodo «brush»: la línea central `pts` = [[x, y, p], …] (p = presión 0..1 ya con la
velocidad aplicada), `size` = grosor máximo en unidades del documento y `brush` = los ajustes del pincel con que se
pintó. El grosor de cada punto se calcula al pintarlo: cambiar el pincel, el tamaño o la presión de un trazo ya
dibujado lo rehace sin perder nada (fase 3: corregir el grosor). El contorno sale de `outline_subs` y se rellena con
el color del trazo (style["fill"]): así encaja con todo lo demás (caja, imán, SVG, Buscatrazos, a trazado).
"""
from __future__ import annotations

import math

import numpy as np

# ajustes de un pincel: min = grosor sin presión (fracción del tamaño); gamma = dureza de la presión (>1 = hay
# que apretar más); taper_s / taper_e = fracción del largo que se afila al empezar / acabar; angle / ratio =
# plumilla de caligrafía (None = redonda; ratio = grosor de la plumilla de canto); velocity = cuánto adelgaza al
# ir rápido (con ratón es la única «presión»); stab = estabilizador por defecto (0..10)
PARAM_KEYS = ("min", "gamma", "taper_s", "taper_e", "angle", "ratio", "velocity")
PRESETS = {
    "gpen": {"name": "Pluma G", "size": 8.0, "min": 0.10, "gamma": 1.0, "taper_s": 0.06, "taper_e": 0.10,
             "angle": None, "ratio": 1.0, "velocity": 0.35, "stab": 4},
    "maru": {"name": "Pluma redonda", "size": 3.0, "min": 0.30, "gamma": 0.9, "taper_s": 0.04, "taper_e": 0.06,
             "angle": None, "ratio": 1.0, "velocity": 0.2, "stab": 3},
    "ink": {"name": "Pincel de tinta", "size": 16.0, "min": 0.04, "gamma": 1.5, "taper_s": 0.15, "taper_e": 0.30,
            "angle": None, "ratio": 1.0, "velocity": 0.5, "stab": 5},
    "marker": {"name": "Rotulador", "size": 6.0, "min": 1.0, "gamma": 1.0, "taper_s": 0.0, "taper_e": 0.0,
               "angle": None, "ratio": 1.0, "velocity": 0.0, "stab": 3},
    "sharp": {"name": "Línea afilada", "size": 5.0, "min": 1.0, "gamma": 1.0, "taper_s": 0.35, "taper_e": 0.35,
              "angle": None, "ratio": 1.0, "velocity": 0.0, "stab": 6},
    "calli": {"name": "Caligrafía", "size": 14.0, "min": 0.7, "gamma": 1.0, "taper_s": 0.0, "taper_e": 0.0,
              "angle": 40.0, "ratio": 0.18, "velocity": 0.0, "stab": 4},
    "sketch": {"name": "Lápiz de boceto", "size": 2.0, "min": 0.25, "gamma": 0.8, "taper_s": 0.02, "taper_e": 0.02,
               "angle": None, "ratio": 1.0, "velocity": 0.15, "stab": 1},
}
DEFAULT = "gpen"
MIN_RADIUS = 0.04  # nunca del todo 0: los extremos afilados siguen teniendo punta


def params_of(brush: dict | None) -> dict:
    """Ajustes completos (lo que falte, del pincel por defecto)."""
    out = {k: PRESETS[DEFAULT][k] for k in PARAM_KEYS}
    for k in PARAM_KEYS:
        if brush and k in brush:
            out[k] = brush[k]
    return out


def node_brush(preset: dict) -> dict:
    """Lo que se guarda en el nodo: nombre y ajustes (sin tamaño ni estabilizador)."""
    d = {k: preset.get(k, PRESETS[DEFAULT][k]) for k in PARAM_KEYS}
    d["name"] = preset.get("name", "")
    return d


# ------------------------------------------------------------------ al dibujar
class Stabilizer:
    """Media móvil de los últimos puntos (posición y presión): cuanto más nivel, más tranquila sale la línea y
    más se queda atrás; `finish` recorre lo que falta hasta el último punto real (sin perder el final)."""

    def __init__(self, level: int):
        self.n = 1 + 2 * max(0, int(level))
        self.buf: list[tuple[float, float, float]] = []
        self.last = None

    def add(self, x: float, y: float, p: float) -> tuple[float, float, float]:
        self.buf.append((x, y, p))
        if len(self.buf) > self.n:
            self.buf.pop(0)
        a = np.asarray(self.buf)
        self.last = (x, y, p)
        return tuple(float(v) for v in a.mean(axis=0))

    def finish(self) -> list[tuple[float, float, float]]:
        out = []
        if self.last is None:
            return out
        for _ in range(len(self.buf) - 1):
            self.buf.pop(0)
            a = np.asarray(self.buf)
            out.append(tuple(float(v) for v in a.mean(axis=0)))
        return out


def velocity_pressure(p: float, speed: float, amount: float, fast: float = 2.5) -> float:
    """Presión con la velocidad: deprisa (speed en píxeles de pantalla por ms) = más fina."""
    if amount <= 0:
        return p
    k = min(1.0, max(0.0, speed / fast))
    return p * (1.0 - amount * 0.85 * k)


def simplify(pts, tol: float, ptol: float = 0.06) -> list[list[float]]:
    """Ramer-Douglas-Peucker sobre la posición, conservando también los puntos donde cambia la presión."""
    a = np.asarray(pts, float).reshape(-1, 3)
    if len(a) <= 2:
        return a.tolist()
    keep = np.zeros(len(a), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(a) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        p0, p1 = a[i, :2], a[j, :2]
        seg = p1 - p0
        L = math.hypot(*seg)
        mid = a[i + 1:j]
        if L < 1e-12:
            d = np.hypot(mid[:, 0] - p0[0], mid[:, 1] - p0[1])
        else:
            d = np.abs(seg[0] * (mid[:, 1] - p0[1]) - seg[1] * (mid[:, 0] - p0[0])) / L
        t = np.linspace(0, 1, j - i + 1)[1:-1]
        dp = np.abs(mid[:, 2] - (a[i, 2] + (a[j, 2] - a[i, 2]) * t))
        k = int(np.argmax(d / max(tol, 1e-9) + dp / ptol * 0.5))
        if d[k] > tol or dp[k] > ptol:
            keep[i + 1 + k] = True
            stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return a[keep].tolist()


# ------------------------------------------------------------------ geometría
def centerline(pts, step: float) -> np.ndarray:
    """Línea central densa (Catmull-Rom entre los puntos guardados), con la presión interpolada. → (n, 3)."""
    a = np.asarray(pts, float).reshape(-1, 3)
    if len(a) < 3:
        if len(a) == 2:
            L = math.hypot(*(a[1, :2] - a[0, :2]))
            k = max(2, int(L / max(step, 1e-6)) + 1)
            t = np.linspace(0, 1, k)[:, None]
            return a[0] + (a[1] - a[0]) * t
        return a
    P = np.vstack([a[0] * 2 - a[1], a, a[-1] * 2 - a[-2]])
    out = [a[0]]
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        L = math.hypot(*(p2[:2] - p1[:2]))
        k = max(1, min(64, int(L / max(step, 1e-6)) + 1))
        t = np.linspace(0, 1, k + 1)[1:, None]
        t2, t3 = t * t, t * t * t
        seg = 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
        seg[:, 2] = p1[2] + (p2[2] - p1[2]) * t[:, 0]  # la presión, sin pasarse (lineal)
        out.extend(seg)
    return np.asarray(out)


def radii(c: np.ndarray, size: float, prm: dict) -> np.ndarray:
    """Radio en cada punto de la línea central."""
    n = len(c)
    p = np.clip(c[:, 2], 0.0, 1.0) ** max(0.05, float(prm["gamma"]))
    w = size * (prm["min"] + (1.0 - prm["min"]) * p)
    if n > 1:
        d = np.hypot(*np.diff(c[:, :2], axis=0).T)
        s = np.concatenate([[0.0], np.cumsum(d)])
        L = s[-1]
        if L > 1e-9:
            for frac, pos in ((prm["taper_s"], s), (prm["taper_e"], L - s)):
                if frac > 0:
                    tl = frac * L
                    w = w * np.sqrt(np.clip(pos / tl, 0.0, 1.0)) if tl > 1e-9 else w
        if prm.get("angle") is not None:  # plumilla: fina en la dirección del canto
            g = np.gradient(c[:, :2], axis=0)
            th = np.arctan2(g[:, 1], g[:, 0])
            r = float(prm.get("ratio", 0.2))
            w = w * (r + (1.0 - r) * np.abs(np.sin(th - math.radians(prm["angle"]))))
    return np.maximum(w / 2.0, size * MIN_RADIUS / 2.0)


def _circle(cx, cy, r, k=16):
    t = np.linspace(0, 2 * math.pi, k, endpoint=False)
    return np.stack([cx + r * np.cos(t), cy + r * np.sin(t)], axis=1)


def outline(pts, size: float, brush: dict | None, step: float | None = None) -> list[np.ndarray]:
    """Contorno del trazo: lista de polígonos (n, 2). Un solo punto = un círculo."""
    prm = params_of(brush)
    a = np.asarray(pts, float).reshape(-1, 3)
    if len(a) == 0 or size <= 0:
        return []
    if len(a) == 1 or np.allclose(a[:, :2], a[0, :2]):
        r = max(size * (prm["min"] + (1 - prm["min"]) * float(np.clip(a[:, 2].max(), 0, 1))) / 2, size * 0.05)
        return [_circle(a[0, 0], a[0, 1], r)]
    c = centerline(a, step or max(size * 0.25, 0.25))
    keep = np.concatenate([[True], np.hypot(*np.diff(c[:, :2], axis=0).T) > 1e-9])
    c = c[keep]
    if len(c) < 2:
        return [_circle(c[0, 0], c[0, 1], size / 2)]
    r = radii(c, size, prm)
    g = np.gradient(c[:, :2], axis=0)
    ln = np.hypot(g[:, 0], g[:, 1])
    ln[ln < 1e-12] = 1.0
    nx, ny = -g[:, 1] / ln, g[:, 0] / ln
    left = np.stack([c[:, 0] + nx * r, c[:, 1] + ny * r], axis=1)
    right = np.stack([c[:, 0] - nx * r, c[:, 1] - ny * r], axis=1)

    def cap(center, normal, rad, forward):
        # media vuelta de left a right (al final) o de right a left (al principio)
        a0 = math.atan2(normal[1], normal[0])
        k = max(4, min(16, int(rad * 2) + 4))
        ts = np.linspace(0, math.pi, k + 1)[1:-1]
        ang = a0 - ts if forward else a0 + math.pi - ts
        return np.stack([center[0] + rad * np.cos(ang), center[1] + rad * np.sin(ang)], axis=1)

    end = cap(c[-1, :2], (nx[-1], ny[-1]), r[-1], True)
    start = cap(c[0, :2], (nx[0], ny[0]), r[0], False)
    poly = np.vstack([left, end, right[::-1], start])
    return [poly]


def outline_subs(n: dict) -> list[dict]:
    """Contorno del nodo «brush» como subtrazados de esquinas (coordenadas locales). Con caché."""
    pts = n.get("pts") or []
    key = (id(pts), len(pts), tuple(pts[0]) if pts else (), tuple(pts[-1]) if pts else (), n.get("size"),
           tuple(sorted((k, v) for k, v in (n.get("brush") or {}).items() if k in PARAM_KEYS)))
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    subs = []
    for poly in outline(pts, float(n.get("size", 1.0)), n.get("brush")):
        subs.append({"nodes": [{"p": [float(x), float(y)], "i": [float(x), float(y)], "o": [float(x), float(y)]}
                               for x, y in poly], "closed": True})
    if len(_CACHE) > 512:
        _CACHE.clear()
    _CACHE[key] = subs
    return subs


_CACHE: dict = {}


def transform_pts(pts, m) -> list[list[float]]:
    a, b, c, d, e, f = m
    return [[a * x + c * y + e, b * x + d * y + f, p] for x, y, p in pts]


def scale_of(m) -> float:
    """Escala media de una matriz (para pasar un grosor al otro sistema de coordenadas)."""
    return math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))


def sample_points(w: float, h: float, pressure: bool = True) -> list[list[float]]:
    """Una «S» de muestra para las miniaturas de los pinceles."""
    out = []
    for k in range(41):
        t = k / 40
        x = 6 + t * (w - 12)
        y = h / 2 + math.sin(t * math.pi * 2) * h * 0.28
        p = math.sin(t * math.pi) ** 0.8 if pressure else 1.0
        out.append([x, y, p])
    return out
