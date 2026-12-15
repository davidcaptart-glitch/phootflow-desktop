"""VECTOR: retoque de líneas (sin Qt), como en los programas de cómic: borrador vectorial (zona, línea entera o
hasta el cruce), corregir el grosor de un trazo de pincel y simplificar. Código propio.

Las «líneas» son los trazos de pincel, las líneas y los trazados sin relleno (las formas rellenas se recortan con
el Buscatrazos). Cada línea se recorre como una o varias «pistas»: una polilínea densa en coordenadas del mundo con
un parámetro `u` por punto (en un trazo de pincel, el índice en su línea central densa; en un trazado, número de
segmento + t de la Bézier, así que lo que queda conserva las curvas exactas). Borrar = quitar intervalos de `u`;
lo que queda se rehace como nodos nuevos (mismo estilo, mismo sitio en la pila).
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import numpy as np

import vector_brush as VB
import vector_geom as VG
import vector_model as VM

SAMPLES = 24  # muestras por segmento de Bézier


@dataclass
class Track:
    node: dict
    sub: int | None  # índice del subtrazado (None = trazo de pincel)
    xy: np.ndarray  # (n, 2) en el mundo
    u: np.ndarray  # (n,) parámetro
    closed: bool
    half: float  # medio grosor visible en el mundo (para tocarla por el borde)
    dense: np.ndarray | None = None  # trazo de pincel: línea central densa en local (n, 3)
    segs: list | None = None  # trazado: segmentos de Bézier en el mundo (para afinar los cortes)
    cut: list = field(default_factory=list)  # intervalos (a, b) de u que se borran


def erasable(n: dict) -> bool:
    t = n.get("type")
    if t in ("brush", "line"):
        return True
    return t == "path" and not (n.get("style") or {}).get("fill")


def lines(doc: dict, only_layer: str | None = None):
    """(nodo, matriz del mundo) de las líneas visibles y desbloqueadas."""
    out = []

    def rec(n, m):
        if not n.get("visible", True) or n.get("locked"):
            return
        mm = VG.mul(m, n.get("transform", VM.IDENTITY))
        if n["type"] == "group":
            for c in n.get("children", ()):
                rec(c, mm)
        elif erasable(n):
            out.append((n, mm))

    for lay in VM.layers(doc):
        if only_layer and lay["id"] != only_layer:
            continue
        rec(lay, list(VM.IDENTITY))
    return out


def brush_step(n: dict) -> float:
    return max(float(n.get("size", 1.0)) * 0.2, 0.25)


def tracks(n: dict, m) -> list[Track]:
    sc = VB.scale_of(m) or 1.0
    t = n.get("type")
    if t == "brush":
        d = VB.centerline(n.get("pts") or [], brush_step(n))
        if len(d) < 2:
            return []
        return [Track(n, None, VG.apply_pts(m, d[:, :2]), np.arange(len(d), dtype=float), False,
                      float(n.get("size", 1.0)) * sc / 2, dense=d)]
    st = n.get("style") or {}
    half = (st.get("stroke_w", 1.0) if st.get("stroke") else 0.0) * sc / 2
    out = []
    for k, sub in enumerate(VG.shape_subs(n)):
        segs = VG.segments(sub)
        if not segs:
            continue
        ts = np.linspace(0, 1, SAMPLES + 1)
        pts, us = [], []
        for j, seg in enumerate(segs):
            p0, p1, p2, p3 = [np.asarray(p, float) for p in seg]
            tt = ts if j == 0 else ts[1:]
            q = ((1 - tt) ** 3)[:, None] * p0 + (3 * (1 - tt) ** 2 * tt)[:, None] * p1 + \
                (3 * (1 - tt) * tt ** 2)[:, None] * p2 + (tt ** 3)[:, None] * p3
            pts.append(q)
            us.append(j + tt)
        wsegs = [tuple(tuple(VG.apply(m, *p)) for p in seg) for seg in segs]
        out.append(Track(n, k, VG.apply_pts(m, np.vstack(pts)), np.concatenate(us), bool(sub.get("closed")), half,
                         segs=wsegs))
    return out


def refine(tr: Track, u: float, x: float, y: float) -> float:
    """En un trazado, el parámetro exacto del punto de la curva más cercano a (x, y) cerca de u (Newton sobre la
    Bézier: entre muestras, t no avanza al mismo ritmo que la longitud)."""
    if tr.segs is None or not tr.segs:
        return u
    j = min(int(u), len(tr.segs) - 1)
    t = u - j
    p0, p1, p2, p3 = [np.asarray(p, float) for p in tr.segs[j]]
    P = np.array([x, y])
    for _ in range(8):
        s = 1 - t
        B = s ** 3 * p0 + 3 * s * s * t * p1 + 3 * s * t * t * p2 + t ** 3 * p3
        d1 = 3 * s * s * (p1 - p0) + 6 * s * t * (p2 - p1) + 3 * t * t * (p3 - p2)
        d2 = 6 * s * (p2 - 2 * p1 + p0) + 6 * t * (p3 - 2 * p2 + p1)
        f, df = (B - P) @ d1, d1 @ d1 + (B - P) @ d2
        if abs(df) < 1e-12:
            break
        t2 = min(1.0, max(0.0, t - f / df))
        if abs(t2 - t) < 1e-10:
            t = t2
            break
        t = t2
    return j + t


def _pt_at(tr: Track, u: float) -> tuple[float, float]:
    return float(np.interp(u, tr.u, tr.xy[:, 0])), float(np.interp(u, tr.u, tr.xy[:, 1]))


# ------------------------------------------------------------------ qué borrar
def _dist_to_polyline(xy: np.ndarray, cx: float, cy: float) -> np.ndarray:
    """Distancia del punto a cada segmento de la polilínea → (n-1,)."""
    a, b = xy[:-1], xy[1:]
    ab = b - a
    L2 = (ab ** 2).sum(1)
    L2[L2 < 1e-18] = 1e-18
    t = np.clip(((cx - a[:, 0]) * ab[:, 0] + (cy - a[:, 1]) * ab[:, 1]) / L2, 0, 1)
    px, py = a[:, 0] + ab[:, 0] * t, a[:, 1] + ab[:, 1] * t
    return np.hypot(px - cx, py - cy)


def touches(tr: Track, cx: float, cy: float, r: float) -> bool:
    if len(tr.xy) < 2:
        return False
    lo, hi = tr.xy.min(0) - r - tr.half, tr.xy.max(0) + r + tr.half
    if not (lo[0] <= cx <= hi[0] and lo[1] <= cy <= hi[1]):
        return False
    return bool(_dist_to_polyline(tr.xy, cx, cy).min() <= r + tr.half)


def circle_cut(tr: Track, cx: float, cy: float, r: float) -> None:
    """Añade a tr.cut los tramos de la línea central dentro del círculo (bordes exactos sobre cada segmento)."""
    r = r + tr.half * 0.5
    xy, u = tr.xy, tr.u
    d = np.hypot(xy[:, 0] - cx, xy[:, 1] - cy)
    inside = d <= r
    n = len(xy)

    def cross(i, j):  # parámetro donde el segmento i→j cruza el borde (i dentro, j fuera o al revés)
        a, b = xy[i], xy[j]
        ab = b - a
        f = a - (cx, cy)
        A = ab @ ab
        if A < 1e-18:
            return u[i]
        B = 2 * f @ ab
        C = f @ f - r * r
        disc = max(B * B - 4 * A * C, 0.0)
        s = math.sqrt(disc)
        cands = [x for x in ((-B - s) / (2 * A), (-B + s) / (2 * A)) if -1e-9 <= x <= 1 + 1e-9]
        t = min(cands, key=lambda x: abs(x - 0.5)) if cands else 0.5
        ue = u[i] + (u[j] - u[i]) * t
        if tr.segs is None:
            return ue
        # sobre la curva de verdad: el punto del círculo en el rayo desde el centro
        px, py = a + ab * t
        return refine(tr, ue, px, py)

    i = 0
    while i < n:
        if not inside[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and inside[j + 1]:
            j += 1
        a = u[0] if i == 0 else cross(i - 1, i)
        b = u[-1] if j == n - 1 else cross(j, j + 1)
        tr.cut.append((a, b))
        i = j + 1
    # un segmento que atraviesa el círculo sin dejar ninguna muestra dentro
    if not inside.any():
        ds = _dist_to_polyline(xy, cx, cy)
        k = int(np.argmin(ds))
        if ds[k] <= r:
            a, b = xy[k], xy[k + 1]
            ab = b - a
            f = a - (cx, cy)
            A = ab @ ab
            B, C = 2 * f @ ab, f @ f - r * r
            s = math.sqrt(max(B * B - 4 * A * C, 0.0))
            t0, t1 = sorted(((-B - s) / (2 * A), (-B + s) / (2 * A)))
            t0, t1 = max(t0, 0.0), min(t1, 1.0)
            if t1 > t0:
                tr.cut.append((u[k] + (u[k + 1] - u[k]) * t0, u[k] + (u[k + 1] - u[k]) * t1))


def _seg_intersections(P: np.ndarray, Q: np.ndarray, same: bool = False) -> np.ndarray:
    """Cruces de la polilínea P con la Q → parámetros fraccionarios sobre P (índice de punto + t)."""
    if len(P) < 2 or len(Q) < 2:
        return np.zeros(0)
    a, b = P[:-1], P[1:]
    c, d = Q[:-1], Q[1:]
    lo = np.minimum(c, d).min(0)
    hi = np.maximum(c, d).max(0)
    keep = (np.maximum(a, b)[:, 0] >= lo[0]) & (np.minimum(a, b)[:, 0] <= hi[0]) & \
           (np.maximum(a, b)[:, 1] >= lo[1]) & (np.minimum(a, b)[:, 1] <= hi[1])
    idx = np.nonzero(keep)[0]
    out = []
    for k0 in range(0, len(idx), 256):
        ii = idx[k0:k0 + 256]
        A, B = a[ii][:, None, :], b[ii][:, None, :]
        r = B - A
        s = (d - c)[None, :, :]
        den = r[..., 0] * s[..., 1] - r[..., 1] * s[..., 0]
        qp = c[None, :, :] - A
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (qp[..., 0] * s[..., 1] - qp[..., 1] * s[..., 0]) / den
            w = (qp[..., 0] * r[..., 1] - qp[..., 1] * r[..., 0]) / den
        ok = (np.abs(den) > 1e-12) & (t >= 0) & (t < 1) & (w >= 0) & (w <= 1)
        if same:  # consigo misma: sin los segmentos vecinos
            jj = np.arange(len(c))[None, :]
            ok &= np.abs(ii[:, None] - jj) > 1
        pi, pj = np.nonzero(ok)
        out.extend((ii[pi] + t[pi, pj]).tolist())
    return np.asarray(out)


def _exact_cross(a: Track, b: Track, u: float) -> float:
    """Cruce de dos trazados afinado alternando proyecciones (converge en pocas vueltas cerca del cruce)."""
    x, y = _pt_at(a, u)
    # parámetro aproximado en b: la muestra más cercana
    k = int(np.argmin(np.hypot(b.xy[:, 0] - x, b.xy[:, 1] - y)))
    ub = float(b.u[k])
    for _ in range(12):
        ub = refine(b, ub, x, y)
        x, y = _bez_pt(b, ub)
        u = refine(a, u, x, y)
        x, y = _bez_pt(a, u)
    return u


def _bez_pt(tr: Track, u: float) -> tuple[float, float]:
    if tr.segs is None:
        return _pt_at(tr, u)
    j = min(int(u), len(tr.segs) - 1)
    return VG.cubic_point(tr.segs[j], u - j)


def _u_at(tr: Track, f: float) -> float:
    i = min(int(f), len(tr.u) - 2)
    return float(tr.u[i] + (tr.u[i + 1] - tr.u[i]) * (f - i))


def cross_cut(target: Track, others: list[Track], cx: float, cy: float) -> None:
    """Borrar hasta el cruce: el tramo tocado, entre los cruces más cercanos (o los extremos)."""
    ds = _dist_to_polyline(target.xy, cx, cy)
    k = int(np.argmin(ds))
    a, b = target.xy[k], target.xy[k + 1]
    ab = b - a
    L2 = max(ab @ ab, 1e-18)
    u0 = _u_at(target, k + float(np.clip((np.array([cx, cy]) - a) @ ab / L2, 0, 1)))
    hits = []
    for o in others:
        fs = _seg_intersections(target.xy, o.xy, same=o is target)
        for f in fs:
            uu = _u_at(target, f)
            hits.append(refine(target, uu, *_pt_at(target, uu)) if o.segs is None else _exact_cross(target, o, uu))
    lo_u, hi_u = float(target.u[0]), float(target.u[-1])
    eps = 1e-6
    below = [h for h in hits if h < u0 - eps]
    above = [h for h in hits if h > u0 + eps]
    if not target.closed:
        target.cut.append((max(below) if below else lo_u, min(above) if above else hi_u))
        return
    if not hits:
        target.cut.append((lo_u, hi_u))
        return
    a_ = max(below) if below else max(hits)
    b_ = min(above) if above else min(hits)
    if a_ < b_:
        target.cut.append((a_, b_))
    else:  # da la vuelta por el cierre
        target.cut += [(a_, hi_u), (lo_u, b_)]


# ------------------------------------------------------------------ lo que queda
def _merge(iv, lo, hi):
    iv = sorted((max(lo, a), min(hi, b)) for a, b in iv if b > a)
    out = []
    for a, b in iv:
        if out and a <= out[-1][1] + 1e-9:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def kept(tr: Track, min_len: float = 1e-3) -> list[list[tuple[float, float]]] | None:
    """Tramos que quedan: lista de piezas, cada una lista de rangos (s, e) de u (dos si da la vuelta por el
    cierre). None = la pista no cambia."""
    lo, hi = float(tr.u[0]), float(tr.u[-1])
    cut = _merge(tr.cut, lo, hi)
    if not cut:
        return None
    keep, x = [], lo
    for a, b in cut:
        if a - x > min_len:
            keep.append((x, a))
        x = b
    if hi - x > min_len:
        keep.append((x, hi))
    pieces = [[k] for k in keep]
    if tr.closed and len(pieces) >= 2 and keep[0][0] == lo and keep[-1][1] == hi:
        pieces = [[keep[-1], keep[0]]] + pieces[1:-1]
    # sin restos más cortos que el propio grosor de la línea (no se verían y estorban)
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(tr.xy, axis=0).T))])
    length = lambda a, b: float(np.interp(b, tr.u, s) - np.interp(a, tr.u, s))  # noqa: E731
    min_w = max(tr.half, 0.25)
    return [pc for pc in pieces if sum(length(a, b) for a, b in pc) >= min_w]


def _bezier_range(segs, s: float, e: float) -> list[tuple]:
    out = []
    j0 = int(math.floor(s))
    j1 = max(j0, int(math.ceil(e)) - 1)
    for j in range(j0, j1 + 1):
        if j >= len(segs):
            break
        seg = segs[j]
        ta = s - j if j == j0 else 0.0
        tb = e - j if j == j1 else 1.0
        ta, tb = max(0.0, ta), min(1.0, tb)
        if tb - ta < 1e-9:
            continue
        if tb < 1.0:
            seg = VG.split_cubic(seg, tb)[0]
        if ta > 0.0:
            seg = VG.split_cubic(seg, ta / tb)[1]
        out.append(seg)
    return out


def _sub_from_beziers(bz) -> dict:
    nodes = [{"p": list(bz[0][0]), "i": list(bz[0][0]), "o": list(bz[0][1])}]
    for s in bz:
        nodes[-1]["o"] = list(s[1])
        nodes.append({"p": list(s[3]), "i": list(s[2]), "o": list(s[3])})
    return {"nodes": nodes, "closed": False}


def _dense_range(d: np.ndarray, s: float, e: float) -> np.ndarray:
    def at(f):
        i = min(int(f), len(d) - 2)
        return d[i] + (d[i + 1] - d[i]) * (f - i)
    inner = d[int(math.floor(s)) + 1:int(math.ceil(e))]
    return np.vstack([at(s), inner, at(e)])


def _clone(n: dict, **vals) -> dict:
    c = {k: copy.deepcopy(v) for k, v in n.items() if k not in vals}
    c.update(vals)
    c["id"] = VM.new_id()
    return c


def rebuild(node: dict, trs: list[Track]) -> list[dict] | None:
    """Nodos que sustituyen al nodo tras los cortes de sus pistas (lista vacía = desaparece; None = igual)."""
    res = [(tr, kept(tr)) for tr in trs]
    if all(p is None for _, p in res):
        return None
    t = node["type"]
    if t == "brush":
        tr, pieces = res[0]
        out = []
        tol = max(brush_step(node) * 0.15, 0.02)
        for pc in pieces:
            pts = np.vstack([_dense_range(tr.dense, s, e) for s, e in pc])
            if len(pts) < 2 or np.hypot(*(pts[-1, :2] - pts[0, :2])) + np.abs(np.diff(pts[:, :2], axis=0)).sum() \
                    < brush_step(node) * 0.5:
                continue
            out.append(_clone(node, pts=VB.simplify(pts.tolist(), tol)))
        return out
    subs_all = VG.shape_subs(node)
    new_subs = []  # (sub, de una pieza)
    for tr, pieces in res:
        sub = subs_all[tr.sub]
        if pieces is None:
            new_subs.append(copy.deepcopy(sub))
            continue
        segs = VG.segments(sub)
        for pc in pieces:
            bz = [b for s, e in pc for b in _bezier_range(segs, s, e)]
            if bz:
                new_subs.append(_sub_from_beziers(bz))
    if t == "line":
        out = []
        for s in new_subs:
            a, b = s["nodes"][0]["p"], s["nodes"][-1]["p"]
            out.append(_clone(node, x1=a[0], y1=a[1], x2=b[0], y2=b[1]))
        return out
    if len(subs_all) == 1:  # un trazado de una pieza se parte en trazados sueltos
        return [_clone(node, subs=[s]) for s in new_subs]
    return [_clone(node, subs=new_subs)] if new_subs else []


# ------------------------------------------------------------------ operaciones sobre el documento
def replace(tx, doc: dict, node: dict, new_nodes: list[dict]) -> None:
    """Sustituye el nodo por los nuevos en su sitio de la pila."""
    _n, par, idx = VM.find(doc, node["id"])
    if par is None:
        return
    tx.remove(par["children"], node)
    for k, nn in enumerate(new_nodes):
        tx.insert(par["children"], idx + k, nn)


def erase_circle(tx, doc: dict, cx: float, cy: float, r: float, layer: str | None = None) -> int:
    """Borrador de zona. Devuelve cuántas líneas cambió."""
    k = 0
    for n, m in lines(doc, layer):
        trs = tracks(n, m)
        hit = False
        for tr in trs:
            if touches(tr, cx, cy, r):
                circle_cut(tr, cx, cy, r)
                hit = hit or bool(tr.cut)
        if not hit:
            continue
        new = rebuild(n, trs)
        if new is not None:
            replace(tx, doc, n, new)
            k += 1
    return k


def erase_capsule(tx, doc: dict, x0, y0, x1, y1, r: float, layer: str | None = None) -> int:
    """El borrador de zona a lo largo de un movimiento (sin huecos aunque el ratón vaya deprisa)."""
    L = math.hypot(x1 - x0, y1 - y0)
    k = max(1, int(L / max(r * 0.5, 1e-6)))
    tot = 0
    for i in range(1, k + 1):
        t = i / k
        tot += erase_circle(tx, doc, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, layer)
    return tot


def lines_at(doc: dict, cx: float, cy: float, r: float, layer: str | None = None) -> list[dict]:
    return [n for n, m in lines(doc, layer) if any(touches(tr, cx, cy, r) for tr in tracks(n, m))]


def erase_lines(tx, doc: dict, cx: float, cy: float, r: float, layer: str | None = None) -> int:
    """Borrador de línea entera."""
    hit = lines_at(doc, cx, cy, r, layer)
    for n in hit:
        replace(tx, doc, n, [])
    return len(hit)


def erase_to_cross(tx, doc: dict, cx: float, cy: float, r: float, layer: str | None = None) -> bool:
    """Borrar hasta el cruce: el tramo de la línea más cercana entre las líneas que la cruzan."""
    allt = [(n, tracks(n, m)) for n, m in lines(doc, layer)]
    best = None
    for n, trs in allt:
        for tr in trs:
            if touches(tr, cx, cy, r):
                dd = float(_dist_to_polyline(tr.xy, cx, cy).min())
                if best is None or dd < best[0]:
                    best = (dd, n, tr, trs)
    if best is None:
        return False
    _d, n, tr, trs = best
    others = [o for _n, ts in allt for o in ts]
    cross_cut(tr, others, cx, cy)
    new = rebuild(n, trs)
    if new is None:
        return False
    replace(tx, doc, n, new)
    return True


# ------------------------------------------------------------------ grosor y simplificar
def flat_pressure(n: dict, headroom: float = 2.0) -> tuple[dict, list, float]:
    """Pincel con «grosor sin presión» = 0 y la presión de cada punto rehecha para que se vea igual: así la
    presión controla todo el grosor y se puede corregir a mano. El tamaño se multiplica por `headroom` (y la
    presión baja a la par) para poder engordar por encima del máximo. → (pincel, puntos, tamaño)."""
    prm = VB.params_of(n.get("brush"))
    mn, g = float(prm["min"]), max(0.05, float(prm["gamma"]))
    b = dict(n.get("brush") or {}, min=0.0)
    pts = [[x, y, ((mn + (1 - mn) * min(max(p, 0.0), 1.0) ** g) / headroom) ** (1 / g)]
           for x, y, p in n.get("pts", [])]
    return b, pts, float(n.get("size", 1.0)) * headroom


def fit_size(pts: list, size: float, brush: dict) -> tuple[list, float]:
    """Tras corregir el grosor: el tamaño vuelve a ser el del punto más grueso (presión 1), sin cambiar nada."""
    g = max(0.05, float(VB.params_of(brush)["gamma"]))
    f = [max(p, 0.0) ** g for _x, _y, p in pts]
    top = max(f, default=0.0)
    if top <= 1e-9:
        return pts, size
    return [[x, y, (fi / top) ** (1 / g)] for (x, y, _p), fi in zip(pts, f)], size * top


def densify(n: dict) -> list:
    """Línea central densa (para corregir el grosor punto a punto); la forma no cambia."""
    return VB.centerline(n.get("pts") or [], brush_step(n)).tolist()


def adjust_width(pts: list, m, cx: float, cy: float, r: float, amount: float) -> bool:
    """Engorda (amount > 0) o adelgaza los puntos bajo el pincel de retoque (en el mundo, con caída suave).
    Cambia pts en su sitio (una copia que luego se guarda con el historial). → si tocó alguno."""
    if not pts:
        return False
    a = np.asarray(pts, float)
    w = VG.apply_pts(m, a[:, :2])
    d = np.hypot(w[:, 0] - cx, w[:, 1] - cy)
    f = np.clip(1 - (d / max(r, 1e-9)) ** 2, 0, 1) ** 2  # campana: suave en el borde del pincel
    if not (f > 0).any():
        return False
    k = np.clip(abs(amount) * f, 0.0, 1.0)
    # hacia el límite sin pasarlo: cada pasada recorre una parte de lo que queda (los bordes, menos)
    a[:, 2] = a[:, 2] + (1.0 - a[:, 2]) * k if amount > 0 else a[:, 2] * (1.0 - k)
    for i in np.nonzero(f > 0)[0]:
        pts[i][2] = float(a[i, 2])
    return True


def simplify_subs(subs: list[dict], tol: float) -> list[dict]:
    """Menos nodos con la misma forma: se reajusta cada tramo entre esquinas marcadas (ángulo > 35°)."""
    out = []
    for sub in subs:
        ns = sub["nodes"]
        segs = VG.segments(sub)
        if len(ns) < 3 or not segs:
            out.append(copy.deepcopy(sub))
            continue
        closed = bool(sub.get("closed"))

        def sharp(k):
            nd = ns[k]
            if not closed and k in (0, len(ns) - 1):
                return True
            i = np.subtract(nd["p"], nd["i"]) if nd["i"] != nd["p"] else np.subtract(nd["p"], ns[k - 1]["p"])
            o = np.subtract(nd["o"], nd["p"]) if nd["o"] != nd["p"] else np.subtract(ns[(k + 1) % len(ns)]["p"],
                                                                                    nd["p"])
            li, lo_ = np.hypot(*i), np.hypot(*o)
            if li < 1e-9 or lo_ < 1e-9:
                return True
            return float(i @ o / (li * lo_)) < math.cos(math.radians(35))

        breaks = [k for k in range(len(ns)) if sharp(k)]
        if closed and not breaks:
            breaks = [0]
        runs = []
        if closed:
            for a_, b_ in zip(breaks, breaks[1:] + [breaks[0] + len(ns)]):
                runs.append([j % len(segs) for j in range(a_, b_)])
        else:
            for a_, b_ in zip(breaks, breaks[1:]):
                runs.append(list(range(a_, b_)))
        nodes: list[dict] = []
        for run in runs:
            pts = []
            for j in run:
                for t in np.linspace(0, 1, SAMPLES + 1)[(1 if pts else 0):]:
                    pts.append(VG.cubic_point(segs[j], float(t)))
            if len(run) == 1:  # un solo segmento: ya es lo más simple
                s = segs[run[0]]
                fit = [{"p": list(s[0]), "i": list(s[0]), "o": list(s[1])},
                       {"p": list(s[3]), "i": list(s[2]), "o": list(s[3])}]
            else:
                fit = VG.fit_curve(pts, tol)[0]["nodes"]
            if nodes:
                nodes[-1]["o"] = fit[0]["o"]
                nodes.extend(fit[1:])
            else:
                nodes.extend(fit)
        if closed and len(nodes) > 2:
            last = nodes.pop()
            nodes[0]["i"] = last["i"]
        s2 = {"nodes": nodes, "closed": closed}
        out.append(s2 if len(nodes) < len(ns) else copy.deepcopy(sub))
    return out


def simplify_values(n: dict, tol: float) -> dict:
    """Valores nuevos de un nodo simplificado ({} si no hay nada que simplificar)."""
    t = n.get("type")
    if t == "brush":
        pts = n.get("pts") or []
        new = VB.simplify(pts, tol, ptol=0.08)
        return {"pts": new} if len(new) < len(pts) else {}
    if t == "path":
        subs = simplify_subs(n.get("subs", []), tol)
        if sum(len(s["nodes"]) for s in subs) < sum(len(s["nodes"]) for s in n.get("subs", [])):
            return {"subs": subs}
    return {}


def node_count(n: dict) -> int:
    if n.get("type") == "brush":
        return len(n.get("pts") or [])
    return sum(len(s["nodes"]) for s in n.get("subs", [])) if n.get("type") == "path" else 0
