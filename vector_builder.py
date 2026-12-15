"""VECTOR: generador de formas (como el de Illustrator o el de Affinity, código propio). Con varias formas elegidas,
sus solapes las parten en regiones; arrastrar por varias regiones las une en una forma, Alt + clic o arrastrar las
borra, y el resto queda como formas sueltas con el estilo de la de más arriba que las contenía.

Trabaja con las áreas de relleno de Qt (`vector_bool.node_area`) escaladas a `VB.WORK` unidades, como el
Buscatrazos, y vuelve a curvas limpias con `VB.polygon_to_sub`.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath, QPolygonF, QTransform

import vector_bool as VBO
import vector_geom as VG
import vector_model as VM
import vector_ops as VO

MIN_AREA = 4.0  # en unidades de trabajo²


@dataclass
class Region:
    path: QPainterPath  # en el espacio de trabajo
    owners: list[str]  # ids de los elegidos que la contienen, de abajo arriba


@dataclass
class Board:
    ids: list[str]  # elegidos, en orden de pintado
    regions: list[Region]
    T: QTransform  # mundo → trabajo
    back: list[float]  # trabajo → mundo (matriz SVG)

    def world_path(self, k: int) -> QPainterPath:
        return _qt(self.back).map(self.regions[k].path)

    def at(self, x: float, y: float) -> int | None:
        """Región bajo el punto del mundo (la más pequeña si hubiera dudas)."""
        q = self.T.map(QPointF(x, y))
        hits = [k for k, r in enumerate(self.regions) if r.path.contains(q)]
        if not hits:
            return None
        return min(hits, key=lambda k: _area(self.regions[k].path))


def _qt(m) -> QTransform:
    a, b, c, d, e, f = m
    return QTransform(a, b, c, d, e, f)


def _poly_area(poly: QPolygonF) -> float:
    s = 0.0
    n = poly.size()
    for i in range(n):
        p, q = poly.at(i), poly.at((i + 1) % n)
        s += p.x() * q.y() - q.x() * p.y()
    return abs(s) / 2


def _area(path: QPainterPath) -> float:
    return sum(_poly_area(p) for p in path.toFillPolygons())


def _components(path: QPainterPath) -> list[QPainterPath]:
    """Piezas sueltas de un área (cada contorno exterior con sus agujeros)."""
    polys = [p for p in path.toSubpathPolygons() if p.size() >= 3 and _poly_area(p) >= MIN_AREA]
    if len(polys) <= 1:
        return [path] if polys else []

    def depth(i):
        q = polys[i].at(0)
        return sum(1 for j, o in enumerate(polys) if j != i and o.containsPoint(q, Qt.OddEvenFill))

    ds = [depth(i) for i in range(len(polys))]
    outers = [i for i in range(len(polys)) if ds[i] % 2 == 0]
    if len(outers) <= 1:
        return [path]
    out = []
    for i in outers:
        p = QPainterPath()
        p.setFillRule(Qt.OddEvenFill)
        p.addPolygon(polys[i])
        p.closeSubpath()
        for j in range(len(polys)):  # sus agujeros: dentro de él y un nivel más hondo
            if ds[j] == ds[i] + 1 and polys[i].containsPoint(polys[j].at(0), Qt.OddEvenFill):
                p.addPolygon(polys[j])
                p.closeSubpath()
        out.append(p)
    return out


def board(doc: dict, ids) -> Board | None:
    """Regiones de los elegidos (de primer nivel, en orden de pintado). None si hay menos de dos formas."""
    ids = VO.paint_order(doc, VO.top_level(doc, ids))
    if len(ids) < 2:
        return None
    areas = [VBO.node_area(VM.find(doc, i)[0], VG.parent_matrix(doc, i)) for i in ids]
    box = None
    for a in areas:
        r = a.boundingRect()
        if not r.isEmpty():
            box = VG.union(box, (r.left(), r.top(), r.right(), r.bottom()))
    if box is None:
        return None
    s = VBO.WORK / max(box[2] - box[0], box[3] - box[1], 1e-9)
    T = QTransform(s, 0, 0, s, -box[0] * s, -box[1] * s)
    regions: list[Region] = []
    for i, a in zip(ids, areas):
        A = T.map(a)
        if _area(A) < MIN_AREA:
            continue
        nxt: list[Region] = []
        rest = QPainterPath(A)
        for r in regions:
            inter = r.path.intersected(A)
            out = r.path.subtracted(A)
            if _area(inter) >= MIN_AREA:
                nxt.append(Region(inter.simplified(), r.owners + [i]))
            if _area(out) >= MIN_AREA:
                nxt.append(Region(out.simplified(), list(r.owners)))
            rest = rest.subtracted(r.path)
        if _area(rest) >= MIN_AREA:
            nxt.append(Region(rest.simplified(), [i]))
        regions = nxt
    pieces = [Region(c, r.owners) for r in regions for c in _components(r.path)]
    return Board(ids, pieces, T, VG.inv([s, 0, 0, s, -box[0] * s, -box[1] * s]))


def _style_of(doc: dict, nid: str) -> dict:
    n, _, _ = VM.find(doc, nid)
    leaves = [x for x, _, _ in VM.walk(n) if x.get("style")]
    st = copy.deepcopy(leaves[-1]["style"] if leaves else VM.style())
    st["fill_rule"] = "evenodd"
    if not st.get("fill") and not st.get("stroke"):
        st["fill"] = "#05070F"
    return st


def apply(tx, doc: dict, b: Board, picked: list[int], delete: bool = False) -> list[str]:
    """Une las regiones elegidas (o las borra) y deja todo lo demás como formas sueltas. → ids nuevos."""
    picked = [k for k in dict.fromkeys(picked) if 0 <= k < len(b.regions)]
    if not picked:
        return []
    ref_id = b.ids[0]  # todo va donde estaba la de más abajo, en su grupo
    _ref, par, idx = VM.find(doc, ref_id)
    Pi = VG.inv(VG.parent_matrix(doc, ref_id))
    to_local = VG.mul(Pi, b.back)
    order = {i: k for k, i in enumerate(b.ids)}
    made = []  # (z, nodo)
    for k, r in enumerate(b.regions):
        if k in picked:
            continue
        subs = VBO.qpath_to_clean_subs(r.path)
        if subs:
            top = max(r.owners, key=order.get)
            made.append((order[top], VM.path(VG.transform_subs(subs, to_local), _style_of(doc, top), "Forma")))
    if not delete:
        u = QPainterPath()
        u.setFillRule(Qt.WindingFill)
        for k in picked:
            u = u.united(b.regions[k].path)
        subs = VBO.qpath_to_clean_subs(u.simplified())
        if subs:
            first = b.regions[picked[0]]
            top = max(first.owners, key=order.get)
            z = max(order[max(b.regions[k].owners, key=order.get)] for k in picked)
            made.append((z + 0.5, VM.path(VG.transform_subs(subs, to_local), _style_of(doc, top), "Forma unida")))
    made.sort(key=lambda zn: zn[0])
    for nid in b.ids:  # fuera los originales
        n, p2, _ = VM.find(doc, nid)
        if n is not None:
            tx.remove(p2["children"], n)
    idx = min(idx, len(par["children"]))
    for k, (_z, n) in enumerate(made):
        tx.insert(par["children"], idx + k, n)
    return [n["id"] for _z, n in made]
