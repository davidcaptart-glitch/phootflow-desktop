"""VECTOR: geometría (sin Qt).

Matrices afines con la convención de SVG ([a, b, c, d, e, f]; mul(A, B) aplica primero B), formas paramétricas →
curvas de Bézier cúbicas (el modelo de nodos de Graphics), cajas exactas, partir y simplificar curvas, ajuste de
curvas para la mano alzada (Schneider, «An Algorithm for Automatically Fitting Digitized Curves», Graphics Gems,
1990), alinear y distribuir, y «hornear» la escala en la geometría para que los trazos no se deformen.
"""
from __future__ import annotations

import copy
import math

import numpy as np

import vector_model as VM

KAPPA = 0.5522847498307936  # tiradores de un cuarto de círculo

# Contorno de un texto: lo pone vector_render (necesita las fuentes de Qt). Sin él, una caja aproximada.
TEXT_OUTLINE = None

# ------------------------------------------------------------------ matrices


def mul(A, B) -> list[float]:
    a1, b1, c1, d1, e1, f1 = A
    a2, b2, c2, d2, e2, f2 = B
    return [a1 * a2 + c1 * b2, b1 * a2 + d1 * b2, a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1]


def mul_all(*ms) -> list[float]:
    out = list(VM.IDENTITY)
    for m in ms:
        out = mul(out, m)
    return out


def inv(m) -> list[float]:
    a, b, c, d, e, f = m
    det = a * d - b * c
    if abs(det) < 1e-12:
        return list(VM.IDENTITY)
    return [d / det, -b / det, -c / det, a / det, (c * f - d * e) / det, (b * e - a * f) / det]


def apply(m, x: float, y: float) -> tuple[float, float]:
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def apply_pts(m, pts) -> np.ndarray:
    p = np.asarray(pts, float).reshape(-1, 2)
    return np.column_stack([m[0] * p[:, 0] + m[2] * p[:, 1] + m[4], m[1] * p[:, 0] + m[3] * p[:, 1] + m[5]])


def translate(tx: float, ty: float) -> list[float]:
    return [1.0, 0.0, 0.0, 1.0, float(tx), float(ty)]


def scale(sx: float, sy: float | None = None) -> list[float]:
    return [float(sx), 0.0, 0.0, float(sx if sy is None else sy), 0.0, 0.0]


def rotate(deg: float) -> list[float]:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return [c, s, -s, c, 0.0, 0.0]


def about(m, cx: float, cy: float) -> list[float]:
    """La transformación m alrededor del punto (cx, cy)."""
    return mul_all(translate(cx, cy), m, translate(-cx, -cy))


def decompose(m) -> dict:
    """m = T · R · K · S (K = sesgo en x). Ángulo en grados; sy negativo = volteado."""
    a, b, c, d, e, f = m
    sx = math.hypot(a, b)
    ang = math.atan2(b, a)
    if sx < 1e-12:
        return {"tx": e, "ty": f, "angle": 0.0, "sx": 0.0, "sy": 0.0, "skew": 0.0}
    cs, sn = math.cos(ang), math.sin(ang)
    # R⁻¹ · [[a, c], [b, d]] = [[sx, k], [0, sy]]
    k = cs * c + sn * d
    sy = -sn * c + cs * d
    return {"tx": e, "ty": f, "angle": math.degrees(ang), "sx": sx, "sy": sy, "skew": k}


def is_identity(m, eps: float = 1e-9) -> bool:
    return all(abs(u - v) < eps for u, v in zip(m, VM.IDENTITY))


def world_matrix(doc: dict, nid: str) -> list[float]:
    n, _, _ = VM.find(doc, nid)
    chain = VM.parent_chain(doc, nid)
    return mul_all(*[a.get("transform", VM.IDENTITY) for a in chain], n.get("transform", VM.IDENTITY))


def parent_matrix(doc: dict, nid: str) -> list[float]:
    return mul_all(*[a.get("transform", VM.IDENTITY) for a in VM.parent_chain(doc, nid)])


# ------------------------------------------------------------------ formas → curvas

def _c(x, y) -> dict:
    return VM.corner(x, y)


