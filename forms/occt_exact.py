"""Devolver a lo importado su forma exacta (dentro del proceso del motor).

Un IGES trae planos y cilindros como B-splines, y un agujero redondo partido en decenas de arcos casi iguales. Así las
operaciones son lentas y alguna de OCCT se cae. `exact` cambia cada cara y cada arista que **ya es** un plano, un cilindro,
una recta o un círculo (a menos de `O.ANA` mm las caras, `NEAR` las aristas) por el de verdad y junta los trozos. Solo se
da por bueno si sigue siendo un sólido válido, cerrado y con el mismo volumen y superficie; si no, se queda como llegó.
"""
from __future__ import annotations

import math

from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
from OCP.BRepTools import BRepTools_ReShape
from OCP.ElCLib import ElCLib
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.ShapeFix import ShapeFix_Face
from OCP.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Face

from . import occt_ops as O

NEAR = 2e-3                      # mm: lo que puede separarse un arco cosido del círculo del que es parte
SAME = 1e-5                      # diferencia relativa de volumen y superficie admitida
FORWARD = TopAbs_Orientation.TopAbs_FORWARD


def _axis(s):
    t = s.GetType()
    x = {O.ST.GeomAbs_Cylinder: "Cylinder", O.ST.GeomAbs_Cone: "Cone", O.ST.GeomAbs_Torus: "Torus"}.get(t)
    return getattr(s, x)().Axis() if x else None


def _about(ax, p) -> tuple[float, float]:
    """(altura sobre el eje, distancia al eje) de un punto."""
    w = O.gp_Vec(ax.Location(), p)
    h = w.Dot(O.gp_Vec(ax.Direction()))
    return h, math.sqrt(max(w.SquareMagnitude() - h * h, 0.0))


def _circle(c, a: float, z: float, sides: list):
    """El círculo del que es parte un arco: el que da el eje de una de sus caras, que un arco corto no lo sabe."""
    pts = [c.Value(a + (z - a) * k / 8) for k in range(9)]
    for s in sorted(sides, key=lambda s: s.GetType() != O.ST.GeomAbs_Cylinder):
        ax = _axis(s)
        if ax is None:
            continue
        hr = [_about(ax, p) for p in pts]
        hs, rs = [x[0] for x in hr], [x[1] for x in hr]
        if max(hs) - min(hs) < NEAR and max(rs) - min(rs) < NEAR:
            r = s.Cylinder().Radius() if s.GetType() == O.ST.GeomAbs_Cylinder else sum(rs) / 9
            v = O.gp_Vec(ax.Direction()).Multiplied(sum(hs) / 9)
            return O.gp_Circ(O.gp_Ax2(ax.Location().Translated(v), ax.Direction()), r) if r > 1e-6 else None
    return None


def _arc(ci, v1, v2, start, mid):
    """La arista de `ci` entre los dos vértices que pasa por `mid`."""
    x = O.gp_Vec(ci.Location(), start)
    for turn in (1, -1):
        n = ci.Axis().Direction() if turn > 0 else ci.Axis().Direction().Reversed()
        k = O.gp_Circ(O.gp_Ax2(ci.Location(), n, O.gp_Dir(x)), ci.Radius())
        m = O.BRepBuilderAPI_MakeEdge(k, v1, v2)
        if m.IsDone():
            t = O.BRepAdaptor_Curve(m.Edge())
            if (ElCLib.Parameter_s(k, mid) - t.FirstParameter()) % (2 * math.pi) <= t.LastParameter() - t.FirstParameter():
                return m.Edge()
    return None


def _edges(shape):
    bb, rs, seen = BRep_Builder(), BRepTools_ReShape(), {}
    fm, an = O.ShapeMap(), O.Ancestors()
    O.TopExp.MapShapes_s(shape, O.FACE, fm)
    O.TopExp.MapShapesAndAncestors_s(shape, O.EDGE, O.FACE, an)
    sides = [O.surface(fm.FindKey(i)) for i in range(1, fm.Extent() + 1)]
    for e in O.subshapes(shape, O.EDGE):
        e = TopoDS.Edge(e.Oriented(FORWARD))
        c = O.BRepAdaptor_Curve(e)
        if BRep_Tool.Degenerated_s(e) or c.GetType() == O.CT.GeomAbs_Line:
            continue
        a, z = c.FirstParameter(), c.LastParameter()
        v1, v2 = O.TopExp.FirstVertex_s(e), O.TopExp.LastVertex_s(e)
        if O.curve(e).GetType() == O.CT.GeomAbs_Line:
            m = O.BRepBuilderAPI_MakeEdge(v1, v2)
            if m.IsDone():
                rs.Replace(e, m.Edge())
            continue
        key = tuple(sorted({fm.FindIndex(f) - 1 for f in O.items(an.FindFromKey(e))}))
        ci = _circle(c, a, z, [sides[k] for k in key])
        if ci is None:
            continue
        for g in seen.setdefault(key, []):                     # los arcos del mismo borde son del mismo círculo
            if (g.Location().Distance(ci.Location()) < NEAR and abs(g.Radius() - ci.Radius()) < NEAR
                    and abs(g.Axis().Direction().Dot(ci.Axis().Direction())) > 1 - 1e-6):
                ci = g
                break
        else:
            seen[key].append(ci)
        for v in (v1, v2):
            h, r = _about(ci.Axis(), BRep_Tool.Pnt_s(v))
            off = math.hypot(h, r - ci.Radius())
            if off > BRep_Tool.Tolerance_s(v):
                bb.UpdateVertex(v, off * 1.01 + 1e-7)
        n = _arc(ci, v1, v2, c.Value(a), c.Value(a + 0.51 * (z - a)))
        if n is not None:
            rs.Replace(e, n)
    return rs.Apply(shape)


