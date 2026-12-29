"""Los engranajes de `forms.gears`, en sólido. Solo en el proceso de OCCT."""
from __future__ import annotations

import math

from OCP.BRep import BRep_Builder
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeSolid, BRepBuilderAPI_MakeWire,
                                BRepBuilderAPI_Sewing, BRepBuilderAPI_Transform)
from OCP.BRepLib import BRepLib
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell, BRepOffsetAPI_ThruSections
from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
from OCP.GC import GC_MakeArcOfCircle
from OCP.Geom import Geom_ConicalSurface, Geom_CylindricalSurface
from OCP.Geom2d import Geom2d_Line
from OCP.GeomAPI import GeomAPI_Interpolate
from OCP.Geom2dAPI import Geom2dAPI_Interpolate
from OCP.TopAbs import TopAbs_ShapeEnum
from OCP.TopExp import TopExp
from OCP.TopoDS import TopoDS, TopoDS_Face, TopoDS_Wire
from OCP.collections import HArray1_double, HArray1_gp_Pnt, HArray1_gp_Pnt2d

from . import occt_ops as O

TOL = 1e-6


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


def _lofted(st: O.State, fid: str, wires: list, made: list, ruled: bool) -> O.Body:
    mk = BRepOffsetAPI_ThruSections(True, ruled, 1e-6)
    mk.CheckCompatibility(False)                               # las secciones son la misma, con las mismas aristas
    for w in wires:
        mk.AddWire(w)
    mk.Build()
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido hacer los dientes")
    b = O.Body(mk.Shape())
    b.tag(TopoDS.Face(mk.FirstShape()), [f"{fid}/start"])
    b.tag(TopoDS.Face(mk.LastShape()), [f"{fid}/end"])
    for name, e in made:
        f = mk.GeneratedFace(e)
        if not f.IsNull():
            b.tag(TopoDS.Face(f), [f"{fid}/side/{name}"])
    return O._turned(b) if b.volume() < 0 else b


def _wheel(st: O.State, s: dict, fr: O.Frame) -> O.Body:
    """La corona: la sección gira un poco de una cara a la otra."""
    n = 3 + math.ceil(abs(s["twist"]) / 0.1)
    wires, first = [], []
    for i in range(n):
        k = i / (n - 1)
        w = s["twist"] * (k - 0.5)
        c, q = math.cos(w), math.sin(w)
        wires.append(wire(lambda p: fr.pt((p[0] * c - p[1] * q, p[0] * q + p[1] * c), k * s["width"]), s["outline"], [] if i else first))  # noqa: B023
    return _lofted(st, s["id"], wires, first, False)


def _bevel(st: O.State, s: dict, fr: O.Frame) -> O.Body:
    """El cono de dientes entre su cono de atrás y el de delante."""
    form = _bevel_form(st, s, fr)
    try:
        return _bevel_faces(s, fr, form)
    except (ValueError, RuntimeError):                         # con alguna medida rara no se cierra: recortando sale siempre, pero tarda el triple
        return _bevel_cut(st, s, fr, form)


def _bevel_form(st: O.State, s: dict, fr: O.Frame) -> O.Body:
    """La forma de la pieza sin dientes: sus dos conos, sus tapas y lo que sobra por detrás."""
    fid, A = s["id"], s["apex"]
    x, y = s["outline"][0]["p"][0]                             # la costura, por donde empieza el primer diente: así casa con la de los conos
    x, y = x / math.hypot(x, y), y / math.hypot(x, y)
    pts = [fr.pt((q * x, q * y), A - h) for q, h in s["blank"]]
    made, mk = [], BRepBuilderAPI_MakeWire()
    n = len(pts)
    names = ["start"] + (["hub"] if n == 7 else []) + ["back", "crest", "front", "end", "axis"]
    for i in range(n):
        mk.Add(BRepBuilderAPI_MakeEdge(pts[i], pts[(i + 1) % n]).Edge())
        made.append((names[i], mk.Edge()))
    turn = BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(mk.Wire(), True).Face(), O.gp_Ax1(fr.pt((0, 0)), O.gp_Dir(*fr.n)))
    form = O._swept(fid, turn, made, st.kin, {}, True)
    for f, ns in form.faces():
        form.tag(f, [f"{fid}/{x.rsplit('/', 1)[1]}" if x.endswith(("/start", "/end")) else x for x in ns])
    return form


