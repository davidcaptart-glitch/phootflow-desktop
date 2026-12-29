"""VECTOR: expandir trazo y desplazar trazado (QtGui, sin ventanas).

- Expandir trazo: el trazo de un objeto (grosor, puntas, uniones y discontinuo) pasa a ser una forma rellena con su
  contorno real, igual que se pinta: el trazo se calcula en las coordenadas del objeto y luego pasa por su matriz,
  así que un objeto estirado da el mismo trazo deformado que se ve. Si el objeto también tenía relleno, queda un
  grupo con el relleno debajo y el trazo expandido encima.
- Desplazar trazado: un contorno paralelo a `d` unidades del mundo (hacia fuera con d > 0, hacia dentro con d < 0)
  con esquinas en punta, redondas o biseladas. Las formas cerradas se desplazan por su área; las líneas y trazados
  abiertos sin relleno dan el contorno de una línea de grosor 2·|d|. El original se queda; el nuevo va encima.

Como el Buscatrazos (vector_bool): se opera a ~WORK unidades y el resultado se reajusta a curvas limpias.
"""
from __future__ import annotations

import copy

import numpy as np

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QTransform

import vector_bool as VBO
import vector_geom as VG
import vector_model as VM
import vector_ops as VO
import vector_render as VR

JOINS = {"miter": "En punta", "round": "Redondas", "bevel": "Biseladas"}
_QJOIN = {"miter": Qt.MiterJoin, "round": Qt.RoundJoin, "bevel": Qt.BevelJoin}
_QCAP = {"round": Qt.RoundCap, "square": Qt.SquareCap}
SKIP = ("group", "image", "raster")


def _work(rect_box) -> tuple[float, QTransform, list[float]]:
    """Escala y transformación de una caja del mundo al espacio de trabajo (y la matriz de vuelta)."""
    x0, y0, x1, y1 = rect_box
    s = VBO.WORK / max(x1 - x0, y1 - y0, 1e-9)
    return s, QTransform(s, 0, 0, s, -x0 * s, -y0 * s), VG.inv([s, 0, 0, s, -x0 * s, -y0 * s])


def _stroker(width: float, cap: str, join: str, miter: float = 4.0, dash=None) -> QPainterPathStroker:
    st = QPainterPathStroker()
    st.setWidth(max(1e-6, width))
    st.setCapStyle(_QCAP.get(cap, Qt.FlatCap))
    st.setJoinStyle(_QJOIN.get(join, Qt.MiterJoin))
    st.setMiterLimit(miter)
    if dash:  # ya en unidades del grosor (como QPen)
        pat = [max(1e-3, float(v)) for v in dash]
        if len(pat) % 2:
            pat *= 2
        st.setDashPattern(pat)
    return st


def _decimate(pts: np.ndarray, step: float) -> np.ndarray:
    """Quita los puntos a menos de `step` del anterior: las uniones redondas del trazador dejan dientes
    diminutos que el ajuste tomaría por esquinas."""
    keep = [pts[0]]
    for q in pts[1:]:
        if np.hypot(*(q - keep[-1])) >= step:
            keep.append(q)
    return np.array(keep)


def _split_smooth_chords(pts: np.ndarray, step: float = 8.0) -> np.ndarray:
    """Trocea los tramos rectos largos que siguen una curva sin esquina en sus extremos (cuerdas de las uniones
    redondas). El Buscatrazos toma los lados rectos largos por esquinas; aquí solo deben serlo los de verdad."""
    q = pts[:-1] if np.allclose(pts[0], pts[-1]) else pts
    n = len(q)
    d = np.roll(q, -1, axis=0) - q
    L = np.hypot(d[:, 0], d[:, 1])
    ang = np.arctan2(d[:, 1], d[:, 0])
    turn = np.abs((ang - np.roll(ang, 1) + np.pi) % (2 * np.pi) - np.pi)  # giro en el punto i
    lim = np.radians(VBO.CORNER_DEG)
    out = []
    for i in range(n):
        out.append(q[i])
        if L[i] > 40.0 and turn[i] < lim and turn[(i + 1) % n] < lim:
            k = int(np.ceil(L[i] / step))
            out.extend(q[i] + d[i] * (j / k) for j in range(1, k))
    return np.array(out)


