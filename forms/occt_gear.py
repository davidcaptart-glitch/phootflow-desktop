"""Los engranajes de `forms.gears`, en sólido. Solo en el proceso de OCCT."""
from __future__ import annotations

import math

from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.GC import GC_MakeArcOfCircle
from OCP.GeomAPI import GeomAPI_Interpolate
from OCP.TopoDS import TopoDS
from OCP.collections import HArray1_gp_Pnt

from . import occt_ops as O


def plane_frame(st: O.State, pl, offset: float) -> O.Frame:
    """El plano de trabajo de una operación: el del mundo, una cara plana o un auxiliar, con su separación."""
    if not isinstance(pl, dict):
        return O.world_frame(pl, offset)
    if "helper" in pl:
        fr = O._helper_plane(st, pl)
    else:
        b = st.at(pl["face"])
        frs = [O.face_frame(b.map.FindKey(i + 1)) for i in O.find_faces(b, st.kin, pl["face"])]
        fr = frs[0]
        if any(math.dist(f.o, fr.o) > 1e-7 or math.dist(f.n, fr.n) > 1e-9 for f in frs[1:]):
            raise O.Doubt("La cara en la que se apoya ahora podría ser más de una")
    return O.Frame(tuple(a + n * offset for a, n in zip(fr.o, fr.n)), fr.x, fr.n)


def posed(fr: O.Frame, pose: list) -> O.Frame:
    """El sitio de un engranaje, dado en su plano."""
    o, x, n = pose
    to = lambda v: tuple(sum(e[k] * c for e, c in zip((fr.x, fr.y, fr.n), v)) for k in range(3))  # noqa: E731
    return O.Frame(tuple(a + b for a, b in zip(fr.o, to(o))), to(x), to(n))


def wire(at, outline: list, made: list):
    """El contorno en aristas; `at(p)` pone cada punto en su sitio."""
    vs: list = []

    def vertex(p):
        q = at(p)
        return O._vertex(vs, _At(q), O._xyz(q))
    mk = BRepBuilderAPI_MakeWire()
    for e in outline:
        ps = e["p"]
        a, b = vertex(ps[0]), vertex(ps[-1])
        if e["kind"] == "line":
            ed = BRepBuilderAPI_MakeEdge(a, b)
        elif e["kind"] == "arc":
            ed = BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(*(at(p) for p in ps)).Value(), a, b)
        else:
            arr = HArray1_gp_Pnt(1, len(ps))
            for i, p in enumerate(ps, 1):
                arr.SetValue(i, at(p))
            go = GeomAPI_Interpolate(arr, False, 1e-9)
            go.Perform()
            if not go.IsDone():
                raise ValueError("OCCT no ha podido trazar el diente")
            ed = BRepBuilderAPI_MakeEdge(go.Curve(), a, b)
        if not ed.IsDone():
            raise ValueError("OCCT no ha podido trazar el diente")
        mk.Add(ed.Edge())
        if not mk.IsDone():
            raise ValueError("El contorno del engranaje no se cierra")
        made.append((e["name"], mk.Edge()))
    return mk.Wire()


class _At:
    """Lo que `occt_ops._vertex` pide de un plano, con el punto ya puesto."""

    def __init__(self, p):
        self.p = p

    def pt(self, _p):
        return self.p


def bored(st: O.State, fid: str, b: O.Body, fr: O.Frame, d: float, h: float) -> O.Body:
    """El agujero del eje, de lado a lado."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    tool = O.Body(BRepPrimAPI_MakeCylinder(O.gp_Ax2(fr.pt((0, 0), -1.0), O.gp_Dir(*fr.n), O.gp_Dir(*fr.x)), d / 2, h + 2).Shape())
    for f, _ in tool.faces():
        if O.surface(f).GetType() == O.ST.GeomAbs_Cylinder:
            tool.tag(f, [f"{fid}/side/bore"])
    mk = O.BRepAlgoAPI_Cut(b.shape, tool.shape)
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido hacer el agujero del eje")
    return O.carry(b, mk, mk.Shape(), (tool,))


def op_gear(st: O.State, s: dict) -> None:
    fr = posed(plane_frame(st, s["plane"], s["offset"]), s["pose"])
    made: list = []
    w = wire(lambda p: fr.pt(p), s["outline"], made)
    mk = BRepBuilderAPI_MakeFace(fr.plane(), w, True)
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido cerrar el contorno del engranaje")
    b = O.prism(s["id"], TopoDS.Face(mk.Face()), made, fr.vec(s["width"]), st.kin, {})
    if s.get("bore"):
        b = bored(st, s["id"], b, fr, s["bore"], s["width"])
    if not b.ok():
        raise ValueError("El engranaje no sale bien con esas medidas")
    st.body = O._join(st, b, s["op"], s["id"])