def rect_subs(x, y, w, h, rx=0.0) -> list[dict]:
    x0, x1 = min(x, x + w), max(x, x + w)
    y0, y1 = min(y, y + h), max(y, y + h)
    r = max(0.0, min(float(rx), (x1 - x0) / 2, (y1 - y0) / 2))
    if r <= 1e-9:
        return [{"nodes": [_c(x0, y0), _c(x1, y0), _c(x1, y1), _c(x0, y1)], "closed": True}]
    k = r * (1 - KAPPA)

    def n(px, py, ix, iy, ox, oy):
        return {"p": [px, py], "i": [ix, iy], "o": [ox, oy]}
    ns = [n(x0 + r, y0, x0 + k, y0, x0 + r, y0), n(x1 - r, y0, x1 - r, y0, x1 - k, y0),
          n(x1, y0 + r, x1, y0 + k, x1, y0 + r), n(x1, y1 - r, x1, y1 - r, x1, y1 - k),
          n(x1 - r, y1, x1 - k, y1, x1 - r, y1), n(x0 + r, y1, x0 + r, y1, x0 + k, y1),
          n(x0, y1 - r, x0, y1 - k, x0, y1 - r), n(x0, y0 + r, x0, y0 + r, x0, y0 + k)]
    return [{"nodes": ns, "closed": True}]


def ellipse_subs(cx, cy, rx, ry) -> list[dict]:
    kx, ky = rx * KAPPA, ry * KAPPA
    return [{"nodes": [
        {"p": [cx + rx, cy], "i": [cx + rx, cy - ky], "o": [cx + rx, cy + ky]},
        {"p": [cx, cy + ry], "i": [cx + kx, cy + ry], "o": [cx - kx, cy + ry]},
        {"p": [cx - rx, cy], "i": [cx - rx, cy + ky], "o": [cx - rx, cy - ky]},
        {"p": [cx, cy - ry], "i": [cx - kx, cy - ry], "o": [cx + kx, cy - ry]}], "closed": True}]


def polygon_points(cx, cy, rx, ry, sides, star=0.0, angle=0.0) -> list[tuple[float, float]]:
    sides = max(3, int(sides))
    pts = []
    count = sides * 2 if star > 0 else sides
    for k in range(count):
        a = math.radians(angle - 90 + 360.0 * k / count)
        f = (star if (star > 0 and k % 2) else 1.0)
        pts.append((cx + rx * f * math.cos(a), cy + ry * f * math.sin(a)))
    return pts


def shape_subs(n: dict) -> list[dict]:
    """Geometría del nodo en sus coordenadas locales (sin la transformación)."""
    t = n.get("type")
    if t == "rect":
        return rect_subs(n["x"], n["y"], n["w"], n["h"], n.get("rx", 0.0))
    if t == "image":
        return rect_subs(n["x"], n["y"], n["w"], n["h"])
    if t == "raster":  # la caja de lo pintado (sin pintar: nada)
        import vector_raster as VRA
        b = VRA.local_box(n)
        return rect_subs(b[0], b[1], b[2] - b[0], b[3] - b[1]) if b else []
    if t == "ellipse":
        return ellipse_subs(n["cx"], n["cy"], n["rx"], n["ry"])
    if t == "polygon":
        pts = polygon_points(n["cx"], n["cy"], n["rx"], n["ry"], n["sides"], n.get("star", 0), n.get("angle", 0))
        return [{"nodes": [_c(x, y) for x, y in pts], "closed": True}]
    if t == "line":
        return [{"nodes": [_c(n["x1"], n["y1"]), _c(n["x2"], n["y2"])], "closed": False}]
    if t == "path":
        return n.get("subs", [])
    if t == "brush":
        import vector_brush as VBR
        return VBR.outline_subs(n)
    if t == "text":
        if TEXT_OUTLINE is not None:
            return TEXT_OUTLINE(n)
        lines = (n.get("text") or "").split("\n")
        w = max(len(x) for x in lines) * n["size"] * 0.55
        x0 = n["x"] - {"center": w / 2, "right": w}.get(n.get("align"), 0)
        h = n["size"] * (1 + n.get("line_height", 1.2) * (len(lines) - 1))
        return rect_subs(x0, n["y"] - n["size"] * 0.8, w, h)
    return []


def transform_subs(subs: list[dict], m) -> list[dict]:
    out = []
    for s in subs:
        ns = []
        for q in s["nodes"]:
            ns.append({k: list(apply(m, *q[k])) for k in ("p", "i", "o")})
        out.append({"nodes": ns, "closed": bool(s.get("closed"))})
    return out


