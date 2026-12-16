"""VECTOR: trazo de ancho variable en trazados normales (perfil de anchura, como el de Illustrator).

`style["width"]` = perfil: lista de puntos `[t, w]` ordenados, `t` = posición a lo largo de cada subtrazado (0..1) y
`w` = fracción del grosor (`stroke_w` es el grosor máximo, así las cajas y el imán siguen valiendo). Sin perfil, o
con uno uniforme, el trazo es el de siempre. Entre puntos, transición suave (smoothstep). Cada subtrazado recorre el
perfil entero; en uno cerrado el final se une con el principio.

El contorno (`outline`) se calcula como un relleno: líneas aplanadas por Qt, normales con unión en punta limitada
(`MITER`) y puntas planas o redondas (`cap`). Se pinta con el color o degradado del trazo (`vector_render`), sale en
PDF como vector, «Expandir trazo» lo convierte en forma y el SVG lo escribe como un trazado relleno al lado del
objeto (`data-pf-width` para reabrirlo). El discontinuo no se aplica con perfil.
"""
from __future__ import annotations

import copy
import json
import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath, QPolygonF

PRESETS = {
    "uniform": ("Uniforme", None),
    "taper": ("Afilado en los extremos", [[0.0, 0.0], [0.5, 1.0], [1.0, 0.0]]),
    "taper_start": ("Afilado al principio", [[0.0, 0.0], [1.0, 1.0]]),
    "taper_end": ("Afilado al final", [[0.0, 1.0], [1.0, 0.0]]),
    "bulge": ("Engrosado en el centro", [[0.0, 0.3], [0.5, 1.0], [1.0, 0.3]]),
    "pinch": ("Estrechado en el centro", [[0.0, 1.0], [0.5, 0.25], [1.0, 1.0]]),
    "brush": ("Pincelada", [[0.0, 0.1], [0.15, 1.0], [0.7, 0.8], [1.0, 0.0]]),
}
MITER = 4.0
MAX_POINTS = 64


# ------------------------------------------------------------------ perfil
def clean(profile) -> list | None:
    """Perfil válido (ordenado, en 0..1, al menos 2 puntos, con extremos en 0 y 1) o None (= uniforme)."""
    if not isinstance(profile, (list, tuple)):
        return None
    pts = []
    for p in profile[:MAX_POINTS]:
        try:
            t, w = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            continue
        if math.isfinite(t) and math.isfinite(w):
            pts.append([max(0.0, min(1.0, t)), max(0.0, min(1.0, w))])
    if not pts:
        return None
    pts.sort(key=lambda p: p[0])
    if pts[0][0] > 0:
        pts.insert(0, [0.0, pts[0][1]])
    if pts[-1][0] < 1:
        pts.append([1.0, pts[-1][1]])
    if all(abs(p[1] - 1.0) < 1e-6 for p in pts):
        return None
    return pts


def profile_of(st: dict | None) -> list | None:
    return clean((st or {}).get("width"))


def has_profile(st: dict | None) -> bool:
    return profile_of(st) is not None


def value(profile: list, t: float) -> float:
    """Fracción del grosor en `t` (0..1)."""
    if t <= profile[0][0]:
        return profile[0][1]
    for (t0, w0), (t1, w1) in zip(profile, profile[1:]):
        if t <= t1:
            if t1 - t0 < 1e-9:
                return w1
            u = (t - t0) / (t1 - t0)
            u = u * u * (3 - 2 * u)
            return w0 + (w1 - w0) * u
    return profile[-1][1]


def preset_of(profile) -> str | None:
    p = clean(profile)
    for k, (_n, v) in PRESETS.items():
        if clean(v) == p:
            return k
    return None


# ------------------------------------------------------------------ contorno
def _dense(poly: list[tuple[float, float]], step: float) -> list[tuple[float, float]]:
    """Añade puntos en los tramos largos (el ancho cambia a lo largo de una recta)."""
    out = [poly[0]]
    for (x0, y0), (x1, y1) in zip(poly, poly[1:]):
        d = math.hypot(x1 - x0, y1 - y0)
        k = max(1, int(d / step))
        for i in range(1, k + 1):
            out.append((x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k))
    return out


def _side_points(pts, closed: bool, half: list[float]):
    n = len(pts)
    left, right = [], []
    for i in range(n):
        if closed:
            a, b = pts[i - 1], pts[(i + 1) % n]
            p = pts[i]
            d1 = (p[0] - a[0], p[1] - a[1])
            d2 = (b[0] - p[0], b[1] - p[1])
        else:
            p = pts[i]
            d1 = (p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) if i > 0 else None
            d2 = (pts[i + 1][0] - p[0], pts[i + 1][1] - p[1]) if i < n - 1 else None
            d1 = d1 or d2
            d2 = d2 or d1
        l1, l2 = math.hypot(*d1) or 1.0, math.hypot(*d2) or 1.0
        n1 = (-d1[1] / l1, d1[0] / l1)
        n2 = (-d2[1] / l2, d2[0] / l2)
        nx, ny = n1[0] + n2[0], n1[1] + n2[1]
        ln = math.hypot(nx, ny)
        if ln < 1e-9:
            nx, ny, k = n2[0], n2[1], 1.0
        else:
            nx, ny = nx / ln, ny / ln
            cos = nx * n2[0] + ny * n2[1]
            k = min(MITER / 2, 1.0 / max(cos, 1e-6))
        h = half[i] * k
        left.append((p[0] + nx * h, p[1] + ny * h))
        right.append((p[0] - nx * h, p[1] - ny * h))
    return left, right