def _toothed_cone(s: dict, fr: O.Frame, inner: tuple, outer: tuple):
    """La cara dentada de atrás o de delante: el cono que pasa por `inner` y `outer` ([al eje, al vértice]), del redondel de dentro al contorno de los dientes.
    Devuelve la cara, el contorno y sus aristas. El contorno viene a distancia 1 del vértice y sube en línea recta hasta el cono."""
    (q1, h1), (q2, h2), A = inner, outer, s["apex"]
    a, b = h1 - h2, q2 - q1
    c, w0 = a * q1 + b * h1, math.atan2(*reversed(s["outline"][0]["p"][0]))
    slope, long = math.atan2(b, a), math.hypot(a, b)
    axis = O.gp_Ax3(fr.pt((0, 0), A - h1), O.gp_Dir(*fr.n), O.gp_Dir(*(math.cos(w0) * x + math.sin(w0) * y for x, y in zip(fr.x, fr.y))))
    cone, B, face = Geom_ConicalSurface(axis, slope, q1), BRep_Builder(), TopoDS_Face()
    B.MakeFace(face, cone, TOL)
    vs, edges, mk, turn = [], [], BRepBuilderAPI_MakeWire(), 0.0
    for e in s["outline"]:
        ps, flat, at, far = [], [], [], 0.0
        for i, (x, y) in enumerate(e["p"]):
            q = math.hypot(x, y)
            h = c / (a * q + b)
            w = math.atan2(y, x) - w0
            turn = w + 2 * math.pi * round((turn - w) / (2 * math.pi))
            far += math.dist(e["p"][i], e["p"][i - 1]) if i else 0.0
            ps.append(fr.pt((x * h, y * h), A - h))
            flat.append((turn, (q * h - q1) * long / b))
            at.append(far)
        if e["kind"] == "arc":                                 # punta y fondo: siempre a la misma distancia del eje
            curve = GC_MakeArcOfCircle(*ps).Value()
            under = Geom2d_Line(O.gp_Pnt2d(flat[0][0] - curve.FirstParameter(), flat[0][1]), O.gp_Dir2d(1, 0))
        else:                                                  # los mismos parámetros en los dos conos: lo de en medio va recto al vértice
            t = HArray1_double(1, len(at))
            for i, x in enumerate(at, 1):
                t.SetValue(i, x)
            curve, under = _through(GeomAPI_Interpolate, HArray1_gp_Pnt, ps, t), _through(Geom2dAPI_Interpolate, HArray1_gp_Pnt2d, [O.gp_Pnt2d(*x) for x in flat], t)
        ed = BRepBuilderAPI_MakeEdge(curve, *(O._vertex(vs, _At(p), O._xyz(p)) for p in (ps[0], ps[-1])))
        if not ed.IsDone():
            raise ValueError("OCCT no ha podido trazar el diente")
        B.UpdateEdge(ed.Edge(), under, face, TOL)
        mk.Add(ed.Edge())
        edges.append((e["name"], ed.Edge()))
    ring = BRepBuilderAPI_MakeEdge(O.gp_Circ(O.gp_Ax2(axis.Location(), axis.Direction(), axis.XDirection()), q1)).Edge()
    B.UpdateEdge(ring, Geom2d_Line(O.gp_Pnt2d(0, 0), O.gp_Dir2d(1, 0)), face, TOL)
    low, high = TopExp.FirstVertex_s(ring), TopExp.FirstVertex_s(edges[0][1])
    seam = BRepBuilderAPI_MakeEdge(low, high).Edge()
    up = lambda u: Geom2d_Line(O.gp_Pnt2d(u, 0), O.gp_Dir2d(0, 1))  # noqa: E731
    B.UpdateEdge(seam, up(2 * math.pi), up(0), face, TOL)
    w = TopoDS_Wire()
    B.MakeWire(w)
    for e in (ring, seam, *(e.Reversed() for _n, e in reversed(edges)), seam.Reversed()):
        B.Add(w, e)
    B.Add(face, w)
    BRepLib.SameParameter_s(face, 1e-7, True)
    return face, mk.Wire(), edges


def _through(tool, kind, ps: list, at):
    arr = kind(1, len(ps))
    for i, p in enumerate(ps, 1):
        arr.SetValue(i, p)
    go = tool(arr, at, False, 1e-9)
    go.Perform()
    if not go.IsDone():
        raise ValueError("OCCT no ha podido trazar el diente")
    return go.Curve()


