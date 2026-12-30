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
        elif s["type"] in ("fillet", "chamfer"):
            row["edges"] = [[_along(e, k) for k in (0.5, 0.23, 0.81)] for r in s["edges"] for e in O.find_edges(prev.body, prev.kin, r)]
        if st.body is not None:
            shape = st.body.shape
            row |= {"volume": O.volume(shape), "area": O.area(shape)[0], "file": os.path.join(folder, f"paso-{n}.brep")}
            BRepTools.Write_s(shape, row["file"])
        out[s["id"]] = row
        prev = st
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
