"""VECTOR: Buscatrazos (unir, menos frente, intersecar y excluir), con QPainterPath (QtGui, sin ventanas).

Qt hace la operación sobre las áreas de relleno pero devuelve las curvas troceadas en rectas. Para que el resultado
se pueda editar como un trazado limpio, se opera a ~4000 unidades (troceado fino), se buscan las esquinas (giros
bruscos y los extremos de los lados rectos largos) y cada tramo entre esquinas se vuelve a ajustar con curvas de
Bézier (vector_geom.fit_curve). Los segmentos casi rectos se dejan rectos.

Estilo del resultado, como en Illustrator: el del objeto de arriba (unir, intersecar, excluir) o el del de abajo
(menos frente). El resultado ocupa el sitio de ese objeto.
"""
from __future__ import annotations

import copy
import math

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainterPath, QTransform

import vector_geom as VG
import vector_model as VM
import vector_ops as VO
import vector_render as VR

OPS = {"unite": "Unir", "minus_front": "Menos frente", "intersect": "Intersecar", "exclude": "Excluir"}
WORK = 4000.0  # tamaño de trabajo de la operación
TOL = 2.5  # tolerancia del ajuste, en unidades de trabajo (≈ 0,06 % del tamaño: no se ve)
CORNER_DEG = 24.0


def node_area(node: dict, m) -> QPainterPath:
    """Área de relleno del nodo (o de todo el grupo) en el sistema de m."""
    if not node.get("visible", True):
        return QPainterPath()
    mm = VG.mul(m, node.get("transform", VM.IDENTITY))
    if node.get("type") == "group":
        out = QPainterPath()
        out.setFillRule(Qt.WindingFill)
        for c in node.get("children", ()):
            out = out.united(node_area(c, mm))
        return out
    p = VR.node_qpath(node)
    rule = (node.get("style") or {}).get("fill_rule", "nonzero")
    p.setFillRule(Qt.OddEvenFill if rule == "evenodd" else Qt.WindingFill)
    return VR.qtransform(mm).map(p).simplified()


def combine(paths: list[QPainterPath], op: str) -> QPainterPath:
    """De abajo arriba. Menos frente: el de abajo sin todos los demás."""
    if not paths:
        return QPainterPath()
    res = paths[0]
    if op == "minus_front":
        rest = QPainterPath()
        for q in paths[1:]:
            rest = rest.united(q)
        return res.subtracted(rest)
    for q in paths[1:]:
        if op == "unite":
            res = res.united(q)
        elif op == "intersect":
            res = res.intersected(q)
        else:
            res = res.subtracted(q).united(q.subtracted(res))
    return res


def _corners(pts: np.ndarray) -> list[int]:
    n = len(pts)
    d = np.roll(pts, -1, axis=0) - pts  # segmento i: de pts[i] a pts[i+1]
    L = np.hypot(d[:, 0], d[:, 1])
    ang = np.arctan2(d[:, 1], d[:, 0])
    turn = np.abs((ang - np.roll(ang, 1) + np.pi) % (2 * np.pi) - np.pi)  # giro en el punto i
    out = set(np.nonzero(turn > math.radians(CORNER_DEG))[0].tolist())
    if n > 8:  # los lados rectos largos (Qt no trocea las rectas) acaban en esquina: quedan rectos
        med = float(np.median(L))
        for i in np.nonzero(L > max(med * 6, 40.0))[0].tolist():
            out |= {i, (i + 1) % n}
    return sorted(out)


def _straighten(sub: dict, tol: float) -> None:
    for a, b in zip(sub["nodes"], sub["nodes"][1:] + sub["nodes"][:1]):
        p0, p3 = np.asarray(a["p"]), np.asarray(b["p"])
        chord = p3 - p0
        L = np.linalg.norm(chord)
        if L < 1e-9:
            continue
        nrm = np.array([-chord[1], chord[0]]) / L
        if abs(np.dot(np.asarray(a["o"]) - p0, nrm)) < tol and abs(np.dot(np.asarray(b["i"]) - p0, nrm)) < tol:
            a["o"] = list(a["p"])
            b["i"] = list(b["p"])


