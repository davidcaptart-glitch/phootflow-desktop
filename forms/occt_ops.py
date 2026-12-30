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

from OCP.BinTools import BinTools
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (BRepBuilderAPI_GTransform, BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeVertex,
                                BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
from OCP.BRepGProp import BRepGProp
from OCP.BRepLib import BRepLib
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepOffset import BRepOffset_Mode
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffsetShape, BRepOffsetAPI_MakePipeShell, BRepOffsetAPI_MakeThickSolid
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
from OCP.Bnd import Bnd_Box
from OCP.GCPnts import GCPnts_AbscissaPoint, GCPnts_QuasiUniformDeflection
from OCP.Geom import Geom_BSplineCurve, Geom_CylindricalSurface
from OCP.Geom2d import Geom2d_Line
from OCP.GeomAdaptor import GeomAdaptor_Curve, GeomAdaptor_Surface
from OCP.GeomConvert import GeomConvert_CurveToAnaCurve, GeomConvert_SurfToAnaSurf
from OCP.GeomAbs import GeomAbs_CurveType as CT
from OCP.GeomAbs import GeomAbs_JoinType
from OCP.GeomAbs import GeomAbs_SurfaceType as ST
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_ReturnStatus
from OCP.IGESControl import IGESControl_Reader
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_Reader, STEPControl_StepModelType, STEPControl_Writer
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum, TopAbs_State
from OCP.TopExp import TopExp, TopExp_Explorer  # noqa: F401 - lo usa `occt_laser`
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Shape, TopoDS_Shell, TopoDS_Solid, TopoDS_Vertex
from OCP.collections import (Array1_double, Array1_gp_Pnt, Array1_int, List_TopoDS_Shape,
                             IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as Ancestors,
                             IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as ShapeMap)
from OCP.gp import gp_Ax1, gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Dir2d, gp_Elips, gp_GTrsf, gp_Lin, gp_Pln, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec

from . import colors as CO
from . import bolt as BO
from . import holes as HO
from . import occt_patch as PT
from . import occt_reuse as RU
from . import sheet as SH

FACE, EDGE, VERTEX = TopAbs_ShapeEnum.TopAbs_FACE, TopAbs_ShapeEnum.TopAbs_EDGE, TopAbs_ShapeEnum.TopAbs_VERTEX
SOLID = TopAbs_ShapeEnum.TopAbs_SOLID
REVERSED = TopAbs_Orientation.TopAbs_REVERSED
VTOL = 2e-6                      # mm: los extremos de dos curvas del croquis se juntan a menos de `sketch2d.tol.LINEAR`
KEEP = 400                       # estados guardados
SPINS = (0.13, 0.37, 0.61)         # vueltas que se corre la costura de una rosca que no ha salido a la primera
AGAIN = 6.0                       # s como mucho repitiendo las que no salen
MAX_TURNS = 62                    # vueltas de una rosca modelada, con las dos que se recortan: M6 × 38 vueltas ya son 4 s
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


def volume(shape, eps: float = 1e-9) -> float:
    """Con Gauss–Kronrod por tramos: `VolumeProperties` se equivoca hasta un 0,2 % en paredes de B-spline con esquinas
    (letras, dibujos a mano), también pidiéndole más precisión; esta da el área del contorno × el alto a 1e-9."""
    g = GProp_GProps()
    if BRepGProp.VolumePropertiesGK_s(shape, g, eps, False, True, False, False) < 0:
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, g, 1e-6)
    return g.Mass()


def center(shape, vol: float, eps: float = 1e-9) -> tuple:
    """El centro de gravedad de un sólido cuyo volumen bueno es `vol`. El cálculo rápido vale si da ese mismo volumen (con superficies
    libres, a la millonésima: en las letras se va mucho más); si no, el de Gauss–Kronrod, que en un cono entero tarda segundos y en una pared oval, un minuto."""
    fs = subshapes(shape, FACE)
    free = any(BRepAdaptor_Surface(TopoDS.Face(f), False).GetType() not in SURF for f in fs)
    if len(fs) > RU.MANY and not free:
        v, c = RU.mass(fs)
        if abs(v - vol) <= 1e-7 * abs(vol):
            return c
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g, 1e-6)
    if abs(g.Mass() - vol) > (1e-6 if free else 1e-7) * abs(vol):
        k = GProp_GProps()
        if BRepGProp.VolumePropertiesGK_s(shape, k, eps, False, True, True, False) >= 0 and abs(k.Mass() - vol) <= max(1e-6, eps) * abs(vol):
            g = k
    c = g.CentreOfMass()
    return c.X(), c.Y(), c.Z()


def area(shape) -> tuple[float, tuple]:
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, g, 1e-6)
    c = g.CentreOfMass()
    return g.Mass(), (c.X(), c.Y(), c.Z())


def valid(shape) -> bool:
    return RU.check(shape)


def subshapes(shape, kind) -> list:
    m = ShapeMap()
    TopExp.MapShapes_s(shape, kind, m)
    return [m.FindKey(i) for i in range(1, m.Extent() + 1)]


def items(lst) -> list:
    """Una lista de OCCT. Sin llegar al final de su iterador: acabarlo lanza una excepción de C++ que cuesta 0,5 ms."""
    return [x for _, x in zip(range(lst.Size()), lst)]


ANA = 1e-5                       # mm: una B-spline a menos de esto de un plano o un cilindro lo es


def surface(face):
    """La superficie de una cara. Lo importado llega a menudo como B-spline o revolución: si es un plano, un cilindro o un
    cono, se da como tal (la cara no se toca)."""
    s = BRepAdaptor_Surface(TopoDS.Face(face))
    if s.GetType() in SURF:
        return s
    try:
        c = GeomConvert_SurfToAnaSurf(BRep_Tool.Surface_s(TopoDS.Face(face)))
        g = c.ConvertToAnalytical(ANA)
        if g is not None and c.Gap() <= ANA:
            a = GeomAdaptor_Surface(g)
            if a.GetType() in SURF:
                return a
    except Exception:                                          # noqa: BLE001 - se queda como llegó
        pass
    return s


def curve(e):
    """Lo mismo con una arista: recta, círculo o elipse aunque llegue como B-spline."""
    c = BRepAdaptor_Curve(e)
    if c.GetType() in CURVE:
        return c
    try:
        a, z = c.FirstParameter(), c.LastParameter()
        g = GeomConvert_CurveToAnaCurve.ComputeCurve_s(BRep_Tool.Curve_s(e, 0.0, 1.0), ANA, a, z, 0.0, 0.0, 0.0)
        if g is not None:
            n = GeomAdaptor_Curve(g)
            if n.GetType() in CURVE:
                return n
    except Exception:                                          # noqa: BLE001
        pass
    return c


def _xyz(p) -> tuple[float, float, float]:
    return p.X(), p.Y(), p.Z()


# ---------------------------------------------------------------------------------------------- cuerpo con nombres
class Body:
    """Un sólido y los nombres de sus caras."""
    open = False                                                # una piel sin cerrar (`occt_free.Open`)

    def __init__(self, shape, names=None):
        self.shape = shape
        self.map = ShapeMap()
        TopExp.MapShapes_s(shape, FACE, self.map)
        self.names: list[frozenset] = [frozenset()] * self.map.Extent()
        self._edges = self._near = self._ok = self._vol = None
        self._same, self._turn, self._area = None, {}, {}
        self.marks: list[dict] = []                             # las roscas que hace al cortar (`_mark`)
        for f, ns in names or ():
            self.tag(f, ns)

    def tag(self, face, names) -> bool:
        i = self.map.FindIndex(face)
        if i:
            self.names[i - 1] = self.names[i - 1] | frozenset(names)
            self._same = None
        return bool(i)

    # Lo que se pregunta por cada cara y cada arista se calcula una vez: en una chapa con miles de agujeros, buscarlo cada vez eran minutos.
    def ok(self, old: "Body | None" = None) -> bool:
        """¿Es un sólido válido? `old` = el cuerpo del que sale: si aquel lo era, basta con mirar lo que ha cambiado."""
        if self._ok is None:
            self._ok = old is not None and bool(old._ok) and RU.valid_after(self, old) or valid(self.shape)
        return self._ok

    def volume(self) -> float:
        if self._vol is None:
            self._vol = volume(self.shape, self.eps())
        return self._vol

    def eps(self) -> float:
        """Con qué finura se cuenta: con una forma libre dentro, más allá de 1e-7 OCCT no acaba nunca."""
        return 1e-7 if any("/skin/q" in n for ns in self.names for n in ns) else 1e-9

    def area(self, i: int) -> tuple[float, tuple]:
        if i not in self._area:
            f = self.map.FindKey(i + 1)
            self._area[i] = RU.area(f) if self.map.Extent() > RU.MANY else area(f)
        return self._area[i]

    def same(self, names) -> list[int]:
        """Las caras con justo esos nombres."""
        if self._same is None:
            self._same = {}
            for i, n in enumerate(self.names):
                self._same.setdefault(n, []).append(i)
        return self._same.get(names, [])

    def near(self, i: int) -> list[int]:
        """Qué aristas (su sitio en `edges()`) son de la cara `i`."""
        if self._near is None:
            near = [[] for _ in self.names]
            for k, (_, x, y) in enumerate(self.edges()):
                near[x].append(k)
                near[y].append(k)
            self._near = near
        return self._near[i]

    def backwards(self, e, i: int) -> bool:
        """¿Recorre la cara `i` esta arista al revés?"""
        if i not in self._turn:
            self._turn[i] = ShapeMap()
            TopExp.MapShapes_s(self.map.FindKey(i + 1), EDGE, self._turn[i])
        k = self._turn[i].FindIndex(e)
        return bool(k) and self._turn[i].FindKey(k).Orientation() == REVERSED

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
        rev = self.backwards(e, i)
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
    mine, his = ([b.near(f) for f in {*b.same(b.names[x]), x}] for x in (i, j))
    maybe = {k for near in min(mine, his, key=lambda ns: sum(map(len, ns))) for k in near}
    pair = [x for x in map(es.__getitem__, sorted(maybe)) if {x[1], x[2]} == {i, j}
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
    return [c[0] for c in _find_edges(b, kin, ref)]


def _find_edges(b: Body, kin: Kin, ref: dict) -> list:
    """[(arista, su cara `a`, su cara `b`, …)]"""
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
        return cands
    if ref.get("twins"):
        raise Doubt("Hay varias aristas iguales a la elegida")
    got = [c for c in cands if _same_ends(kin, ref["ends"], b.ends(c[0], c[1], c[2]))]
    if not got:
        raise Doubt("La arista elegida ha cambiado y no se sabe cuál es ahora")
    if len(got) > 1:
        raise Doubt("La arista elegida ahora podría ser más de una")
    return got


def _around(b: Body, i: int) -> list[list[str]]:
    return sorted({tuple(sorted(b.names[y if x == i else x])) for _, x, y in map(b.edges().__getitem__, b.near(i))})


def face_ref(b: Body, kin: Kin, i: int) -> dict:
    ref = _name_ref(kin, b.names[i])
    if not ref["names"]:
        raise Lost("Esta cara no tiene nombre estable")
    same = b.same(b.names[i])
    ref["of"], ref["around"] = len(same), [list(t) for t in _around(b, i)]
    if len(same) > 1 and sum(_around(b, k) == _around(b, i) for k in same) > 1:
        ref["twins"] = True
    ref["near"] = [round(x, 6) for x in b.area(i)[1]]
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
    s = surface(face)
    if s.GetType() != ST.GeomAbs_Plane:
        raise ValueError("Esa cara no es plana")
    pl = s.Plane()
    n = _xyz(pl.Axis().Direction())
    if isinstance(s, GeomAdaptor_Surface):                     # hacia dónde mira la de verdad
        r, p, u, v = BRepAdaptor_Surface(TopoDS.Face(face)), gp_Pnt(), gp_Vec(), gp_Vec()
        r.D1((r.FirstUParameter() + r.LastUParameter()) / 2, (r.FirstVParameter() + r.LastVParameter()) / 2, p, u, v)
        if sum(a * b for a, b in zip(_xyz(u.Crossed(v)), n)) < 0:
            n = tuple(-c for c in n)
    elif not pl.Direct():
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
    return _swept(fid, BRepPrimAPI_MakePrism(face, vec), made, kin, up)


def _swept(fid: str, mk, made, kin: Kin, up: dict, closed: bool = False) -> Body:
    """El cuerpo que deja un contorno al recorrer un camino; `closed` = vuelve a donde empezó, sin tapas."""
    b = Body(mk.Shape())
    if not closed:
        b.tag(mk.FirstShape(), [f"{fid}/start"])
        b.tag(mk.LastShape(), [f"{fid}/end"])
    for eid, e in made:
        name = f"{fid}/side/{eid}"
        for g in items(mk.Generated(e)):
            b.tag(g, [name])
        kin.add(name, [f"{fid}/side/{k}" for k in up.get(eid, ())])
    if closed:                                                 # al dar la vuelta entera, OCCT calla las caras planas
        for f, ns in b.faces():
            for eid, e in made if not ns else ():
                c = BRepAdaptor_Curve(e)
                p = c.Value(0.45 * c.FirstParameter() + 0.55 * c.LastParameter())
                if BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(p).Vertex(), f).Value() < VTOL:
                    b.tag(f, [f"{fid}/side/{eid}"])
                    break
    return b