def _clean(path: QPainterPath, back) -> list[dict]:
    path.setFillRule(Qt.WindingFill)
    out = []
    for poly in path.simplified().toSubpathPolygons():
        pts = np.array([[q.x(), q.y()] for q in poly], float)
        if len(pts) < 3:
            continue
        pts = _decimate(pts, VBO.TOL * 0.8)
        if len(pts) < 3:
            continue
        pts = _split_smooth_chords(pts)
        area = 0.5 * abs(np.dot(pts[:, 0], np.roll(pts[:, 1], -1)) - np.dot(pts[:, 1], np.roll(pts[:, 0], -1)))
        if area < VBO.TOL * VBO.TOL:
            continue
        sub = VBO.polygon_to_sub(pts)
        if sub:
            out.append(sub)
    return VG.transform_subs(out, back)


def has_stroke(n: dict) -> bool:
    st = n.get("style") or {}
    return n.get("type") not in SKIP and bool(st.get("stroke")) and float(st.get("stroke_w", 0) or 0) > 0


def stroke_subs(doc: dict, nid: str) -> list[dict]:
    """El trazo del objeto como subtrazados rellenos, en coordenadas de su padre."""
    n = VM.find(doc, nid)[0]
    st = n.get("style") or {}
    local = VR.node_qpath(n)
    lb = local.boundingRect()
    w = float(st.get("stroke_w", 1.0))
    if lb.isEmpty() and lb.width() == 0 and lb.height() == 0:
        return []
    # el trazo se hace en local (como al pintar) pero agrandado k veces para que las curvas salgan finas
    k = VBO.WORK / max(lb.width() + w, lb.height() + w, 1e-9)
    big = QTransform(k, 0, 0, k, 0, 0).map(local)
    import vector_width as VW
    if VW.has_profile(st) and n.get("type") != "text":   # ancho variable: su contorno
        out = VW.outline_qpath(big, st, w * k)
    else:
        dash = [v / max(w, 1e-6) for v in st.get("dash") or []]
        out = _stroker(w * k, st.get("cap", "butt"), st.get("join", "miter"), 4.0, dash).createStroke(big)
    W = VG.mul(VG.parent_matrix(doc, nid), n.get("transform", VM.IDENTITY))
    world = VR.qtransform(VG.mul(W, [1 / k, 0, 0, 1 / k, 0, 0])).map(out)
    r = world.boundingRect()
    if r.isEmpty():
        return []
    _s, T, back = _work((r.left(), r.top(), r.right(), r.bottom()))
    subs = _clean(T.map(world), back)
    return VG.transform_subs(subs, VG.inv(VG.parent_matrix(doc, nid)))


def expand_stroke(tx, doc: dict, ids) -> list[str]:
    """Expande el trazo de lo elegido (cada hoja con trazo). → ids de lo que queda en su lugar."""
    out = []
    for n in list(VO.leaves(doc, ids)):
        if n.get("type") == "brush":  # ya es un contorno relleno: basta con pasarlo a trazado
            VO.convert_to_path(tx, n)
            out.append(n["id"])
            continue
        if not has_stroke(n):
            continue
        subs = stroke_subs(doc, n["id"])
        _, par, _ = VM.find(doc, n["id"])
        st = n["style"]
        line = VM.path(subs, VM.style(fill=copy.deepcopy(st["stroke"]), stroke=None, fill_rule="evenodd"),
                       "Trazo expandido")
        line["opacity"] = n.get("opacity", 1.0)
        has_fill = bool(st.get("fill")) and n.get("type") != "line"
        i = par["children"].index(n)
        if not has_fill:
            tx.insert(par["children"], i, line)
            tx.remove(par["children"], n)
            out.append(line["id"])
            continue
        body = copy.deepcopy(n)  # el relleno, sin trazo, debajo
        body["id"] = VM.new_id()
        body["style"] = dict(copy.deepcopy(st), stroke=None)
        body["opacity"] = 1.0
        line["opacity"] = 1.0
        g = VM.group([body, line], name="Trazo expandido")
        g["opacity"] = n.get("opacity", 1.0)
        tx.insert(par["children"], i, g)
        tx.remove(par["children"], n)
        out.append(g["id"])
    return out


def _is_open(n: dict) -> bool:
    """Línea o trazado abierto sin relleno: se desplaza como una línea, no como un área."""
    if n.get("type") == "line":
        return True
    if n.get("type") == "path" and not (n.get("style") or {}).get("fill"):
        return any(not s.get("closed") for s in n.get("subs", []))
    if n.get("type") == "brush":
        return False
    return False


def _contours(path: QPainterPath) -> list[QPainterPath]:
    """Cada contorno por separado, con sus curvas."""
    out, i = [], 0
    while i < path.elementCount():
        e = path.elementAt(i)
        if e.isMoveTo() or not out:
            out.append(QPainterPath(QPointF(e.x, e.y)))
        elif e.isCurveTo():
            b, c = path.elementAt(i + 1), path.elementAt(i + 2)
            out[-1].cubicTo(e.x, e.y, b.x, b.y, c.x, c.y)
            i += 2
        else:
            out[-1].lineTo(e.x, e.y)
        i += 1
    for q in out:
        q.closeSubpath()
    return [q for q in out if q.elementCount() > 2]


