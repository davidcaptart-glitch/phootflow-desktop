"""Dentro del proceso del motor (lo llama `cad_read.occt_solid`): lo que la descripción neutra necesita de la geometría de verdad.

De cada paso: el plano de su croquis, un punto de la cara en que se apoya, los puntos de las aristas que toca **antes** de tocarlas y cómo
queda la pieza después (volumen, área, caja y su forma). Las referencias de FORMS las resuelve su propio motor: aquí no se adivina nada.
"""
from __future__ import annotations

import os


def describe(steps: list[dict], folder: str) -> dict:
    from OCP.BRepTools import BRepTools

    from forms import occt_ops as O
    out, prev = {}, O.State()
    for n, s in enumerate(steps):
        st, failed, _ = O.run(steps[:n + 1])
        if failed:
            raise ValueError(f"{failed[-1]['feature']}: {failed[-1]['message']}")
        row = {"bodies": len(st.bodies)}
        if s.get("off"):
            pass
        elif s["type"] == "sketch":
            row["frame"] = st.sketches[s["id"]][0].as_list()
            pl = s.get("plane")
            if isinstance(pl, dict) and "face" in pl:
                b = prev.at(pl["face"])
                row["on"] = [_inside(b.map.FindKey(i + 1)) for i in O.find_faces(b, prev.kin, pl["face"])]
        elif s["type"] == "mirror" and isinstance(s["plane"], dict) and "face" in s["plane"]:
            b = prev.at(s["plane"]["face"])
            row["on"] = [_inside(b.map.FindKey(i + 1)) for i in O.find_faces(b, prev.kin, s["plane"]["face"])]
        elif s["type"] in ("linear", "circular"):           # solo aristas: FreeCAD no sigue el eje de una cara
            row["axes"] = {k: [_along(O.find_edges(prev.at(s[k]["edge"]), prev.kin, s[k]["edge"])[0], q) for q in (0.5, 0.23, 0.81)]
                           for k in ("dir", "dir2", "axis") if isinstance(s.get(k), dict) and "edge" in s[k]}
        elif s["type"] in ("fillet", "chamfer"):
            row["edges"] = [[_along(e, k) for k in (0.5, 0.23, 0.81)] for r in s["edges"] for e in O.find_edges(prev.body, prev.kin, r)]
        if st.body is not None:
            shape = st.body.shape
            row |= {"volume": O.volume(shape), "area": O.area(shape)[0], "center": _center(shape), "file": os.path.join(folder, f"paso-{n}.brep")}
            BRepTools.Write_s(shape, row["file"])
        out[s["id"]] = row
        prev = st
    return out


def _center(shape) -> list[float]:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g)
    p = g.CentreOfMass()
    return [p.X(), p.Y(), p.Z()]


def split(file: str, lines: list, to: str) -> bool:
    """Parte los arcos abiertos que cruzan alguna de esas rectas ([punto, dirección]) y guarda la forma en `to`. La pieza no cambia: solo tiene
    más vértices. Es donde FreeCAD empieza sus círculos; False si no había nada que partir."""
    from OCP.BRep import BRep_Builder
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepAlgoAPI import BRepAlgoAPI_BuilderAlgo
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepTools import BRepTools
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as Map, List_TopoDS_Shape
    from OCP.ElCLib import ElCLib
    from OCP.GeomAbs import GeomAbs_CurveType
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_ShapeEnum
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS, TopoDS_Shape
    s, m, spots = TopoDS_Shape(), Map(), []
    BRepTools.Read_s(s, file, BRep_Builder())
    TopExp.MapShapes_s(s, TopAbs_ShapeEnum.TopAbs_EDGE, m)
    for n in range(1, m.Extent() + 1):
        c = BRepAdaptor_Curve(TopoDS.Edge(m.FindKey(n)))
        if c.GetType() != GeomAbs_CurveType.GeomAbs_Circle or c.LastParameter() - c.FirstParameter() > 6.2831:
            continue
        circle = c.Circle()
        o = circle.Location()
        for p, d in lines:
            k = sum((a - b) * u for a, b, u in zip((o.X(), o.Y(), o.Z()), p, d))
            q = gp_Pnt(*(a + k * u for a, u in zip(p, d)))
            if abs(q.Distance(o) - circle.Radius()) > 1e-6 or circle.Distance(q) > 1e-6:
                continue
            t = ElCLib.Parameter_s(circle, q)
            while t < c.FirstParameter():
                t += 6.283185307179586
            if c.FirstParameter() + 1e-6 < t < c.LastParameter() - 1e-6:
                spots.append(BRepBuilderAPI_MakeVertex(q).Vertex())
    if not spots:
        return False
    args = List_TopoDS_Shape()
    for x in (s, *spots):
        args.Append(x)
    b, solids = BRepAlgoAPI_BuilderAlgo(), Map()
    b.SetArguments(args)
    b.Build()
    TopExp.MapShapes_s(b.Shape(), TopAbs_ShapeEnum.TopAbs_SOLID, solids)
    if not b.IsDone() or solids.Extent() != 1:
        return False
    return bool(BRepTools.Write_s(solids.FindKey(1), to))


def index(asked: list[dict]) -> list[dict]:
    """[{"at": números, "file": la forma en que valen}]. El número de cada arista o cara (como las cuenta OCCT, desde 1) que pasa por alguno de sus puntos: [{"file", "kind", "points"}]."""
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepTools import BRepTools
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as Map
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_ShapeEnum
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS, TopoDS_Shape
    out = []
    for a in asked:
        if a.get("lines") and (os.path.exists(a["split"]) or split(a["file"], a["lines"], a["split"])):
            a["file"] = a["split"]
        s, m = TopoDS_Shape(), Map()
        BRepTools.Read_s(s, a["file"], BRep_Builder())
        TopExp.MapShapes_s(s, getattr(TopAbs_ShapeEnum, "TopAbs_" + a["kind"].upper()), m)
        spots = [BRepBuilderAPI_MakeVertex(gp_Pnt(*p)).Vertex() for p in a["points"]]
        out.append({"file": a["file"], "at": [n for n in range(1, m.Extent() + 1) if any(BRepExtrema_DistShapeShape(m.FindKey(n), v).Value() < 1e-6 for v in spots)]})
    return out


def _along(edge, k: float) -> list[float]:
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    c = BRepAdaptor_Curve(edge)
    p = c.Value(c.FirstParameter() + k * (c.LastParameter() - c.FirstParameter()))
    return [p.X(), p.Y(), p.Z()]


def _inside(face) -> list[float]:
    """Un punto que cae de verdad en la cara, y no en uno de sus agujeros."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepTools import BRepTools
    from OCP.gp import gp_Pnt2d
    from OCP.TopAbs import TopAbs_State
    from OCP.TopoDS import TopoDS
    f = TopoDS.Face(face)
    u0, u1, v0, v1 = BRepTools.UVBounds_s(f)
    for n in (2, 3, 7, 23, 61):
        for i in range(1, n):
            for j in range(1, n):
                q = gp_Pnt2d(u0 + (u1 - u0) * i / n, v0 + (v1 - v0) * j / n)
                c = BRepClass_FaceClassifier(f, q, 1e-6)
                if c.State() == TopAbs_State.TopAbs_IN:
                    p = BRep_Tool.Surface_s(f).Value(q.X(), q.Y())
                    return [p.X(), p.Y(), p.Z()]
    raise ValueError("no se encuentra un punto en la cara del croquis")