def _bevel_faces(s: dict, fr: O.Frame, form: O.Body) -> O.Body:
    """Cara a cara, sin recortar nada: cada diente va recto al vértice, así que se sabe por dónde corta a los conos de atrás y de delante."""
    fid, blank = s["id"], s["blank"]
    back, w1, made = _toothed_cone(s, fr, blank[-5], blank[-4])
    front, w2, _m = _toothed_cone(s, fr, blank[-2], blank[-3])
    mk = BRepOffsetAPI_ThruSections(False, True, 1e-6)
    mk.CheckCompatibility(False)
    mk.AddWire(w1)
    mk.AddWire(w2)
    mk.Build()
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido hacer los dientes")
    faces = [([f"{fid}/side/{n}"], mk.GeneratedFace(e)) for n, e in made] + [([f"{fid}/side/back"], back), ([f"{fid}/side/front"], front)]
    faces += [(ns, f) for f, ns in form.faces() if {f"{fid}/start", f"{fid}/end", f"{fid}/side/hub"} & set(ns)]
    sew = BRepBuilderAPI_Sewing(1e-4)
    for _n, f in faces:
        sew.Add(f)
    sew.Perform()
    shells = O.subshapes(sew.SewedShape(), TopAbs_ShapeEnum.TopAbs_SHELL)
    if len(shells) != 1 or sew.NbFreeEdges() or sew.NbMultipleEdges():
        raise ValueError("Los dientes no se cierran")
    b = O.Body(BRepBuilderAPI_MakeSolid(TopoDS.Shell(shells[0])).Solid())
    for ns, f in faces:
        b.tag(sew.Modified(f) if sew.IsModified(f) else f, ns)
    if not b.ok():
        raise ValueError("Los dientes no se cierran")
    return O._turned(b) if b.volume() < 0 else b


def _bevel_cut(st: O.State, s: dict, fr: O.Frame, form: O.Body) -> O.Body:
    """Los dientes, más largos por los dos lados, recortados con la forma de la pieza."""
    fid, blank, A, first = s["id"], s["blank"], s["apex"], []
    far, near = A * 1.05, blank[-1][1]
    near = min(near, blank[-3][1]) * 0.9
    body = _lofted(st, fid, [wire(lambda p: fr.pt((p[0] * h, p[1] * h), A - h), s["outline"], [] if j else first)  # noqa: B023
                             for j, h in enumerate((far, near))], first, True)
    cut = O.BRepAlgoAPI_Common()                               # los conos cortan cada flanco por separado: repartido entre los núcleos tarda mucho menos
    a, c = O.List_TopoDS_Shape(), O.List_TopoDS_Shape()
    a.Append(body.shape)
    c.Append(form.shape)
    cut.SetArguments(a)
    cut.SetTools(c)
    cut.SetRunParallel(True)
    cut.Build()
    if not cut.IsDone():
        raise ValueError("OCCT no ha podido recortar los dientes")
    return O.carry(body, cut, cut.Shape(), (form,))


