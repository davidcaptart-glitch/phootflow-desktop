"""VECTOR: entrelazar trazos — nudos, anillos y cintas que pasan por encima y por debajo (QtGui, sin ventanas).

Un entrelazado es un grupo normal con `g["weave"]` = {v, gap, color, x}. Sus hijos son **los dibujos de siempre**, que se siguen
moviendo y cambiando; el último hijo es un grupo «Cruces» (`weave_patch`) que PhootFlow rehace solo al cerrar cada paso: en cada cruce
donde pasa por encima el que está debajo, el trozo de ese dibujo; y, si hay separación, un borde del color del papel. Son trazados
normales, así que SVG, PDF, EPS y DXF los llevan sin saber nada de esto.

`x` = [{a, b, p, over}]: un cruce entre los hijos con esas marcas (`weave_k`; la misma dos veces = se cruza consigo mismo), dónde está
(coordenadas del grupo) y si pasa por encima el segundo hilo (True). Al mover algo, cada cruce busca el suyo por cercanía y conserva quién
pasa por encima; los cruces nuevos siguen alternando.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QPolygonF, QTransform

import vector_geom as VG
import vector_model as VM
import vector_paint as VP

ATTR, PATCH_ATTR = "data-pf-weave", "data-pf-weave-patch"
MAX_CROSS = 400                    # más cruces que esto no es un nudo: se deja como está
FINE = 0.01                        # lo que un borde puede apartarse del exacto, en unidades del dibujo
SKIP = ("image", "raster")


def strands(g: dict) -> list[dict]:
    return [c for c in g.get("children", ()) if not c.get("weave_patch")]


def patch_of(g: dict) -> dict | None:
    return next((c for c in g.get("children", ()) if c.get("weave_patch")), None)


def of(doc: dict, ids) -> dict | None:
    """El entrelazado elegido, o el que contiene lo elegido."""
    for i in ids or ():
        n = VM.find(doc, i)[0]
        for g in [n] + VM.parent_chain(doc, i)[::-1]:
            if g and g.get("weave"):
                return g
    return None


def clean(w) -> dict | None:
    try:
        c = VP.normalize(w.get("color") or "#FFFFFF")
        sig = {"sig": w["sig"]} if isinstance(w.get("sig"), str) else {}
        return {**sig, "v": 1, "gap": min(1000.0, max(0.0, float(w.get("gap", 0)))), "color": c if isinstance(c, str) else "#FFFFFF",
                "x": [{"a": str(x["a"]), "b": str(x["b"]), "p": [float(x["p"][0]), float(x["p"][1])], "over": bool(x["over"])}
                      for x in w.get("x", ())[:MAX_CROSS]]}
    except (TypeError, ValueError, KeyError, AttributeError, IndexError):
        return None


# ------------------------------------------------------------------ áreas: lo que cubre cada dibujo

def _q(m) -> QTransform:
    return QTransform(*m)


def _leaves(n: dict, m=None):
    """Las hojas visibles que se pueden entrelazar, con su matriz hasta el grupo y su opacidad."""
    if not n.get("visible", True):
        return
    M = VG.mul(m or VM.IDENTITY, n.get("transform", VM.IDENTITY))
    if n.get("type") == "group":
        for c in n.get("children", ()):
            for leaf, lm, op in _leaves(c, M):
                yield leaf, lm, op * n.get("opacity", 1.0)
    elif n.get("type") not in SKIP:
        yield n, M, n.get("opacity", 1.0)


def _stroke_area(n: dict, path: QPainterPath, k: float) -> QPainterPath | None:
    """El trazo de `n` como relleno; `path` va k veces ampliado."""
    import vector_offset as VOFF
    import vector_width as VW
    st = n.get("style") or {}
    w = float(st.get("stroke_w", 0) or 0)
    if not st.get("stroke") or w <= 0 or n.get("type") == "brush":
        return None
    if VW.has_profile(st) and n.get("type") != "text":
        return VW.outline_qpath(path, st, w * k)
    dash = [v / w for v in st.get("dash") or []]
    return VOFF._stroker(w * k, st.get("cap", "butt"), st.get("join", "miter"), 4.0, dash).createStroke(path)


def _thin(p: QPainterPath, eps: float) -> QPainterPath:
    """El área en polígonos con los puntos justos (sin apartarse más de `eps`): las cuentas de Qt van con el número de puntos."""
    import cv2
    out = QPainterPath()
    out.setFillRule(Qt.WindingFill)
    for poly in p.simplified().toSubpathPolygons():
        a = np.array([[q.x(), q.y()] for q in poly], np.float32)
        if len(a) > 1 and np.allclose(a[0], a[-1]):
            a = a[:-1]
        a = cv2.approxPolyDP(a[:, None], eps, True)[:, 0] if len(a) > 3 else a
        if len(a) > 2:
            out.addPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in a]))
            out.closeSubpath()
    return out


def _areas(n: dict, S: float) -> list[tuple]:
    """[(área en el espacio de trabajo, pintura, hoja, matriz, opacidad)] de abajo arriba."""
    import vector_render as VR
    out = []
    for leaf, m, op in _leaves(n):
        d = VG.decompose(m)
        k = max(1e-6, S * max(abs(d["sx"]), abs(d["sy"])))                # se trocea ya a su tamaño: curvas finas
        big = QTransform(k, 0, 0, k, 0, 0).map(VR.node_qpath(leaf))
        T = _q(VG.mul(VG.mul([S, 0, 0, S, 0, 0], m), [1 / k, 0, 0, 1 / k, 0, 0]))
        st = leaf.get("style") or {}
        if st.get("fill") and leaf.get("type") != "line":
            big.setFillRule(Qt.OddEvenFill if st.get("fill_rule") == "evenodd" else Qt.WindingFill)
            out.append((_thin(T.map(big), S * FINE), st["fill"], leaf, m, op))
        s = _stroke_area(leaf, big, k)
        if s is not None:
            s.setFillRule(Qt.WindingFill)
            out.append((_thin(T.map(s), S * FINE), st["stroke"], leaf, m, op))
    return out


def _union(paths) -> QPainterPath:
    out = QPainterPath()
    for p in paths:
        out = p if out.isEmpty() else out.united(p)
    return out


def _grow(p: QPainterPath, d: float) -> QPainterPath:
    if d <= 0:
        return p
    p = _thin(p, d * 0.1)
    s = QPainterPathStroker()
    s.setWidth(2 * d)
    s.setJoinStyle(Qt.RoundJoin)
    s.setCapStyle(Qt.RoundCap)
    o = s.createStroke(p)
    o.setFillRule(Qt.WindingFill)
    return _thin(p.united(o.simplified()), d * 0.05)


def _pieces(p: QPainterPath, least: float) -> list[QPainterPath]:
    """Los trozos sueltos de un área (sus agujeros no cuentan)."""
    polys = []
    for poly in p.simplified().toSubpathPolygons():
        a = np.array([[q.x(), q.y()] for q in poly])
        if len(a) < 3 or 0.5 * abs(np.dot(a[:, 0], np.roll(a[:, 1], -1)) - np.dot(a[:, 1], np.roll(a[:, 0], -1))) < least:
            continue
        q = QPainterPath()
        q.addPolygon(poly)
        q.closeSubpath()
        polys.append((q, QPointF(*a[0])))
    return [q for q, at in polys if not any(o is not q and o.contains(at) and o.contains(q.boundingRect()) for o, _ in polys)]


def _inside(p: QPainterPath) -> tuple[float, float]:
    """Un punto bien dentro del área (el centro de la caja de un cruce largo y curvo puede caer fuera)."""
    r, c = p.boundingRect(), p.boundingRect().center()
    best = None
    for poly in p.toSubpathPolygons():
        a = np.array([[q.x(), q.y()] for q in poly])
        for f in (0.5, 0.4, 0.6, 0.25, 0.75):
            y = r.top() + r.height() * f + 1e-7
            z = np.roll(a, -1, 0)
            k = (a[:, 1] > y) != (z[:, 1] > y)
            xs = np.sort(a[k, 0] + (y - a[k, 1]) * (z[k, 0] - a[k, 0]) / (z[k, 1] - a[k, 1]))
            for x0, x1 in zip(xs[::2], xs[1::2]):
                score = (x1 - x0) - 0.5 * math.hypot((x0 + x1) / 2 - c.x(), y - c.y())
                if best is None or score > best[0]:
                    best = (score, (x0 + x1) / 2, y)
    return (best[1], best[2]) if best else (c.x(), c.y())


# ------------------------------------------------------------------ hilos: por dónde va cada uno

def _tracks(n: dict) -> list[tuple[np.ndarray, bool, dict, list]]:
    """[(puntos en el grupo, cerrado, hoja, matriz)] de cada hilo del dibujo."""
    out = []
    for leaf, m, _op in _leaves(n):
        if leaf.get("type") == "brush":
            subs = [{"pts": np.array([p[:2] for p in leaf["pts"]], float), "closed": False}]
        else:
            subs = []
            for s in VG.shape_subs(leaf):
                pts = []
                for seg in VG.segments(s):
                    seg = [np.asarray(v, float) for v in seg]
                    L = sum(np.hypot(*(b - a)) for a, b in zip(seg, seg[1:]))
                    chord = np.hypot(*(seg[3] - seg[0]))
                    t = np.linspace(0, 1, 2 if L - chord < 1e-9 else 33)[:, None]
                    pts.append(((1 - t) ** 3 * seg[0] + 3 * (1 - t) ** 2 * t * seg[1] + 3 * (1 - t) * t * t * seg[2] + t ** 3 * seg[3])
                               if len(t) > 2 else np.array([seg[0], seg[3]]))
                if pts:
                    subs.append({"pts": np.concatenate([pts[0]] + [p[1:] for p in pts[1:]]), "closed": bool(s.get("closed"))})
        for s in subs:
            if len(s["pts"]) > 1:
                out.append((VG.apply_pts(m, s["pts"]), s["closed"], leaf, m))
    return out


def _lengths(p: np.ndarray) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])


def _cross(p: np.ndarray, q: np.ndarray, same: bool, closed: bool):
    """Cruces de dos polilíneas: [(largo en p, largo en q, punto, seno del ángulo)]."""
    a, r, c, s = p[:-1], np.diff(p, axis=0), q[:-1], np.diff(q, axis=0)
    lp, lq = _lengths(p), _lengths(q)
    out = []
    for i in range(len(a)):
        lo = i + 2 if same else 0
        cc, ss = c[lo:], s[lo:]
        if same and closed and i == 0:
            cc, ss = cc[:-1], ss[:-1]                                      # el último tramo de un cerrado toca al primero
        if not len(cc):
            continue
        den = r[i, 0] * ss[:, 1] - r[i, 1] * ss[:, 0]
        w = cc - a[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (w[:, 0] * ss[:, 1] - w[:, 1] * ss[:, 0]) / den
            u = (w[:, 0] * r[i, 1] - w[:, 1] * r[i, 0]) / den
        for j in np.nonzero((np.abs(den) > 1e-12) & (t >= 0) & (t < 1) & (u >= 0) & (u < 1))[0]:
            lr, ls = np.hypot(*r[i]), np.hypot(*ss[j])
            out.append((lp[i] + t[j] * lr, lq[lo + j] + u[j] * ls, a[i] + t[j] * r[i], abs(den[j]) / (lr * ls)))
    return out


def _cut(p: np.ndarray, closed: bool, at: float, h: float) -> np.ndarray:
    """El tramo de `at − h` a `at + h` de la polilínea."""
    L = _lengths(p)
    total = L[-1]
    if closed:
        h = min(h, total * 0.49)
        p, L = np.concatenate([p[:-1], p[:-1], p]), np.concatenate([L[:-1] - total, L[:-1], L + total])
    a, b = max(at - h, L[0]), min(at + h, L[-1])
    keep = (L > a + 1e-9) & (L < b - 1e-9)
    end = [np.array([np.interp(v, L, p[:, 0]), np.interp(v, L, p[:, 1])]) for v in (a, b)]
    return np.vstack([end[0], p[keep], end[1]])


def _poly(p: np.ndarray, S: float) -> QPainterPath:
    q = QPainterPath(QPointF(*(p[0] * S)))
    for x, y in p[1:] * S:
        q.lineTo(x, y)
    return q


# ------------------------------------------------------------------ cruces

def _mean_scale(m) -> float:
    return math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0


def _self_strand(leaf: dict) -> bool:
    """¿Puede cruzarse consigo mismo? Solo un trazo seguido, de un grosor y sin relleno."""
    import vector_width as VW
    st = leaf.get("style") or {}
    return (leaf.get("type") in ("path", "polygon") and bool(st.get("stroke")) and not st.get("fill") and not st.get("dash")
            and float(st.get("stroke_w", 0) or 0) > 0 and not VW.has_profile(st))


def _scale(size: float) -> float:
    return min(max(8000.0 / size, 8.0), 40000.0 / size)


def _find(kids: list[dict], S: float):
    """Todos los cruces: [{a, b, p, …lo que hace falta para pintarlo}], en el orden de los hijos."""
    areas = [_areas(c, S) for c in kids]
    full = [_union([a[0] for a in ar]) for ar in areas]
    out = []
    for i in range(len(kids)):
        for j in range(i + 1, len(kids)):
            if not full[i].boundingRect().intersects(full[j].boundingRect()):
                continue
            for r in _pieces(full[i].intersected(full[j]), (0.2 * S) ** 2):
                cx, cy = _inside(r)
                out.append({"a": kids[i]["weave_k"], "b": kids[j]["weave_k"], "p": [float(cx) / S, float(cy) / S], "i": i, "j": j, "r": r})
                if len(out) > MAX_CROSS:
                    return None, areas, full
    for i, c in enumerate(kids):
        if c.get("type") == "group":
            continue
        tr = _tracks(c)
        for ti, (p, cl, leaf, m) in enumerate(tr):
            for tj in range(ti, len(tr)):
                if not _self_strand(leaf):
                    continue
                q, cl2 = tr[tj][:2]
                for u, v, at, sin in _cross(p, q, ti == tj, cl):
                    out.append({"a": c["weave_k"], "b": c["weave_k"], "p": [float(at[0]), float(at[1])], "i": i, "j": i,
                                "u": u, "v": v, "sin": max(0.15, sin), "t": (tr[ti], tr[tj])})
                    if len(out) > MAX_CROSS:
                        return None, areas, full
    return out, areas, full


def _alternate(xs: list[dict], kids: list[dict]) -> None:
    """Pone quién pasa por encima en los cruces que aún no lo tienen: siguiendo cada hilo, una vez por encima y otra por debajo."""
    along: dict[tuple, list] = {}
    for x in xs:
        if x["a"] == x["b"]:
            ids = [id(t[0]) for t in x["t"]]
            along.setdefault((x["i"], ids[0]), []).append((x["u"], x, 0, x["t"][0][1]))
            along.setdefault((x["i"], ids[1]), []).append((x["v"], x, 1, x["t"][1][1]))
    tracks = {i: _tracks(c) for i, c in enumerate(kids)}
    for i, tr in list(tracks.items()):                                     # los mismos hilos que usó _find, por su sitio
        used = [t for x in xs if x["a"] == x["b"] and x["i"] == i for t in x["t"]]
        tracks[i] = [next((u for u in used if u[2] is t[2] and u[0].shape == t[0].shape and np.array_equal(u[0], t[0])), t) for t in tr]
    for x in xs:
        if x["a"] == x["b"]:
            continue
        for side, i in ((0, x["i"]), (1, x["j"])):
            best = None
            for t in tracks[i]:
                p = t[0]
                d = np.diff(p, axis=0)
                ll = np.maximum((d ** 2).sum(1), 1e-12)
                k = np.clip(((np.asarray(x["p"]) - p[:-1]) * d).sum(1) / ll, 0, 1)
                far = np.hypot(*(p[:-1] + d * k[:, None] - x["p"]).T)
                n = int(far.argmin())
                if best is None or far[n] < best[0]:
                    best = (far[n], _lengths(p)[n] + k[n] * math.sqrt(ll[n]), t)
            if best:
                along.setdefault((i, id(best[2][0])), []).append((best[1], x, side, best[2][1]))
    near: dict[int, list] = {}
    for run in along.values():
        run.sort(key=lambda r: r[0])
        for (_, x, s, closed), (_, y, z, _c) in zip(run, run[1:] + (run[:1] if len(run) > 2 and run[0][3] else [])):
            near.setdefault(id(x), []).append((y, s == z))                 # seguidos en el mismo hilo: al revés uno del otro
            near.setdefault(id(y), []).append((x, s == z))
    todo = [x for x in xs if "over" in x] + xs
    for first in todo:
        first.setdefault("over", False)
        queue = [first]
        while queue:
            x = queue.pop(0)
            for y, same_side in near.get(id(x), ()):
                if "over" not in y:
                    y["over"] = (not x["over"]) if same_side else x["over"]
                    queue.append(y)


def _match(xs: list[dict], old: list[dict], reach: float) -> None:
    """Los cruces que ya estaban conservan quién pasa por encima: cada uno busca el suyo por cercanía."""
    pairs = sorted((math.dist(x["p"], o["p"]), i, k) for i, x in enumerate(xs) for k, o in enumerate(old)
                   if (x["a"], x["b"]) in ((o["a"], o["b"]), (o["b"], o["a"])))
    got, used = set(), set()
    for d, i, k in pairs:
        if d <= reach and i not in got and k not in used:
            got.add(i)
            used.add(k)
            o = old[k]
            xs[i]["over"] = o["over"] if xs[i]["a"] == o["a"] else not o["over"]


# ------------------------------------------------------------------ los trozos que se pintan encima

def _repaint(v, leaf: dict, subs: list[dict]):
    """La misma pintura en un trozo: los degradados y patrones van con la caja del dibujo entero."""
    if not isinstance(v, dict):
        return v
    import vector_render as VR
    b0, b1 = VR.geometry_box(leaf), VG.subs_bbox(subs)
    if b0 is None or b1 is None:
        return copy.deepcopy(v)
    if VP.is_pattern(v):
        return dict(copy.deepcopy(v), dx=v.get("dx", 0.0) + b0[0] - b1[0], dy=v.get("dy", 0.0) + b0[1] - b1[1])
    w0, h0, w1, h1 = b0[2] - b0[0] or 1, b0[3] - b0[1] or 1, b1[2] - b1[0] or 1, b1[3] - b1[1] or 1
    return VP.bbox_transform(copy.deepcopy(v), [w0 / w1, 0, 0, h0 / h1, (b0[0] - b1[0]) / w1, (b0[1] - b1[1]) / h1])


def _path_node(area: QPainterPath, S: float, paint, name: str, leaf=None, m=None, op: float = 1.0) -> dict | None:
    import vector_offset as VOFF
    if area.isEmpty():
        return None
    r = area.boundingRect()                                               # cada trozo, a su tamaño de trabajo: curvas finas
    if r.width() <= 0 or r.height() <= 0:
        return None
    k = max(1.0, 1500.0 / max(r.width(), r.height()))
    T = QTransform(k, 0, 0, k, -r.left() * k, -r.top() * k)
    back = VG.mul([1 / S, 0, 0, 1 / S, 0, 0], [1 / k, 0, 0, 1 / k, r.left(), r.top()])
    subs = VOFF._clean(T.map(area), VG.mul(VG.inv(m), back) if m else back)
    if not subs:
        return None
    n = VM.path(subs, VM.style(fill=_repaint(paint, leaf, subs) if leaf else paint, stroke=None, fill_rule="evenodd"), name)
    n["transform"] = list(m) if m else list(VM.IDENTITY)
    n["opacity"] = op
    return n


def build(kids: list[dict], w: dict) -> tuple[list[dict], list[dict]]:
    """(cruces al día, trozos que se pintan encima)."""
    boxes = [b for b in (VG.node_bbox(c) for c in kids) if b]
    if len(boxes) < 1:
        return [], []
    x0, y0, x1, y1 = (f(b[i] for b in boxes) for i, f in enumerate((min, min, max, max)))
    size = max(x1 - x0, y1 - y0, 1e-6)
    S = _scale(size)
    xs, areas, full = _find(kids, S)
    if not xs:
        return ([], []) if xs is not None else (w["x"], [])
    _match(xs, w["x"], size * 0.5)
    _alternate(xs, kids)
    gap, out = w["gap"], []
    for x in xs:
        if "r" in x:
            top, low = (x["j"], x["i"]) if not x["over"] else (x["i"], x["j"])
            # over = False: pasa por encima el que ya está más arriba en las capas
            if gap > 0:
                near = _grow(x["r"], (3 * gap + 1) * S)
                out.append(_path_node(full[low].intersected(_grow(full[top].intersected(_grow(near, gap * S)), gap * S)).intersected(near),
                                      S, w["color"], "Separación"))
            if gap > 0 or x["over"]:
                reg = _grow(x["r"], min(1.0, size * 0.002) * S)
                for area, paint, leaf, m, op in areas[top]:
                    out.append(_path_node(area.intersected(reg), S, paint, leaf.get("name", ""), leaf, m, op))
        elif gap > 0:                                                     # se cruza consigo mismo: sin separación no se vería nada
            t, u = (x["t"][1], x["v"]) if not x["over"] else (x["t"][0], x["u"])
            t2, u2 = (x["t"][0], x["u"]) if not x["over"] else (x["t"][1], x["v"])
            leaf, m = t[2], t[3]
            sw = float(leaf["style"]["stroke_w"]) * _mean_scale(m)
            h = (sw / 2 + gap) * (1 + math.sqrt(max(0.0, 1 - x["sin"] ** 2))) / x["sin"] + sw * 0.05

            def band(track, at, half, width):
                s = QPainterPathStroker()
                s.setWidth(width * S)
                s.setCapStyle(Qt.FlatCap)
                s.setJoinStyle(Qt.MiterJoin)
                b = s.createStroke(_poly(_cut(track[0], track[1], at, half), S))
                b.setFillRule(Qt.WindingFill)
                return _thin(b, S * FINE)
            over = band(t, u, h, sw)
            out.append(_path_node(band(t2, u2, h, sw).intersected(band(t, u, h, sw + 2 * gap)), S, w["color"], "Separación"))
            out.append(_path_node(over, S, leaf["style"]["stroke"], leaf.get("name", ""), leaf, m, leaf.get("opacity", 1.0)))
    return ([{k: x[k] for k in ("a", "b", "p", "over")} for x in xs], [n for n in out if n])


# ------------------------------------------------------------------ operaciones (con historial)

def _sig(g: dict, w: dict) -> str:
    raw = json.dumps([strands(g), w["gap"], w["color"], w["x"], (patch_of(g) or {}).get("children")], sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def refresh(tx, g: dict) -> None:
    """Rehace los cruces del grupo si algo ha cambiado."""
    w = g["weave"]
    if w.get("sig") == _sig(g, w):
        return
    kids, seen = strands(g), set()
    for c in kids:
        if not c.get("weave_k") or c["weave_k"] in seen:
            tx.set(c, "weave_k", VM.new_id("w"))
        seen.add(c["weave_k"])
    xs, new = build(kids, w)
    pg = patch_of(g)
    if pg is None:
        pg = VM.group(name="Cruces")
        pg["weave_patch"] = True
        pg["locked"] = True
    tx.assign(pg["children"], new)
    if g["children"][-1:] != [pg] or g["children"][-1] is not pg:
        tx.assign(g["children"], kids + [pg])
    w = dict(w, x=xs)
    w["sig"] = _sig(g, w)
    tx.set(g, "weave", w)


def default_gap(kids: list[dict]) -> float:
    """Sin separación si los hilos se distinguen por el color; si son iguales o hay un nudo, una pequeña para que se vea."""
    ws, cols, knot = [], [], False
    for c in kids:
        for leaf, m, _op in _leaves(c):
            st = leaf.get("style") or {}
            if st.get("stroke"):
                ws.append(float(st.get("stroke_w", 1) or 1) * _mean_scale(m))
            cols.append(json.dumps(st.get("stroke") or st.get("fill"), sort_keys=True))
            if _self_strand(leaf) and c.get("type") != "group":
                knot = knot or any(_cross(t[0], t[0], True, t[1]) for t in _tracks(c))
    if not knot and len(set(cols)) == len(cols):
        return 0.0
    return round(max(1.0, 0.25 * (sum(ws) / len(ws))), 1) if ws else 2.0


def crossings(kids: list[dict]) -> int:
    """Cuántos cruces hay (para no entrelazar lo que no se cruza)."""
    marked = [dict(c, weave_k=str(i)) for i, c in enumerate(kids)]
    boxes = [b for b in (VG.node_bbox(c) for c in kids) if b]
    if not boxes:
        return 0
    size = max(max(b[2] for b in boxes) - min(b[0] for b in boxes), max(b[3] for b in boxes) - min(b[1] for b in boxes), 1e-6)
    xs = _find(marked, _scale(size))[0]
    return MAX_CROSS + 1 if xs is None else len(xs)


def create(tx, doc: dict, ids) -> str | None:
    """Entrelaza lo elegido (o lo de dentro de un grupo). → id del grupo; None si nada se cruza."""
    import vector_ops as VO
    ids = VO.top_level(doc, ids)
    nodes = [VM.find(doc, i)[0] for i in ids]
    if not nodes or any(n is None or n.get("layer") for n in nodes) or of(doc, ids):
        return None
    n = nodes[0]
    plain = len(ids) == 1 and n.get("type") == "group" and not any(n.get(k) for k in ("warp", "symmetry", "pattern_src", "symbol"))
    if plain:
        kids = list(n["children"])
    else:
        kids = [dict(VM.find(doc, i)[0], transform=VG.world_matrix(doc, i)) for i in VO.paint_order(doc, ids)]
    if not 0 < crossings(kids) <= MAX_CROSS:
        return None
    gid = ids[0] if plain else VO.group(tx, doc, ids)
    if gid is None:
        return None
    g = VM.find(doc, gid)[0]
    if not plain:
        tx.set(g, "name", "Entrelazado")
    tx.set(g, "weave", {"v": 1, "gap": default_gap(g["children"]), "color": "#FFFFFF", "x": []})
    refresh(tx, g)
    return gid


def set_params(tx, g: dict, **kw) -> None:
    tx.set(g, "weave", dict(g["weave"], **kw))
    refresh(tx, g)


def flip(tx, g: dict, i: int) -> None:
    """Cambia quién pasa por encima en ese cruce."""
    set_params(tx, g, x=[dict(x, over=not x["over"]) if k == i else x for k, x in enumerate(g["weave"]["x"])])


def invert(tx, g: dict) -> None:
    set_params(tx, g, x=[dict(x, over=not x["over"]) for x in g["weave"]["x"]])


def alternate(tx, g: dict) -> None:
    """Olvida lo cambiado a mano: una vez por encima y otra por debajo."""
    set_params(tx, g, x=[])


def release(tx, g: dict) -> None:
    """Quita el entrelazado: quedan los dibujos, sin tocar."""
    pg = patch_of(g)
    if pg is not None:
        tx.remove(g["children"], pg)
    for c in g["children"]:
        if "weave_k" in c:
            tx.unset(c, "weave_k")
    tx.unset(g, "weave")


def _loose(tx, pg: dict) -> None:
    """Unos cruces fuera de su entrelazado (al desagrupar) son un dibujo normal."""
    tx.unset(pg, "weave_patch")
    tx.set(pg, "locked", False)


def expand(tx, g: dict) -> None:
    """Se queda como se ve, en trazados normales."""
    pg = patch_of(g)
    if pg is not None:
        _loose(tx, pg)
    tx.unset(g, "weave")


def sync(tx, doc: dict) -> None:
    if not tx.ops:
        return
    for n, par, _ in list(VM.walk(doc["root"])):
        if n.get("weave"):
            refresh(tx, n)
        elif n.get("weave_patch") and not (par or {}).get("weave"):
            _loose(tx, n)


def install(history, doc_of) -> None:
    if getattr(history, "_weave_hook", False):
        return


    def hook(tx):
        if doc_of() is not None:
            try:
                sync(tx, doc_of())
            except Exception:  # noqa: BLE001 — un cruce raro no puede impedir guardar el paso: se queda como estaba
                import traceback
                traceback.print_exc()
    history.before_commit.insert(0, hook)
    history._weave_hook = True


# ------------------------------------------------------------------ SVG

def to_attr(g: dict) -> str:
    """Con el número de cada hijo en vez de su marca: al reabrir se vuelven a poner."""
    at = {c.get("weave_k"): str(i) for i, c in enumerate(strands(g))}
    w = g["weave"]
    return json.dumps({"v": 1, "gap": w["gap"], "color": w["color"],
                       "x": [dict(x, a=at[x["a"]], b=at[x["b"]]) for x in w["x"] if x["a"] in at and x["b"] in at]},
                      separators=(",", ":"))


def from_attr(raw: str, kids: list[dict]) -> dict | None:
    try:
        w = clean(json.loads(raw))
    except (TypeError, ValueError):
        return None
    if w is None:
        return None
    for i, c in enumerate(k for k in kids if not k.get("weave_patch")):
        c["weave_k"] = str(i)
    return w