def _area(poly) -> float:
    a = np.array([[q.x(), q.y()] for q in poly], float)
    return .5 * float(np.dot(a[:, 0], np.roll(a[:, 1], -1)) - np.dot(a[:, 1], np.roll(a[:, 0], -1))) if len(a) > 2 else 0.0


def _grow(g: QPainterPath, d: float, cap: str, join: str, miter: float) -> QPainterPath:
    """La forma, `d` más grande. De la banda del trazador solo vale el borde de fuera: al pasar del centro de la forma el de dentro
    se cruza consigo mismo cientos de veces y unirlo dejaba el programa parado medio minuto."""
    st = _stroker(2 * d, cap, join, miter)
    cs = _contours(g)
    polys = [q.toFillPolygon() for q in cs]
    big, holes = QPainterPath(), []
    big.setFillRule(Qt.WindingFill)
    for i, c in enumerate(cs):
        p = c.pointAtPercent(0)
        if sum(j != i and o.containsPoint(p, Qt.OddEvenFill) for j, o in enumerate(polys)) % 2:
            holes.append(c)
            continue
        loops = st.createStroke(c).toSubpathPolygons() if d > 0 else [polys[i]]
        edge = max(loops, key=lambda q: q.boundingRect().width() + q.boundingRect().height(), default=None)
        if edge is not None:                                   # todos en el mismo sentido: donde se pisan, se suman
            big.addPolygon(edge if _area(edge) >= 0 else type(edge)(list(reversed(list(edge)))))
            big.closeSubpath()
    big = big.simplified()
    for c in holes:
        r = c.boundingRect()
        if min(r.width(), r.height()) <= 2 * d:                # se cierra entero
            continue
        ring = st.createStroke(c)
        ring.setFillRule(Qt.WindingFill)
        big = big.subtracted(c.subtracted(ring) if d > 0 else c)
    return big


def offset_subs(doc: dict, nid: str, d: float, join: str = "miter", miter: float = 4.0) -> list[dict]:
    """Contorno desplazado d unidades del mundo, en coordenadas del padre del objeto."""
    n = VM.find(doc, nid)[0]
    P = VG.parent_matrix(doc, nid)
    W = VG.mul(P, n.get("transform", VM.IDENTITY))
    if _is_open(n):
        geo = VR.qtransform(W).map(VR.node_qpath(n))
    else:
        geo = VBO.node_area(n, P)
    r = geo.boundingRect()
    if r.width() <= 0 and r.height() <= 0:
        return []
    pad = abs(d)
    s, T, back = _work((r.left() - pad, r.top() - pad, r.right() + pad, r.bottom() + pad))
    g = T.map(geo)
    cap = {"round": "round", "miter": "square"}.get(join, "butt")
    if _is_open(n) and d <= 0:
        return []
    if d >= 0 and not _is_open(n):
        res = _grow(g, abs(d) * s, cap, join, miter)
        return VG.transform_subs(_clean(res, back), VG.inv(P))
    ring = _stroker(2 * abs(d) * s, cap, join, miter).createStroke(g)
    ring.setFillRule(Qt.WindingFill)
    if _is_open(n):
        res = ring
    else:
        res = g.subtracted(ring)
    return VG.transform_subs(_clean(res, back), VG.inv(P))


def offset_path(tx, doc: dict, ids, d: float, join: str = "miter", miter: float = 4.0) -> list[str]:
    """Un contorno desplazado encima de cada objeto elegido. → ids nuevos."""
    out = []
    for n in list(VO.leaves(doc, ids)):
        if n.get("type") in SKIP:
            continue
        subs = offset_subs(doc, n["id"], d, join, miter)
        if not subs:
            continue
        _, par, _ = VM.find(doc, n["id"])
        st = copy.deepcopy(n.get("style") or VM.style())
        if n.get("type") == "brush" or _is_open(n):  # el contorno de una línea se ve como su color
            col = st.get("fill") if n.get("type") == "brush" else st.get("stroke")
            st = VM.style(fill=None, stroke=copy.deepcopy(col) or "#05070F", stroke_w=1.0)
        st["fill_rule"] = "evenodd"
        node = VM.path(subs, st, "Desplazado")
        node["opacity"] = n.get("opacity", 1.0)
        tx.insert(par["children"], par["children"].index(n) + 1, node)
        out.append(node["id"])
    return out