def _worm(st: O.State, s: dict, fr: O.Frame) -> O.Body:
    """El alma y el hilo, que le da vueltas; con varias entradas, los hilos repartidos."""
    t, L, n, fid = s["thread"], s["width"], s["starts"], s["id"]
    lead, r1, r2 = s["lead"], t["root"], t["tip"]
    pitch, d = lead / n, s["size"] / 2
    around = L / lead + 2
    if around * n > O.MAX_TURNS:
        raise ValueError(f"Son demasiadas vueltas de hilo (como mucho {O.MAX_TURNS}): acorta el sinfín")
    wide = lambda r: t["wide"] - 2 * (r - d) * t["tan"]  # noqa: E731
    r0 = r1 - 0.1 * pitch
    if wide(r1) >= pitch:
        raise ValueError("Los hilos se juntan por el fondo: baja el ángulo de presión")
    cyl = Geom_CylindricalSurface(O.gp_Ax3(O.gp_Pnt(0, 0, -lead), O.gp_Dir(0, 0, 1), O.gp_Dir(1, 0, 0)), r1)
    line = Geom2d_Line(O.gp_Pnt2d(0, 0), O.gp_Dir2d(-2 * math.pi if s["left"] else 2 * math.pi, lead))
    e = BRepBuilderAPI_MakeEdge(line, cyl, 0, around * math.hypot(2 * math.pi, lead)).Edge()
    BRepLib.BuildCurves3d_s(e)
    prof = BRepBuilderAPI_MakePolygon()
    for r, z in ((r0, -1), (r2, -1), (r2, 1), (r0, 1)):
        prof.Add(O.gp_Pnt(r, 0, z * wide(r) / 2 - lead))
    prof.Close()
    mk = BRepOffsetAPI_MakePipeShell(BRepBuilderAPI_MakeWire(e).Wire())
    mk.SetMode(O.gp_Dir(0, 0, 1))
    mk.Add(prof.Wire())
    mk.Build()
    if not mk.IsDone() or not mk.MakeSolid():
        raise ValueError("OCCT no ha podido hacer el hilo")
    one = O.BRepAlgoAPI_Common(mk.Shape(), O.BRepPrimAPI_MakeCylinder(2 * r2, L).Shape()).Shape()
    whole = O.BRepPrimAPI_MakeCylinder(r1, L).Shape()
    for i in range(n):
        tr = O.gp_Trsf()
        tr.SetRotation(O.gp_Ax1(O.gp_Pnt(0, 0, 0), O.gp_Dir(0, 0, 1)), 2 * math.pi * i / n)
        whole = O.BRepAlgoAPI_Fuse(whole, BRepBuilderAPI_Transform(one, tr, True).Shape()).Shape()
    ring = lambda a, b: t["wide"] * (b * b - a * a) * math.pi - 4 * math.pi * t["tan"] * ((b ** 3 - a ** 3) / 3 - d * (b * b - a * a) / 2)  # noqa: E731
    want = math.pi * r1 * r1 * L + L / pitch * ring(r1, r2)
    if not O.valid(whole) or abs(O.volume(whole) / want - 1) > 1e-3:
        raise ValueError("El hilo del sinfín no sale bien con esas medidas")
    tr = O.gp_Trsf()
    tr.SetTransformation(O.gp_Ax3(fr.pt((0, 0)), O.gp_Dir(*fr.n), O.gp_Dir(*fr.x)), O.gp_Ax3(O.gp_Pnt(0, 0, 0), O.gp_Dir(0, 0, 1), O.gp_Dir(1, 0, 0)))
    b = O.Body(BRepBuilderAPI_Transform(whole, tr, True).Shape())
    seen: dict[str, int] = {}
    high = lambda p: sum((x - o) * k for x, o, k in zip(p, fr.o, fr.n))  # noqa: E731
    for i in sorted(range(len(b.names)), key=lambda i: round(high(b.area(i)[1]), 6)):
        f = TopoDS.Face(b.map.FindKey(i + 1))
        g = O.surface(f)
        if g.GetType() == O.ST.GeomAbs_Plane:
            b.tag(f, [f"{fid}/{'start' if high(b.area(i)[1]) < L / 2 else 'end'}"])
            continue
        role = ("root" if abs(g.Cylinder().Radius() - r1) < 1e-6 else "tip") if g.GetType() == O.ST.GeomAbs_Cylinder else "thread"
        seen[role] = seen.get(role, 0) + 1
        b.tag(f, [f"{fid}/side/{role}#{seen[role]}"])
    return b


def op_gear(st: O.State, s: dict) -> None:
    fr = posed(plane_frame(st, s["plane"], s["offset"]), s["pose"])
    make = {"worm": _worm, "wheel": _wheel, "bevel": _bevel}.get(s["gear"], _flat)
    b = make(st, s, fr)
    if s.get("bore"):
        b = bored(st, s["id"], b, fr, s["bore"], s["apex"] if s["gear"] == "bevel" else s["width"])
    if not b.ok() or len(O.subshapes(b.shape, O.SOLID)) != 1 or not all(b.names):
        raise ValueError("El engranaje no sale bien con esas medidas")
    st.body = O._join(st, b, s["op"], s["id"])
    st.gears[s["id"]] = {"gear": s["gear"], "o": list(fr.o), "x": list(fr.x), "n": list(fr.n), "width": s["width"], "centers": s.get("centers")}


def _flat(st: O.State, s: dict, fr: O.Frame) -> O.Body:
    made: list = []
    w = wire(lambda p: fr.pt(p), s["outline"], made)
    mk = BRepBuilderAPI_MakeFace(fr.plane(), w, True)
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido cerrar el contorno del engranaje")
    return O.prism(s["id"], TopoDS.Face(mk.Face()), made, fr.vec(s["width"]), st.kin, {})