# ---------------------------------------------------------------------------------------------- operaciones
class State:
    """Lo que lleva hecho la receta. Cada cuerpo se llama como la operación que lo empezó; `body` y `marks` son los de aquel en el
    que trabaja el paso (`focus`)."""

    def __init__(self):
        self.bodies: dict[str, Body] = {}
        self.threads: dict[str, list[dict]] = {}                # las roscas de cada cuerpo, estén o no en su geometría
        self.focus = self.first = ""                            # `first` = el primero que hubo: el de las referencias sin `body`
        self.home: dict[str, str] = {}                          # {operación: en qué cuerpo trabajó}
        self.into: dict[str, str] = {}                          # {herramienta gastada: el cuerpo en el que acabó}
        self.used: dict[str, dict[str, Body]] = {}              # {combinación: sus herramientas, como eran}
        self.kin = Kin()
        self.sketches: dict[str, tuple[Frame, dict]] = {}
        self.tools: dict[str, list[tuple[str, Body]]] = {}      # lo que ha sumado o quitado cada operación
        self.notes: list[str] = []
        self.refs: dict[str, Body] = {}                         # lo importado que solo se mira
        self.seams: dict[str, list] = {}                        # {cordón: sus líneas}
        self.loose: dict | None = None                          # un corte sobre todo el conjunto (`_everywhere`)
        self.sticks: dict[str, dict] = {}                       # {añadido: cuántos y cuánto metal suman} (`occt_stick`)
        self.gems: dict[str, dict] = {}                         # {engaste: sus gemas en su sitio} (`occt_gems`)
        self.reliefs: dict[str, dict] = {}                      # {grabado o relieve: lo que ocupa y lo que queda debajo} (`occt_relief`)
        self.helpers: dict[str, dict] = {}                      # {auxiliar: dónde está, su cuerpo y si ha perdido el apoyo} (`occt_helpers`)
        self.pegs: dict[str, dict] = {}                         # {partir: los encajes que ha puesto} (`occt_split`)
        self.gears: dict[str, dict] = {}                        # {engranaje: dónde ha quedado, su ancho y lo que hay de eje a eje}
        self.starts: dict[str, list] = {}                       # {transición: el punto de salida de cada perfil} (`occt_loft`)
        self.dry: list | None = None                            # con una lista, las herramientas se apuntan aquí y el cuerpo no se toca (`_peek`)

    @property
    def body(self) -> Body | None:
        return self.bodies.get(self.focus)

    @body.setter
    def body(self, b: Body) -> None:
        self.bodies[self.focus] = b
        self.first = self.first or self.focus

    @property
    def marks(self) -> list[dict]:
        return self.threads.setdefault(self.focus, [])

    @marks.setter
    def marks(self, ms: list[dict]) -> None:
        self.threads[self.focus] = ms

    def at(self, ref: dict) -> Body:
        """El cuerpo de una cara o arista elegida."""
        b = self.bodies.get(ref.get("body") or self.first)
        if b is None:
            raise Lost("El cuerpo de lo elegido ya no existe" if (ref.get("body") or self.first) not in self.into
                       else "El cuerpo de lo elegido ya se ha gastado en una combinación")
        return b

    @classmethod
    def of(cls, body: Body, kin: Kin) -> "State":
        s = cls()
        s.body, s.kin = body, kin
        return s

    def look(self, k: str) -> "State":
        """El mismo estado, mirando a otro cuerpo."""
        s = self.copy()
        s.focus = k
        return s

    def copy(self) -> "State":
        s = State()
        s.bodies, s.threads, s.focus, s.first = dict(self.bodies), {k: list(v) for k, v in self.threads.items()}, self.focus, self.first
        s.home, s.into, s.used = dict(self.home), dict(self.into), dict(self.used)
        s.sketches, s.tools = dict(self.sketches), dict(self.tools)
        s.kin.up = dict(self.kin.up)
        s.refs, s.seams, s.gems = self.refs, dict(self.seams), dict(self.gems)
        s.reliefs, s.helpers, s.pegs, s.starts = dict(self.reliefs), dict(self.helpers), dict(self.pegs), dict(self.starts)
        s.gears, s.sticks = dict(self.gears), dict(self.sticks)
        return s


def _target(st: State, s: dict) -> str:
    """En qué cuerpo trabaja un paso: el de lo que se eligió; si no se eligió nada, el que diga `body` o el primero."""
    t = s["type"]
    if t in ("bar", "seam") or not st.bodies or (t in ("extrude", "revolve", "import", "tube", "sweep", "loft", "gear", "fold", "free") and s.get("op") == "new") or t == "cap":
        return s["id"]
    if t == "combine":
        return s["target"]
    ids = [s["body"]] if s.get("body") else []
    if t == "loft" and not ids:
        ids = [k for x in s["sections"] if x["sketch"] in st.sketches and (k := _plane_home(st, st.sketches[x["sketch"]][1]["plane"]))]
    if t == "sweep" and not ids and "plane" not in s:
        if s.get("edges"):
            ids = [r.get("body") or st.first for r in s["edges"]]
        else:                                                  # donde se apoya el recorrido o, si no, la forma
            ids = next(([k] for x in (s.get("sketch"), s["profile"]["sketch"]) if x and (k := _plane_home(st, st.sketches[x][1]["plane"]))), [])
    if (t in ("split", "gear") or t in ("tube", "sweep") and "plane" in s) and not ids:
        ids = [k] if (k := _plane_home(st, s["plane"])) else []
    if t == "draft" and not ids:
        ids = [r.get("body") or st.first for r in s["faces"]] if s["faces"] != "sides" else [k] if (k := _plane_home(st, s["plane"])) else []
    if t in ("relief", "stick"):
        ids = [s["face"].get("body") or st.first]
    if t in ("hole", "slot", "extrude", "revolve", "tube", "bend", "fold") and s.get("sketch") and not ids:
        pl = st.sketches[s["sketch"]][1]["plane"]
        ids = [k] if (k := _plane_home(st, pl)) else []
    elif t in ("push", "skim", "gems", "thread", "fillet", "chamfer", "shell", "flange") and "loop" not in s:
        ids = [r.get("body") or st.first for r in ([s["face"]] if t in ("push", "skim", "gems", "thread") else s["edges"] if t != "shell" else s["open"])] or ids
    elif t in ("linear", "circular", "mirror") and s["of"] != "body":
        ids = [st.home[k] for k in s["of"] if k in st.home]
        ids = [next((x for x in _chain(st.into, i) if x in st.bodies), i) for i in ids]
    if len(set(ids)) > 1:
        raise ValueError("Lo elegido es de cuerpos distintos: hazlo en cada uno por separado")
    if ids and ids[0] not in st.bodies:
        raise Lost("Su cuerpo ya se ha gastado en una combinación" if ids[0] in st.into else "Su cuerpo ya no existe")
    return ids[0] if ids else st.first if st.first in st.bodies else next(iter(st.bodies))


def _chain(into: dict, k: str) -> list[str]:
    out = [k]
    while into.get(out[-1]) and into[out[-1]] not in out:
        out.append(into[out[-1]])
    return out


def _join(st: State, tool: Body, op: str, fid: str = "") -> Body:
    if st.dry is not None:
        st.dry.append(tool)
        return st.body or tool
    if fid and (st.loose is None or st.loose["first"]):
        st.home[fid] = st.focus
        st.tools[fid] = [*st.tools.get(fid, ()), ("cut" if op == "cut" else "add", tool)]
    if st.loose is not None:
        st.loose["n"] += 1
        a, b = Bnd_Box(), Bnd_Box()
        BRepBndLib.Add_s(st.body.shape, a)
        BRepBndLib.Add_s(tool.shape, b)
        if a.IsOut(b):
            return st.body
    if op == "new" or st.body is None:
        if op == "cut":
            raise ValueError("No hay nada que cortar")
        if op == "new" and st.body is not None:
            raise ValueError("La pieza ya está empezada: usa «sumar» o «cortar»")
        return tool
    mk = (BRepAlgoAPI_Fuse if op == "add" else BRepAlgoAPI_Cut)(st.body.shape, tool.shape)
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido " + ("sumar" if op == "add" else "cortar"))
    b = carry(st.body, mk, mk.Shape(), (tool,))
    RU.tick()
    b = unify(b)
    if not b.names:
        raise ValueError("No queda nada de la pieza")
    if op == "cut" and abs(b.volume() - st.body.volume()) < 1e-9:
        if st.loose is not None:
            return st.body
        raise ValueError("Este corte no toca la pieza")
    st.marks += tool.marks
    if st.loose is not None:
        st.loose["hit"].add(st.loose["n"])
    return b


def _everywhere(st: State, s: dict) -> None:
    """Después de soldar, un corte es de todo el conjunto: cada herramienta quita lo suyo de cada cuerpo que toca. Un taladro pasante atraviesa el
    trozo donde se ha puesto, no el que hay al otro lado."""
    main, sk = st.focus, st.sketches.get(s.get("sketch") or "")
    box = Bnd_Box()
    for b in st.bodies.values():
        BRepBndLib.Add_s(b.shape, box)
    if sk:
        box.Add(sk[0].pt((0, 0)))
    st.loose = {"hit": set(), "n": 0, "first": True, "span": 2 * math.sqrt(box.SquareExtent()) + 1.0, "deep": None}
    if s["type"] == "hole" and s["depth"] is None:
        st.loose["deep"] = max((_extent(st.bodies[main].shape, sk[0], c["p"]) for c in sk[1]["centers"]), default=0.0) + 1e-3
    try:
        for k in [main, *(k for k in st.bodies if k != main)]:
            st.focus, st.loose["n"] = k, 0
            APPLY[s["type"]](st, s)
            st.loose["first"] = False
        if len(st.loose["hit"]) < st.loose["n"] or not st.loose["n"]:
            raise ValueError("Este corte no toca la pieza")
    finally:
        st.focus, st.loose = main, None


def _reach(shape) -> float:
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    return math.sqrt(box.SquareExtent()) + 1.0


def _helper_plane(st: "State", pl: dict) -> Frame:
    from .occt_helpers import plane
    return plane(st, pl)[0]


def _plane_home(st: "State", pl) -> str:
    """El cuerpo del que cuelga un plano: el de su cara o el de su auxiliar. «» = de ninguno."""
    if not isinstance(pl, dict):
        return ""
    return st.helpers.get(pl["helper"], {}).get("body", "") if "helper" in pl else pl["face"].get("body") or st.first


def op_sketch(st: State, s: dict) -> None:
    pl = s["plane"]
    if isinstance(pl, dict):
        if "helper" in pl:
            fr = _helper_plane(st, pl)
        else:
            if not st.bodies:
                raise Lost("El croquis se apoya en una cara y aún no hay pieza")
            b = st.at(pl["face"])
            frs = [face_frame(b.map.FindKey(i + 1)) for i in find_faces(b, st.kin, pl["face"])]
            fr = frs[0]
            if any(math.dist(f.o, fr.o) > 1e-7 or math.dist(f.n, fr.n) > 1e-9 for f in frs[1:]):
                raise Doubt("La cara del croquis ahora podría ser más de una")
        if s["offset"]:
            fr = Frame(tuple(o + n * s["offset"] for o, n in zip(fr.o, fr.n)), fr.x, fr.n)
    else:
        fr = world_frame(pl, s["offset"])
    if s.get("place"):                                         # movido y girado en su plano (`forms.sketch_place`)
        x, y, a, cx, cy = s["place"]
        c, z = math.cos(math.radians(a)), math.sin(math.radians(a))
        q = (cx - c * cx + z * cy + x, cy - z * cx - c * cy + y)
        fr = Frame(tuple(fr.o[k] + fr.x[k] * q[0] + fr.y[k] * q[1] for k in range(3)), tuple(c * fr.x[k] + z * fr.y[k] for k in range(3)), fr.n)
    st.sketches[s["id"]] = (fr, s)


