"""Ida y vuelta entre el croquis (mm, y hacia arriba) y VECTOR (px a 96 por pulgada, y hacia abajo), sin Qt.

No cambia nada de lo que VECTOR hace hoy: los nodos que salen de aquí son los de siempre (línea, elipse, trazado)
y VECTOR los pinta con su Bézier. **La entidad exacta va en `node["sketch"]`**, en coordenadas locales del nodo (px):
- `line` {a, b}; `circle` {c, r}; `arc` {c, r, a0, sweep} (radianes en px, con su signo); `ellipse` {c, A (matriz
  2×2 por columnas: punto = c + A·(cos t, sin t)), t0, t1}; `bspline` {degree, poles, knots, weights};
- `id` (de la entidad), `pids` (ids de sus puntos), `construction`, `layer` y `sig` = huella del dibujo al crearlo.
Moverlo, girarlo o escalarlo en VECTOR cambia solo la matriz del nodo, que se aplica exacta al volver (un círculo
en un grupo escalado distinto en x e y vuelve como elipse exacta; un espejo invierte el sentido de los arcos). Si
se editan sus nodos de Bézier, la huella ya no coincide y vuelve desde el dibujo (`changed` en el informe).

Lo dibujado a mano en VECTOR (sin `sketch`) entra así: línea → línea; rectángulo → 4 líneas (y 4 arcos si tiene
esquinas redondeadas); elipse → círculo o elipse; polígono → líneas; trazado → líneas en los tramos rectos y
B-spline cúbica **exacta** de sus Bézier en los curvos. Lo que solo «parece» un círculo no se convierte: se
**propone** (`suggestions`, con su error) y decide el usuario (§6.10).

`origin` = el punto de VECTOR (px del mundo) que es el 0 del croquis. Restricciones y cotas viajan en el grupo
(`group["sketch_meta"]`) y vuelven si sus entidades siguen.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from . import geom as GE
from . import model as M
from . import tol

K = tol.PX_PER_MM
IDENT = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]


# ------------------------------------------------------------------ matrices (convención SVG [a, b, c, d, e, f])

def mul(A, B):
    a, b, c, d, e, f = A
    g, h, i, j, k, m = B
    return [a * g + c * h, b * g + d * h, a * i + c * j, b * i + d * j, a * k + c * m + e, b * k + d * m + f]


def inv(A):
    a, b, c, d, e, f = A
    det = a * d - b * c
    if abs(det) < 1e-300:
        raise ValueError("Matriz sin inversa")
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    return [ia, ib, ic, id_, -(ia * e + ic * f), -(ib * e + id_ * f)]


def ap(Mx, p):
    a, b, c, d, e, f = Mx
    return a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f


def mm_to_px(origin=(0.0, 0.0)):
    """Matriz del croquis (mm, y arriba) al mundo de VECTOR (px, y abajo)."""
    return [K, 0.0, 0.0, -K, float(origin[0]), float(origin[1])]


def px_to_mm(origin=(0.0, 0.0)):
    return inv(mm_to_px(origin))


# ------------------------------------------------------------------ entidades «en línea» (sin ids de punto)

def inline(sk: dict, ent: dict) -> dict:
    """La entidad con sus coordenadas dentro (lo que se guarda en el nodo)."""
    t = ent["type"]
    out = {"type": t, "id": ent["id"]}
    for k in ("construction", "layer"):
        if ent.get(k):
            out[k] = ent[k]
    if t == "point":
        out["p"] = list(ent["p"])
    elif t == "line":
        out.update(a=list(M.xy(sk, ent["a"])), b=list(M.xy(sk, ent["b"])), pids={"a": ent["a"], "b": ent["b"]})
    elif t == "circle":
        out.update(c=list(M.xy(sk, ent["c"])), r=ent["r"], pids={"c": ent["c"]})
    elif t == "arc":
        cv = GE.curve(sk, ent)
        out.update(c=list(cv.c), r=cv.r, a0=cv.a0, sweep=cv.sweep,
                   pids={"c": ent["c"], "s": ent["s"], "e": ent["e"]})
    elif t == "ellipse":
        cv = GE.curve(sk, ent)
        out.update(c=list(cv.c), A=[cv.M[0], cv.M[1], cv.m[0], cv.m[1]], t0=cv.t0, t1=cv.t1, pids={"c": ent["c"]})
    elif t == "bspline":
        out.update(degree=ent["degree"], poles=[list(p) for p in ent["poles"]], knots=list(ent["knots"]),
                   weights=list(ent["weights"]) if ent.get("weights") is not None else None)
    return out


def _svd(A):
    """A = [a, b, c, d] por columnas ((a, b) y (c, d)) → (σ1, σ2 con signo, ángulo de U, ángulo de V)."""
    a, c, b, d = A[0], A[1], A[2], A[3]      # fila-columna: [[a, b], [c, d]]
    E, F, G, H = (a + d) / 2, (a - d) / 2, (c + b) / 2, (c - b) / 2
    Q, R = math.hypot(E, H), math.hypot(F, G)
    a1, a2 = math.atan2(G, F), math.atan2(H, E)
    return Q + R, Q - R, (a2 + a1) / 2, (a2 - a1) / 2


def _conic(c, A, t0, t1, ccw=True):
    """Curva c + A·(cos θ, sin θ), θ de t0 a t1 (en ese sentido si ccw) → elipse del modelo (major, ratio, t0, t1)
    o círculo/arco si A es una semejanza."""
    s1, s2, phi, th = _svd(A)
    if s1 <= 1e-300 or abs(s2) <= 1e-12 * s1:
        raise ValueError("La transformación aplasta la curva")
    u1 = (math.cos(phi), math.sin(phi))
    if not ccw:
        t0, t1 = t1, t0
    if s2 > 0:
        a, b = t0 - th, t1 - th
    else:
        a, b = th - t1, th - t0
    full = abs((t1 - t0) - tol.TAU) <= 1e-12 or abs(t1 - t0) >= tol.TAU - 1e-12
    return {"c": list(c), "major": [s1 * u1[0], s1 * u1[1]], "ratio": abs(s2) / s1, "t0": a, "t1": b,
            "full": full}


def transform(ent: dict, Mx) -> dict:
    """Entidad en línea transformada por la afín Mx (exacta)."""
    e = copy.deepcopy(ent)
    L = Mx[:4]
    det = L[0] * L[3] - L[1] * L[2]
    t = e["type"]
    if t == "point":
        e["p"] = list(ap(Mx, e["p"]))
    elif t == "line":
        e["a"], e["b"] = list(ap(Mx, e["a"])), list(ap(Mx, e["b"]))
    elif t == "bspline":
        e["poles"] = [list(ap(Mx, p)) for p in e["poles"]]
    elif t in ("circle", "arc", "ellipse"):
        c = ap(Mx, e["c"])
        if t == "ellipse":
            A0 = e["A"]
            A = [L[0] * A0[0] + L[2] * A0[1], L[1] * A0[0] + L[3] * A0[1],
                 L[0] * A0[2] + L[2] * A0[3], L[1] * A0[2] + L[3] * A0[3]]
            t0, t1, ccw = e["t0"], e["t1"], True
        else:
            r = e["r"]
            A = [L[0] * r, L[1] * r, L[2] * r, L[3] * r]
            t0, t1 = (0.0, tol.TAU) if t == "circle" else (e["a0"], e["a0"] + e["sweep"])
            ccw = t == "circle" or e["sweep"] > 0
        s1, s2, phi, th = _svd(A)
        similar = abs(s1 - abs(s2)) <= 1e-12 * s1
        if similar and t in ("circle", "arc"):
            e["c"], e["r"] = list(c), s1
            if t == "arc":
                rot = math.atan2(L[1], L[0])
                if det > 0:
                    e["a0"] = e["a0"] + rot
                else:                                    # espejo: ángulo reflejado y sentido al revés
                    ang = math.atan2(L[1] * math.cos(e["a0"]) + L[3] * math.sin(e["a0"]),
                                     L[0] * math.cos(e["a0"]) + L[2] * math.sin(e["a0"]))
                    e["a0"], e["sweep"] = ang, -e["sweep"]
        else:
            q = _conic(c, A, t0, t1, ccw)
            if t == "circle" or q["full"]:
                q["t0"], q["t1"] = 0.0, tol.TAU
            e.update(type="ellipse", c=q["c"], A=[q["major"][0], q["major"][1], -q["major"][1] * q["ratio"],
                                                  q["major"][0] * q["ratio"]], t0=q["t0"], t1=q["t1"])
            e.pop("r", None), e.pop("a0", None), e.pop("sweep", None)
            pids = e.get("pids", {})
            e["pids"] = {"c": pids["c"]} if "c" in pids else {}
    return e


class PointIndex:
    """Rejilla de los puntos de un croquis para `add_inline` cuando se añaden muchas entidades (un DXF): buscar el
    punto que ya existe deja de recorrer todo el croquis. Se pone al día sola con lo que se haya añadido."""

    CELL = 1.0     # mm; mucho mayor que tol.LINEAR: basta mirar la celda y sus vecinas

    def __init__(self, sk: dict):
        self.sk, self.n, self.ids, self.grid = sk, 0, set(), {}
        self.sync()

    def _key(self, x, y):
        return (math.floor(x / self.CELL), math.floor(y / self.CELL))

    def sync(self):
        ents = self.sk["entities"]
        for x in ents[self.n:]:
            self.ids.add(x["id"])
            if x["type"] == "point":
                self.grid.setdefault(self._key(*x["p"]), []).append(x)
        self.n = len(ents)

    def find(self, xy):
        kx, ky = self._key(*xy)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for x in self.grid.get((kx + dx, ky + dy), ()):
                    if math.hypot(x["p"][0] - xy[0], x["p"][1] - xy[1]) <= tol.LINEAR:
                        return x["id"]
        return None


def add_inline(sk: dict, e: dict, keep_id: bool = True, index: PointIndex | None = None) -> str:
    """Añade al croquis una entidad en línea (en mm). Junta extremos con los puntos que ya haya (a `tol.LINEAR`).
    Con `index` (un `PointIndex` del mismo croquis) la búsqueda no depende de cuántos puntos haya."""
    if index is not None:
        index.sync()
        used = index.ids
    else:
        used = {x["id"] for x in sk["entities"]}
    pids = e.get("pids", {})

    def pt(xy, key, construction=False):
        want = pids.get(key)
        if want:
            if want in used:
                if M.get(sk, want)["type"] == "point" and math.hypot(*(a - b for a, b in zip(M.xy(sk, want), xy))) \
                        <= tol.LINEAR:
                    return want
            else:
                sk["entities"].append({"id": want, "type": "point", "p": [float(xy[0]), float(xy[1])],
                                       **({"construction": True} if construction else {})})
                used.add(want)
                return want
        if index is not None:
            index.sync()
            found = index.find(xy)
            if found:
                return found
        else:
            for x in sk["entities"]:
                if x["type"] == "point" and math.hypot(x["p"][0] - xy[0], x["p"][1] - xy[1]) <= tol.LINEAR:
                    return x["id"]
        return M.add_point(sk, xy[0], xy[1], construction=construction)

    kw = {k: e[k] for k in ("construction", "layer") if e.get(k)}
    t = e["type"]
    if t == "point":
        nid = M.add_point(sk, e["p"][0], e["p"][1], **kw)
    elif t == "line":
        nid = M.add_line(sk, pt(e["a"], "a"), pt(e["b"], "b"), **kw)
    elif t == "circle":
        nid = M.add_circle(sk, pt(e["c"], "c", True), e["r"], **kw)
    elif t == "arc":
        c, r = e["c"], e["r"]
        a1 = e["a0"] + e["sweep"]
        s = (c[0] + r * math.cos(e["a0"]), c[1] + r * math.sin(e["a0"]))
        en = (c[0] + r * math.cos(a1), c[1] + r * math.sin(a1))
        nid = M.add_arc(sk, pt(c, "c", True), pt(s, "s"), pt(en, "e"), ccw=e["sweep"] > 0, **kw)
    elif t == "ellipse":
        A = e["A"]
        nid = M.add_ellipse(sk, pt(e["c"], "c", True), (A[0], A[1]), math.hypot(A[2], A[3]) / math.hypot(A[0], A[1]),
                            e["t0"], e["t1"], **kw)
    elif t == "bspline":
        nid = M.add_bspline(sk, e["poles"], e["degree"], e["knots"], e.get("weights"), **kw)
    else:
        raise ValueError(t)
    if keep_id and e.get("id") and e["id"] not in used and e["id"] != nid:
        ent = M.get(sk, nid)
        ent["id"] = e["id"]
        nid = e["id"]
    return nid


# ------------------------------------------------------------------ dibujo para VECTOR (Bézier)

def _hermite(curve_pt, curve_d, ts):
    """Bézier cúbicas por Hermite con la derivada exacta (exacto si la curva es cúbica en ese tramo)."""
    nodes = []
    for i, t in enumerate(ts):
        p = curve_pt(t)
        d = curve_d(t)
        hp = (ts[i] - ts[i - 1]) / 3 if i > 0 else 0.0
        hn = (ts[i + 1] - ts[i]) / 3 if i + 1 < len(ts) else 0.0
        nodes.append({"p": [p[0], p[1]], "i": [p[0] - d[0] * hp, p[1] - d[1] * hp],
                      "o": [p[0] + d[0] * hn, p[1] + d[1] * hn]})
    return nodes


def _px_curve(e: dict) -> GE.Curve:
    t = e["type"]
    if t == "arc":
        return GE.Arc(e["c"], e["r"], e["a0"], e["sweep"])
    if t == "ellipse":
        A = e["A"]
        cv = GE.Ellipse(e["c"], (A[0], A[1]), 1.0, e["t0"], e["t1"])
        cv.m = (A[2], A[3])                  # la matriz tal cual (en px puede no ser la del modelo)
        return cv
    return GE.BSpline(e["degree"], e["poles"], e["knots"], e.get("weights"))


def draw_subs(e: dict) -> list[dict]:
    """El dibujo en Bézier (px) de una entidad en línea que no es línea ni círculo."""
    cv = _px_curve(e)
    if isinstance(cv, GE.BSpline):
        exact = e.get("weights") is None and e["degree"] <= 3
        ks = [cv.t0] + cv.breaks() + [cv.t1]
        per = 1 if exact else 4
        ts = []
        for a, b in zip(ks, ks[1:]):
            ts += [a + (b - a) * j / per for j in range(per)]
        ts.append(cv.t1)
        if e["degree"] == 1:
            return [{"nodes": [{"p": list(p), "i": list(p), "o": list(p)} for p in e["poles"]], "closed": False}]
    else:
        span = cv.t1 - cv.t0 if not isinstance(cv, GE.Arc) else abs(cv.sweep)
        n = max(1, math.ceil(span / (math.pi / 2) - 1e-9))
        ts = [cv.t0 + (cv.t1 - cv.t0) * j / n for j in range(n + 1)]
    closed = isinstance(cv, GE.Ellipse) and cv.closed
    nodes = _hermite(cv.point, cv.tangent, ts)
    if closed:
        last = nodes.pop()
        nodes[0]["i"] = last["i"]
    return [{"nodes": nodes, "closed": closed}]


def _sig(node: dict) -> str:
    keys = {"line": ("x1", "y1", "x2", "y2"), "ellipse": ("cx", "cy", "rx", "ry"), "path": ("subs",)}
    data = {k: node.get(k) for k in keys.get(node.get("type"), ())}
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def _node(kind: str, st=None, **geo) -> dict:
    import vector_model as VM
    fn = {"line": VM.line, "ellipse": VM.ellipse, "path": VM.path}[kind]
    if kind == "line":
        return fn(geo["x1"], geo["y1"], geo["x2"], geo["y2"], st=st)
    if kind == "ellipse":
        return fn(geo["cx"], geo["cy"], geo["rx"], geo["ry"], st=st)
    return fn(geo["subs"], st=st)


def entity_node(e_px: dict, st=None) -> dict | None:
    """Nodo de VECTOR que dibuja la entidad (en px locales) y la guarda exacta."""
    t = e_px["type"]
    if t == "point":
        return None
    if t == "line":
        n = _node("line", st, x1=e_px["a"][0], y1=e_px["a"][1], x2=e_px["b"][0], y2=e_px["b"][1])
    elif t == "circle":
        n = _node("ellipse", st, cx=e_px["c"][0], cy=e_px["c"][1], rx=e_px["r"], ry=e_px["r"])
    else:
        n = _node("path", st, subs=draw_subs(e_px))
    if t != "line" and st is None:
        n["style"]["fill"] = None
    n["sketch"] = dict(e_px, v=1)
    n["sketch"]["sig"] = _sig(n)
    n["name"] = {"line": "Línea", "circle": "Círculo", "arc": "Arco", "ellipse": "Elipse",
                 "bspline": "Curva"}.get(t, n["name"])
    return n


def to_vector(sk: dict, origin=(0.0, 0.0), parent_matrix=None, st=None, name: str = "Capa técnica") -> dict:
    """El croquis como un grupo de VECTOR (capa técnica). `parent_matrix` = matriz del mundo de donde va a ir (los
    nodos llevan coordenadas locales a ella). Devuelve el grupo, con las restricciones y cotas en `sketch_meta`."""
    import vector_model as VM
    unit = tol.UNITS[sk.get("units", "mm")]
    Mx = mul(inv(parent_matrix or IDENT), mm_to_px(origin))
    Mx = mul(Mx, [unit, 0, 0, unit, 0, 0])
    nodes, skipped = [], []
    for ent in sk["entities"]:
        if ent["type"] == "point":
            if not M.users(sk, ent["id"]):
                skipped.append(ent["id"])
            continue
        n = entity_node(transform(inline(sk, ent), Mx), st)
        if n is not None:
            nodes.append(n)
    g = VM.group(nodes, name=name)
    g["sketch_meta"] = {"v": 1, "units": sk.get("units", "mm"), "origin": [float(origin[0]), float(origin[1])],
                        "constraints": copy.deepcopy(sk["constraints"]), "dims": copy.deepcopy(sk["dims"]),
                        "points": [transform(inline(sk, M.get(sk, i)), Mx) for i in skipped]}
    return g


# ------------------------------------------------------------------ de VECTOR al croquis

def _is_straight(a, b) -> bool:
    return (math.hypot(a["o"][0] - a["p"][0], a["o"][1] - a["p"][1]) <= 1e-12
            and math.hypot(b["i"][0] - b["p"][0], b["i"][1] - b["p"][1]) <= 1e-12)


def subs_entities(subs: list[dict]) -> list[dict]:
    """Trazado de VECTOR (px locales) → entidades en línea: tramos rectos = líneas; seguidos curvos = una B-spline
    cúbica con nudos triples en las juntas (la misma curva, exacta)."""
    out = []
    for s in subs:
        ns = s["nodes"]
        segs = list(zip(ns, ns[1:])) + ([(ns[-1], ns[0])] if s.get("closed") and len(ns) > 1 else [])
        run = []

        def flush():
            if not run:
                return
            poles = [list(run[0][0]["p"])]
            for a, b in run:
                poles += [list(a["o"]), list(b["i"]), list(b["p"])]
            n = len(run)
            knots = [0.0] * 4 + [float(k) for k in range(1, n) for _ in range(3)] + [float(n)] * 4
            out.append({"type": "bspline", "degree": 3, "poles": poles, "knots": knots, "weights": None})
            run.clear()
        for a, b in segs:
            if _is_straight(a, b):
                flush()
                if math.hypot(b["p"][0] - a["p"][0], b["p"][1] - a["p"][1]) > 1e-12:
                    out.append({"type": "line", "a": list(a["p"]), "b": list(b["p"])})
            else:
                run.append((a, b))
        flush()
    return out


def node_entities(node: dict) -> list[dict]:
    """Entidades en línea (px locales) de un nodo de VECTOR dibujado a mano, desde sus parámetros."""
    import vector_geom as VG
    t = node.get("type")
    if t == "line":
        return [{"type": "line", "a": [node["x1"], node["y1"]], "b": [node["x2"], node["y2"]]}]
    if t == "ellipse":
        if abs(node["rx"] - node["ry"]) <= 1e-12 * max(node["rx"], node["ry"]):
            return [{"type": "circle", "c": [node["cx"], node["cy"]], "r": node["rx"]}]
        return [{"type": "ellipse", "c": [node["cx"], node["cy"]], "A": [node["rx"], 0.0, 0.0, node["ry"]],
                 "t0": 0.0, "t1": tol.TAU}]
    if t == "rect":
        x0, x1 = sorted((node["x"], node["x"] + node["w"]))
        y0, y1 = sorted((node["y"], node["y"] + node["h"]))
        r = max(0.0, min(float(node.get("rx", 0.0)), (x1 - x0) / 2, (y1 - y0) / 2))
        if r <= 1e-12:
            pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            return [{"type": "line", "a": list(pts[i]), "b": list(pts[(i + 1) % 4])} for i in range(4)]
        out = []
        corners = [((x1 - r, y0 + r), -math.pi / 2), ((x1 - r, y1 - r), 0.0), ((x0 + r, y1 - r), math.pi / 2),
                   ((x0 + r, y0 + r), math.pi)]
        for (c, a0) in corners:
            out.append({"type": "arc", "c": list(c), "r": r, "a0": a0, "sweep": math.pi / 2})
        for (c1, a1), (c2, a2) in zip(corners, corners[1:] + corners[:1]):
            p = (c1[0] + r * math.cos(a1 + math.pi / 2), c1[1] + r * math.sin(a1 + math.pi / 2))
            q = (c2[0] + r * math.cos(a2), c2[1] + r * math.sin(a2))
            if math.hypot(q[0] - p[0], q[1] - p[1]) > 1e-12:
                out.append({"type": "line", "a": list(p), "b": list(q)})
        return out
    if t == "polygon":
        pts = VG.polygon_points(node["cx"], node["cy"], node["rx"], node["ry"], node["sides"], node.get("star", 0),
                                node.get("angle", 0))
        return [{"type": "line", "a": list(pts[i]), "b": list(pts[(i + 1) % len(pts)])} for i in range(len(pts))]
    if t == "path":
        return subs_entities(node.get("subs", []))
    return []


def looks_like_circle(e_mm: dict, rel: float = 2e-3):
    """Si una B-spline cerrada (o casi) parece un círculo: (centro, radio, error máximo en mm); si no, None."""
    if e_mm["type"] != "bspline":
        return None
    cv = GE.BSpline(e_mm["degree"], e_mm["poles"], e_mm["knots"], e_mm.get("weights"))
    pts = [cv.point(cv.t0 + (cv.t1 - cv.t0) * i / 64) for i in range(65)]
    # círculo por mínimos cuadrados (Kåsa), respecto al primer punto
    ox, oy = pts[0]
    sxx = sxy = syy = sx = sy = sz = sxz = syz = 0.0
    n = len(pts)
    for x, y in pts:
        x, y = x - ox, y - oy
        z = x * x + y * y
        sxx += x * x
        sxy += x * y
        syy += y * y
        sx += x
        sy += y
        sz += z
        sxz += x * z
        syz += y * z
    # [sxx sxy sx; sxy syy sy; sx sy n] · [D E F] = -[sxz syz sz]
    A = [[sxx, sxy, sx], [sxy, syy, sy], [sx, sy, n]]
    b = [-sxz, -syz, -sz]
    try:
        D, E, F = _solve3(A, b)
    except ZeroDivisionError:
        return None
    cx, cy = -D / 2, -E / 2
    r2 = cx * cx + cy * cy - F
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    err = max(abs(math.hypot(x - ox - cx, y - oy - cy) - r) for x, y in pts)
    if err > rel * r:
        return None
    return (cx + ox, cy + oy), r, err


NAMES = {"line": "La línea", "circle": "El círculo", "arc": "El arco", "ellipse": "La elipse", "bspline": "La curva"}


def _hausdorff(sk: dict, a: GE.Curve, ids) -> float:
    """Distancia máxima, en los dos sentidos, entre la curva `a` y las curvas `ids` del croquis."""
    others = [GE.curve(sk, M.get(sk, i)) for i in ids if M.get(sk, i)["type"] != "point"]
    if not others:
        return float("inf")
    worst = 0.0
    for i in range(65):
        q = a.point(a.t0 + (a.t1 - a.t0) * i / 64)
        worst = max(worst, min(o.nearest(q)[2] for o in others))
    for o in others:
        for i in range(33):
            worst = max(worst, a.nearest(o.point(o.t0 + (o.t1 - o.t0) * i / 32))[2])
    return worst


def _stale(sk: dict, node: dict, data: dict, full, new_ids) -> dict:
    exact = transform({k: v for k, v in data.items() if k not in ("v", "sig")}, full)
    tmp = M.new_sketch(sk.get("units", "mm"))
    eid = add_inline(tmp, exact, keep_id=False)
    err = _hausdorff(sk, GE.curve(tmp, M.get(tmp, eid)), new_ids)
    name = NAMES.get(exact["type"], "La entidad")
    return {"node": node.get("id"), "ids": list(new_ids), "entity": exact, "kind": exact["type"], "error": err,
            "message": f"{name} cambió en VECTOR: vuelve lo que se ve y la forma exacta queda propuesta, a {f'{err:.4f}'.replace('.', ',')} mm "
                       "de lo dibujado."}


def accept_stale(sk: dict, item: dict) -> tuple[dict, dict]:
    """Pone la entidad exacta propuesta en lugar de lo que volvió del dibujo (en un croquis nuevo)."""
    from . import edit as ED
    out = copy.deepcopy(sk)
    rep = ED._report()
    for i in item["ids"]:
        try:
            ED._remove(out, i, rep)
        except (KeyError, ValueError):
            pass
    rep["added"].append(add_inline(out, copy.deepcopy(item["entity"])))
    return out, rep


def _solve3(A, b):
    m = [row[:] + [v] for row, v in zip(A, b)]
    for i in range(3):
        piv = max(range(i, 3), key=lambda k: abs(m[k][i]))
        if abs(m[piv][i]) < 1e-300:
            raise ZeroDivisionError
        m[i], m[piv] = m[piv], m[i]
        for k in range(i + 1, 3):
            f = m[k][i] / m[i][i]
            m[k] = [x - f * y for x, y in zip(m[k], m[i])]
    x = [0.0] * 3
    for i in (2, 1, 0):
        x[i] = (m[i][3] - sum(m[i][j] * x[j] for j in range(i + 1, 3))) / m[i][i]
    return x


def from_vector(group: dict, parent_matrix=None, origin=None, units: str | None = None) -> tuple[dict, dict]:
    """Grupo (o capa) de VECTOR → croquis. `parent_matrix` = matriz del mundo del padre del grupo (la del propio
    grupo y la de cada hijo se aplican aquí). Informe: `exact` (ids que volvieron de su dato exacto), `changed`
    (nodos con `sketch` cuyo dibujo se editó: vuelven desde la Bézier), `converted` (dibujado a mano), `skipped`
    (tipos que no son geometría de croquis), `suggestions` (lo que parece un círculo, con su error) y `stale`: por
    cada nodo cuya entidad exacta ya no corresponde a lo que se ve (nodos movidos, Buscatrazos, simplificar…),
    manda lo que se ve y la entidad exacta queda **propuesta** con su error y un mensaje (`accept_stale` la pone)."""
    meta = group.get("sketch_meta") or {}
    units = units or meta.get("units", "mm")
    origin = origin if origin is not None else meta.get("origin", (0.0, 0.0))
    unit = tol.UNITS[units]
    sk = M.new_sketch(units)
    rep = {"exact": [], "changed": [], "converted": [], "skipped": [], "suggestions": [], "stale": []}
    to_mm = mul([1 / unit, 0, 0, 1 / unit, 0, 0], px_to_mm(origin))
    idx = PointIndex(sk)                    # buscar el punto que ya hay sin recorrer todo el croquis (un DXF grande)

    def walk(node, m):
        m = mul(m, node.get("transform", IDENT))
        if node.get("type") == "group":
            for ch in node.get("children", []):
                if ch.get("visible", True):
                    walk(ch, m)
            return
        full = mul(to_mm, m)
        data = node.get("sketch")
        if data and data.get("sig") == _sig(node):
            e = transform({k: v for k, v in data.items() if k not in ("v", "sig")}, full)
            rep["exact"].append(add_inline(sk, e, index=idx))
            return
        if data:
            rep["changed"].append(node.get("id"))
        ents = node_entities(node)
        if not ents:
            rep["skipped"].append(node.get("id"))
            return
        new_ids = []
        for e in ents:
            e = transform(e, full)
            nid = add_inline(sk, e, keep_id=False, index=idx)
            new_ids.append(nid)
            rep["converted"].append(nid)
            hint = looks_like_circle(e)
            if hint:
                rep["suggestions"].append({"id": nid, "kind": "circle", "c": list(hint[0]), "r": hint[1],
                                           "error": hint[2]})
        if data:
            rep["stale"].append(_stale(sk, node, data, full, new_ids))
    walk(group, parent_matrix or IDENT)
    for p in meta.get("points", []):
        add_inline(sk, transform(p, mul(to_mm, mul(parent_matrix or IDENT, group.get("transform", IDENT)))), index=idx)
    ids = {e["id"] for e in sk["entities"]}
    for k in ("constraints", "dims"):
        sk[k] = [copy.deepcopy(c) for c in meta.get(k, []) if all(r in ids for r in c.get("of", []))]
    return M.clean(sk), rep