def world_subs(node: dict, m=None) -> list[dict]:
    """Curvas del nodo (o de todo lo que hay en el grupo) con la matriz m por delante."""
    m = mul(m or VM.IDENTITY, node.get("transform", VM.IDENTITY))
    if node.get("type") == "group":
        out = []
        for c in node.get("children", ()):
            if c.get("visible", True):
                out += world_subs(c, m)
        return out
    return transform_subs(shape_subs(node), m)


# ------------------------------------------------------------------ Bézier

def segments(sub: dict) -> list[tuple]:
    ns = sub["nodes"]
    pairs = list(zip(ns, ns[1:]))
    if sub.get("closed") and len(ns) > 1:
        pairs.append((ns[-1], ns[0]))
    return [(a["p"], a["o"], b["i"], b["p"]) for a, b in pairs]


def cubic_point(seg, t: float) -> tuple[float, float]:
    p0, p1, p2, p3 = seg
    u = 1 - t
    a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
    return (a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1])


def split_cubic(seg, t: float):
    p0, p1, p2, p3 = [np.asarray(p, float) for p in seg]
    a, b, c = p0 + (p1 - p0) * t, p1 + (p2 - p1) * t, p2 + (p3 - p2) * t
    d, e = a + (b - a) * t, b + (c - b) * t
    f = d + (e - d) * t
    L = lambda v: [float(v[0]), float(v[1])]  # noqa: E731
    return (L(p0), L(a), L(d), L(f)), (L(f), L(e), L(c), L(p3))


def _axis_extrema(a, b, c, d) -> list[float]:
    """Valores de t en (0, 1) donde la derivada de una cúbica 1D se anula."""
    qa = 3 * (-a + 3 * b - 3 * c + d)
    qb = 6 * (a - 2 * b + c)
    qc = 3 * (b - a)
    ts = []
    if abs(qa) < 1e-12:
        if abs(qb) > 1e-12:
            ts.append(-qc / qb)
    else:
        disc = qb * qb - 4 * qa * qc
        if disc >= 0:
            r = math.sqrt(disc)
            ts += [(-qb + r) / (2 * qa), (-qb - r) / (2 * qa)]
    return [t for t in ts if 0 < t < 1]