def _regions(sk: dict, fr: Frame, pick) -> list:
    """Las regiones elegidas de un croquis (todas, sin elegir)."""
    if sk["issues"]:
        e = ValueError(sk["issues"][0]["message"])
        e.where = _xyz(fr.pt(sk["issues"][0]["p"]))
        raise e
    regs = sk["regions"]
    if pick:
        want = set(pick)
        got = [(r, {i for e in sk["loops"][r["outer"]] for i in (e["id"], *sk["from"].get(e["id"], ()))} & want)
               for r in regs]
        regs = [r for r, h in got if h]
        gone = want - set().union(*(h for _, h in got))
        if gone:
            raise Lost("El contorno elegido ya no existe")
    if not regs:
        raise ValueError("El croquis no tiene ningún contorno cerrado")
    return regs


def op_import(st: State, s: dict) -> None:
    """Un cuerpo traído de un STEP o un IGES, tal como se guardó. Sus caras se llaman como dice `faces`."""
    try:
        with open(s["path"], "rb") as f:
            same = hashlib.sha256(f.read()).hexdigest() == s["sha256"]
    except OSError:
        raise Lost("El cuerpo importado no está en la carpeta del documento") from None
    if not same:
        raise Lost("El cuerpo importado está dañado")
    shape = TopoDS_Shape()
    if not BinTools.Read_s(shape, s["path"]) or shape.IsNull():
        raise ValueError("El cuerpo importado no se puede leer")
    b = Body(shape)
    names = s.get("faces") or range(1, len(b.names) + 1)
    if len(names) != len(b.names):
        raise ValueError("El cuerpo importado no cuadra con sus caras")
    for (f, _), k in zip(b.faces(), names):
        b.tag(f, [f"{s['id']}/face/{k}"])
    if s["ref"]:
        st.refs = {**st.refs, s["id"]: b}
    else:
        st.body = _join(st, b, s["op"], s["id"])


def op_extrude(st: State, s: dict) -> None:
    fr, sk = st.sketches[s["sketch"]]
    regs = _regions(sk, fr, s.get("pick"))
    d = s["distance"]
    if s["through"]:
        d = d * (st.loose["span"] if st.loose else _reach(st.body.shape) + max(abs(c) for c in fr.o)) if st.body else d
    if abs(d) < 1e-6:
        raise ValueError("La distancia es cero")
    for r in regs:
        face, made = region_face(fr, sk, r)
        st.body = _join(st, prism(s["id"], face, made, fr.vec(d), st.kin, sk["from"]),
                        s["op"] if r is regs[0] or s["op"] == "cut" else "add", s["id"])


def _in_plane(st: State, fr: Frame, d: dict) -> list:
    """Un eje de la pieza, en las medidas del croquis que gira."""
    p, u = _direction(st, d)
    w = [a - b for a, b in zip(p, fr.o)]
    if abs(sum(a * b for a, b in zip(u, fr.n))) > 1e-7 or abs(sum(a * b for a, b in zip(w, fr.n))) > 1e-5:
        raise ValueError("El eje tiene que estar en el plano del croquis")
    a = [sum(x * y for x, y in zip(w, e)) for e in (fr.x, fr.y)]
    return [tuple(a), tuple(c + sum(x * y for x, y in zip(u, e)) for c, e in zip(a, (fr.x, fr.y)))]


def op_revolve(st: State, s: dict) -> None:
    fr, sk = st.sketches[s["sketch"]]
    regs = _regions(sk, fr, s.get("pick"))
    p, q = _in_plane(st, fr, s["axis"]) if isinstance(s["axis"], dict) else s["axis"]
    u = [b - a for a, b in zip(p, q)]
    m = math.hypot(*u)
    o, d = fr.pt(p), [fr.x[k] * u[0] / m + fr.y[k] * u[1] / m for k in range(3)]
    side = [(-u[1] * a + u[0] * b) / m for a, b in ((x[k] for k in (0, 1)) for r in regs for x in _samples(fr, sk, r))]
    off = (-u[1] * p[0] + u[0] * p[1]) / m
    if min(side) - off < -VTOL and max(side) - off > VTOL:
        raise ValueError("El contorno cruza el eje de giro")
    whole = abs(s["angle"]) >= 360 - 1e-9
    for r in regs:
        face, made = region_face(fr, sk, r)
        ax = gp_Ax1(o, gp_Dir(*d))
        mk = BRepPrimAPI_MakeRevol(face, ax) if whole else BRepPrimAPI_MakeRevol(face, ax, math.radians(s["angle"]))
        tool = _swept(s["id"], mk, made, st.kin, sk["from"], whole)
        if volume(tool.shape) < 0:                             # el contorno estaba al otro lado: sale del revés
            tool = _turned(tool)
        if abs(s.get("wide", 1.0) - 1) > 1e-9:
            tool = _wide(tool, o, [fr.y[k] * u[0] / m - fr.x[k] * u[1] / m for k in range(3)], s["wide"])
        st.body = _join(st, tool, s["op"] if r is regs[0] or s["op"] == "cut" else "add", s["id"])


def _wide(b: Body, o, d, k: float) -> Body:
    """El mismo cuerpo, `k` veces más ancho en la dirección `d`, desde `o`. Cada cara conserva su nombre."""
    t = gp_GTrsf()
    t.SetAffinity(gp_Ax2(o, gp_Dir(*d)), k)
    mk = BRepBuilderAPI_GTransform(b.shape, t, True)
    n = Body(mk.Shape())
    for f, ns in b.faces():
        n.tag(mk.ModifiedShape(f), ns)
    return n


def _turned(b: Body) -> Body:
    n = Body(b.shape.Reversed())
    for f, ns in b.faces():
        n.tag(f, ns)
    return n


def _samples(fr: Frame, sk: dict, r: dict) -> list:
    """Puntos del contorno de una región, en su plano."""
    out, made = [], []
    make_wire(fr, sk["loops"][r["outer"]], False, [], made)
    for _, e in made:
        c = BRepAdaptor_Curve(e)
        a, z = c.FirstParameter(), c.LastParameter()
        n = 1 if c.GetType() == CT.GeomAbs_Line else 64
        for k in range(n + 1):
            v = [x - y for x, y in zip(_xyz(c.Value(a + (z - a) * k / n)), fr.o)]
            out.append((sum(x * y for x, y in zip(v, fr.x)), sum(x * y for x, y in zip(v, fr.y))))
    return out


def op_slot(st: State, s: dict) -> None:
    """Una ranura por línea: su contorno (con las puntas redondas) ya viene hecho de `forms.doc`."""
    if st.body is None:
        raise ValueError("No hay pieza que ranurar")
    fr, sk = st.sketches[s["sketch"]]
    d = s["depth"] if s["depth"] is not None else (st.loose["deep"] or st.loose["span"]) if st.loose else _reach(st.body.shape)
    up = {f"{k}.{t}": [f"{o}.{t}" for o in v] for k, v in sk["from"].items() for t in "lrab"}
    for lp in s["loops"]:
        face, made = region_face(fr, {"loops": [lp]}, {"outer": 0, "holes": []})
        try:
            st.body = _join(st, prism(s["id"], face, made, fr.vec(-d), st.kin, up), "cut", s["id"])
        except ValueError as e:
            raise ValueError(f"La ranura de {lp[0]['id'].split('.')[0]}: {e}") from None


def _extent(shape, fr: Frame, p) -> float:
    """Lo que hay de pieza desde un punto de una cara hacia dentro, como mucho."""
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    lo, hi, o = _xyz(box.CornerMin()), _xyz(box.CornerMax()), _xyz(fr.pt(p))
    return max(sum((o[k] - c[k]) * fr.n[k] for k in range(3))
               for c in ((x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])))


def _seam(z: float, spin: float) -> gp_Ax2:
    """Dónde cae la costura de un cilindro, en vueltas. Se cambia cuando OCCT se equivoca con la de siempre."""
    a = 2 * math.pi * spin
    return gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1), gp_Dir(math.cos(a), math.sin(a), 0))


def _ridge(t: dict, length: float, left: bool, whole: bool = True, spin: float = 0.0):
    """El hueco entero de una rosca de `length` mm, de z = 0 hacia arriba: el cilindro de dentro y el surco que le da vueltas.
    `whole` = primero se unen y luego se recortan. Al revés, si la costura del cilindro cae donde el surco cruza el corte (con 14 mm de paso 3, por ejemplo),
    OCCT da un sólido válido pero sin surco."""
    p, r1, r2 = t["pitch"], t["minor"] / 2, t["major"] / 2
    turns = length / p + 2                                      # empieza y acaba fuera; lo que sobra se recorta
    if turns > MAX_TURNS:
        raise ValueError(f"Son {turns - 2:.0f} vueltas de rosca y modeladas pesan demasiado (como mucho {MAX_TURNS - 2}): acórtala o déjala para el taller")

    def wide(r):
        return p / 2 - 2 * (r - t["mid"] / 2) * math.tan(math.radians(t["angle"] / 2))
    r0 = r1 - 0.1 * p                                           # un poco dentro del cilindro: la suma queda limpia
    cyl = Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, -p), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)), r1)
    line = Geom2d_Line(gp_Pnt2d(0, 0), gp_Dir2d(-2 * math.pi if left else 2 * math.pi, p))
    e = BRepBuilderAPI_MakeEdge(line, cyl, 0, turns * math.hypot(2 * math.pi, p)).Edge()
    BRepLib.BuildCurves3d_s(e)
    prof = BRepBuilderAPI_MakePolygon()
    for r, z in ((r0, -wide(r0) / 2), (r2, -wide(r2) / 2), (r2, wide(r2) / 2), (r0, wide(r0) / 2)):
        prof.Add(gp_Pnt(r, 0, z - p))
    prof.Close()
    mk = BRepOffsetAPI_MakePipeShell(BRepBuilderAPI_MakeWire(e).Wire())
    mk.SetMode(gp_Dir(0, 0, 1))
    mk.Add(prof.Wire())
    mk.Build()
    if not mk.IsDone() or not mk.MakeSolid():
        raise ValueError("OCCT no ha podido hacer la hélice de la rosca")
    box = BRepPrimAPI_MakeCylinder(2 * r2, length).Shape()
    if whole:
        core = BRepPrimAPI_MakeCylinder(_seam(-3 * p, spin), r1, length + 6 * p).Shape()
        return BRepAlgoAPI_Common(BRepAlgoAPI_Fuse(core, mk.Shape()).Shape(), box).Shape()
    return BRepAlgoAPI_Fuse(BRepPrimAPI_MakeCylinder(r1, length).Shape(), BRepAlgoAPI_Common(mk.Shape(), box).Shape()).Shape()


def _thread_shape(t: dict, length: float, left: bool, spin: float = 0.0):
    """La de arriba, guardada: la misma rosca en diez sitios, o al cambiar otra cosa, se hace una vez."""
    key = (*(round(t[k], 9) for k in ("pitch", "minor", "major", "mid", "angle")), round(length, 9), left, spin)
    if key not in _THREADS:
        for whole in (True, False):
            s = _ridge(t, length, left, whole, spin)
            if valid(s) and abs(volume(s) / HO.removed(t, length) - 1) <= 1e-3:
                break
        else:
            raise ValueError("La rosca modelada no sale bien: déjala para el taller")
        _THREADS[key] = s
        while len(_THREADS) > 12:
            _THREADS.popitem(last=False)
    _THREADS.move_to_end(key)
    return _THREADS[key]


def _bite(t: dict, length: float) -> float:
    """Lo que quita el surco fuera del agujero de la broca, por cuentas (`holes.removed`)."""
    r = t["minor"] / 2
    return HO.removed(t, length) - math.pi * r * r * length


def _span(st: State, m: dict) -> tuple[float, float]:
    """De dónde a dónde va el surco. Si otra operación ha tapado parte del agujero, ahí no se rosca."""
    at, n = m["at"], m["n"]
    a, z = m["run"], m["to"]
    lo, hi = m["seen"]
    look = BRepClass3d_SolidClassifier(st.body.shape)

    def full(h):
        look.Perform(gp_Pnt(*(p + k * h for p, k in zip(at, n))), 1e-6)
        return look.State() == TopAbs_State.TopAbs_IN
    if lo > a + 1e-6 and full((a + lo) / 2):
        a = lo
    if hi < z - 1e-6 and full((hi + z) / 2):
        z = hi
    return a, z


def _thread_place(m: dict, a: float, spin: float = 0.0) -> gp_Ax3:
    n = gp_Dir(*m["n"])
    x = gp_Dir(1, 0, 0) if abs(n.X()) < 0.9 else gp_Dir(0, 1, 0)
    ax = gp_Ax3(gp_Pnt(*(p + k * a for p, k in zip(m["at"], m["n"]))), n, x)
    return ax.Rotated(ax.Axis(), 2 * math.pi * spin) if spin else ax


