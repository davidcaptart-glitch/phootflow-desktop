"""Grabar y relieve: de un texto o un dibujo a los contornos que se hunden o se levantan (D-386, D-392). QtGui, sin ventanas.

Lo usan FORMS, SCULPT, JOYERÍA e IMPRESIÓN 3D: aquí no se sabe nada de la pieza. `art` es lo que se guarda, en datos:

- texto: {"kind": "text", "text", "font", "weight", "italic", "size" = alto de una mayúscula en mm, "align", "gap" = espacio entre letras en ‰}.
- dibujo: {"kind": "drawing", "name", "size" = ancho en mm, "fills" = contornos cerrados, "lines" = [{"segs", "closed"}], "line" = cómo engordan las
  líneas: {"width" en mm, "open" center/left/right, "closed" center/in/out, "ends" round/flat}}. Las medidas de `fills` y `lines` son para un ancho de 1.

`regions(art)` da las manchas en mm, centradas, con la y hacia arriba: [{"outer", "holes"}], cada contorno una lista de rectas (2 puntos) y Bézier (4).
Por fuera van al revés de las agujas y los huecos al contrario, que es lo que pide `forms.occt_relief`.

Los rellenos blancos tapan lo de debajo, como se ve; lo que no se puede grabar (fotos, pintura, transparencias) se cuenta y se dice.
"""
from __future__ import annotations

import copy
import functools
import json
import math
import os

import cv2
import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath, QTransform

import vector_bool as VBO
import vector_offset as VOF
import vector_render as VR

MM = 25.4 / 96
TOL = 1.0                                                      # unidades de trabajo, de `VBO.WORK`: 0,015 mm en un dibujo de 60
MOST = 6000                                                    # trozos de contorno: más es un dibujo para ENGRAVING, no para un sólido
OPEN = {"left": "Hacia un lado", "center": "Centrado", "right": "Hacia el otro"}
CLOSED = {"in": "Hacia dentro", "center": "Centrado", "out": "Hacia fuera"}
ENDS = {"round": "Redondas", "flat": "Rectas"}
LINE = {"width": 1.0, "open": "center", "closed": "center", "ends": "round"}
TEXT = {"kind": "text", "text": "", "font": "Segoe UI", "weight": 700, "italic": False, "size": 10.0, "align": "center", "gap": 0.0}
KINDS = (".pfvector", ".svg")


def text(words: str, size: float = 10.0, font: str = "Segoe UI", weight: int = 700, **more) -> dict:
    return clean({**TEXT, "text": words, "size": size, "font": font, "weight": weight, **more})


