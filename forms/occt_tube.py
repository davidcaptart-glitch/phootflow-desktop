"""El tubo por un recorrido (`forms.tube`). Solo en el proceso de OCCT: tramos rectos de cilindro y codos de rosco, exactos."""
from __future__ import annotations

import math

from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipe
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Vec
from OCP.TopoDS import TopoDS, TopoDS_Vertex
from OCP.BRep import BRep_Builder

from . import occt_ops as O


def way_frame(st: O.State, s: dict) -> O.Frame:
    """Dónde van las medidas del recorrido: el croquis, el plano de la hélice o el mundo."""
    if s.get("sketch"):
        return st.sketches[s["sketch"]][0]
    if "plane" in s:
        from .occt_gear import plane_frame
        return plane_frame(st, s["plane"], s["offset"])
    return O.Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))


def op_tube(st: O.State, s: dict) -> None:
    fr = way_frame(st, s)
    pt = lambda p: fr.pt(p[:2], p[2])  # noqa: E731
    to = lambda v: gp_Dir(*(fr.x[k] * v[0] + fr.y[k] * v[1] + fr.n[k] * v[2] for k in range(3)))  # noqa: E731
    path, closed = s["path"], s["closed"]
    if any(x["kind"] == "curve" for x in path):
        _free(st, s, fr)
        return
    ring = closed and len(path) == 1
    verts = []
    for p in [x["a"] for x in path] + ([] if closed else [path[-1]["b"]]):
        v = TopoDS_Vertex()
        BRep_Builder().MakeVertex(v, pt(p), O.VTOL)
        verts.append(v)
    wire, spine = BRepBuilderAPI_MakeWire(), []
    for i, x in enumerate(path):
        a, b = verts[i], verts[(i + 1) % len(verts)]
        if x["kind"] == "line":
            mk = BRepBuilderAPI_MakeEdge(a, b)
        else:
            c, out = pt(x["c"]), gp_Vec(pt(x["c"]), pt(x["a"]))
            circ = gp_Circ(gp_Ax2(c, to(x["n"]), gp_Dir(out)), out.Magnitude())
            mk = BRepBuilderAPI_MakeEdge(circ) if ring else BRepBuilderAPI_MakeEdge(circ, a, b)
        if not mk.IsDone():
            raise ValueError("OCCT no ha podido hacer el recorrido del tubo")
        wire.Add(mk.Edge())
        spine.append(wire.Edge())
    x = path[0]
    way = [q - p for p, q in zip(x["a"], x["b"])] if x["kind"] == "line" else _cross(x["n"], [p - c for p, c in zip(x["a"], x["c"])])
    ax = gp_Ax2(pt(x["a"]), to(way))
    R = s["diameter"] / 2
    radii = [("side", R)] + ([] if s["wall"] is None else [("inner", R - s["wall"])])
    whole = None
    for role, r in radii:
        edge = BRepBuilderAPI_MakeEdge(gp_Circ(ax, r)).Edge()
        w = BRepBuilderAPI_MakeWire(edge).Wire()
        mk = BRepOffsetAPI_MakePipe(wire.Wire(), BRepBuilderAPI_MakeFace(w, True).Face())
        mk.Build()
        if not mk.IsDone():
            raise ValueError("OCCT no ha podido llevar el tubo por ese recorrido")
        b = O.Body(mk.Shape())
        want = math.pi * r * r * s["length"]                   # el centro va por el recorrido: su volumen se sabe (Pappus)
        if abs(b.volume()) < 1e-12 or abs(abs(b.volume()) / want - 1) > 1e-6 or len(O.subshapes(b.shape, O.SOLID)) != 1:
            raise ValueError("El tubo no sale bien con ese recorrido")
        if not closed:
            b.tag(mk.FirstShape(), [f"{s['id']}/start"])
            b.tag(mk.LastShape(), [f"{s['id']}/end"])
        for seg, e in zip(path, spine):
            f = mk.Generated(e, edge)
            if not f.IsNull():
                for g in O.subshapes(f, O.FACE) or [f]:
                    b.tag(TopoDS.Face(g), [f"{s['id']}/{role}/{seg['name']}"])
        if any(not n for n in b.names):
            raise ValueError("El tubo no sale bien con ese recorrido")
        if b.volume() < 0:
            b = O._turned(b)
        whole = b if whole is None else _bored(whole, b)
    st.body = O._join(st, whole, s["op"], s["id"])


def _free(st: O.State, s: dict, fr: O.Frame) -> None:
    """Con alguna curva libre, el tubo es un barrido de su círculo."""
    from . import occt_sweep as SW
    legs = SW.pieces(SW.halved(SW.placed(s["path"], fr), s["closed"]))
    o, t = legs[0]["a"], legs[0]["ta"]
    x = SW.unit(SW.cross(t, (0.0, 0.0, 1.0) if abs(t[2]) < 0.9 else (1.0, 0.0, 0.0)))
    base, fid, whole = O.Frame(o, x, t), s["id"], None
    al = SW.Along(legs, s["closed"], base, 1.0, 0.0)
    for role, r in [("side", s["diameter"] / 2)] + ([] if s["wall"] is None else [("inner", s["diameter"] / 2 - s["wall"])]):
        edge = BRepBuilderAPI_MakeEdge(gp_Circ(base.axis((0, 0)), r)).Edge()
        w = BRepBuilderAPI_MakeWire(edge)
        b = SW.swept(st, al, w.Wire(), [("c", w.Edge())], lambda e, leg, role=role: f"{fid}/{e}" if e in ("start", "end") and not leg else f"{fid}/{role}/{leg}",
                     r, math.pi * r * r, (0.0, 0.0))
        whole = b if whole is None else _bored(whole, b)
    st.body = O._join(st, whole, s["op"], fid)


def _bored(a: O.Body, b: O.Body) -> O.Body:
    mk = O.BRepAlgoAPI_Cut(a.shape, b.shape)
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido vaciar el tubo")
    n = O.Body(mk.Shape())
    for body, ends in ((a, True), (b, False)):                 # las puntas son del tubo, no del hueco
        for f, ns in body.faces():
            for g in O.items(mk.Modified(f)) or [f]:
                n.tag(g, ns if ends else [x for x in ns if "/inner/" in x])
    return n


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