def _thread_at(m: dict, a: float, z: float, spin: float = 0.0):
    """La forma de una rosca en su sitio, de `a` a `z` mm de donde empieza."""
    t = gp_Trsf()
    t.SetDisplacement(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)), _thread_place(m, a))      # un giro: no cambia la mano
    return BRepBuilderAPI_Transform(_thread_shape(m["thread"], z - a, m["left"], spin), t, True).Shape()


def _groove(st: State, m: dict, spin: float = 0.0) -> tuple[Body, Body, float]:
    """(el hueco de una rosca en su sitio, el tapón de su agujero, lo que quita de más que el agujero si no le falta pared)."""
    if m.get("out"):
        from .occt_thread import groove
        return groove(st, m, spin)
    a, z = _span(st, m)
    ax, b = _thread_place(m, a, spin), Body(_thread_at(m, a, z, spin))
    for f, _ in b.faces():
        b.tag(f, [m["wall"]])                                  # la pared del agujero sigue siendo la misma
    return b, Body(BRepPrimAPI_MakeCylinder(ax.Ax2(), m["thread"]["minor"] / 2, z - a).Shape()), \
        BO.taken(m["thread"], m["to"] - m["from"], m["lead"], False) if m.get("lead") else _bite(m["thread"], z - a)


def _boolean(cls, body: Body, tools: list[Body], fuzzy: float = 0.0) -> Body:
    mk, args, cut = cls(), List_TopoDS_Shape(), List_TopoDS_Shape()
    args.Append(body.shape)
    for b in tools:
        cut.Append(b.shape)
    mk.SetArguments(args)
    mk.SetTools(cut)
    if fuzzy:
        mk.SetFuzzyValue(fuzzy)
    mk.SetRunParallel(True)
    mk.Build()
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido con la rosca")
    return carry(body, mk, mk.Shape(), tools)


def _carve(body: Body, tools: list[tuple[Body, Body, float]], fuzzy: float = 0.0) -> Body | None:
    """Hace los surcos: tapa los agujeros y los vuelve a abrir ya con rosca. Cortar el surco contra la pared del agujero sería cuatro
    veces más lento y, medido, una de cada cinco veces OCCT devuelve una pieza válida pero mal. None si lo que sale no es lo pedido."""
    try:
        new = _boolean(BRepAlgoAPI_Cut, unify(_boolean(BRepAlgoAPI_Fuse, body, [p for _, p, _ in tools])), [b for b, _, _ in tools], fuzzy)
    except ValueError:
        return None
    gone = volume(body.shape) - volume(new.shape)
    if not new.names or not new.ok(body) or gone <= 0:
        return None
    want = sum(v for _, _, v in tools)
    if abs(gone - want) > 1e-3 * want:                         # no es lo de una rosca entera: ¿le falta sitio o se ha equivocado?
        want = sum(volume(BRepAlgoAPI_Common(body.shape, b.shape).Shape()) for b, _, _ in tools)
    return new if abs(gone - want) <= 1e-3 * want else None


def helix(st: State, marks: list[dict]) -> tuple[Body, list]:
    """(la pieza con el surco de sus roscas modeladas, fallos). Es lo último que se hace, así que un chaflán en la boca o un patrón
    salen igual se calcule la hélice o no: «simplificada» y «detallada» solo se diferencian en este paso."""
    todo, failed = [], []

    def bad(m, text):
        if m["feature"] not in [f["feature"] for f in failed]:
            failed.append({"feature": m["feature"], "code": "helix", "message": text, "where": None})
    for m in marks:
        try:
            todo.append((m, _groove(st, m)))
        except ValueError as e:
            bad(m, str(e))
    body = st.body
    if todo:
        body = _carve(body, [g for _, g in todo])
        if body is None:                                       # de una en una, para saber cuál no sale
            body, t0 = st.body, time.perf_counter()
            for m, g in todo:
                got = _carve(body, [g])
                for spin in (0.0, *SPINS) if got is None else ():      # con una pizca de tolerancia, o la costura en otro sitio, sale
                    if got is None and time.perf_counter() - t0 > AGAIN:
                        break
                    got = got or _carve(body, [_groove(st, m, spin) if spin else g], 1e-5)
                body = got or body
                if got is None:
                    bad(m, "La hélice de la rosca no sale bien en esta pieza: déjala para el taller")
    return body, failed


def _nut(s: dict, fr: Frame, c: dict) -> Body:
    """El hueco de una tuerca: seis caras, con `d` entre caras y una punta hacia `turn` grados."""
    h = s["head"]
    r, ps = h["d"] / math.sqrt(3), []
    for k in range(6):
        a = math.radians(60 * k + h.get("turn", 0.0))
        ps.append((c["p"][0] + r * math.cos(a), c["p"][1] + r * math.sin(a)))
    poly = BRepBuilderAPI_MakePolygon()
    for p in ps:
        poly.Add(fr.pt(p))
    poly.Close()
    b = Body(BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(poly.Wire()).Face(), fr.vec(-h["h"])).Shape())
    o = _xyz(fr.pt(c["p"]))
    for f, _ in b.faces():
        pl = surface(f).Plane()
        n = _xyz(pl.Axis().Direction())
        if abs(sum(x * y for x, y in zip(n, fr.n))) > 0.5:
            b.tag(f, [f"{s['id']}/seat/{c['id']}"])
            continue
        far = sum((x - y) * z for x, y, z in zip(_xyz(pl.Location()), o, n))                # hacia fuera, mire a donde mire su normal
        out = [math.copysign(1.0, far) * v for v in n]
        mids = [_xyz(fr.pt(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2))) for p, q in zip(ps, ps[1:] + ps[:1])]
        k = max(range(6), key=lambda k: sum((x - y) * z for x, y, z in zip(mids[k], o, out)))
        b.tag(f, [f"{s['id']}/head{k + 1}/{c['id']}"])
    return b


def _headed(s: dict, fr: Frame, c: dict) -> Body:
    """Lo que quita la cabeza del tornillo: un cilindro o un cono desde la cara."""
    h = s["head"]
    if h["type"] == "nut":
        return _nut(s, fr, c)
    a = gp_Ax2(fr.pt(c["p"]), gp_Dir(*(-k for k in fr.n)), gp_Dir(*fr.x))
    mk = BRepPrimAPI_MakeCylinder(a, h["d"] / 2, h["h"]) if h["type"] in ("bore", "bearing") else BRepPrimAPI_MakeCone(a, h["d"] / 2, s["diameter"] / 2, h["h"])
    b = Body(mk.Shape())
    for f, _ in b.faces():
        b.tag(f, [f"{s['id']}/{'seat' if surface(f).GetType() == ST.GeomAbs_Plane else 'head'}/{c['id']}"])
    return b


def _mark(s: dict, fr: Frame, c: dict, length: float) -> dict:
    """Una rosca apuntada: dónde empieza, hacia dónde va y su mano. `r` = el radio de la pared que tiene que seguir en la pieza."""
    t = s["thread"]
    top = s["head"]["h"] if s["head"] else 0.0
    return {"feature": s["id"], "label": t["label"], "make": t["make"], "left": t["left"], "want": t["left"], "major": t["major"], "pitch": t["pitch"],
            "r": s["diameter"] / 2, "at": _xyz(fr.pt(c["p"])), "n": tuple(-k for k in fr.n), "from": top, "to": min(t["depth"] or length, length),
            "run": top if s["head"] and s["head"]["type"] == "bore" else 0.0, "wall": f"{s['id']}/side/{c['id']}",
            "thread": {k: t[k] for k in ("pitch", "minor", "major", "mid", "angle")}, "through": s["depth"] is None and t["depth"] is None}


def _mark_moved(m: dict, tr: gp_Trsf, prefix: str) -> dict:
    """La rosca en otro sitio, con la mano que se pidió."""
    o, n = gp_Pnt(*m["at"]).Transformed(tr), gp_Vec(*m["n"]).Transformed(tr)
    return {**m, "at": _xyz(o), "n": _xyz(n), "wall": prefix + m["wall"]}


def threads(st: State) -> list[dict]:
    """Las roscas que siguen en la pieza: las que aún tienen pared (otra operación puede haberlas quitado o tapado)."""
    walls = []
    for f, _ in st.body.faces() if st.marks and st.body else ():
        a = surface(f)
        if a.GetType() == ST.GeomAbs_Cylinder:
            box = Bnd_Box()
            BRepBndLib.AddOptimal_s(f, box, False, False)
            walls.append((a.Cylinder(), _xyz(box.CornerMin()), _xyz(box.CornerMax())))
    out = []
    for m in st.marks:
        m = {k: v for k, v in m.items() if k != "seen"}
        for c, lo, hi in walls:
            o, u = _xyz(c.Axis().Location()), _xyz(c.Axis().Direction())
            k = sum(a * b for a, b in zip(u, m["n"]))
            w = [a - b for a, b in zip(m["at"], o)]
            along = sum(a * b for a, b in zip(w, u))
            if abs(c.Radius() - m["r"]) > 1e-4 or abs(abs(k) - 1) > 1e-9 or sum(a * a for a in w) - along ** 2 > 1e-8:
                continue
            z = [sum((p[i] - m["at"][i]) * m["n"][i] for i in range(3)) for p in ((x, y, q) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for q in (lo[2], hi[2]))]
            slack = m["r"] * sum(abs(m["n"][i]) * math.sqrt(max(0.0, 1 - m["n"][i] ** 2)) for i in range(3))     # la caja de un cilindro inclinado
            if max(z) - slack > m["from"] + 1e-6 and min(z) + slack < m["to"] - 1e-6:
                a, b = m.get("seen", (math.inf, -math.inf))
                m["seen"] = (min(a, min(z) + slack), max(b, max(z) - slack))
        if "seen" in m:
            out.append(m)
    return out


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
        raise ValueError("El croquis no tiene centros (puntos sueltos o círculos)")
    d = s["depth"] if s["depth"] is not None else (st.loose["deep"] or st.loose["span"]) if st.loose else _reach(st.body.shape)
    t = s.get("thread")
    for c in cs:
        try:
            deep = d if s["depth"] is not None or st.loose else _extent(st.body.shape, fr, c["p"]) if t else d
            if deep <= 1e-6:
                raise ValueError("ahí no hay pieza que taladrar")
            circ = {"kind": "circle", "id": c["id"], "c": c["p"], "r": s["diameter"] / 2, "a": None, "b": None, "fwd": True}
            face, made = region_face(fr, {"loops": [[circ]]}, {"outer": 0, "holes": []})
            tool = prism(s["id"], face, made, fr.vec(-d), st.kin, sk["from"])
            if t:
                tool.marks = [_mark(s, fr, c, deep)]
            st.body = _join(st, tool, "cut", s["id"])
            if s.get("head"):
                st.body = _join(st, _headed(s, fr, c), "cut", s["id"])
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
    st.body = _join(st, tool, "add" if d > 0 else "cut", s["id"])


def _on_edges(st: State, s: dict, mk, size: float, role: str, what: str, verb: str) -> None:
    """Redondeo o chaflán de `size` mm en las aristas de `s`, con la cadena tangente de cada una."""
    b, picked = st.body, []
    for r in s["edges"]:
        es = find_edges(b, st.kin, r)
        if len(es) > 1:
            st.notes.append(f"La arista está ahora en {len(es)} tramos: se {verb} todos")
        picked += [(r.get("id", "k"), e) for e in es]
    s["_edges"] = [e for _, e in picked]
    try:
        for _, e in picked:
            if not mk.Contour(e):                              # no estaba ya en la cadena tangente de otra
                mk.Add(size, e)
        chain = [mk.Edge(i, k) for i in range(1, mk.NbContours() + 1) for k in range(1, mk.NbEdges(i) + 1)]
        mk.Build()
        ok = mk.IsDone()
    except Exception:                                          # noqa: BLE001 - StdFail, Standard_Failure
        ok = False
    if not ok:
        raise ValueError(f"No cabe un {what} de {size:g} mm en esa arista")
    new = carry(b, mk, mk.Shape())
    for e in chain:
        k = next((k for k, p in picked if p.IsSame(e)), "chain")
        for g in items(mk.Generated(e)):
            new.tag(g, [f"{s['id']}/{role}/{k}"])
    for v in subshapes(b.shape, VERTEX):
        for g in items(mk.Generated(v)):
            new.tag(g, [f"{s['id']}/corner"])
    st.body = new


