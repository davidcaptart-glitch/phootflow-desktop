"""Lo que sabe hacer el proceso del motor de sólidos (OCCT por `OCP`). Solo se importa dentro de `occt_worker`.

`rebuild` recorre los pasos de `forms.doc.plan`. Cada cara lleva un conjunto de **nombres**: quién la creó y su papel.
Tras cada operación los nombres pasan a las caras nuevas con lo que OCCT informa (modificadas, generadas, borradas); al
unir dos caras del mismo plano la que queda tiene los de las dos. Una referencia se busca por esos nombres
(`find_edges`, `find_faces`); si falta o es dudosa, la operación falla (`Lost`, `Doubt`) y el sólido sigue como estaba.

El estado tras cada paso se guarda por la huella de la receta hasta ahí: cambiar una medida rehace solo desde ahí.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import struct
import time

from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.Bnd import Bnd_Box
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.Geom import Geom_BSplineCurve
from OCP.GeomAbs import GeomAbs_CurveType as CT
from OCP.GeomAbs import GeomAbs_SurfaceType as ST
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_ReturnStatus
from OCP.IGESControl import IGESControl_Reader
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_Reader, STEPControl_StepModelType, STEPControl_Writer
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum
from OCP.TopExp import TopExp, TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Vertex
from OCP.collections import (Array1_double, Array1_gp_Pnt, Array1_int,
                             IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as Ancestors,
                             IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as ShapeMap)
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Elips, gp_Pln, gp_Pnt, gp_Vec

FACE, EDGE, VERTEX = TopAbs_ShapeEnum.TopAbs_FACE, TopAbs_ShapeEnum.TopAbs_EDGE, TopAbs_ShapeEnum.TopAbs_VERTEX
SOLID = TopAbs_ShapeEnum.TopAbs_SOLID
REVERSED = TopAbs_Orientation.TopAbs_REVERSED
VTOL = 2e-6                      # mm: los extremos de dos curvas del croquis se juntan a menos de `sketch2d.tol.LINEAR`
KEEP = 400                       # estados guardados
SURF = {ST.GeomAbs_Plane: "plane", ST.GeomAbs_Cylinder: "cylinder", ST.GeomAbs_Cone: "cone",
        ST.GeomAbs_Sphere: "sphere", ST.GeomAbs_Torus: "torus"}
CURVE = {CT.GeomAbs_Line: "line", CT.GeomAbs_Circle: "circle", CT.GeomAbs_Ellipse: "ellipse"}


class Lost(ValueError):
    """La cara o la arista ya no existe."""
    code = "lost"


class Doubt(ValueError):
    """Podría ser más de una: se pregunta."""
    code = "doubt"


def version() -> str:
    import importlib.metadata as md
    for name in ("cadquery-ocp-novtk", "cadquery-ocp"):
        try:
            return ".".join(md.version(name).split(".")[:3])
        except md.PackageNotFoundError:
            continue
    return "?"


def volume(shape) -> float:
    """Con Gauss–Kronrod por tramos: `VolumeProperties` se equivoca hasta un 0,2 % en paredes de B-spline con esquinas
    (letras, dibujos a mano), también pidiéndole más precisión; esta da el área del contorno × el alto a 1e-9."""
    g = GProp_GProps()
    if BRepGProp.VolumePropertiesGK_s(shape, g, 1e-9, False, True, False, False) < 0:
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, g, 1e-6)
    return g.Mass()


def area(shape) -> tuple[float, tuple]:
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, g, 1e-6)
    c = g.CentreOfMass()
    return g.Mass(), (c.X(), c.Y(), c.Z())


def valid(shape) -> bool:
    return shape is not None and not shape.IsNull() and BRepCheck_Analyzer(shape).IsValid()


def subshapes(shape, kind) -> list:
    m = ShapeMap()
    TopExp.MapShapes_s(shape, kind, m)
    return [m.FindKey(i) for i in range(1, m.Extent() + 1)]


def items(lst) -> list:
    """Una lista de OCCT. Sin llegar al final de su iterador: acabarlo lanza una excepción de C++ que cuesta 0,5 ms."""
    return [x for _, x in zip(range(lst.Size()), lst)]


def _xyz(p) -> tuple[float, float, float]:
    return p.X(), p.Y(), p.Z()


# ---------------------------------------------------------------------------------------------- cuerpo con nombres
class Body:
    """Un sólido y los nombres de sus caras."""

    def __init__(self, shape, names=None):
        self.shape = shape
        self.map = ShapeMap()
        TopExp.MapShapes_s(shape, FACE, self.map)
        self.names: list[frozenset] = [frozenset()] * self.map.Extent()
        self._edges = None
        for f, ns in names or ():
            self.tag(f, ns)

    def tag(self, face, names) -> bool:
        i = self.map.FindIndex(face)
        if i:
            self.names[i - 1] = self.names[i - 1] | frozenset(names)
        return bool(i)

    def faces(self):
        return [(TopoDS.Face(self.map.FindKey(i + 1)), n) for i, n in enumerate(self.names)]

    def edges(self) -> list:
        """[(arista, i de cara, j de cara)] sin costuras de un cilindro ni aristas sin longitud."""
        if self._edges is None:
            m, out = Ancestors(), []
            TopExp.MapShapesAndAncestors_s(self.shape, EDGE, FACE, m)
            for k in range(1, m.Extent() + 1):
                e = TopoDS.Edge(m.FindKey(k))
                fs = sorted({self.map.FindIndex(f) - 1 for f in items(m.FindFromIndex(k))})
                if len(fs) == 2 and not BRep_Tool.Degenerated_s(e):
                    out.append((e, fs[0], fs[1]))
            self._edges = out
            v = Ancestors()
            TopExp.MapShapesAndAncestors_s(self.shape, VERTEX, FACE, v)
            self._verts = v
        return self._edges

    def ends(self, e, i: int, j: int) -> list[list[list[str]]]:
        """Las otras caras que tocan cada punta de la arista, recorrida como la recorre la cara `i`."""
        self.edges()
        rev = False
        ex = TopExp_Explorer(self.map.FindKey(i + 1), EDGE)
        while ex.More():
            if ex.Current().IsSame(e):
                rev = ex.Current().Orientation() == REVERSED
                break
            ex.Next()
        out = []
        for v in (TopExp.FirstVertex_s(e), TopExp.LastVertex_s(e)):
            fs = {self.map.FindIndex(f) - 1 for f in items(self._verts.FindFromKey(v))} if self._verts.Contains(v) else set()
            out.append(sorted(sorted(self.names[k]) for k in fs - {i, j}))
        return out[::-1] if rev else out


def carry(old: Body, mk, new_shape, extra=()) -> Body:
    """El cuerpo nuevo con los nombres de `old` llevados por el informe de la operación `mk`."""
    b = Body(new_shape)
    for body in (old, *extra):
        for f, ns in body.faces():
            if not ns:
                continue
            mod = items(mk.Modified(f))
            if mod:
                for g in mod:
                    b.tag(g, ns)
            elif not (mk.IsRemoved(f) if hasattr(mk, "IsRemoved") else mk.IsDeleted(f)):
                b.tag(f, ns)
    return b


def unify(b: Body) -> Body:
    """Junta caras del mismo plano (o cilindro) que una suma deja partidas."""
    u = ShapeUpgrade_UnifySameDomain(b.shape, True, True, False)
    u.Build()
    return carry(b, u.History(), u.Shape())


# ---------------------------------------------------------------------------------------------- referencias
class Kin:
    """Quién desciende de quién: una línea partida en dos deja hijas con su `from`."""

    def __init__(self):
        self.up: dict[str, tuple[str, ...]] = {}          # «f2/side/e7» → («f2/side/e3», …)

    def add(self, name: str, olds) -> None:
        if olds:
            self.up[name] = tuple(olds)

    def hits(self, names: frozenset, ref) -> frozenset:
        """Qué nombres de la referencia cumple una cara (el mismo o una hija nacida después)."""
        had = set(ref.get("had") or ())
        got = set()
        for n in names:
            if n in ref["names"]:
                got.add(n)
            elif n not in had:
                got.update(k for k in self.up.get(n, ()) if k in ref["names"])
        return frozenset(got)


def _name_ref(kin: Kin, names) -> dict:
    """Referencia a una cara por sus nombres; `had` = las hijas que ya existían (esas no son ella)."""
    names = sorted(names)
    d = {"names": names}
    had = sorted(n for n, up in kin.up.items() if n not in names and any(k in names for k in up))
    if had:
        d["had"] = had
    return d


def _same_ends(kin: Kin, ref_ends, now_ends) -> bool:
    for want, now in zip(ref_ends, now_ends):
        if len(want) != len(now):
            return False
        left = [frozenset(n) for n in now]
        for w in want:
            k = next((i for i, n in enumerate(left) if kin.hits(n, {"names": w})), None)
            if k is None:
                return False
            left.pop(k)
    return True


def _narrow(cands: list, full: list) -> list:
    """Si alguna cumple todos los nombres, solo esas."""
    best = [c for c, ok in zip(cands, full) if ok]
    return best or cands


def edge_ref(b: Body, kin: Kin, k: int) -> dict:
    """Lo que se guarda al elegir la arista `k` de `b.edges()`."""
    es = b.edges()
    e, i, j = es[k]
    if sorted(b.names[j]) < sorted(b.names[i]):
        i, j = j, i
    a, c = _name_ref(kin, b.names[i]), _name_ref(kin, b.names[j])
    if not a["names"] or not c["names"]:
        raise Lost("Esta arista no tiene nombre estable")
    ref = {"a": a, "b": c, "ends": b.ends(e, i, j)}
    pair = [x for x in es if {x[1], x[2]} & {i} and {x[1], x[2]} & {j}
            or {b.names[x[1]], b.names[x[2]]} == {b.names[i], b.names[j]}]
    ref["of"] = len(pair)
    if len(pair) > 1:
        same = 0
        for e2, i2, j2 in pair:
            if b.names[i2] != b.names[i]:
                i2, j2 = j2, i2
            same += _same_ends(kin, ref["ends"], b.ends(e2, i2, j2))
        if same > 1:
            ref["twins"] = same
    c0 = BRepAdaptor_Curve(e)
    ref["near"] = [round(x, 6) for x in _xyz(c0.Value((c0.FirstParameter() + c0.LastParameter()) / 2))]
    return ref


def find_edges(b: Body, kin: Kin, ref: dict) -> list:
    """Las aristas de una referencia. `Lost` si no está; `Doubt` si podría ser otra."""
    cands, full = [], []
    na, nb = len(ref["a"]["names"]), len(ref["b"]["names"])
    for e, i, j in b.edges():
        for x, y in ((i, j), (j, i)):
            ha, hb = kin.hits(b.names[x], ref["a"]), kin.hits(b.names[y], ref["b"])
            if ha and hb:
                cands.append((e, x, y, ha, hb))
                full.append(len(ha) == na and len(hb) == nb)
                break
    cands = _narrow(cands, full)
    if not cands:
        raise Lost("La arista elegida ya no existe")
    if ref.get("of", 1) == 1:
        # era todo el cruce de las dos caras: sigue siéndolo aunque ahora esté cortado en tramos
        if len({(c[3], c[4]) for c in cands}) > 1:
            raise Doubt("La arista elegida ahora podría ser más de una")
        return [c[0] for c in cands]
    if ref.get("twins"):
        raise Doubt("Hay varias aristas iguales a la elegida")
    got = [c[0] for c in cands if _same_ends(kin, ref["ends"], b.ends(c[0], c[1], c[2]))]
    if not got:
        raise Doubt("La arista elegida ha cambiado y no se sabe cuál es ahora")
    if len(got) > 1:
        raise Doubt("La arista elegida ahora podría ser más de una")
    return got


def _around(b: Body, i: int) -> list[list[str]]:
    return sorted({tuple(sorted(b.names[y if x == i else x])) for _, x, y in b.edges() if i in (x, y)})


def face_ref(b: Body, kin: Kin, i: int) -> dict:
    ref = _name_ref(kin, b.names[i])
    if not ref["names"]:
        raise Lost("Esta cara no tiene nombre estable")
    same = [k for k, n in enumerate(b.names) if n == b.names[i]]
    ref["of"], ref["around"] = len(same), [list(t) for t in _around(b, i)]
    if sum(_around(b, k) == _around(b, i) for k in same) > 1:
        ref["twins"] = True
    ref["near"] = [round(x, 6) for x in area(b.map.FindKey(i + 1))[1]]
    return ref


def find_faces(b: Body, kin: Kin, ref: dict) -> list[int]:
    cands, full = [], []
    for i, n in enumerate(b.names):
        h = kin.hits(n, ref)
        if h:
            cands.append((i, h))
            full.append(len(h) == len(ref["names"]))
    cands = _narrow(cands, full)
    if not cands:
        raise Lost("La cara elegida ya no existe")
    if len(cands) > 1 and len({h for _, h in cands}) > 1:
        raise Doubt("La cara elegida ahora podría ser más de una")
    if ref.get("of", 1) == 1 or len(cands) == 1 and ref.get("of", 1) == 1:
        return [i for i, _ in cands]
    if ref.get("twins"):
        raise Doubt("Hay varias caras iguales a la elegida")
    want = [tuple(x) for x in ref["around"]]
    got = [i for i, _ in cands if [tuple(x) for x in _around(b, i)] == want]
    if len(got) != 1:
        raise Doubt("La cara elegida ha cambiado y no se sabe cuál es ahora")
    return got


# ---------------------------------------------------------------------------------------------- planos y croquis
class Frame:
    """Plano de trabajo: origen, x, y, normal hacia fuera."""

    def __init__(self, o, x, n):
        self.o, self.x, self.n = o, x, n
        self.y = (n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0])

    def pt(self, p, h: float = 0.0):
        return gp_Pnt(*(self.o[k] + self.x[k] * p[0] + self.y[k] * p[1] + self.n[k] * h for k in range(3)))

    def axis(self, p):
        return gp_Ax2(self.pt(p), gp_Dir(*self.n), gp_Dir(*self.x))

    def vec(self, d):
        return gp_Vec(*(c * d for c in self.n))

    def plane(self):
        from OCP.gp import gp_Ax3
        return gp_Pln(gp_Ax3(self.pt((0, 0)), gp_Dir(*self.n), gp_Dir(*self.x)))

    def as_list(self):
        return {"o": list(self.o), "x": list(self.x), "y": list(self.y), "n": list(self.n)}


def world_frame(name: str, offset: float) -> Frame:
    n, x = {"XY": ((0, 0, 1), (1, 0, 0)), "XZ": ((0, -1, 0), (1, 0, 0)), "YZ": ((1, 0, 0), (0, 1, 0))}[name]
    return Frame(tuple(offset * c for c in n), x, n)


def face_frame(face) -> Frame:
    """El plano de una cara, siempre igual para el mismo plano: origen = el del mundo proyectado; x = X (o Y) del
    mundo proyectada. No depende de cómo guarde OCCT la cara."""
    s = BRepAdaptor_Surface(TopoDS.Face(face))
    if s.GetType() != ST.GeomAbs_Plane:
        raise ValueError("Esa cara no es plana")
    pl = s.Plane()
    n = _xyz(pl.Axis().Direction())
    if not pl.Direct():
        n = tuple(-c for c in n)
    if face.Orientation() == REVERSED:
        n = tuple(-c for c in n)
    n = tuple(round(c) + 0.0 if abs(c - round(c)) < 1e-12 else c for c in n)
    d = sum(a * b for a, b in zip(_xyz(pl.Location()), n))
    x = (1, 0, 0) if abs(n[0]) < 0.9 else (0, 1, 0)
    k = sum(a * b for a, b in zip(x, n))
    x = tuple(a - k * b for a, b in zip(x, n))
    m = math.sqrt(sum(a * a for a in x))
    return Frame(tuple(c * d for c in n), tuple(a / m for a in x), n)


def _vertex(cache: list, fr: Frame, p):
    for q, v in cache:
        if math.dist(p, q) <= VTOL:
            return v
    v = TopoDS_Vertex()
    BRep_Builder().MakeVertex(v, fr.pt(p), VTOL)
    cache.append((tuple(p), v))
    return v


def _bspline(fr: Frame, e: dict):
    kn, mu = [], []
    for k in e["knots"]:
        if kn and abs(k - kn[-1]) <= 1e-12:
            mu[-1] += 1
        else:
            kn.append(k)
            mu.append(1)
    P, W = Array1_gp_Pnt(1, len(e["poles"])), Array1_double(1, len(e["poles"]))
    for i, q in enumerate(e["poles"], 1):
        P.SetValue(i, fr.pt(q))
        W.SetValue(i, float((e.get("weights") or [1.0] * len(e["poles"]))[i - 1]))
    K, U = Array1_double(1, len(kn)), Array1_int(1, len(kn))
    for i, (k, m) in enumerate(zip(kn, mu), 1):
        K.SetValue(i, k)
        U.SetValue(i, m)
    return Geom_BSplineCurve(P, W, K, U, e["degree"])


def make_edge(fr: Frame, e: dict, verts: list):
    a, b = (None if e.get("a") is None else _vertex(verts, fr, e["a"]),
            None if e.get("b") is None else _vertex(verts, fr, e["b"]))
    if e["kind"] == "line":
        m = BRepBuilderAPI_MakeEdge(a, b)
    elif e["kind"] == "circle":
        c = gp_Circ(fr.axis(e["c"]), e["r"])
        m = BRepBuilderAPI_MakeEdge(c) if a is None else BRepBuilderAPI_MakeEdge(c, a, b)
    elif e["kind"] == "ellipse":
        M = e["major"]
        L = math.hypot(*M)
        d = gp_Dir(*(fr.x[k] * M[0] / L + fr.y[k] * M[1] / L for k in range(3)))
        c = gp_Elips(gp_Ax2(fr.pt(e["c"]), gp_Dir(*fr.n), d), L, L * e["ratio"])
        m = BRepBuilderAPI_MakeEdge(c) if a is None else BRepBuilderAPI_MakeEdge(c, a, b)
    else:
        m = BRepBuilderAPI_MakeEdge(_bspline(fr, e), a, b, e["t"][0], e["t"][1])
    if not m.IsDone():
        raise ValueError(f"No se puede hacer la arista {e['id']}")
    return m.Edge()


def make_wire(fr: Frame, loop: list, hole: bool, verts: list, made: list):
    w = BRepBuilderAPI_MakeWire()
    for e in (reversed(loop) if hole else loop):
        ed = make_edge(fr, e, verts)
        if e["fwd"] == hole:
            ed = TopoDS.Edge(ed.Reversed())
        w.Add(ed)
        if not w.IsDone():
            raise ValueError("El contorno no se cierra")
        made.append((e["id"], w.Edge()))
    return w.Wire()


def region_face(fr: Frame, sk: dict, r: dict):
    """La cara de una región y sus aristas con el id de su entidad."""
    verts, made = [], []
    mk = BRepBuilderAPI_MakeFace(fr.plane(), make_wire(fr, sk["loops"][r["outer"]], False, verts, made), True)
    for h in r["holes"]:
        mk.Add(make_wire(fr, sk["loops"][h], True, verts, made))
    if not mk.IsDone():
        raise ValueError("El contorno no da una cara")
    return mk.Face(), made


def prism(fid: str, face, made, vec, kin: Kin, up: dict) -> Body:
    mk = BRepPrimAPI_MakePrism(face, vec)
    b = Body(mk.Shape())
    b.tag(mk.FirstShape(), [f"{fid}/start"])
    b.tag(mk.LastShape(), [f"{fid}/end"])
    for eid, e in made:
        name = f"{fid}/side/{eid}"
        for g in items(mk.Generated(e)):
            b.tag(g, [name])
        kin.add(name, [f"{fid}/side/{k}" for k in up.get(eid, ())])
    return b


# ---------------------------------------------------------------------------------------------- operaciones
class State:
    def __init__(self):
        self.body: Body | None = None
        self.kin = Kin()
        self.sketches: dict[str, tuple[Frame, dict]] = {}
        self.notes: list[str] = []

    def copy(self) -> "State":
        s = State()
        s.body, s.sketches = self.body, dict(self.sketches)
        s.kin.up = dict(self.kin.up)
        return s


def _join(st: State, tool: Body, op: str) -> Body:
    if op == "new" or st.body is None:
        if op == "cut":
            raise ValueError("No hay nada que cortar")
        if op == "new" and st.body is not None:
            raise ValueError("Esta prueba solo lleva un cuerpo: usa «sumar»")
        return tool
    mk = (BRepAlgoAPI_Fuse if op == "add" else BRepAlgoAPI_Cut)(st.body.shape, tool.shape)
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido " + ("sumar" if op == "add" else "cortar"))
    b = carry(st.body, mk, mk.Shape(), (tool,))
    b = unify(b)
    if not b.names:
        raise ValueError("No queda nada de la pieza")
    if op == "cut" and abs(volume(b.shape) - volume(st.body.shape)) < 1e-9:
        raise ValueError("Este corte no toca la pieza")
    return b


def _reach(shape) -> float:
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    return math.sqrt(box.SquareExtent()) + 1.0


def op_sketch(st: State, s: dict) -> None:
    pl = s["plane"]
    if isinstance(pl, dict):
        if st.body is None:
            raise Lost("El boceto se apoya en una cara y aún no hay pieza")
        idx = find_faces(st.body, st.kin, pl["face"])
        frs = [face_frame(st.body.map.FindKey(i + 1)) for i in idx]
        fr = frs[0]
        if any(math.dist(f.o, fr.o) > 1e-7 or math.dist(f.n, fr.n) > 1e-9 for f in frs[1:]):
            raise Doubt("La cara del boceto ahora podría ser más de una")
        if s["offset"]:
            fr = Frame(tuple(o + n * s["offset"] for o, n in zip(fr.o, fr.n)), fr.x, fr.n)
    else:
        fr = world_frame(pl, s["offset"])
    st.sketches[s["id"]] = (fr, s)


def op_extrude(st: State, s: dict) -> None:
    fr, sk = st.sketches[s["sketch"]]
    if sk["issues"]:
        e = ValueError(sk["issues"][0]["message"])
        e.where = _xyz(fr.pt(sk["issues"][0]["p"]))
        raise e
    regs = sk["regions"]
    if s.get("pick"):
        want = set(s["pick"])
        got = [(r, {i for e in sk["loops"][r["outer"]] for i in (e["id"], *sk["from"].get(e["id"], ()))} & want)
               for r in regs]
        regs = [r for r, h in got if h]
        gone = want - set().union(*(h for _, h in got))
        if gone:
            raise Lost("El contorno elegido ya no existe")
    if not regs:
        raise ValueError("El boceto no tiene ningún contorno cerrado")
    d = s["distance"]
    if s["through"]:
        d = d * (_reach(st.body.shape) + max(abs(c) for c in fr.o)) if st.body else d
    if abs(d) < 1e-6:
        raise ValueError("La distancia es cero")
    for r in regs:
        face, made = region_face(fr, sk, r)
        st.body = _join(st, prism(s["id"], face, made, fr.vec(d), st.kin, sk["from"]),
                        s["op"] if r is regs[0] or s["op"] == "cut" else "add")


def op_hole(st: State, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay pieza que taladrar")
    fr, sk = st.sketches[s["sketch"]]
    cs = sk["centers"]
    if s.get("centers"):
        by = {c["id"]: c for c in cs}
        if any(i not in by for i in s["centers"]):
            raise Lost("El centro elegido ya no existe")
        cs = [by[i] for i in s["centers"]]
    if not cs:
        raise ValueError("El boceto no tiene centros (puntos sueltos o círculos)")
    d = s["depth"] if s["depth"] is not None else _reach(st.body.shape)
    for c in cs:
        circ = {"kind": "circle", "id": c["id"], "c": c["p"], "r": s["diameter"] / 2, "a": None, "b": None, "fwd": True}
        face, made = region_face(fr, {"loops": [[circ]]}, {"outer": 0, "holes": []})
        try:
            st.body = _join(st, prism(s["id"], face, made, fr.vec(-d), st.kin, sk["from"]), "cut")
        except ValueError as e:
            raise ValueError(f"El agujero de {c['id']}: {e}") from None


def op_push(st: State, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay pieza")
    idx = find_faces(st.body, st.kin, s["face"])
    d = s["distance"]
    if abs(d) < 1e-6:
        raise ValueError("La distancia es cero")
    if len(idx) > 1:
        raise Doubt("La cara elegida ahora está en varios trozos")
    face = TopoDS.Face(st.body.map.FindKey(idx[0] + 1))
    fr = face_frame(face)
    mk = BRepPrimAPI_MakePrism(face, fr.vec(d))
    tool = Body(mk.Shape())
    tool.tag(mk.LastShape(), [f"{s['id']}/end", *(st.body.names[idx[0]])])
    for e, i, j in st.body.edges():
        if idx[0] in (i, j):
            other = st.body.names[j if i == idx[0] else i]
            for g in items(mk.Generated(e)):
                tool.tag(g, [f"{s['id']}/side/({'+'.join(sorted(other)[:1])})"])
    st.body = _join(st, tool, "add" if d > 0 else "cut")


def op_fillet(st: State, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay pieza que redondear")
    b, picked, mk = st.body, [], BRepFilletAPI_MakeFillet(st.body.shape)
    for r in s["edges"]:
        es = find_edges(b, st.kin, r)
        if len(es) > 1:
            st.notes.append(f"La arista está ahora en {len(es)} tramos: se redondean todos")
        picked += [(r.get("id", "k"), e) for e in es]
    for _, e in picked:
        if not mk.Contour(e):                                  # no estaba ya en la cadena tangente de otra
            mk.Add(s["radius"], e)
    chain = [mk.Edge(i, k) for i in range(1, mk.NbContours() + 1) for k in range(1, mk.NbEdges(i) + 1)]
    s["_edges"] = [e for _, e in picked]
    try:
        mk.Build()
        ok = mk.IsDone()
    except Exception:                                          # noqa: BLE001 - StdFail, Standard_Failure
        ok = False
    if not ok:
        raise ValueError(f"No cabe un redondeo de {s['radius']:g} mm en esa arista")
    new = carry(b, mk, mk.Shape())
    for e in chain:
        k = next((k for k, p in picked if p.IsSame(e)), "chain")
        for g in items(mk.Generated(e)):
            new.tag(g, [f"{s['id']}/round/{k}"])
    for v in subshapes(b.shape, VERTEX):
        for g in items(mk.Generated(v)):
            new.tag(g, [f"{s['id']}/corner"])
    st.body = new


APPLY = {"sketch": op_sketch, "extrude": op_extrude, "hole": op_hole, "push": op_push, "fillet": op_fillet}
_CACHE: collections.OrderedDict[str, tuple] = collections.OrderedDict()


def _edge_info(e) -> dict:
    c = BRepAdaptor_Curve(e)
    a, z = c.FirstParameter(), c.LastParameter()
    g = GProp_GProps()
    BRepGProp.LinearProperties_s(e, g)
    d = {"kind": CURVE.get(c.GetType(), "other"), "length": g.Mass(),
         "mid": _xyz(c.Value((a + z) / 2)), "ends": [_xyz(c.Value(a)), _xyz(c.Value(z))]}
    if d["kind"] == "circle":
        d.update(radius=c.Circle().Radius(), center=_xyz(c.Circle().Location()))
    return d


def run(steps: list, progress=None) -> tuple[State, list, dict]:
    """(estado final, fallos, {operación: aristas redondeadas}) rehaciendo solo lo que cambia."""
    st, failed, key = State(), [], ""
    rounds: dict[str, list] = {}
    for n, s in enumerate(steps):
        key = hashlib.sha1((key + json.dumps(s, sort_keys=True)).encode()).hexdigest()
        hit = _CACHE.get(key)
        if hit:
            _CACHE.move_to_end(key)
            st, bad, rd = hit
        else:
            new, bad, rd = st.copy(), None, None
            try:
                if s.get("off"):
                    pass
                elif s.get("error"):
                    raise ValueError(s["error"])
                else:
                    if s["type"] in ("extrude", "hole") and s["sketch"] not in new.sketches:
                        raise ValueError("Su boceto tiene un fallo")
                    APPLY[s["type"]](new, s)
                    if new.body is not None and new.body is not st.body and not valid(new.body.shape):
                        raise ValueError("El sólido que sale no es válido")
            except Exception as e:                             # noqa: BLE001 - una operación que falla no para las demás
                text = str(e) if isinstance(e, ValueError) else f"OCCT: {type(e).__name__} {e}".strip()
                bad = {"feature": s["id"], "code": getattr(e, "code", "error"), "message": text,
                       "where": getattr(e, "where", None)}
                new = st.copy()
            if s.get("_edges") and not bad:
                rd = [_edge_info(e) for e in s["_edges"]]
            s.pop("_edges", None)
            st = new
            _CACHE[key] = (st, bad, rd)
            while len(_CACHE) > KEEP:
                _CACHE.popitem(last=False)
        if bad:
            failed.append(bad)
        if rd:
            rounds[s["id"]] = rd
        if progress:
            progress((n + 1) / len(steps), s["id"])
    return st, failed, rounds


def topology(st: State) -> dict:
    """Caras y aristas con lo que hace falta para enseñarlas y elegirlas; `ref` = lo que se guarda al elegirla."""
    b, faces, edges = st.body, [], []
    for i, (f, names) in enumerate(b.faces()):
        s = BRepAdaptor_Surface(f)
        a, c = area(f)
        d = {"names": sorted(names), "kind": SURF.get(s.GetType(), "other"), "area": a, "center": c}
        if d["kind"] == "plane":
            d["frame"] = face_frame(f).as_list()
        elif d["kind"] == "cylinder":
            d["radius"], d["axis"] = s.Cylinder().Radius(), _xyz(s.Cylinder().Axis().Direction())
        try:
            d["ref"] = face_ref(b, st.kin, i)
        except Lost:
            d["ref"] = None
        faces.append(d)
    for k, (e, i, j) in enumerate(b.edges()):
        d = _edge_info(e)
        d["faces"] = [i, j]
        try:
            d["ref"] = edge_ref(b, st.kin, k)
        except Lost:
            d["ref"] = None
        edges.append(d)
    return {"faces": faces, "edges": edges}


def mesh(shape, path: str, deflection: float, angle: float, f64: bool = False) -> dict:
    """Triángulos por cara en un binario (float32, o float64 para exportar, y uint32); la cabecera dice dónde está cada una."""
    w = "d" if f64 else "f"
    BRepMesh_IncrementalMesh(shape, deflection, False, math.radians(angle), True)
    out, head, at, tris = open(path + ".part", "wb"), {"faces": [], "edges": []}, 0, 0
    with out:
        for f in subshapes(shape, FACE):
            f = TopoDS.Face(f)
            loc = TopLoc_Location()
            t = BRep_Tool.Triangulation_s(f, loc)
            if t is None:
                head["faces"].append(None)
                continue
            tr = loc.Transformation()
            t.ComputeNormals()
            rev = f.Orientation() == REVERSED
            k = -1.0 if rev else 1.0
            pos, nrm, tri = [], [], []
            for i in range(1, t.NbNodes() + 1):
                pos += _xyz(t.Node(i).Transformed(tr))
                nrm += [k * c for c in _xyz(t.Normal(i).Transformed(tr))]
            for i in range(1, t.NbTriangles() + 1):
                a, b, c = t.Triangle(i).Get()
                tri += [a - 1, c - 1, b - 1] if rev else [a - 1, b - 1, c - 1]
            data = struct.pack(f"<{len(pos)}{w}", *pos) + struct.pack(f"<{len(nrm)}{w}", *nrm) \
                + struct.pack(f"<{len(tri)}I", *tri)
            out.write(data)
            head["faces"].append({"at": at, "nodes": t.NbNodes(), "tris": t.NbTriangles()})
            at += len(data)
            tris += t.NbTriangles()
    os.replace(path + ".part", path)
    head.update(file=os.path.basename(path), tris=tris, f64=f64)
    return head


def polylines(b: Body, deflection: float) -> list:
    out = []
    for e, _, _ in b.edges():
        c = BRepAdaptor_Curve(e)
        if c.GetType() == CT.GeomAbs_Line:
            out.append([_xyz(c.Value(c.FirstParameter())), _xyz(c.Value(c.LastParameter()))])
            continue
        q = GCPnts_QuasiUniformDeflection(c, deflection)
        out.append([_xyz(q.Value(i)) for i in range(1, q.NbPoints() + 1)])
    return out


def _rebuild(data, d, progress) -> dict:
    """{steps, mesh: {deflection, angle} | None, topology: bool} → cuerpo, fallos y, si se pide, malla y topología."""
    t = time.perf_counter()
    st, failed, rounds = run(data["steps"], progress)
    out = {"ok": not failed, "failed": failed, "rounds": rounds, "notes": st.notes, "body": None,
           "solve_ms": round((time.perf_counter() - t) * 1000, 1)}
    b = st.body
    if b is None:
        return out
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(b.shape, box, False, False)
    lo, hi = _xyz(box.CornerMin()), _xyz(box.CornerMax())
    out["body"] = {"valid": valid(b.shape), "volume": volume(b.shape), "area": area(b.shape)[0],
                   "solids": len(subshapes(b.shape, SOLID)), "bbox": [lo, hi]}
    out["frames"] = {k: fr.as_list() for k, (fr, _) in st.sketches.items()}
    if data.get("topology"):
        out["topology"] = topology(st)
    if data.get("mesh") is not None:
        m = data["mesh"]
        out["mesh"] = mesh(b.shape, os.path.join(d, "mesh.bin"), m.get("deflection", 0.1), m.get("angle", 15.0),
                           bool(m.get("f64")))
        out["mesh"]["edges"] = polylines(b, m.get("deflection", 0.1))
    if data.get("step"):
        out["step"] = {"file": "pieza.step"}
        write_step(b.shape, os.path.join(d, "pieza.step"), str(data["step"]))
    return out


def write_step(shape, path: str, name: str) -> None:
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    Interface_Static.SetCVal_s("write.step.product.name", name.encode("ascii", "replace").decode())
    w = STEPControl_Writer()
    if w.Transfer(shape, STEPControl_StepModelType.STEPControl_AsIs) != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise ValueError("OCCT no ha podido pasar la pieza a STEP")
    if w.Write(path) != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise ValueError("No se ha podido escribir el STEP")


def _measure(data, d, progress) -> dict:
    """Lee un STEP o un IGES y lo mide. Lo que no es un sólido cerrado se cuenta (`free` = lados abiertos)."""
    kind = data["format"]
    r = STEPControl_Reader() if kind == "STEP" else IGESControl_Reader()
    if r.ReadFile(data["path"]) != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise ValueError(f"No es un {kind} que se pueda leer")
    r.TransferRoots()
    s = r.OneShape()
    if s.IsNull():
        raise ValueError(f"El {kind} no trae ninguna forma")
    solids = subshapes(s, SOLID)
    kinds = collections.Counter(SURF.get(BRepAdaptor_Surface(TopoDS.Face(f)).GetType(), "other")
                                for f in subshapes(s, FACE))
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(s, box, False, False)
    m = Ancestors()
    TopExp.MapShapesAndAncestors_s(s, EDGE, FACE, m)
    free = sum(m.FindFromIndex(k).Size() == 1 and not BRep_Tool.Degenerated_s(TopoDS.Edge(m.FindKey(k)))
               for k in range(1, m.Extent() + 1))
    return {"valid": bool(solids) and all(valid(x) for x in solids), "solids": len(solids), "free": free,
            "volume": sum(volume(x) for x in solids), "area": area(s)[0], "kinds": dict(kinds),
            "bbox": [_xyz(box.CornerMin()), _xyz(box.CornerMax())]}


def _forget(data, d, progress) -> dict:
    _CACHE.clear()
    return {}


# ---------------------------------------------------------------------------------------------- comprobar el motor
def _check(data, d, progress) -> dict:
    """Una pieza conocida (placa con agujero): dice si el motor calcula bien en este equipo."""
    s = BRepAlgoAPI_Cut(BRepPrimAPI_MakeBox(40.0, 30.0, 10.0).Shape(),
                        BRepPrimAPI_MakeCylinder(5.0, 10.0).Shape()).Shape()
    want = 12000 - math.pi * 250 / 4
    return {"valid": valid(s), "volume": volume(s), "expected": want}


def _hang(data, d, progress) -> dict:
    progress(0.5, "a mitad")
    time.sleep(float(data.get("seconds", 60)))
    return {}


def _crash(data, d, progress) -> dict:
    """Un acceso ilegal de verdad, como el que daría un fallo del motor."""
    import ctypes
    progress(0.5, "a mitad")
    ctypes.string_at(0)
    return {}


def _hog(data, d, progress) -> dict:
    keep = []
    while True:
        keep.append(bytearray(50 * 1024 * 1024))


OPS = {"check": _check, "rebuild": _rebuild, "measure": _measure, "forget": _forget}
TEST_OPS = {"_hang": _hang, "_crash": _crash, "_hog": _hog}