def cubic_bbox(seg) -> tuple[float, float, float, float]:
    p0, p1, p2, p3 = seg
    xs, ys = [p0[0], p3[0]], [p0[1], p3[1]]
    for t in _axis_extrema(p0[0], p1[0], p2[0], p3[0]) + _axis_extrema(p0[1], p1[1], p2[1], p3[1]):
        x, y = cubic_point(seg, t)
        xs.append(x)
        ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def union(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def subs_bbox(subs: list[dict]):
    box = None
    for s in subs:
        ps = [n["p"] for n in s["nodes"]]
        if len(ps) > 1:                    # si ningún tirador sale de la caja de los nodos, la curva tampoco: es esa
            xs, ys = [p[0] for p in ps], [p[1] for p in ps]
            b = (min(xs), min(ys), max(xs), max(ys))
            if all(b[0] <= q[0] <= b[2] and b[1] <= q[1] <= b[3] for n in s["nodes"] for q in (n["i"], n["o"])):
                box = union(box, b)
                continue
        ns = s["nodes"]
        if len(ns) == 1:
            p = ns[0]["p"]
            box = union(box, (p[0], p[1], p[0], p[1]))
        for seg in segments(s):
            box = union(box, cubic_bbox(seg))
    return box


def node_bbox(node: dict, m=None):
    """Caja (x0, y0, x1, y1) en el sistema de m (geométrica: sin el grosor del trazo)."""
    return subs_bbox(world_subs(node, m))


def world_bbox(doc: dict, nid: str):
    n, _, _ = VM.find(doc, nid)
    return node_bbox(n, parent_matrix(doc, nid)) if n is not None else None


def visual_bbox(doc: dict, nid: str):
    """Como world_bbox, con medio grosor de trazo alrededor (para pintar y exportar sin cortar)."""
    b = world_bbox(doc, nid)
    if b is None:
        return None
    n, _, _ = VM.find(doc, nid)
    hw = 0.0
    for x, _, _ in VM.walk(n):
        s = x.get("style") or {}
        if s.get("stroke"):
            hw = max(hw, s.get("stroke_w", 1.0) / 2 * (2 if s.get("join") == "miter" else 1))
    return b[0] - hw, b[1] - hw, b[2] + hw, b[3] + hw


def nearest_on_subs(subs: list[dict], x: float, y: float, steps: int = 24):
    """Punto más cercano: (índice de subtrazado, índice de segmento, t, distancia, (px, py))."""
    best = None
    for si, s in enumerate(subs):
        for gi, seg in enumerate(segments(s)):
            ts = np.linspace(0, 1, steps + 1)
            pts = np.array([cubic_point(seg, t) for t in ts])
            d = np.hypot(pts[:, 0] - x, pts[:, 1] - y)
            k = int(d.argmin())
            lo, hi = ts[max(0, k - 1)], ts[min(steps, k + 1)]
            for _ in range(20):  # afinar por sección áurea
                m1, m2 = lo + (hi - lo) * 0.382, lo + (hi - lo) * 0.618
                d1 = math.dist(cubic_point(seg, m1), (x, y))
                d2 = math.dist(cubic_point(seg, m2), (x, y))
                lo, hi = (lo, m2) if d1 < d2 else (m1, hi)
            t = (lo + hi) / 2
            p = cubic_point(seg, t)
            dd = math.dist(p, (x, y))
            if best is None or dd < best[3]:
                best = (si, gi, t, dd, p)
    return best


# ------------------------------------------------------------------ edición de nodos

def insert_node(sub: dict, seg_index: int, t: float) -> int:
    """Parte el segmento en t con un nodo nuevo que no cambia la forma; devuelve su índice."""
    ns = sub["nodes"]
    a = ns[seg_index]
    bi = (seg_index + 1) % len(ns)
    b = ns[bi]
    left, right = split_cubic((a["p"], a["o"], b["i"], b["p"]), t)
    a["o"] = left[1]
    b["i"] = right[2]
    new = {"p": left[3], "i": left[2], "o": right[1]}
    ns.insert(seg_index + 1, new)
    return seg_index + 1


def is_corner(n: dict) -> bool:
    return n["i"] == n["p"] and n["o"] == n["p"]


def make_corner(n: dict) -> None:
    n["i"] = list(n["p"])
    n["o"] = list(n["p"])


def make_smooth(sub: dict, idx: int) -> None:
    """Tiradores simétricos en la dirección de los vecinos (como al hacer doble clic en un ancla)."""
    ns = sub["nodes"]
    p = np.asarray(ns[idx]["p"], float)
    prev = ns[idx - 1]["p"] if (idx > 0 or sub.get("closed")) else None
    nxt = ns[(idx + 1) % len(ns)]["p"] if (idx < len(ns) - 1 or sub.get("closed")) else None
    if prev is None and nxt is None:
        return
    a = np.asarray(prev if prev is not None else 2 * p - np.asarray(nxt), float)
    b = np.asarray(nxt if nxt is not None else 2 * p - np.asarray(prev), float)
    d = b - a
    L = np.linalg.norm(d)
    if L < 1e-9:
        return
    d /= L
    li = np.linalg.norm(p - a) / 3
    lo = np.linalg.norm(b - p) / 3
    ns[idx]["i"] = [float(v) for v in p - d * li]
    ns[idx]["o"] = [float(v) for v in p + d * lo]


def mirror_handle(n: dict, moved: str, keep_length: bool = False) -> None:
    """Al mover un tirador de un ancla suave, el otro sigue alineado (como en Illustrator)."""
    other = "i" if moved == "o" else "o"
    p = np.asarray(n["p"], float)
    v = np.asarray(n[moved], float) - p
    L = np.linalg.norm(v)
    if L < 1e-9:
        return
    lo = np.linalg.norm(np.asarray(n[other], float) - p)
    lo = L if keep_length or lo < 1e-9 else lo
    n[other] = [float(c) for c in p - v / L * lo]


def is_smooth(n: dict, tol: float = 0.02) -> bool:
    """Los dos tiradores existen y están alineados."""
    p = np.asarray(n["p"], float)
    a, b = np.asarray(n["i"], float) - p, np.asarray(n["o"], float) - p
    la, lb = np.linalg.norm(a), np.linalg.norm(b)
    if la < 1e-9 or lb < 1e-9:
        return False
    return float(np.dot(a, b) / (la * lb)) < -1 + tol


def delete_nodes(subs: list[dict], picks: set[tuple[int, int]]) -> list[dict]:
    """Quita los nodos elegidos (subtrazado, nodo); los subtrazados que se quedan sin dos nodos desaparecen."""
    out = []
    for si, s in enumerate(subs):
        ns = [copy.deepcopy(q) for k, q in enumerate(s["nodes"]) if (si, k) not in picks]
        if len(ns) >= 2:
            out.append({"nodes": ns, "closed": bool(s.get("closed")) and len(ns) >= 3})
    return out


# ------------------------------------------------------------------ mano alzada: ajuste de curvas

def _bezier_q(ctrl, t):
    u = 1 - t
    return (u ** 3)[:, None] * ctrl[0] + (3 * u * u * t)[:, None] * ctrl[1] + \
        (3 * u * t * t)[:, None] * ctrl[2] + (t ** 3)[:, None] * ctrl[3]


def _bezier_dq(ctrl, t):
    u = 1 - t
    return (3 * u * u)[:, None] * (ctrl[1] - ctrl[0]) + (6 * u * t)[:, None] * (ctrl[2] - ctrl[1]) + \
        (3 * t * t)[:, None] * (ctrl[3] - ctrl[2])


def _bezier_ddq(ctrl, t):
    u = 1 - t
    return (6 * u)[:, None] * (ctrl[2] - 2 * ctrl[1] + ctrl[0]) + (6 * t)[:, None] * (ctrl[3] - 2 * ctrl[2] + ctrl[1])


def _unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def _chord_params(pts):
    d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    return d / d[-1] if d[-1] > 0 else np.linspace(0, 1, len(pts))


def _generate(pts, u, t1, t2):
    p0, p3 = pts[0], pts[-1]
    a1 = np.outer(3 * (1 - u) ** 2 * u, t1)
    a2 = np.outer(3 * (1 - u) * u ** 2, t2)
    c = np.array([[np.sum(a1 * a1), np.sum(a1 * a2)], [np.sum(a1 * a2), np.sum(a2 * a2)]])
    base = _bezier_q(np.array([p0, p0, p3, p3]), u)
    tmp = pts - base
    x = np.array([np.sum(a1 * tmp), np.sum(a2 * tmp)])
    det = c[0, 0] * c[1, 1] - c[0, 1] * c[1, 0]
    seg = np.linalg.norm(p3 - p0)
    if abs(det) > 1e-12:
        al1 = (x[0] * c[1, 1] - x[1] * c[0, 1]) / det
        al2 = (c[0, 0] * x[1] - c[1, 0] * x[0]) / det
    else:
        al1 = al2 = seg / 3
    eps = 1e-6 * seg
    if al1 < eps or al2 < eps:
        al1 = al2 = seg / 3
    return np.array([p0, p0 + t1 * al1, p3 + t2 * al2, p3])


def _reparam(ctrl, pts, u):
    q = _bezier_q(ctrl, u) - pts
    d1 = _bezier_dq(ctrl, u)
    d2 = _bezier_ddq(ctrl, u)
    num = np.sum(q * d1, axis=1)
    den = np.sum(d1 * d1 + q * d2, axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        nu = np.where(np.abs(den) > 1e-12, u - num / den, u)
    return np.clip(nu, 0, 1)


def _max_error(ctrl, pts, u):
    d = np.sum((_bezier_q(ctrl, u) - pts) ** 2, axis=1)
    k = int(d.argmax())
    return float(d[k]), k


def _fit(pts, t1, t2, err, out, depth=0):
    if len(pts) == 2:
        dist = np.linalg.norm(pts[1] - pts[0]) / 3
        out.append(np.array([pts[0], pts[0] + t1 * dist, pts[1] + t2 * dist, pts[1]]))
        return
    u = _chord_params(pts)
    ctrl = _generate(pts, u, t1, t2)
    e, split = _max_error(ctrl, pts, u)
    if e < err:
        out.append(ctrl)
        return
    if e < err * 4:
        for _ in range(20):
            u = _reparam(ctrl, pts, u)
            ctrl = _generate(pts, u, t1, t2)
            e, split = _max_error(ctrl, pts, u)
            if e < err:
                out.append(ctrl)
                return
    split = min(max(split, 1), len(pts) - 2)
    if depth > 40:
        out.append(ctrl)
        return
    tc = _unit(pts[split - 1] - pts[split + 1])
    _fit(pts[:split + 1], t1, tc, err, out, depth + 1)
    _fit(pts[split:], -tc, t2, err, out, depth + 1)


def fit_curve(points, tolerance: float = 2.0, closed: bool = False) -> list[dict]:
    """Puntos de un trazo a mano alzada → un subtrazado de Bézier suave (tolerancia en unidades del documento)."""
    pts = np.asarray(points, float).reshape(-1, 2)
    if len(pts) == 0:
        return []
    keep = np.concatenate([[True], np.hypot(*np.diff(pts, axis=0).T) > 1e-6])
    pts = pts[keep]
    if len(pts) == 1:
        return [{"nodes": [VM.corner(*pts[0])], "closed": False}]
    t1 = _unit(pts[1] - pts[0])
    t2 = _unit(pts[-2] - pts[-1])
    curves: list[np.ndarray] = []
    _fit(pts, t1, t2, tolerance * tolerance, curves)
    L = lambda v: [float(v[0]), float(v[1])]  # noqa: E731
    nodes = [{"p": L(curves[0][0]), "i": L(curves[0][0]), "o": L(curves[0][1])}]
    for c in curves:
        nodes[-1]["o"] = L(c[1])
        nodes.append({"p": L(c[3]), "i": L(c[2]), "o": L(c[3])})
    if closed and len(nodes) > 2:
        first, last = nodes[0], nodes.pop()
        first["i"] = last["i"]
    return [{"nodes": nodes, "closed": bool(closed and len(nodes) > 2)}]


# ------------------------------------------------------------------ alinear y distribuir

ALIGN_MODES = ("left", "hcenter", "right", "top", "vcenter", "bottom")


def align_offsets(boxes: list, mode: str, ref=None) -> list[tuple[float, float]]:
    """Desplazamientos para alinear cada caja con ref (por defecto, la unión de todas)."""
    if not boxes:
        return []
    if ref is None:
        ref = boxes[0]
        for b in boxes[1:]:
            ref = union(ref, b)
    out = []
    for b in boxes:
        dx = dy = 0.0
        if mode == "left":
            dx = ref[0] - b[0]
        elif mode == "right":
            dx = ref[2] - b[2]
        elif mode == "hcenter":
            dx = (ref[0] + ref[2]) / 2 - (b[0] + b[2]) / 2
        elif mode == "top":
            dy = ref[1] - b[1]
        elif mode == "bottom":
            dy = ref[3] - b[3]
        elif mode == "vcenter":
            dy = (ref[1] + ref[3]) / 2 - (b[1] + b[3]) / 2
        out.append((dx, dy))
    return out


def distribute_offsets(boxes: list, axis: str = "h", mode: str = "spacing") -> list[tuple[float, float]]:
    """Reparte de la primera a la última: «spacing» = mismo hueco entre objetos; «center» = centros equidistantes."""
    n = len(boxes)
    if n < 3:
        return [(0.0, 0.0)] * n
    i0, i1 = (0, 2) if axis == "h" else (1, 3)
    order = sorted(range(n), key=lambda k: (boxes[k][i0] + boxes[k][i1]) / 2)
    out = [(0.0, 0.0)] * n
    first, last = boxes[order[0]], boxes[order[-1]]
    if mode == "center":
        c0, c1 = (first[i0] + first[i1]) / 2, (last[i0] + last[i1]) / 2
        for r, k in enumerate(order):
            d = c0 + (c1 - c0) * r / (n - 1) - (boxes[k][i0] + boxes[k][i1]) / 2
            out[k] = (d, 0.0) if axis == "h" else (0.0, d)
        return out
    total = sum(boxes[k][i1] - boxes[k][i0] for k in order)
    gap = ((last[i1] - first[i0]) - total) / (n - 1)
    pos = first[i0]
    for k in order:
        d = pos - boxes[k][i0]
        out[k] = (d, 0.0) if axis == "h" else (0.0, d)
        pos += boxes[k][i1] - boxes[k][i0] + gap
    return out


# ------------------------------------------------------------------ transformar sin deformar el trazo

def baked(node: dict) -> dict:
    """Valores nuevos del nodo con la escala de su transformación pasada a la geometría.

    Trazados y líneas se quedan sin transformación (los puntos la absorben entera). Rectángulos, elipses,
    polígonos e imágenes conservan giro y volteo y absorben el tamaño. Los grupos y lo que tiene sesgo, igual.
    """
    t = node.get("type")
    m = node.get("transform", VM.IDENTITY)
    if t in ("group", "raster") or is_identity(m):  # los píxeles no se remuestrean al escalar: matriz
        return {}
    if t == "text":  # solo la escala uniforme pasa al tamaño de letra; estirado, se queda en la matriz
        dc = decompose(m)
        if abs(dc["skew"]) > 1e-6 or dc["sx"] < 1e-9 or abs(abs(dc["sy"]) - dc["sx"]) > 1e-6 * dc["sx"] \
                or abs(dc["sx"] - 1) < 1e-9:
            return {}
        s = dc["sx"]
        flip = -1.0 if dc["sy"] < 0 else 1.0
        out = {"transform": mul_all(translate(dc["tx"], dc["ty"]), rotate(dc["angle"]), scale(1.0, flip)),
               "x": node["x"] * s, "y": node["y"] * s, "size": node["size"] * s}
        if node.get("on_path"):  # texto sobre un trazado: la curva también
            import vector_textpath as VTP
            out["on_path"] = VTP.bake_scale(node["on_path"], s)
        return out
    if t == "path":
        return {"subs": transform_subs(node["subs"], m), "transform": list(VM.IDENTITY)}
    if t == "brush":  # la línea central absorbe la matriz; el grosor, su escala media
        import vector_brush as VBR
        return {"pts": VBR.transform_pts(node["pts"], m), "size": node["size"] * VBR.scale_of(m),
                "transform": list(VM.IDENTITY)}
    if t == "line":
        x1, y1 = apply(m, node["x1"], node["y1"])
        x2, y2 = apply(m, node["x2"], node["y2"])
        return {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "transform": list(VM.IDENTITY)}
    dc = decompose(m)
    if abs(dc["skew"]) > 1e-6 or dc["sx"] < 1e-9 or abs(dc["sy"]) < 1e-9:
        return {}
    sx, sy = dc["sx"], abs(dc["sy"])
    if abs(sx - 1) < 1e-9 and abs(sy - 1) < 1e-9:
        return {}
    flip = -1.0 if dc["sy"] < 0 else 1.0
    keep = mul_all(translate(dc["tx"], dc["ty"]), rotate(dc["angle"]), scale(1.0, flip))
    out = {"transform": keep}
    if t in ("rect", "image"):
        out.update(x=node["x"] * sx, y=node["y"] * sy, w=node["w"] * sx, h=node["h"] * sy)
        if t == "rect":
            out["rx"] = node.get("rx", 0.0) * min(sx, sy)
    elif t in ("ellipse", "polygon"):
        out.update(cx=node["cx"] * sx, cy=node["cy"] * sy, rx=node["rx"] * sx, ry=node["ry"] * sy)
    return out


def to_path(node: dict) -> dict:
    """La forma paramétrica como trazado editable (mismo id, estilo y transformación)."""
    if node.get("type") in ("path", "group", "image", "raster"):
        return node
    n = {k: copy.deepcopy(v) for k, v in node.items()
         if k not in ("x", "y", "w", "h", "rx", "ry", "cx", "cy", "sides", "star", "angle",
                      "x1", "y1", "x2", "y2") + VM.TEXT_KEYS + VM.BRUSH_KEYS}
    n["type"] = "path"
    n["subs"] = copy.deepcopy(shape_subs(node))
    if node.get("type") == "text":  # los agujeros de las letras (o, a, e…) van por el sentido del contorno
        n["style"] = dict(n.get("style") or VM.style(), fill_rule="nonzero")
    return n


def selection_frame(nodes_world: list[tuple[dict, list[float]]]):
    """Marco de transformación de la selección: (F, caja en el sistema de F).

    Un solo objeto girado → el marco gira con él (asas alineadas con el objeto); varios → el del mundo.
    nodes_world: [(nodo, matriz del padre)].
    """
    F = list(VM.IDENTITY)
    if len(nodes_world) == 1:
        n, pm = nodes_world[0]
        ang = decompose(mul(pm, n.get("transform", VM.IDENTITY)))["angle"]
        if abs(ang) > 1e-6:
            F = rotate(ang)
    Fi = inv(F)
    box = None
    for n, pm in nodes_world:
        box = union(box, node_bbox(n, mul(Fi, pm)))
    return F, box