def op_fillet(st: State, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay pieza que redondear")
    _on_edges(st, s, BRepFilletAPI_MakeFillet(st.body.shape), s["radius"], "round", "redondeo", "redondean")


def op_chamfer(st: State, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay pieza que achaflanar")
    _on_edges(st, s, BRepFilletAPI_MakeChamfer(st.body.shape), s["distance"], "chamfer", "chaflán", "achaflanan")


# ---------------------------------------------------------------------------------------------- vaciar
def op_flange(st: State, s: dict) -> None:
    """Una pestaña con su pliegue en cada arista elegida de una chapa: sube hacia la cara de esa arista (D-266)."""
    if st.body is None:
        raise ValueError("No hay chapa donde poner la pestaña")
    b, tools = st.body, []
    faces = [f for f, _ in b.faces()]
    ray = IntCurvesFace_ShapeIntersector()
    ray.Load(b.shape, 1e-6)
    for ref in s["edges"]:
        for e, i, j in ((e, i, j) for e, i, j in b.edges() if any(e.IsSame(x) for x in find_edges(b, st.kin, ref))):
            c = curve(e)
            if CURVE.get(c.GetType()) != "line" or any(SURF.get(surface(faces[k]).GetType()) != "plane" for k in (i, j)):
                raise ValueError("Una pestaña va en una arista recta entre dos caras planas")
            p, q = _xyz(c.Value(c.FirstParameter())), _xyz(c.Value(c.LastParameter()))
            ni, nj = face_frame(faces[i]).n, face_frame(faces[j]).n
            if abs(sum(x * y for x, y in zip(ni, nj))) > 1e-4:
                raise ValueError("El canto de la chapa no está a escuadra con su cara")

            def depth(n, other):                               # el material que hay bajo una cara, junto a la arista
                o = tuple((x + y) / 2 - 1e-3 * m for x, y, m in zip(p, q, other))
                ray.Perform(gp_Lin(gp_Pnt(*o), gp_Dir(*(-x for x in n))), 1e-6, 1e6)
                return min((ray.WParameter(k) for k in range(1, ray.NbPnt() + 1) if ray.WParameter(k) > 1e-4), default=math.inf)
            di, dj = depth(ni, nj), depth(nj, ni)
            top, wall, t = (ni, nj, di) if di < dj else (nj, ni, dj)       # la cara de la chapa es la que tiene poco debajo
            n = (wall[1] * top[2] - wall[2] * top[1], wall[2] * top[0] - wall[0] * top[2], wall[0] * top[1] - wall[1] * top[0])
            if sum((y - x) * m for x, y, m in zip(p, q, n)) < 0:
                p, q = q, p
            long = math.dist(p, q) - sum(s["gaps"])
            if long < 1e-3:
                raise ValueError("Las separaciones se comen toda la pestaña")
            fr = Frame(tuple(x - t * a + s["gaps"][0] * m for x, a, m in zip(p, top, n)), wall, n)
            loop = SH.flange_loop(s["angle"], s["radius"], s["length"], t)
            face, made = region_face(fr, {"loops": [loop]}, {"outer": 0, "holes": []})
            tools.append(prism(f"{s['id']}/{ref.get('id', 'k')}", face, made, fr.vec(long), st.kin, {}))
    want = volume(b.shape) + sum(volume(x.shape) for x in tools)
    for x in tools:
        st.body = _join(st, x, "add", s["id"])
    if abs(volume(st.body.shape) - want) > 1e-6 * want:
        raise ValueError("Esta pestaña choca con otra parte de la pieza")


def op_fix(st: State, s: dict) -> None:
    """Un arreglo de chapa: cortes y añadidos de contornos con altura, en su sitio. Cada uno comprueba el volumen que cambia: si no es
    el que tenía que ser, la pieza no es la que se revisó y no se toca nada."""
    if st.body is None:
        raise ValueError("No hay chapa que arreglar")
    n = len(subshapes(st.body.shape, SOLID))
    for i, x in enumerate(s["steps"]):
        fr = Frame(*(tuple(x["frame"][k]) for k in ("o", "x", "n")))
        face, made = region_face(fr, {"loops": [x["loop"]]}, {"outer": 0, "holes": []})
        was = volume(st.body.shape)
        st.body = _join(st, prism(f"{s['id']}/{i}", face, made, fr.vec(x["h"]), st.kin, {}), x["op"], s["id"])
        off = abs(volume(st.body.shape) - was)
        if x.get("dv") and min(abs(off - v) / v for v in x["dv"]) > 1e-4:
            raise ValueError("Aquí la pieza no es como hacía falta para este arreglo: no se toca")
    if len(subshapes(st.body.shape, SOLID)) != n:
        raise ValueError("El arreglo partiría la pieza en trozos: no se toca")


def _compound(shapes) -> TopoDS_Compound:
    c, bb = TopoDS_Compound(), BRep_Builder()
    bb.MakeCompound(c)
    for x in shapes:
        bb.Add(c, x)
    return c


def op_shell(st: State, s: dict) -> None:
    """Deja una pared de `thickness` mm hacia dentro, abierta por las caras de `open` (sin ninguna, hueca y cerrada)."""
    if st.body is None:
        raise ValueError("No hay pieza que vaciar")
    b, t = st.body, s["thickness"]
    gone = sorted({i for r in s["open"] for i in find_faces(b, st.kin, r)})
    no = ValueError(f"No cabe una pared de {t:.12g} mm en esta pieza")
    if len(subshapes(b.shape, SOLID)) != 1:
        raise ValueError("Para vaciar, la pieza tiene que ser un solo cuerpo")
    # primero la forma rápida; si no sale, cortando todas las paralelas entre sí (segundos, pero así desaparecen por
    # dentro las caras más pequeñas que la pared, como deben)
    for every in (False, True):
        new = _hollow(st, s, gone, t, every)
        if new is not None:
            st.body = new
            return
    raise no


def _hollow(st: State, s: dict, gone: list[int], t: float, every: bool) -> Body | None:
    b = st.body
    how = (BRepOffset_Mode.BRepOffset_Skin, every, False, GeomAbs_JoinType.GeomAbs_Intersection)
    try:
        if gone:
            faces = List_TopoDS_Shape()
            for i in gone:
                faces.Append(b.map.FindKey(i + 1))
            mk = BRepOffsetAPI_MakeThickSolid()
            mk.MakeThickSolidByJoin(b.shape, faces, -t, 1e-4, *how)
        else:
            mk = BRepOffsetAPI_MakeOffsetShape()
            mk.PerformByJoin(b.shape, -t, 1e-4, *how)
        shape = mk.Shape() if mk.IsDone() else None
    except Exception:                                          # noqa: BLE001 - StdFail, Standard_Failure
        shape = None
    if shape is None or shape.IsNull() or not valid(shape) or abs(volume(shape)) < 1e-9:
        return None
    new, pre = Body(shape), f"{s['id']}/in/"
    for i, (f, ns) in enumerate(b.faces()):
        if i not in gone:
            for g in items(mk.Generated(f)):
                new.tag(g, [f"{pre}({n})" for n in ns])
            for n in ns:
                st.kin.add(f"{pre}({n})", [f"{pre}({k})" for k in st.kin.up.get(n, ())])
    if gone:                                                   # las de fuera siguen siendo las mismas
        for f, ns in b.faces():
            for g in (items(mk.Modified(f)) or [f]):
                new.tag(g, ns)
    else:                                                      # el hueco es otro cuerpo: se resta
        hole = _turned(new) if volume(shape) < 0 else new
        cut = BRepAlgoAPI_Cut(b.shape, hole.shape)
        new = carry(b, cut, cut.Shape(), (hole,))
    # la pared mide lo que se pide: si las de dentro se cruzan o se dan la vuelta, OCCT no siempre lo dice
    inner = [f for f, ns in new.faces() if any(n.startswith(pre) for n in ns)]
    if not inner or not new.ok(b) or not 0 < new.volume() < volume(b.shape):
        return None
    far = BRepExtrema_DistShapeShape(_compound(inner), _compound([f for i, (f, _) in enumerate(b.faces()) if i not in gone]))
    return new if far.IsDone() and abs(far.Value() - t) < 1e-5 else None


# ---------------------------------------------------------------------------------------------- repetir y reflejar
def _direction(st: State, d) -> tuple[tuple, tuple]:
    """(punto, dirección) de un eje: «X», «Y», «Z» por el origen, una arista recta o redonda, o una cara plana, cilíndrica o
    cónica. `d["d"]` = hacia dónde miraba al elegirlo: el sentido no se da la vuelta solo."""
    if isinstance(d, dict) and "helper" in d:
        h = st.helpers.get(d["helper"])
        if h is None:
            raise Lost("El auxiliar elegido ya no está")
        if h["kind"] == "point":
            raise ValueError("Un punto no marca una dirección")
        k = sum(a * b for a, b in zip(h["n"], d.get("d") or h["n"]))
        return tuple(h["c"] if h["kind"] == "plane" else h["o"]), tuple(h["n"]) if k > 0 else tuple(-x for x in h["n"])
    if isinstance(d, str):
        return (0.0, 0.0, 0.0), {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}[d]
    got = []
    if "edge" in d:
        for e in find_edges(st.at(d["edge"]), st.kin, d["edge"]):
            c = curve(e)
            if c.GetType() == CT.GeomAbs_Line:
                got.append((_xyz(c.Line().Location()), _xyz(c.Line().Direction())))
            elif c.GetType() == CT.GeomAbs_Circle:
                got.append((_xyz(c.Circle().Location()), _xyz(c.Circle().Axis().Direction())))
            else:
                raise ValueError("Esa arista no marca una dirección: elige una recta o un círculo")
    else:
        b = st.at(d["face"])
        for i in find_faces(b, st.kin, d["face"]):
            f = TopoDS.Face(b.map.FindKey(i + 1))
            a = surface(f)
            if a.GetType() == ST.GeomAbs_Plane:
                fr = face_frame(f)
                got.append((area(f)[1], fr.n))
            elif a.GetType() in (ST.GeomAbs_Cylinder, ST.GeomAbs_Cone):
                x = (a.Cylinder() if a.GetType() == ST.GeomAbs_Cylinder else a.Cone()).Axis()
                got.append((_xyz(x.Location()), _xyz(x.Direction())))
            else:
                raise ValueError("Esa cara no marca un eje: elige una plana, un cilindro o un cono")
    p, u = got[0]
    dot = lambda a, b: sum(x * y for x, y in zip(a, b))  # noqa: E731
    for q, v in got[1:]:
        w = [x - y for x, y in zip(q, p)]
        if abs(abs(dot(u, v)) - 1) > 1e-9 or math.sqrt(max(dot(w, w) - dot(w, u) ** 2, 0)) > 1e-6:
            raise Doubt("El eje elegido ahora podría ser más de uno")
    want = d.get("d") or max(((1, 0, 0), (0, 1, 0), (0, 0, 1)), key=lambda a: abs(dot(a, u)))
    k = dot(want, u) / math.sqrt(dot(want, want))
    if abs(k) < 0.5:
        raise Doubt("El eje elegido ha girado tanto que no se sabe hacia dónde repetir")
    return p, u if k > 0 else tuple(-x for x in u)


def _moved(st: State, b: Body, tr: gp_Trsf, prefix: str) -> Body:
    """El cuerpo en otro sitio. Sus caras se llaman como las de partida, con la copia delante."""
    mk = BRepBuilderAPI_Transform(b.shape, tr, True)
    n = Body(mk.Shape())
    for f, ns in b.faces():
        n.tag(mk.ModifiedShape(f), [prefix + x for x in ns])
        for x in ns:
            if x in st.kin.up:
                st.kin.add(prefix + x, [prefix + k for k in st.kin.up[x]])
    if volume(n.shape) < 0:
        n = _turned(n)
    n.marks = [_mark_moved(m, tr, prefix) for m in b.marks]
    return n


def _apply(st: State, fid: str, op: str, tools: list[tuple[str, Body]], must: bool = True, cores: bool = False) -> None:
    """Suma o corta todas las copias a la vez: con muchas, mucho más rápido que de una en una. `must` = cada una tiene que cortar algo.
    `cores` = con todos los núcleos."""
    if st.loose is not None:
        for _, t in tools:
            st.body = _join(st, t, op, fid)
        return
    mk = BRepAlgoAPI_Fuse() if op == "add" else BRepAlgoAPI_Cut()
    a, b = List_TopoDS_Shape(), List_TopoDS_Shape()
    a.Append(st.body.shape)
    for _, t in tools:
        b.Append(t.shape)
    mk.SetArguments(a)
    mk.SetTools(b)
    if cores:
        mk.SetRunParallel(True)
        mk.SetUseOBB(True)
    mk.Build()
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido hacer las copias")
    new = Body(mk.Shape())
    if not new.names:
        raise ValueError("No queda nada de la pieza")
    if op == "cut" and must:
        for name, t in tools:                                  # una copia que corta deja alguna cara suya en la pieza
            if not any(new.map.FindIndex(g) for f, _ in t.faces() for g in (items(mk.Modified(f)) or [f])):
                raise ValueError(f"La copia {name} no toca la pieza")
    st.body = unify(carry(st.body, mk, mk.Shape(), [t for _, t in tools]))
    st.marks += [m for _, t in tools for m in t.marks]
    st.home[fid] = st.focus
    st.tools[fid] = [*st.tools.get(fid, ()), *((op, t) for _, t in tools)]


def _repeat(st: State, s: dict, where: list[tuple[str, gp_Trsf]]) -> None:
    """Repite en cada sitio lo que hicieron las operaciones de `of` (o la pieza entera)."""
    if st.body is None:
        raise ValueError("No hay pieza")
    fid = s["id"]
    if s["of"] == "body":
        whole = Body(st.body.shape, st.body.faces())
        whole.marks = list(st.marks)                         
        todo = [("add", whole)]
    else:
        todo = []
        for k in s["of"]:
            if k not in st.tools:
                raise ValueError("La operación que repite tiene un fallo o está apagada")
            todo += st.tools[k]
    for op, tool in todo:
        n = len(st.marks)
        _apply(st, fid, op, [(name, _moved(st, tool, tr, f"{fid}/{name}/")) for name, tr in where])
        if s["of"] == "body":                                  # la pieza entera se refleja tal cual, hélices incluidas: `export.turned_say` lo avisa
            st.marks[n:] = [{**m, "left": m["left"] != (m["make"] == "model" and where[0][1].IsNegative())} for m in st.marks[n:]]


def op_linear(st: State, s: dict) -> None:
    def shift(d, step):
        if d is None:
            return (0.0, 0.0, 0.0)
        return tuple(c * step for c in _direction(st, d)[1])
    if st.body is None:
        raise ValueError("No hay pieza")
    v, w = shift(s["dir"], s["step"]), shift(s["dir2"], s["step2"])
    if s["dir2"] is not None and s["count2"] > 1 and s["count"] > 1:
        x = (v[1] * w[2] - v[2] * w[1], v[2] * w[0] - v[0] * w[2], v[0] * w[1] - v[1] * w[0])
        if math.hypot(*x) < 1e-9 * math.hypot(*v) * math.hypot(*w):
            raise ValueError("Las dos direcciones son la misma")
    where = []
    for j in range(s["count2"]):
        for i in range(s["count"]):
            if i or j:
                t = gp_Trsf()
                t.SetTranslation(gp_Vec(*(a * i + b * j for a, b in zip(v, w))))
                where.append((f"{i + 1}" if s["count2"] == 1 else f"{i + 1}x{j + 1}", t))
    _repeat(st, s, where)


def op_circular(st: State, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay pieza")
    p, u = _direction(st, s["axis"])
    n, whole = s["count"], abs(s["angle"]) >= 360 - 1e-9
    step = math.radians(math.copysign(360.0, s["angle"]) / n if whole else s["angle"] / (n - 1))
    where = []
    for i in range(1, n):
        t = gp_Trsf()
        t.SetRotation(gp_Ax1(gp_Pnt(*p), gp_Dir(*u)), step * i)
        where.append((f"{i + 1}", t))
    _repeat(st, s, where)


def op_mirror(st: State, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay pieza que reflejar")
    pl = s["plane"]
    if isinstance(pl, dict) and "helper" in pl:
        fr = _helper_plane(st, pl)
        o = tuple(a + n * s["offset"] for a, n in zip(fr.o, fr.n))
    elif isinstance(pl, dict):
        b = st.at(pl["face"])
        frs = [face_frame(b.map.FindKey(i + 1)) for i in find_faces(b, st.kin, pl["face"])]
        fr = frs[0]
        if any(math.dist(f.o, fr.o) > 1e-7 or math.dist(f.n, fr.n) > 1e-9 for f in frs[1:]):
            raise Doubt("La cara del espejo ahora podría ser más de una")
        o = tuple(a + n * s["offset"] for a, n in zip(fr.o, fr.n))
    else:
        fr = world_frame(pl, s["offset"])
        o = fr.o
    t = gp_Trsf()
    t.SetMirror(gp_Ax2(gp_Pnt(*o), gp_Dir(*fr.n), gp_Dir(*fr.x)))
    _repeat(st, s, [("m", t)])


def op_place(st: State, s: dict) -> None:
    """Lleva un cuerpo a otro sitio (`s["m"]`, 3 × 4, solo gira y desplaza) con todo lo que va con él: sus roscas, los croquis apoyados
    en sus caras y lo que hizo cada operación, por si después se repite."""
    if st.body is None:
        raise ValueError("Aún no hay ningún cuerpo que mover")
    tr = gp_Trsf()
    tr.SetValues(*s["m"])
    old = st.body
    st.body = _moved(st, old, tr, "")
    if abs(volume(st.body.shape) - volume(old.shape)) > 1e-7 * abs(volume(old.shape)):
        raise ValueError("El motor no sabe mover este cuerpo: su volumen ha cambiado")
    st.marks = [_mark_moved(m, tr, "") for m in st.marks]
    for k, b in st.home.items():
        if st.focus in _chain(st.into, b) and k in st.tools:
            st.tools[k] = [(op, _moved(st, t, tr, "")) for op, t in st.tools[k]]
    for k, g in st.gems.items():
        if st.focus in _chain(st.into, g["body"]):
            to = lambda v, kind: _xyz(kind(*v).Transformed(tr))  # noqa: E731
            st.gems[k] = {**g, "at": [{**x, "o": to(x["o"], gp_Pnt), "n": to(x["n"], gp_Vec), "x": to(x["x"], gp_Vec)} for x in g["at"]]}
    for k, h in list(st.helpers.items()):
        if h["body"] and st.focus in _chain(st.into, h["body"]):
            from .occt_helpers import moved
            st.helpers[k] = moved(h, tr)
    for k, r in list(st.reliefs.items()):
        if st.focus in _chain(st.into, r["body"]):
            pt, vec = (lambda v: _xyz(gp_Pnt(*v).Transformed(tr))), (lambda v: _xyz(gp_Vec(*v).Transformed(tr)))
            st.reliefs[k] = {**r, "frame": {a: (pt if a == "o" else vec)(v) for a, v in r["frame"].items()}, "box": r["box"] and [[pt(p) for p in side] for side in r["box"]]}
    for k, (fr, sk) in list(st.sketches.items()):
        pl = sk["plane"]
        if (h := _plane_home(st, pl)) and st.focus in _chain(st.into, h):
            o, x, n = gp_Pnt(*fr.o).Transformed(tr), gp_Vec(*fr.x).Transformed(tr), gp_Vec(*fr.n).Transformed(tr)
            st.sketches[k] = (Frame(_xyz(o), _xyz(x), _xyz(n)), sk)


def _common(a: Body, b: Body) -> float:
    """El volumen que comparten dos cuerpos."""
    mk = BRepAlgoAPI_Common(a.shape, b.shape)
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido comparar los dos cuerpos")
    return volume(mk.Shape())


def op_combine(st: State, s: dict) -> None:
    """Une, resta o interseca cuerpos enteros. El resultado es el cuerpo `target`; las herramientas se gastan, salvo con `keep`."""
    op, what = s["op"], {"union": "unir", "subtract": "restar", "intersect": "intersecar"}[s["op"]]
    for k, who in ((s["target"], "La pieza"), *((t, "La herramienta") for t in s["tools"])):
        if k not in st.bodies:
            raise Lost(f"{who} ya se ha gastado en otra combinación" if k in st.into else f"{who} no está: su operación falla, está apagada o va después")
    many = len(s["tools"]) > 1
    for i, k in enumerate(s["tools"], 1):
        a, t = st.body, st.bodies[k]
        who = f"La herramienta {i}" if many else "La herramienta"
        va, vt, vc = volume(a.shape), volume(t.shape), _common(a, t)
        tiny = 1e-7 * min(va, vt)
        if vc <= tiny:
            far = BRepExtrema_DistShapeShape(a.shape, t.shape).Value()
            if far > VTOL:
                raise ValueError(f"No se tocan: hay {far:.3g} mm entre la pieza y {who.lower()}".replace(".", ","))
            if op != "union":
                raise ValueError(f"{who} solo toca la pieza por fuera: no hay nada que {what}")
        if op == "subtract" and vc >= va - tiny:
            raise ValueError(f"El resultado queda vacío: {who.lower()} cubre toda la pieza")
        if op == "union" and vc >= vt - tiny:
            raise ValueError(f"{who} está entera dentro de la pieza: al unir no cambia nada")
        if op == "intersect" and vc >= va - tiny:
            raise ValueError(f"La pieza está entera dentro de {who.lower()}: al intersecar no cambia nada")
        n = len(subshapes(a.shape, SOLID))
        mk = {"union": BRepAlgoAPI_Fuse, "subtract": BRepAlgoAPI_Cut, "intersect": BRepAlgoAPI_Common}[op](a.shape, t.shape)
        if not mk.IsDone():
            raise ValueError(f"OCCT no ha podido {what}")
        new = unify(carry(a, mk, mk.Shape(), (t,)))
        want = {"union": va + vt - vc, "subtract": va - vc, "intersect": vc}[op]
        if not new.names or not new.ok(a) or abs(new.volume() - want) > 1e-5 * (va + vt):      # a veces OCCT se equivoca y no avisa
            raise ValueError(f"El motor no sabe {what} estos dos cuerpos: el resultado no cuadra con sus volúmenes")
        m = len(subshapes(new.shape, SOLID))
        if m > n and not s.get("pieces"):
            raise ValueError("Solo se tocan en una arista o en un punto: no quedarían unidos" if op == "union"
                             else f"El resultado sale en {m} trozos sueltos. Si es lo que quieres, marca «Aceptar trozos sueltos»")
        st.body = new
        if op != "subtract":                                   # las roscas van con su cuerpo; el hueco que deja una herramienta no lo es
            st.marks += [dict(x) for x in st.threads.get(k, ())]
    st.used[s["id"]] = {k: st.bodies[k] for k in s["tools"]}
    st.home[s["id"]] = s["target"]
    for k in s["tools"] if not s["keep"] else ():
        del st.bodies[k]
        st.threads.pop(k, None)
        st.into[k] = s["target"]


def op_gems(st: State, s: dict) -> None:
    from .occt_gems import op_gems as go
    go(st, s)


def op_stick(st: State, s: dict) -> None:
    from .occt_stick import op_stick as go
    go(st, s)


def op_relief(st: State, s: dict) -> None:
    from .occt_relief import op_relief as go
    go(st, s)


def op_split(st: State, s: dict) -> None:
    from .occt_split import op_split as go
    go(st, s)


def op_gear(st: State, s: dict) -> None:
    from .occt_gear import op_gear as go
    go(st, s)


def op_fit(st: State, s: dict) -> None:
    from .occt_fit import op_fit as go
    go(st, s)


def op_tube(st: State, s: dict) -> None:
    from .occt_tube import op_tube as go
    go(st, s)


def op_draft(st: State, s: dict) -> None:
    from .occt_reshape import op_draft as go
    go(st, s)


def op_scale(st: State, s: dict) -> None:
    from .occt_reshape import op_scale as go
    go(st, s)


def op_sweep(st: State, s: dict) -> None:
    from .occt_sweep import op_sweep as go
    go(st, s)


def op_loft(st: State, s: dict) -> None:
    from .occt_loft import op_loft as go
    go(st, s)


def op_helper(st: State, s: dict) -> None:
    from .occt_helpers import op_helper as go
    go(st, s)


def op_bend(st: State, s: dict) -> None:
    from .occt_bend import op_bend as go
    go(st, s)


def op_fold(st: State, s: dict) -> None:
    from .occt_bend import op_fold as go
    go(st, s)


def op_thread(st: State, s: dict) -> None:
    from .occt_thread import op_thread as go
    go(st, s)


def op_cap(st: State, s: dict) -> None:
    from .occt_thread import op_cap as go
    go(st, s)


def op_free(st: State, s: dict) -> None:
    from .occt_free import op_free as go
    go(st, s)


OPEN_OK = ("sketch", "helper", "move", "rotate", "free", "import")           # lo que se puede hacer con una piel sin cerrar


def _closed(st: State, s: dict) -> None:
    """Con una piel sin cerrar no se puede operar: se dice qué hacer, en vez de que OCCT dé algo sin sentido."""
    if s["type"] in OPEN_OK or s.get("op") == "new" or not any(b.open for b in st.bodies.values()):
        return
    for k in {st.focus, *((s["target"], *s["tools"]) if s["type"] == "combine" else ()), *((s["to"],) if s["type"] == "fit" and isinstance(s.get("to"), str) else ())}:
        if k in st.bodies and st.bodies[k].open:
            raise ValueError("Esta forma está abierta: antes, hazla maciza o dale grosor")


APPLY = {"free": op_free, "stick": op_stick, "thread": op_thread, "cap": op_cap, "bend": op_bend, "fold": op_fold, "helper": op_helper, "tube": op_tube, "sweep": op_sweep, "draft": op_draft, "scale": op_scale, "loft": op_loft, "split": op_split, "gear": op_gear, "fit": op_fit, "relief": op_relief, "sketch": op_sketch, "gems": op_gems, "combine": op_combine, "move": op_place, "rotate": op_place, "import": op_import, "extrude": op_extrude, "hole": op_hole, "push": op_push, "fillet": op_fillet,
         "chamfer": op_chamfer, "revolve": op_revolve, "slot": op_slot, "shell": op_shell, "linear": op_linear, "flange": op_flange, "fix": op_fix,
         "circular": op_circular, "mirror": op_mirror}
_THREADS: collections.OrderedDict[tuple, object] = collections.OrderedDict()
_LOST: set[str] = set()                                       # los pasos de un auxiliar que ha perdido su apoyo
_CACHE: collections.OrderedDict[str, tuple] = collections.OrderedDict()


def _edge_info(e) -> dict:
    got = RU.about(e)
    if "info" not in got:
        got["info"] = _edge_measure(e)
    return dict(got["info"])


def _edge_measure(e) -> dict:
    c = BRepAdaptor_Curve(e)
    a, z = c.FirstParameter(), c.LastParameter()
    g = GProp_GProps()
    BRepGProp.LinearProperties_s(e, g)
    n = curve(e)
    d = {"kind": CURVE.get(n.GetType(), "other"), "length": g.Mass(),
         "mid": _xyz(c.Value((a + z) / 2)), "ends": [_xyz(c.Value(a)), _xyz(c.Value(z))]}
    if d["kind"] == "circle":
        d.update(radius=n.Circle().Radius(), center=_xyz(n.Circle().Location()))
    return d


def run(steps: list, progress=None) -> tuple[State, list, dict]:
    """(estado final, fallos, {operación: aristas redondeadas}) rehaciendo solo lo que cambia."""
    st, failed, key = State(), [], ""
    rounds: dict[str, list] = {}
    for n, s in enumerate(steps):
        last = s.get("last") if s["type"] == "helper" else None
        key = hashlib.sha1((key + json.dumps({k: v for k, v in s.items() if last is None or k != "last" or s["how"] == "fixed"}, sort_keys=True)).encode()).hexdigest()
        if last is not None and key in _LOST:                  # el último sitio de un auxiliar solo cuenta cuando ha perdido su apoyo
            key = hashlib.sha1((key + json.dumps(last)).encode()).hexdigest()
        hit = _CACHE.get(key)
        RU.tick()
        if hit:
            _CACHE.move_to_end(key)
            st, bad, rd = hit
        else:
            new, bad, rd = st.copy(), None, None
            try:
                if s.get("off"):
                    pass
                elif s.get("error"):
                    bad = (Lost if s.get("code") == "lost" else ValueError)(s["error"])
                    at, home = s.get("where"), st.sketches.get(s.get("sketch") or "")
                    bad.where = _xyz(home[0].pt(at[:2], at[2])) if at and home and len(at) == 3 else at
                    if s.get("info"):
                        bad.info = s["info"]
                    raise bad
                else:
                    if any(x["sketch"] not in new.sketches for x in ([s] if s.get("sketch") else []) + (s.get("sections") or []) + ([s["profile"]] if s["type"] == "sweep" else [])):
                        raise ValueError("Su croquis tiene un fallo")
                    if s["type"] not in ("sketch", "helper") and not s.get("ref"):
                        new.focus = _target(new, s)
                        _closed(new, s)
                    (_everywhere if s.get("all") else APPLY[s["type"]])(new, s)
                    RU.tick()
                    if any(b is not st.bodies.get(k) and not b.ok(st.bodies.get(k)) for k, b in new.bodies.items()):
                        raise ValueError("El sólido que sale no es válido")
            except Exception as e:                             # noqa: BLE001 - una operación que falla no para las demás
                text = str(e) if isinstance(e, ValueError) else f"OCCT: {type(e).__name__} {e}".strip()
                bad = {"feature": s["id"], "code": getattr(e, "code", "error"), "message": text,
                       "where": getattr(e, "where", None), **({"info": e.info} if hasattr(e, "info") else {})}
                new = st.copy()
            if s.get("_edges") and not bad:
                rd = [_edge_info(e) for e in s["_edges"]]
            s.pop("_edges", None)
            st = new
            if last is not None and st.helpers.get(s["id"], {}).get("lost") and key not in _LOST:
                _LOST.add(key)
                key = hashlib.sha1((key + json.dumps(last)).encode()).hexdigest()
            if not (bad and s["type"] == "import"):            # su archivo puede volver: se mira cada vez
                _CACHE[key] = (st, bad, rd)
            while len(_CACHE) > max(KEEP, 2 * len(steps)):
                _CACHE.popitem(last=False)
        if bad:
            failed.append(bad)
        if rd:
            rounds[s["id"]] = rd
        if progress:
            progress((n + 1) / len(steps), s["id"])
    return st, failed, rounds


def topology(st: State, shown: Body | None = None, refs: bool = True) -> dict:
    """Caras y aristas con lo que hace falta para enseñarlas y elegirlas; `ref` = lo que se guarda al elegirla. Con las hélices a la
    vista (`shown`), lo que se guarda es lo de la pieza de debajo: la receta no sabe cómo se está mirando."""
    if shown is not None and shown is not st.body:
        under, out = topology(st), topology(State.of(shown, st.kin), refs=False)
        faces, edges = {tuple(f["names"]): f["ref"] for f in under["faces"]}, {}
        for e in under["edges"]:
            edges.setdefault(tuple(sorted(tuple(under["faces"][k]["names"]) for k in e["faces"])), []).append(e)
        for f in out["faces"]:
            f["ref"] = faces.get(tuple(f["names"]))
        for e in out["edges"]:
            same = edges.get(tuple(sorted(tuple(out["faces"][k]["names"]) for k in e["faces"])), [])
            e["ref"] = min(same, key=lambda x: math.dist(x["mid"], e["mid"]))["ref"] if same else None
        return out
    b, faces, edges = st.body, [], []
    for i, (f, names) in enumerate(b.faces()):
        if not i % 200:
            RU.tick()
        s = surface(f)
        a, c = b.area(i)
        d = {"names": sorted(names), "kind": SURF.get(s.GetType(), "other"), "area": a, "center": c}
        if d["kind"] == "plane":
            d["frame"] = face_frame(f).as_list()
        elif d["kind"] == "cylinder":
            d["radius"], d["axis"] = s.Cylinder().Radius(), _xyz(s.Cylinder().Axis().Direction())
            d["at"] = _xyz(s.Cylinder().Axis().Location())
        elif d["kind"] in ("torus", "cone"):
            ax = (s.Torus() if d["kind"] == "torus" else s.Cone()).Axis()
            d["round"] = [_xyz(ax.Location()), _xyz(ax.Direction())]
        try:
            d["ref"] = face_ref(b, st.kin, i) if refs else None
        except Lost:
            d["ref"] = None
        faces.append(d)
    for k, (e, i, j) in enumerate(b.edges()):
        if not k % 400:
            RU.tick()
        d = _edge_info(e)
        d["faces"] = [i, j]
        if soft(b, i, j):
            d["soft"] = True
        try:
            d["ref"] = edge_ref(b, st.kin, k) if refs else None
        except Lost:
            d["ref"] = None
        edges.append(d)
    return {"faces": faces, "edges": edges}


def mesh(shapes, path: str, deflection: float, angle: float, f64: bool = False) -> dict:
    """Triángulos por cara en un binario (float32, o float64 para exportar, y uint32); la cabecera dice dónde está cada una."""
    w = "d" if f64 else "f"
    shapes = shapes if isinstance(shapes, list) else [shapes]
    nets = None if f64 else _nets(shapes, deflection, angle)      # lo que se exporta, entero y de una vez
    if nets is None:
        nets = {}
        for shape in shapes:
            BRepMesh_IncrementalMesh(shape, deflection, False, math.radians(angle), True)
    out, head, at, tris = open(path + ".part", "wb"), {"faces": [], "edges": []}, 0, 0
    with out:
        for f in (f for shape in shapes for f in subshapes(shape, FACE)):
            f = TopoDS.Face(f)
            net = nets.get(RU.number(f)) if nets else None
            if net is not None:
                data = _net_data(f, net, w)
                out.write(data)
                head["faces"].append({"at": at, "nodes": len(net.pts), "tris": len(net.tris)})
                at += len(data)
                tris += len(net.tris)
                continue
            loc = TopLoc_Location()
            t = BRep_Tool.Triangulation_s(f, loc)
            if t is None:
                head["faces"].append(None)
                continue
            rev = f.Orientation() == REVERSED
            seen, key = RU.about(f), ("mesh", w, rev)
            had = seen.get(key) if not f64 else None
            if had and had[0] is t:                            # los triángulos de antes, sin volver a sacarlos
                out.write(had[1])
                head["faces"].append({"at": at, "nodes": t.NbNodes(), "tris": t.NbTriangles()})
                at += len(had[1])
                tris += t.NbTriangles()
                continue
            RU.tick()
            tr = loc.Transformation()
            t.ComputeNormals()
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
            if not f64:
                seen[key] = t, data
            head["faces"].append({"at": at, "nodes": t.NbNodes(), "tris": t.NbTriangles()})
            at += len(data)
            tris += t.NbTriangles()
    os.replace(path + ".part", path)
    head.update(file=os.path.basename(path), tris=tris, f64=f64, patched=len(nets))
    return head


def _nets(shapes: list, deflection: float, angle: float) -> dict | None:
    """Triangula para mirar rehaciendo, de las caras planas enormes, solo lo que ha cambiado: {número de cara: su malla}. Las demás las hace OCCT.
    None = no hay ninguna enorme: todo de una vez."""
    look = (deflection, angle)
    huge = [f for s in shapes for f in RU.shapes(s, FACE) if RU.about(f).get("huge", None) is not False and PT.big(f)]
    for s in shapes:
        for f in RU.shapes(s, FACE):
            RU.about(f).setdefault("huge", False)
    if not huge:
        return None
    for f in huge:
        RU.about(f)["huge"] = True
    todo = [f for f in huge if RU.about(f).get(("net", look)) is None and RU.about(f).get("done") != look]
    skip = ShapeMap()
    for f in todo:
        skip.Add(f)
    BRepMesh_IncrementalMesh(_compound([f for s in shapes for f in RU.shapes(s, FACE) if not skip.Contains(f) and RU.about(f).get("done") != look
                                        and RU.about(f).get(("net", look)) is None]), deflection, False, math.radians(angle), True)
    beside = Ancestors()
    if todo:
        for s in shapes:
            TopExp.MapShapesAndAncestors_s(s, EDGE, FACE, beside)

    def line(e):
        """Los puntos de una arista, los mismos que tiene la cara de al lado."""
        for f in items(beside.FindFromKey(e)):
            loc = TopLoc_Location()
            t = None if skip.Contains(f) else BRep_Tool.Triangulation_s(TopoDS.Face(f), loc)
            g = BRep_Tool.PolygonOnTriangulation_s(TopoDS.Edge(e), t, loc) if t is not None else None
            if g is not None:
                return [_xyz(t.Node(g.Node(i)).Transformed(loc.Transformation())) for i in range(1, g.NbNodes() + 1)]
        return None
    whole = []
    for f in todo:
        RU.tick()
        net = PT.patch(f, look, line)
        if net is None:
            whole.append(f)
        else:
            RU.about(f)["net", look] = net
            RU.about(f)["patched"] = True
    if whole:
        RU.tick()
        BRepMesh_IncrementalMesh(_compound(whole), deflection, False, math.radians(angle), True)
        for f in whole:
            RU.about(f)["done"] = look
    for f in todo:
        PT.remember(f, look)
    for s in shapes:
        for f in RU.shapes(s, FACE):
            RU.about(f).setdefault("done", look)
    return {RU.number(f): RU.about(f)["net", look] for f in huge if RU.about(f).get("patched") and RU.about(f).get(("net", look)) is not None}


def _net_data(f, net, w: str) -> bytes:
    """Una malla rehecha, con la misma forma que las de OCCT."""
    rev = f.Orientation() == REVERSED
    p = BRepAdaptor_Surface(f).Plane().Position()
    n = p.XDirection().Crossed(p.YDirection())
    n = tuple((-c if rev else c) for c in _xyz(n))
    pos = [c for q in net.pts for c in q]
    tri = [k for a, b, c in net.tris for k in ((a, c, b) if rev else (a, b, c))]
    return struct.pack(f"<{len(pos)}{w}", *pos) + struct.pack(f"<{len(pos)}{w}", *(n * len(net.pts))) + struct.pack(f"<{len(tri)}I", *tri)


def soft(b: Body, i: int, j: int) -> bool:
    """¿Es la unión de dos trozos de la misma forma libre? Ahí no hay canto: ni se dibuja ni se elige."""
    a, c = ({n.rpartition("/")[0] for n in b.names[k] if "/skin/q" in n} for k in (i, j))
    return bool(a & c)


def polylines(b: Body, deflection: float) -> list:
    out = []
    for e, i, j in b.edges():
        if soft(b, i, j):
            out.append([])
            continue
        got = RU.about(e)
        if ("line", deflection) not in got:
            got["line", deflection] = _polyline(e, deflection)
        out.append(got["line", deflection])
    return out


def _polyline(e, deflection: float) -> list:
    c = BRepAdaptor_Curve(e)
    if c.GetType() == CT.GeomAbs_Line:
        return [_xyz(c.Value(c.FirstParameter())), _xyz(c.Value(c.LastParameter()))]
    q = GCPnts_QuasiUniformDeflection(c, deflection)
    return [_xyz(q.Value(i)) for i in range(1, q.NbPoints() + 1)]


FEW = 12                         # con más caras, las de una forma libre se miden aparte: a OCCT le cuestan segundos


def _sum(shape, mass: bool = True, ok: bool | None = None, v: float | None = None, eps: float = 1e-9) -> dict:
    v = volume(shape) if v is None else v
    fs = subshapes(shape, FACE)
    if len(fs) > FEW:
        from .occt_free import bounds
        box = bounds(shape, fs)
    else:
        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(shape, box, False, False)
    return {"valid": valid(shape) if ok is None else ok, "volume": v, **({"center": center(shape, v, eps)} if mass else {}), "area": area(shape)[0] if len(fs) <= RU.MANY else sum(RU.area(f)[0] for f in fs),
            "solids": len(subshapes(shape, SOLID)),
            "bbox": [_xyz(box.CornerMin()), _xyz(box.CornerMax())]}


def _painted(done: list, st: State, ref: dict) -> list[int]:
    """Qué caras son ahora una guardada, contando las de todos los cuerpos seguidas; [] si ya no está o no se sabe cuál es."""
    want, at, got = ref.get("body", st.first), 0, {}
    for k, one, b in done:
        try:
            mine = find_faces(one.body, one.kin, ref)
        except (Lost, Doubt):
            mine = []
        if mine and b is not one.body:                         # con las hélices a la vista, las caras son otras
            names = {one.body.names[i] for i in mine}
            mine = [i for i, n in enumerate(b.names) if n in names]
        if mine:
            got[k] = [i + at for i in mine]
        at += len(b.names)
    return got.get(want) or next(iter(got.values()), [])


def _look(m: dict, n: int) -> tuple[float, float, bool]:
    """Con qué detalle se hace la malla. La de mirar, con miles de aristas, más basta: a la vista es igual y tarda la tercera parte."""
    angle, f64 = m.get("angle", 15.0), bool(m.get("f64"))
    return m.get("deflection", 0.1), angle if f64 else max(angle, 5.0 * math.ceil(min(30.0, n / 170) / 5) if n > 1700 else 0.0), f64


def _rebuild(data, d, progress) -> dict:
    """{steps, mesh: {deflection, angle} | None, topology: bool} → cuerpo, fallos y, si se pide, malla y topología. Cada cuerpo lleva su centro de
    gravedad; con roscas modeladas cuesta el doble y solo va si se pide (`mass`)."""
    t = time.perf_counter()
    st, failed, rounds = run(data["steps"], progress)
    out = {"ok": not failed, "failed": failed, "rounds": rounds, "notes": st.notes, "body": None,
           "solve_ms": round((time.perf_counter() - t) * 1000, 1)}
    out["frames"] = {k: fr.as_list() for k, (fr, _) in st.sketches.items()}
    if st.seams:
        out["seams"] = st.seams
    if st.sticks:
        out["sticks"] = st.sticks
    if st.gems:
        out["gems"] = st.gems
    if st.reliefs:
        out["reliefs"] = st.reliefs
    if st.helpers:
        out["helpers"] = st.helpers
    if st.pegs:
        out["pegs"] = st.pegs
    if st.gears:
        out["gears"] = st.gears
    if st.starts:
        out["starts"] = st.starts
    if data.get("touch") is not None:
        from .occt_weld import touching
        out["touch"] = touching(st, data["touch"])
    if st.refs and data.get("mesh") is not None:                # lo que solo se mira también se enseña
        m = data["mesh"]
        out["refs"] = {}
        for k, x in st.refs.items():
            out["refs"][k] = mesh(x.shape, os.path.join(d, f"ref-{k}.bin"), m.get("deflection", 0.1), m.get("angle", 15.0))
    if data.get("ghost") in st.used and data.get("mesh") is not None:      # al probar una combinación: sus herramientas, para verlas encima
        m = data["mesh"]
        out["ghosts"] = {k: mesh(x.shape, os.path.join(d, f"ghost-{k}.bin"), m.get("deflection", 0.1), m.get("angle", 15.0))
                         for k, x in st.used[data["ghost"]].items()}
    if not st.bodies:
        return out
    done, marks, simple, t = [], [], False, time.perf_counter()     # [(id, estado, cuerpo con sus hélices)]
    for k in st.bodies:
        one = st.look(k)
        b, ms = one.body, threads(one)
        model = [m for m in ms if m["make"] == "model"]
        if model and data.get("simple"):
            simple = True                                      # hay hélices que faltan en estas cuentas
        elif model:
            b, bad = helix(one, model)
            out["failed"] += bad
            out.update(ok=not out["failed"], helix_ms=round((time.perf_counter() - t) * 1000, 1))
        done.append((k, one, b))
        marks += [{**m, "body": k} for m in ms]
    out["threads"] = [{k: v for k, v in m.items() if k not in ("thread", "wall", "seen", "run")} for m in marks]
    out["simple"] = simple
    eps = 1e-5 if st.gems or st.sticks else 1e-9               # con piedras ovales, a la millonésima tarda un minuto; así, un segundo y sale igual hasta la quinta cifra
    if eps > 1e-9:
        for _k, _one, b in done:
            b._vol = volume(b.shape, eps) if b._vol is None else b._vol
    out["bodies"] = [{"id": k, **_sum(b.shape, not b.open and (b is one.body or bool(data.get("mass"))), b.ok(), b.volume(), max(eps, b.eps())), "faces": len(b.names), **({"open": True} if b.open else {})} for k, one, b in done]
    lo, hi = zip(*(x["bbox"] for x in out["bodies"]))
    out["body"] = {"valid": all(x["valid"] for x in out["bodies"]), **{n: sum(x[n] for x in out["bodies"]) for n in ("volume", "area", "solids")},
                   "bbox": [[min(c) for c in zip(*lo)], [max(c) for c in zip(*hi)]], **({"open": True} if any(b.open for _k, _one, b in done) else {})}
    if data.get("topology"):
        out["topology"] = {"faces": [], "edges": []}
        for k, one, b in done:
            n, tp = len(out["topology"]["faces"]), topology(one, b)
            for x in tp["edges"]:
                x["faces"] = [i + n for i in x["faces"]]
            for x in (*tp["faces"], *tp["edges"]):
                x["body"] = k
                if k != st.first and x["ref"]:
                    x["ref"] = {**x["ref"], "body": k}
            out["topology"]["faces"] += tp["faces"]
            out["topology"]["edges"] += tp["edges"]
        if data.get("paint"):
            out["painted"] = {CO.key(ref): _painted(done, st, ref) for ref in data["paint"]}
    if data.get("mesh") is not None:
        m = data["mesh"]
        if progress:
            progress(1.0, "Preparando la vista…")
        out["mesh"] = mesh([b.shape for _, _, b in done], os.path.join(d, "mesh.bin"), *_look(m, sum(len(b.edges()) for _, _, b in done)))
        out["mesh"]["edges"] = [ln for _, _, b in done for ln in polylines(b, m.get("deflection", 0.1))]
    if data.get("step"):
        out["step"] = {"file": "pieza.step"}
        name = str(data["step"])
        write_step([(b.shape, name if len(done) == 1 else f"{name} {i}") for i, (_, _, b) in enumerate(done, 1)], os.path.join(d, "pieza.step"))
    return out


def _peek(data, d, progress) -> dict:
    """La vista mientras se escribe: lo que añade o quita el último paso, tal cual, sin operar con la pieza. {tool: su malla o None (no tiene una que
    enseñar: un redondeo, un vaciado…), message}. No cambia nada ni queda guardado."""
    steps = data["steps"]
    st = run(steps[:-1])[0].copy()
    s, st.dry, text = dict(steps[-1]), [], ""
    try:
        if s.get("error"):
            raise ValueError(s["error"])
        if s["type"] not in ("sketch", "helper") and not s.get("ref"):
            st.focus = _target(st, s)
        APPLY[s["type"]](st, s)
    except Exception as e:                                     # noqa: BLE001 - se sabrá al terminar de escribir
        text = str(e) if isinstance(e, ValueError) else ""
    m = data.get("mesh") or {}
    tool = mesh([b.shape for b in st.dry], os.path.join(d, "tool.bin"), m.get("deflection", 0.1), m.get("angle", 15.0)) if st.dry else None
    if tool:
        tool["edges"] = [ln for b in st.dry for ln in polylines(b, m.get("deflection", 0.1))]
    return {"tool": tool,
            "message": "" if st.dry else text}


def write_step(shapes: list, path: str) -> None:
    """Un sólido por cuerpo, cada uno con su nombre."""
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    w = STEPControl_Writer()
    for shape, name in shapes:
        Interface_Static.SetCVal_s("write.step.product.name", name.encode("ascii", "replace").decode())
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
    RU.forget()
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


def _spoiled(data, d, progress) -> dict:
    """Chapas con la cara de arriba cambiada a mano, bien y mal: [lo que dice mirar solo lo que cambia (y si duda, todo), lo que dice mirarlo todo]."""
    n = data["n"]
    plate = BRepPrimAPI_MakeBox(6.0 * n, 6.0 * n, 3.0).Shape()
    holes = [BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(6.0 * i + 3, 6.0 * j + 3, 0), gp_Dir(0, 0, 1)), 2.0, 3.0).Shape() for i in range(n) for j in range(n)]
    mk, a, t = BRepAlgoAPI_Cut(), List_TopoDS_Shape(), List_TopoDS_Shape()
    a.Append(plate)
    for h in holes:
        t.Append(h)
    mk.SetArguments(a)
    mk.SetTools(t)
    mk.Build()
    old = Body(subshapes(mk.Shape(), SOLID)[0])
    assert old.ok()
    top = next(f for f, _ in old.faces() if abs(old.area(old.map.FindIndex(f) - 1)[1][2] - 3) < 1e-9)
    put = BRep_Builder()

    def ring(x, y, r):
        c = gp_Circ(gp_Ax2(gp_Pnt(x, y, 3), gp_Dir(0, 0, 1)), r)
        return TopoDS.Wire(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(c).Edge()).Wire().Reversed())

    def with_ring(*c):
        """La cara de arriba con un contorno más, puesto a la fuerza."""
        g = TopoDS.Face(top.EmptyCopied())
        for w in subshapes(top, TopAbs_ShapeEnum.TopAbs_WIRE):
            put.Add(g, w)
        put.Add(g, ring(*c))
        return g
    olds = [(top, RU._edges(top))]
    good = Body(BRepAlgoAPI_Cut(old.shape, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(6, 6, 0), gp_Dir(0, 0, 1)), 0.8, 3.0).Shape()).Shape())
    out = {"good": [RU.valid_after(good, old), valid(good.shape)]}
    for name, c in (("crossed", (6, 3, 1.5)), ("outside", (-20, 3, 1.0)), ("inside", (3, 3, 1.0))):
        g = with_ring(*c)
        out[name] = [RU._face_ok(g, olds), BRepCheck_Analyzer(g).IsValid()]
    s = TopoDS_Solid()                                         # le falta una cara: abierto
    put.MakeSolid(s)
    sh = TopoDS_Shell()
    put.MakeShell(sh)
    for f, _ in old.faces()[1:]:
        put.Add(sh, f)
    put.Add(s, sh)
    s = Body(s)
    out["open"] = [RU.valid_after(s, old), valid(s.shape)]
    return out


OPS = {"check": _check, "rebuild": _rebuild, "peek": _peek, "measure": _measure, "forget": _forget}
TEST_OPS = {"_spoiled": _spoiled, "_hang": _hang, "_crash": _crash, "_hog": _hog}