def _cap(center, a, b, outward, round_: bool, steps: int = 10):
    """Puntos de la punta redonda entre `a` y `b` alrededor de `center`, por el lado de `outward`."""
    if not round_:
        return []
    cx, cy = center
    r = math.hypot(a[0] - cx, a[1] - cy)
    if r < 1e-6:
        return []
    a0 = math.atan2(a[1] - cy, a[0] - cx)
    mid = math.atan2(outward[1], outward[0])
    d = (mid - a0 + math.pi) % (2 * math.pi) - math.pi   # de `a` al centro de la punta, por el lado de fuera
    sweep = 2 * d
    return [(cx + r * math.cos(a0 + sweep * i / steps), cy + r * math.sin(a0 + sweep * i / steps))
            for i in range(1, steps)]


def outline_qpath(path: QPainterPath, st: dict, stroke_w: float | None = None) -> QPainterPath:
    """El trazo de ancho variable de `path` como relleno (regla de relleno «winding»)."""
    prof = profile_of(st)
    w = float(st.get("stroke_w", 1.0) if stroke_w is None else stroke_w)
    out = QPainterPath()
    if prof is None or w <= 0:
        return out
    round_cap = st.get("cap") == "round"
    step = max(w / 3.0, 0.5)
    for poly in path.toSubpathPolygons():
        pts = [(p.x(), p.y()) for p in poly]
        closed = len(pts) > 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-6
        if closed:
            pts = pts[:-1]
        clean_pts = [pts[0]] if pts else []
        for q in pts[1:]:
            if math.hypot(q[0] - clean_pts[-1][0], q[1] - clean_pts[-1][1]) > 1e-6:
                clean_pts.append(q)
        if len(clean_pts) < 2:
            continue
        loop = clean_pts + [clean_pts[0]] if closed else clean_pts
        dense = _dense(loop, step)
        if closed:
            dense = dense[:-1]
        seg = [0.0]
        for (x0, y0), (x1, y1) in zip(dense, dense[1:]):
            seg.append(seg[-1] + math.hypot(x1 - x0, y1 - y0))
        total = seg[-1] + (math.hypot(dense[0][0] - dense[-1][0], dense[0][1] - dense[-1][1]) if closed else 0.0)
        if total < 1e-9:
            continue
        half = [w / 2.0 * value(prof, s / total) for s in seg]
        left, right = _side_points(dense, closed, half)
        if closed:
            out.addPolygon(QPolygonF([QPointF(*p) for p in left + left[:1]]))
            out.addPolygon(QPolygonF([QPointF(*p) for p in list(reversed(right)) + right[-1:]]))
            continue
        ring = list(left)
        t_end = (dense[-1][0] - dense[-2][0], dense[-1][1] - dense[-2][1])
        t_start = (dense[0][0] - dense[1][0], dense[0][1] - dense[1][1])
        ring += _cap(dense[-1], left[-1], right[-1], t_end, round_cap)
        ring += list(reversed(right))
        ring += _cap(dense[0], right[0], left[0], t_start, round_cap)
        out.addPolygon(QPolygonF([QPointF(*p) for p in ring + ring[:1]]))
    out.setFillRule(Qt.WindingFill)
    return out


_CACHE: dict[str, QPainterPath] = {}


def outline(n: dict) -> QPainterPath:
    """Contorno del trazo del nodo en sus coordenadas locales (en caché por geometría y estilo)."""
    import vector_render as VR
    key = json.dumps({k: v for k, v in n.items() if k not in ("id", "name", "transform", "opacity", "visible",
                                                               "locked", "fx")}, sort_keys=True, default=str)
    got = _CACHE.get(key)
    if got is None:
        got = outline_qpath(VR.node_qpath(n), n.get("style") or {})
        if len(_CACHE) > 256:
            _CACHE.clear()
        _CACHE[key] = got
    return QPainterPath(got)


# ------------------------------------------------------------------ ops (historial)
def set_profile(tx, doc: dict, ids, profile) -> int:
    """Pone el perfil (lista de [t, w], el nombre de un PRESETS o None) a las hojas con trazo de `ids`."""
    import vector_ops as VO
    if isinstance(profile, str):
        profile = PRESETS[profile][1]
    prof = clean(profile)
    k = 0
    for n in VO.leaves(doc, ids):
        st = n.get("style")
        if not st or n.get("type") in ("brush", "text", "image", "raster"):
            continue
        if profile_of(st) == prof:
            continue
        new = copy.deepcopy(st)
        if prof is None:
            new.pop("width", None)
        else:
            new["width"] = copy.deepcopy(prof)
        tx.set(n, "style", new)
        k += 1
    return k


def can_carry(n: dict) -> bool:
    return n.get("type") in ("path", "line", "rect", "ellipse", "polygon")


# ------------------------------------------------------------------ SVG
ATTR = "data-pf-width"
OUTLINE_ATTR = "data-pf-width-outline"


def to_attr(st: dict) -> str:
    p = profile_of(st)
    return json.dumps(p, separators=(",", ":")) if p else ""


def from_attr(s: str | None) -> list | None:
    if not s:
        return None
    try:
        return clean(json.loads(s))
    except ValueError:
        return None


def qpath_to_d(path: QPainterPath) -> str:
    parts = []
    for poly in path.toSubpathPolygons():
        if poly.size() < 2:
            continue
        pts = [f"{p.x():.3f} {p.y():.3f}".replace(".000", "") for p in poly]
        parts.append("M" + " L".join(pts) + "Z")
    return "".join(parts)