def _num(v, least: float, most: float, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{what} no es un número")
    if not least <= v <= most:
        raise ValueError(f"{what} va de {str(least).replace('.', ',')} a {most:g} mm")
    return float(v)


def clean(art: dict) -> dict:
    """El mismo, con lo que falte puesto. `ValueError` con lo que no vale."""
    if not isinstance(art, dict) or art.get("kind") not in ("text", "drawing"):
        raise ValueError("Falta el texto o el dibujo")
    if art["kind"] == "text":
        out = {**TEXT, **art}
        out["text"] = str(out["text"])[:400]
        if not out["text"].strip():
            raise ValueError("Falta el texto")
        out["size"] = _num(out["size"], 0.2, 2000, "El alto de la letra")
        out["weight"] = int(min(900, max(100, out["weight"])))
        out["align"] = out["align"] if out["align"] in ("left", "center", "right") else "center"
        return out
    out = {"name": "Dibujo", "fills": [], "lines": [], **copy.deepcopy(art)}
    out["size"] = _num(out.get("size"), 0.2, 5000, "El ancho del dibujo")
    ln = out["line"] = {**LINE, **(out.get("line") or {})}
    if out["lines"]:
        ln["width"] = _num(ln["width"], 0.02, 500, "El grosor de la línea")
    for k, ways in (("open", OPEN), ("closed", CLOSED), ("ends", ENDS)):
        if ln[k] not in ways:
            raise ValueError("No se entiende hacia dónde engorda la línea")
    if not out["fills"] and not out["lines"]:
        raise ValueError("El dibujo está vacío")
    return out


def label(art: dict) -> str:
    t = " ".join(art["text"].split()) if art["kind"] == "text" else art.get("name") or "Dibujo"
    return t if len(t) <= 24 else t[:23].rstrip() + "…"


# ------------------------------------------------------------------ traer un dibujo
def load(path: str, size: float | None = None) -> tuple[dict, list[str]]:
    """(dibujo, avisos) de un .pfvector o un SVG. `size` = ancho en mm; sin él, el que tiene."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pfvector":
        import vector_model as VM
        doc = VM.load(path)
    elif ext == ".svg":
        import vector_model as VM
        import vector_svg as VS
        with open(path, "rb") as f:
            group, _ = VS.parse_svg(f.read(), untrusted=True)
        doc = VM.new_document()
        VM.out_layers(doc)[0]["children"].append(group)
    else:
        raise ValueError("Se puede poner un dibujo de VECTOR o un SVG")
    art, said = from_doc(doc, size)
    art["name"] = os.path.splitext(os.path.basename(path))[0]
    return art, said


def from_doc(doc: dict, size: float | None = None) -> tuple[dict, list[str]]:
    import vector_export as VE
    rep = VE.Report()
    ops = VE._Walker((0, 0, 1, 1), 96, rep).doc(doc)
    fills, lines, clips, lost = QPainterPath(), [], [], 0
    for o in ops:
        if isinstance(o, VE._Clip):
            clips.pop() if o.path is None and clips else clips.append(o.path) if o.path is not None else None
            continue
        if isinstance(o, VE._Image):
            lost += 1
            continue
        p = VR.qtransform(o.m).map(o.path)
        if o.fill:
            a = QPainterPath(p)
            a = a.simplified()
            for c in clips:
                a = a.intersected(c)
            fills = fills.subtracted(a) if _white(o.fill) else fills.united(a)
        if o.stroke and (o.fill or not _white(o.stroke["stroke"])):
            if o.fill:                                         # el borde de un relleno va tal cual se ve
                w = float(o.stroke.get("stroke_w", 1.0))
                k = VBO.WORK / max(o.path.boundingRect().width() + w, o.path.boundingRect().height() + w, 1e-9)
                body = VOF._stroker(w * k, o.stroke.get("cap", "butt"), o.stroke.get("join", "miter")).createStroke(QTransform.fromScale(k, k).map(o.path))
                body.setFillRule(Qt.WindingFill)
                body = VR.qtransform(o.m).map(QTransform.fromScale(1 / k, 1 / k).map(body.simplified()))
                fills = fills.subtracted(body) if _white(o.stroke["stroke"]) else fills.united(body)
            else:
                lines += [s for s in VR.qpath_to_subs(p) if len(s["nodes"]) > 1]
    box = fills.boundingRect()
    for s in lines:
        for n in s["nodes"]:
            for q in (n["p"], n["i"], n["o"]):
                pt = QPainterPath(QPointF(*q))
                pt.lineTo(q[0] + 1e-9, q[1])
                box = box.united(pt.boundingRect()) if not box.isNull() else pt.boundingRect()
    if box.width() < 1e-6 and box.height() < 1e-6:
        raise ValueError("Ese dibujo no tiene líneas ni rellenos que se puedan grabar" + (": lo que trae son fotos o pintura" if lost else ""))
    k = 1 / max(box.width(), 1e-6) if box.width() > 1e-3 * box.height() else 1 / box.height()
    cx, cy = box.center().x(), box.center().y()

    def at(q):
        return [round((q[0] - cx) * k, 7), round((cy - q[1]) * k, 7)]
    subs = VBO.boolean_qpaths([fills], "unite") if not fills.isEmpty() else []
    art = {"kind": "drawing", "name": doc.get("name") or "Dibujo", "size": size or round(MM / k, 3), "line": dict(LINE),
           "fills": [_segs(s, at) for s in subs or []], "lines": [{"segs": _segs(s, at), "closed": bool(s.get("closed"))} for s in lines]}
    said = []
    if lost:
        said.append("Una foto o pintura no se puede grabar y se ha quedado fuera." if lost == 1 else f"{lost} fotos o pinturas no se pueden grabar y se han quedado fuera.")
    if any("fecto" in x for x in rep.ignored):
        said.append("Las sombras y los brillos no se graban.")
    return clean(art), said


def _white(c) -> bool:
    if not isinstance(c, str) or len(c) < 7:
        return False
    return min(int(c[i:i + 2], 16) for i in (1, 3, 5)) >= 250


def _segs(sub: dict, at=lambda q: [float(q[0]), float(q[1])]) -> list:
    """Un subtrazado de VECTOR como lista de rectas y curvas, sin trozos de nada."""
    ns, out = sub["nodes"], []
    for a, b in zip(ns, ns[1:] + ns[:1] if sub.get("closed") else ns[1:]):
        p, q, c, d = at(a["p"]), at(b["p"]), at(a["o"]), at(b["i"])
        if math.dist(p, q) < 1e-7 and math.dist(p, c) < 1e-7:
            continue
        L = max(math.dist(p, q), 1e-12)
        straight = all(abs((c_[0] - p[0]) * (q[1] - p[1]) - (c_[1] - p[1]) * (q[0] - p[0])) / L < 1e-6 * max(1.0, L) for c_ in (c, d))
        out.append([p, q] if straight and math.dist(p, q) > 1e-7 else [p, c, d, q])
    return out


# ------------------------------------------------------------------ las manchas
def _path(loops, k: float = 1.0) -> QPainterPath:
    p = QPainterPath()
    for lp in loops:
        if not lp:
            continue
        p.moveTo(lp[0][0][0] * k, lp[0][0][1] * k)
        for s in lp:
            q = [QPointF(x * k, y * k) for x, y in s[1:]]
            p.lineTo(q[0]) if len(q) == 1 else p.cubicTo(*q)
        p.closeSubpath()
    return p


def _line_body(line: dict, w: float, how: dict, k: float) -> QPainterPath:
    """Lo que ocupa una línea al darle `w` de grosor, en unidades de trabajo (`k` por mm)."""
    p = QPainterPath()
    p.moveTo(*(c * k for c in line["segs"][0][0]))
    for s in line["segs"]:
        q = [QPointF(x * k, y * k) for x, y in s[1:]]
        p.lineTo(q[0]) if len(q) == 1 else p.cubicTo(*q)
    if line["closed"]:
        p.closeSubpath()
    way = how["closed" if line["closed"] else "open"]
    cap, join = ("round", "round") if how["ends"] == "round" else ("butt", "miter")
    if way == "center":
        b = VOF._stroker(w * k, cap, join).createStroke(p)
        b.setFillRule(Qt.WindingFill)
        return b.simplified()
    if line["closed"]:
        b = VOF._stroker(2 * w * k, cap, join).createStroke(p)
        b.setFillRule(Qt.WindingFill)
        return b.simplified().intersected(p) if way == "in" else b.simplified().subtracted(p)
    return _one_side(p, w * k, 1.0 if way == "left" else -1.0, how["ends"] == "round")


def _one_side(p: QPainterPath, w: float, side: float, round_: bool) -> QPainterPath:
    """Todo lo que queda a menos de `w` de la línea por un lado: un cuadrado por tramo y su cuña en cada giro."""
    out = QPainterPath()
    out.setFillRule(Qt.WindingFill)

    def add(ps):
        a = sum(x[0] * y[1] - y[0] * x[1] for x, y in zip(ps, ps[1:] + ps[:1]))
        ps = ps if a > 0 else ps[::-1]
        out.moveTo(*ps[0])
        for x in ps[1:]:
            out.lineTo(*x)
        out.closeSubpath()
    for poly in p.toSubpathPolygons():
        q = np.array([[a.x(), a.y()] for a in poly], float)
        q = q[np.concatenate([[True], np.hypot(*np.diff(q, axis=0).T) > 1e-6])]
        if len(q) < 2:
            continue
        d = np.diff(q, axis=0)
        d /= np.hypot(d[:, 0], d[:, 1])[:, None]
        n = np.stack([-d[:, 1], d[:, 0]], 1) * side * w
        for a, b, m in zip(q, q[1:], n):
            add([tuple(a), tuple(b), tuple(b + m), tuple(a + m)])
        for i in range(1, len(d)):
            turn = d[i - 1][0] * d[i][1] - d[i - 1][1] * d[i][0]
            if turn * side >= -1e-9:                           # por este lado, el giro cierra
                continue
            c, u, v = q[i], n[i - 1], n[i]
            a0 = math.atan2(u[1], u[0])
            da = (math.atan2(v[1], v[0]) - a0 + math.pi) % (2 * math.pi) - math.pi
            if round_ or abs(da) < 0.2:
                m = max(1, math.ceil(abs(da) / 0.12))
                add([tuple(c), *((c[0] + w * math.cos(a0 + da * j / m), c[1] + w * math.sin(a0 + da * j / m)) for j in range(m + 1))])
            else:
                f = 1 / max(math.cos(da / 2), 0.25)
                add([tuple(c), tuple(c + u), (c[0] + w * f * math.cos(a0 + da / 2), c[1] + w * f * math.sin(a0 + da / 2)), tuple(c + v)])
        if round_:
            for c, m, t in ((q[0], n[0], -d[0]), (q[-1], n[-1], d[-1])):
                o, r = c + m / 2, w / 2
                a0 = math.atan2(t[1], t[0])
                add([(o[0] + r * math.cos(a0 + a), o[1] + r * math.sin(a0 + a)) for a in np.linspace(-math.pi / 2, math.pi / 2, 13)])
    return out.simplified()


def cap_height(font: str, weight: int, italic: bool) -> float:
    """Lo que mide de alto una mayúscula con la letra a 100."""
    r = VR.text_qpath({"text": "H", "family": font, "weight": weight, "italic": italic, "size": 100, "x": 0, "y": 0}).boundingRect()
    return r.height() or 70.0


def regions(art: dict) -> list[dict]:
    """Las manchas del texto o del dibujo. Lo ya hecho se guarda: se pide a cada movimiento del ratón."""
    return copy.deepcopy(_regions(json.dumps(clean(art), sort_keys=True)))


@functools.lru_cache(64)
def _regions(key: str) -> list[dict]:
    art = json.loads(key)
    if art["kind"] == "text":
        k = art["size"] / cap_height(art["font"], art["weight"], art["italic"])
        p = VR.text_qpath({"text": art["text"], "family": art["font"], "weight": art["weight"], "italic": art["italic"], "size": 100, "x": 0, "y": 0,
                           "align": art["align"], "tracking": art["gap"]})
        raw = [_segs(s) for s in VR.qpath_to_subs(p)]
        raw = [s for s in raw if s and abs(_area(s)) > 1e-3]
        if not raw:
            raise ValueError("Esa letra no tiene dibujo para ese texto")
        solid = QPainterPath(p)
        solid.setFillRule(Qt.WindingFill)
        whole = solid.simplified()
        if abs(abs(sum(map(_area, raw))) - _covered(whole)) < 2e-3 * _covered(whole):    # las letras no se pisan: sus curvas, tal cual
            loops = raw
        else:
            loops = [_segs(s) for s in VBO.boolean_qpaths([whole], "unite") or []]
        loops = [[[[x * k, -y * k] for x, y in s] for s in lp] for lp in loops]
    else:
        size, how = art["size"], art["line"]
        z = VBO.WORK / max(size, 1e-9)
        whole = _path(art["fills"], size * z)
        whole.setFillRule(Qt.OddEvenFill)
        whole = whole.simplified()
        for ln in art["lines"]:
            whole = whole.united(_line_body({**ln, "segs": [[[x * size, y * size] for x, y in s] for s in ln["segs"]]}, how["width"], how, z))
        loops = [[[[x / z, y / z] for x, y in s] for s in lp] for lp in map(_segs, _refit(whole))] if art["lines"] else \
            [[[[x * size, y * size] for x, y in s] for s in lp] for lp in art["fills"]]
    if sum(map(len, loops)) > MOST:
        raise ValueError("El dibujo tiene demasiado detalle para hacerlo sólido. Simplifícalo en VECTOR")
    ps = [q for lp in loops for s in lp for q in s]
    if not ps:
        raise ValueError("No queda nada que grabar")
    box = _path(loops).boundingRect()
    cx, cy = box.center().x(), box.center().y()
    return _nest([[[[x - cx, y - cy] for x, y in s] for s in lp] for lp in loops])


def _refit(path: QPainterPath) -> list[dict]:
    out = []
    for poly in path.toSubpathPolygons():
        pts = np.array([[q.x(), q.y()] for q in poly], float)
        if len(pts) < 3:
            continue
        pts = VOF._decimate(pts, TOL * 0.8)
        if len(pts) < 3 or abs(np.dot(pts[:, 0], np.roll(pts[:, 1], -1)) - np.dot(pts[:, 1], np.roll(pts[:, 0], -1))) < 8 * TOL * TOL:
            continue
        sub = VBO.polygon_to_sub(VOF._split_smooth_chords(pts), TOL)
        if sub:
            out.append(sub)
    return out


def _covered(p: QPainterPath) -> float:
    return abs(sum(sum(a.x() * b.y() - b.x() * a.y() for a, b in zip(q, list(q)[1:] + list(q)[:1])) / 2 for q in p.toSubpathPolygons()))


def points(loop, n: int = 12) -> np.ndarray:
    out = []
    for s in loop:
        P = np.asarray(s, float)
        if len(P) == 2:
            out.append(P[:1])
            continue
        t = np.arange(n)[:, None] / n
        out.append((1 - t) ** 3 * P[0] + 3 * (1 - t) ** 2 * t * P[1] + 3 * (1 - t) * t * t * P[2] + t ** 3 * P[3])
    return np.concatenate(out)


def _area(loop) -> float:
    p = points(loop)
    q = np.roll(p, -1, 0)
    return float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum() / 2)


def _turn(loop, ccw: bool) -> list:
    return loop if (_area(loop) > 0) == ccw else [s[::-1] for s in reversed(loop)]


def _nest(loops: list) -> list[dict]:
    """Qué contorno está dentro de cuál: los impares son huecos."""
    ps = [points(lp).astype(np.float32) for lp in loops]
    areas = [abs(_area(lp)) for lp in loops]
    order = sorted(range(len(loops)), key=lambda i: -areas[i])
    inside: dict[int, list[int]] = {}
    for n, i in enumerate(order):
        lo, hi = ps[i].min(0), ps[i].max(0)
        probe = [ps[i][0], ps[i][len(ps[i]) // 3], ps[i][2 * len(ps[i]) // 3]]
        inside[i] = [j for j in order[:n] if (ps[j].min(0) <= lo + 1e-6).all() and (ps[j].max(0) >= hi - 1e-6).all()
                     and sum(cv2.pointPolygonTest(ps[j], (float(q[0]), float(q[1])), False) >= 0 for q in probe) >= 2]
    out = {i: {"outer": _turn(loops[i], True), "holes": []} for i in order if len(inside[i]) % 2 == 0}
    for i in order:
        if len(inside[i]) % 2:
            home = max(inside[i], key=lambda j: len(inside[j]))
            out[home]["holes"].append(_turn(loops[i], False))
    return list(out.values())


# ------------------------------------------------------------------ medir y avisar
def size(regs: list[dict]) -> tuple[float, float]:
    b = _path([r["outer"] for r in regs]).boundingRect()
    return b.width(), b.height()


def area(regs: list[dict]) -> float:
    return sum(_area(lp) for r in regs for lp in (r["outer"], *r["holes"]))


def _mask(reg: dict, z: float) -> np.ndarray:
    ps = [points(lp) for lp in (reg["outer"], *reg["holes"])]
    lo, hi = ps[0].min(0), ps[0].max(0)
    m = np.zeros((int((hi[1] - lo[1]) * z) + 5, int((hi[0] - lo[0]) * z) + 5), np.uint8)
    cv2.fillPoly(m, [np.round(((p - lo) * z + 2) * 16).astype(np.int32) for p in ps], 255, shift=4)
    return m


def _thin(m: np.ndarray, d: float) -> bool:
    """¿Hay partes que una punta redonda de `d` píxeles no puede hacer? Las esquinas y las puntas de nada no cuentan."""
    r = d / 2
    core = (cv2.distanceTransform(m, cv2.DIST_L2, 5) >= r - 0.5).astype(np.uint8)
    if not core.any():
        return True
    far = cv2.distanceTransform(1 - core, cv2.DIST_L2, 5)
    return float(((m > 0) & (far > r + 0.3 * d + 0.7)).sum()) > 0.04 * float((m > 0).sum())


def stroke(regs: list[dict]) -> float:
    """Lo que mide de ancho el trazo más fino, en mm (± 5 %)."""
    out = math.inf
    for r in regs:
        p = points(r["outer"])
        w, h = p.max(0) - p.min(0)
        lo, hi = 0.0, min(w, h)
        if hi <= 0:
            return 0.0
        z = min(1600 / max(w, h), 60 / max(1e-6, 2 * area([r]) / (sum(math.dist(a, b) for lp in (r["outer"], *r["holes"]) for a, b in _pairs(lp)) or 1)))
        m = _mask(r, z)
        if not _thin(m, hi * z * 0.98):
            lo = hi
        while hi - lo > 0.03 * hi and hi * z > 1:
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if _thin(m, mid * z) else (mid, hi)
        out = min(out, hi)
    return 0.0 if out is math.inf else out


def _pairs(lp):
    p = points(lp)
    return zip(p, np.roll(p, -1, 0))


def touch(art: dict) -> float | None:
    """Si al engordar se juntan dos líneas que no se tocan, el grosor más grande con el que no; si no, None."""
    art = clean(art)
    if art["kind"] != "drawing" or len(art["lines"]) < 2:
        return None
    w = art["line"]["width"]

    def count(width: float) -> int:
        a = copy.deepcopy(art)
        a["line"]["width"] = width
        a["fills"] = []
        return len(regions(a))
    least = max(0.004 * art["size"], 0.02)
    if w <= least or count(least) <= count(w):
        return None
    apart, lo, hi = count(least), least, w
    for _ in range(9):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if count(mid) == apart else (lo, mid)
    return math.floor(lo * 0.95 * 10) / 10 if lo > 0.12 else round(lo * 0.95, 2)


def widen(art: dict, least: float) -> dict | None:
    """El mismo dibujo con las líneas a ese grosor, si lo fino son sus líneas; en un texto, la letra más gruesa o más grande que llega."""
    art = clean(art)
    if art["kind"] == "drawing":
        if art["fills"] or not art["lines"]:
            return None
        art["line"]["width"] = least
        return art
    for weight in (w for w in (600, 700, 900) if w > art["weight"]):
        b = {**art, "weight": weight}
        if stroke(regions(b)) >= least:
            return b
    now = stroke(regions(art))
    return {**art, "size": round(art["size"] * least / now * 1.04 + 0.05, 1)} if now else None