def _normal(s, u: float, v: float):
    p, a, b = O.gp_Pnt(), O.gp_Vec(), O.gp_Vec()
    s.D1(u, v, p, a, b)
    return p, a.Crossed(b)


def _face(g, old, turn: bool):
    """Una cara sobre la superficie `g` con los contornos de otra."""
    bb, new = BRep_Builder(), TopoDS_Face()
    bb.MakeFace(new, g, TopLoc_Location(), 1e-6)
    ex = TopExp_Explorer(old, TopAbs_ShapeEnum.TopAbs_WIRE)
    while ex.More():
        bb.Add(new, ex.Current().Reversed() if turn else ex.Current())
        ex.Next()
    return new


def _faces(shape, areas: list[float]):
    """`areas` = lo que medía cada cara antes de tocar sus aristas."""
    rs = BRepTools_ReShape()
    for f, want in zip(O.subshapes(shape, O.FACE), areas):
        f = TopoDS.Face(f)
        s = O.BRepAdaptor_Surface(f)
        g = None
        if s.GetType() not in O.SURF:
            c = O.GeomConvert_SurfToAnaSurf(BRep_Tool.Surface_s(f))
            g = c.ConvertToAnalytical(O.ANA)
            g = None if g is None or c.Gap() > O.ANA else g
        if g is None:
            if not O.valid(f):                                 # se queda, pero le faltan las aristas nuevas
                fx = ShapeFix_Face(TopoDS.Face(f.Oriented(FORWARD)))
                fx.Perform()
                rs.Replace(f, fx.Face().Reversed() if f.Orientation() == O.REVERSED else fx.Face())
            continue
        p, n = _normal(s, (s.FirstUParameter() + s.LastUParameter()) / 2, (s.FirstVParameter() + s.LastVParameter()) / 2)
        u, v = GeomAPI_ProjectPointOnSurf(p, g).LowerDistanceParameters()
        flip = n.Dot(_normal(O.GeomAdaptor_Surface(g), u, v)[1]) < 0
        fx = ShapeFix_Face(_face(g, f.Oriented(FORWARD), flip))
        fx.Perform()
        k = fx.Face()
        if O.area(k)[0] < 0:                                   # en media superficie cerrada puede dejar el contorno al revés
            k = _face(g, k.Oriented(FORWARD), True)
        if abs(O.area(k)[0] - want) <= 1e-3 * want and O.valid(k):
            rs.Replace(f, k.Reversed() if flip != (f.Orientation() == O.REVERSED) else k)
    return rs.Apply(shape)


def _plain(solid) -> bool:
    """¿Ya llega con sus formas de verdad (planos, cilindros, rectas, círculos)? Es lo normal en un STEP."""
    return (all(O.BRepAdaptor_Surface(TopoDS.Face(f)).GetType() in O.SURF for f in O.subshapes(solid, O.FACE))
            and all(BRep_Tool.Degenerated_s(TopoDS.Edge(e)) or O.BRepAdaptor_Curve(TopoDS.Edge(e)).GetType() in O.CURVE for e in O.subshapes(solid, O.EDGE)))


def exact(solid, free):
    """El mismo sólido con sus formas exactas, o None si no se puede asegurar que es el mismo. `free` cuenta lados abiertos."""
    if _plain(solid):                                          # nada que cambiar: como mucho, juntar caras partidas
        u = O.ShapeUpgrade_UnifySameDomain(BRepBuilderAPI_Copy(solid).Shape(), True, True, False)
        u.Build()
        if all(len(O.subshapes(u.Shape(), k)) == len(O.subshapes(solid, k)) for k in (O.FACE, O.EDGE)):
            return solid
    v, a = O.volume(solid), O.area(solid)[0]
    areas = [O.area(f)[0] for f in O.subshapes(solid, O.FACE)]
    for edges in (True, False):                                # si las aristas estorban, al menos las caras
        try:
            s = BRepBuilderAPI_Copy(solid).Shape()
            s = _faces(_edges(s) if edges else s, areas)
            u = O.ShapeUpgrade_UnifySameDomain(s, True, True, False)
            u.Build()
            for t in (u.Shape(), s):
                got = O.subshapes(t, O.SOLID)
                if (len(got) == 1 and O.valid(got[0]) and not free(got[0]) and abs(O.volume(got[0]) - v) <= SAME * abs(v)
                        and abs(O.area(got[0])[0] - a) <= SAME * a):
                    return got[0]
        except Exception:                                      # noqa: BLE001 - se queda como llegó
            continue
    return None