def polygon_to_sub(pts: np.ndarray, tol: float = TOL) -> dict | None:
    """Polígono cerrado (troceado fino de curvas y rectas) → subtrazado cerrado de Bézier."""
    if len(pts) > 1 and np.allclose(pts[0], pts[-1]):
        pts = pts[:-1]
    keep = np.concatenate([[True], np.hypot(*np.diff(pts, axis=0).T) > 1e-6])
    pts = pts[keep]
    if len(pts) < 3:
        return None
    cs = _corners(pts)
    if not cs:
        sub = VG.fit_curve(np.vstack([pts, pts[:1]]), tol, closed=True)[0]
        _straighten(sub, tol * 0.5)
        return sub
    n = len(pts)
    nodes: list[dict] = []
    for k, c in enumerate(cs):
        nxt = cs[(k + 1) % len(cs)]
        idx = list(range(c, (nxt if nxt > c else nxt + n) + 1))
        run = pts[[i % n for i in idx]]
        if len(run) == 2:
            seg = [VM.corner(*run[0]), VM.corner(*run[1])]
        else:
            seg = VG.fit_curve(run, tol)[0]["nodes"]
        if nodes:
            seg[0]["i"] = nodes[-1]["i"]
            nodes[-1] = seg[0]
            nodes += seg[1:]
        else:
            nodes += seg
    if len(nodes) > 1:  # el último nodo es la primera esquina otra vez
        nodes[0]["i"] = nodes[-1]["i"]
        nodes.pop()
    sub = {"nodes": nodes, "closed": True}
    _straighten(sub, tol * 0.5)
    return sub


def qpath_to_clean_subs(path: QPainterPath, tol: float = TOL) -> list[dict]:
    out = []
    for poly in path.toSubpathPolygons():
        pts = np.array([[q.x(), q.y()] for q in poly], float)
        if len(pts) < 3:
            continue
        area = 0.5 * abs(np.dot(pts[:, 0], np.roll(pts[:, 1], -1)) - np.dot(pts[:, 1], np.roll(pts[:, 0], -1)))
        if area < tol * tol:
            continue
        sub = polygon_to_sub(pts, tol)
        if sub:
            out.append(sub)
    return out


def boolean_qpaths(areas: list[QPainterPath], op: str):
    """Núcleo común del Buscatrazos (Vector y Graphics, G3): áreas de abajo arriba, en un mismo sistema → subtrazados
    de Bézier limpios en ese sistema ([] si no queda nada), o None si ninguna tiene área. Se opera a `WORK` unidades
    y el contorno se reajusta a curvas (esquinas + `fit_curve`, rectas que siguen rectas)."""
    box = None
    for a in areas:
        r = a.boundingRect()
        if not r.isEmpty():
            box = VG.union(box, (r.left(), r.top(), r.right(), r.bottom()))
    if box is None:
        return None
    s = WORK / max(box[2] - box[0], box[3] - box[1], 1e-9)
    T = QTransform(s, 0, 0, s, -box[0] * s, -box[1] * s)
    res = combine([T.map(a) for a in areas], op)
    subs = qpath_to_clean_subs(res)
    if not subs:
        return []
    back = VG.inv([s, 0, 0, s, -box[0] * s, -box[1] * s])
    return VG.transform_subs(subs, back)


def boolean_subs(doc: dict, ids, op: str):
    """→ (subtrazados en el mundo, id del objeto que da estilo y sitio) o None."""
    ids = VO.paint_order(doc, VO.top_level(doc, ids))
    if len(ids) < 2:
        return None
    subs = boolean_qpaths([node_area(VM.find(doc, i)[0], VG.parent_matrix(doc, i)) for i in ids], op)
    if subs is None:
        return None
    return subs, (ids[0] if op == "minus_front" else ids[-1])


def apply(tx, doc: dict, ids, op: str) -> str | None:
    """Hace la operación dentro de la transacción: quita los originales y deja un trazado. Devuelve su id."""
    got = boolean_subs(doc, ids, op)
    if got is None:
        return None
    subs, ref_id = got
    ids = VO.top_level(doc, ids)
    ref, par, _ = VM.find(doc, ref_id)
    leaves = [x for x, _, _ in VM.walk(ref) if x.get("style")]
    st = copy.deepcopy(leaves[0]["style"] if leaves else VM.style())
    st["fill_rule"] = "evenodd"
    if not st.get("fill") and not st.get("stroke"):
        st["fill"] = "#05070F"
    Pi = VG.inv(VG.parent_matrix(doc, ref_id))
    node = VM.path(VG.transform_subs(subs, Pi), st, OPS[op])
    if not subs:
        VO.delete(tx, doc, ids)  # sin área en común (intersecar dos que no se tocan): no queda nada
        return None
    tx.insert(par["children"], par["children"].index(ref), node)
    VO.delete(tx, doc, ids)
    return node["id"]
