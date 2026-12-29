"""Piezas para láser, dentro del proceso del motor (solo lo importa `occt_worker`). D-300. Las cuentas y las propuestas, en `forms.laser`.

`outline`: lo que se ve de la pieza al mirarla por una dirección, exacto: la unión de sus caras proyectadas (las curvas, partidas antes por
donde se dejan de ver), con sus huecos pasantes, sus rebajes y sus agujeros. `blank`: ese contorno con creces en los cantos elegidos y los
huecos que se pidan, hecho sólido y **comparado con la pieza**: `out` es lo que asoma, en mm³. Si la sombra no se puede sacar exacta (superficies
libres), el contorno es un rectángulo que la contiene, y se dice (`exact`).
"""
from __future__ import annotations

import collections
import json
import math

from OCP.BRepAlgoAPI import BRepAlgoAPI_Splitter
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.Geom import Geom_OffsetCurve, Geom_Plane, Geom_TrimmedCurve
from OCP.GeomConvert import GeomConvert_ApproxCurve
from OCP.GeomAbs import GeomAbs_Shape
from OCP.GeomProjLib import GeomProjLib
from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
from OCP.ShapeFix import ShapeFix_Face
from OCP.TopAbs import TopAbs_ShapeEnum, TopAbs_State
from OCP.TopoDS import TopoDS
from OCP.collections import HSequence_TopoDS_Shape
from OCP.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec

from . import occt_ops as O
from .occt_sheet import _cross, _dot, _flat_edge, _sub, _unit

WIRE = TopAbs_ShapeEnum.TopAbs_WIRE
FLAT = 1e-7                                       # coseno por debajo del cual una cara está de canto
JOIN = 1e-4                                       # mm: dos aristas proyectadas que se tocan
TAU = 2 * math.pi
_SEEN: collections.OrderedDict = collections.OrderedDict()


def _solid(data):
    st, failed, _ = O.run(data["steps"])
    if failed:
        raise ValueError(failed[0]["message"])
    b = st.bodies.get(data.get("body") or st.first)
    if b is None:
        raise ValueError("La pieza no tiene volumen")
    if len(O.subshapes(b.shape, O.SOLID)) != 1:
        raise ValueError("Son varios sólidos sueltos: sepáralos en piezas")
    return st, b


def frame(n) -> O.Frame:
    """Visto desde `n`, con el origen del mundo en el suyo: la x es la X (o la Y) del mundo proyectada."""
    n = _unit(n)
    n = tuple(round(c) + 0.0 if abs(c - round(c)) < 1e-12 else c for c in n)
    x = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0)
    k = _dot(x, n)
    return O.Frame((0.0, 0.0, 0.0), _unit(tuple(a - k * b for a, b in zip(x, n))), n)


def _box(shape, fr: O.Frame):
    """((x, y, z) mínimo, máximo) en el plano de `fr`."""
    t = gp_Trsf()
    t.SetValues(*fr.x, 0.0, *fr.y, 0.0, *fr.n, 0.0)
    b = O.Bnd_Box()
    O.BRepBndLib.AddOptimal_s(BRepBuilderAPI_Transform(shape, t, False).Shape(), b, False, False)
    return O._xyz(b.CornerMin()), O._xyz(b.CornerMax())


# ---------------------------------------------------------------------------------------------- la sombra
def _cuts(s, d) -> list | None:
    """Los planos por los que una cara curva se deja de ver desde `d`; None si no son planos."""
    k = O.SURF.get(s.GetType())
    if k == "plane":
        return []
    if k == "sphere":
        return [(O._xyz(s.Sphere().Location()), d)]
    if k == "cylinder":
        ax = s.Cylinder().Axis()
        a = _unit(O._xyz(ax.Direction()))
        r = _cross(a, d)
        return [(O._xyz(ax.Location()), _unit(_cross(a, _unit(r))))] if math.sqrt(_dot(r, r)) > FLAT else []
    if k == "cone":
        c = s.Cone()
        a, half = _unit(O._xyz(c.Axis().Direction())), c.SemiAngle()
        da = _dot(d, a)
        p = tuple(x - da * y for x, y in zip(d, a))
        dp = math.sqrt(_dot(p, p))
        if dp < FLAT:
            return []
        cos = math.tan(half) * da / dp
        if abs(cos) >= 1:
            return []
        p = _unit(p)
        q, sin = _cross(a, p), math.sqrt(1 - cos * cos)
        g = [tuple(math.sin(half) * (cos * x + e * sin * y) + math.cos(half) * z for x, y, z in zip(p, q, a)) for e in (1, -1)]
        return [(O._xyz(c.Apex()), _unit(_cross(*g)))]
    if k == "torus":
        ax = s.Torus().Axis()
        a = _dot(_unit(O._xyz(ax.Direction())), d)
        return [(O._xyz(ax.Location()), d)] if abs(a) > 1 - 1e-12 or abs(a) < FLAT else None
    return None


def _pieces(face, d, size: float) -> list | None:
    cuts = _cuts(O.surface(face), d)
    if not cuts:
        return cuts if cuts is None else [face]
    big = [BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*o), gp_Dir(*n)), -size, size, -size, size).Face() for o, n in cuts]
    try:
        return O.subshapes(_bool(BRepAlgoAPI_Splitter, [face], big), O.FACE)
    except ValueError:
        return None


def _faces_up(face, d) -> float:
    """Cuánto mira esa cara hacia `d`, en un punto suyo de dentro."""
    from .occt_sheet import Face
    f = Face(0, face)
    return max((_dot(n, d) for _p, n in f.points()[:3] if n), key=abs, default=0.0)


def _wires(edges: list) -> list:
    seq = HSequence_TopoDS_Shape()
    for e in edges:
        seq.Append(e)
    out = ShapeAnalysis_FreeBounds.ConnectEdgesToWires_s(seq, JOIN, False)
    return [TopoDS.Wire(out.Value(i)) for i in range(1, out.Length() + 1)]


def _face(plane, wires: list):
    """Una cara plana: el contorno mayor y los demás, sus huecos."""
    made = []
    for w in wires:
        if not w.Closed() and not O.BRep_Tool.IsClosed_s(w):
            return None
        m = BRepBuilderAPI_MakeFace(plane, w, True)
        if not m.IsDone():
            return None
        made.append((abs(O.area(m.Face())[0]), w))
    made.sort(key=lambda x: -x[0])
    made = [x for x in made if x[0] > 1e-9]
    if not made:
        return None
    m = BRepBuilderAPI_MakeFace(plane, made[0][1], True)
    for _a, w in made[1:]:
        m.Add(TopoDS.Wire(w.Reversed()))
    fix = ShapeFix_Face(m.Face())
    fix.FixOrientation()
    fix.Perform()
    return fix.Face()


def _project(face, fr: O.Frame, plane, gplane):
    """La cara proyectada. Las costuras no cuentan: solo su borde."""
    seen = collections.Counter()
    edges = O.subshapes(face, O.EDGE)
    ex = O.TopExp_Explorer(face, O.EDGE)
    while ex.More():
        for i, e in enumerate(edges):
            if e.IsSame(ex.Current()):
                seen[i] += 1
        ex.Next()
    out = []
    for i, e in enumerate(edges):
        e = TopoDS.Edge(e)
        if seen[i] > 1 or O.BRep_Tool.Degenerated_s(e):
            continue
        c = O.BRepAdaptor_Curve(e)
        a, z = c.FirstParameter(), c.LastParameter()
        ps = [O._xyz(c.Value(a + (z - a) * k / 4)) for k in range(5)]
        flat = [(_dot(p, fr.x), _dot(p, fr.y)) for p in ps]
        if max(math.dist(flat[0], q) for q in flat) < JOIN / 10:
            continue                                                                   # de canto: un punto
        (x0, y0), (x1, y1) = flat[0], flat[-1]
        ln = math.dist(flat[0], flat[-1])
        if ln > JOIN and max(abs((x1 - x0) * (y - y0) - (y1 - y0) * (x - x0)) / ln for x, y in flat) < 1e-7:
            out.append(BRepBuilderAPI_MakeEdge(fr.pt(flat[0]), fr.pt(flat[-1])).Edge())        # recta, también un arco visto de canto
            continue
        g = GeomProjLib.ProjectOnPlane_s(Geom_TrimmedCurve(O.BRep_Tool.Curve_s(e, 0.0, 1.0), a, z), gplane, gp_Dir(*fr.n), True)
        m = BRepBuilderAPI_MakeEdge(g)
        if not m.IsDone():
            return None
        out.append(m.Edge())
    return _face(plane, _wires(out)) if out else None


def _fuse(faces: list):
    if len(faces) == 1:
        shape = faces[0]
    else:
        shape = _bool(O.BRepAlgoAPI_Fuse, faces[:1], faces[1:], 1e-5)
    u = O.ShapeUpgrade_UnifySameDomain(shape, True, True, False)
    u.SetLinearTolerance(1e-5)
    u.Build()
    got = [TopoDS.Face(f) for f in O.subshapes(u.Shape(), O.FACE)]
    if len(got) != 1:
        raise ValueError("el contorno queda en trozos sueltos")
    return got[0]


def _rect(fr: O.Frame, lo, hi):
    w = BRepBuilderAPI_MakeWire()
    q = [(lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1])]
    for a, b in zip(q, q[1:] + q[:1]):
        w.Add(BRepBuilderAPI_MakeEdge(fr.pt(a), fr.pt(b)).Edge())
    return BRepBuilderAPI_MakeFace(fr.plane(), w.Wire(), True).Face()


def _prism(face, fr: O.Frame, z0: float, z1: float):
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(*(c * z0 for c in fr.n)))
    return O.BRepPrimAPI_MakePrism(BRepBuilderAPI_Transform(face, t, False).Shape(), fr.vec(z1 - z0)).Shape()


def _bool(cls, args: list, tools: list, fuzzy: float = 0.0):
    """Una booleana que no toca lo que recibe: si falla de refilón, OCCT dejaría cambiadas las tolerancias para la siguiente."""
    op, A, T = cls(), O.List_TopoDS_Shape(), O.List_TopoDS_Shape()
    for x in args:
        A.Append(x)
    for x in tools:
        T.Append(x)
    op.SetArguments(A)
    op.SetTools(T)
    op.SetNonDestructive(True)
    if fuzzy:
        op.SetFuzzyValue(fuzzy)
    op.Build()
    if not op.IsDone():
        raise ValueError("el motor no ha podido")
    return op.Shape()


def _peeps(shape, tool) -> bool:
    """¿Hay algún punto de la piel de `shape` fuera de `tool`? No depende de la resta."""
    from .occt_sheet import Face
    k = BRepClass3d_SolidClassifier(tool)
    pts = [p for i, f in enumerate(O.subshapes(shape, O.FACE)) for p, _n in Face(i, f).points()]
    for e in O.subshapes(shape, O.EDGE):
        if not O.BRep_Tool.Degenerated_s(TopoDS.Edge(e)):
            c = O.BRepAdaptor_Curve(TopoDS.Edge(e))
            a, z = c.FirstParameter(), c.LastParameter()
            pts += [O._xyz(c.Value(a + (z - a) * q / 8)) for q in range(9)]
    for p in pts:
        k.Perform(gp_Pnt(*p), 1e-3)
        if k.State() == TopAbs_State.TopAbs_OUT:
            return True
    return False


def _out(shape, tool) -> float:
    """Lo que hay de `shape` fuera de `tool`, en mm³. Donde se tocan de refilón, OCCT puede equivocarse al restar: se prueba también con la
    pieza una millonésima más pequeña, y para decir que no asoma nada tienen que estar de acuerdo la resta y los puntos de su piel."""
    vol, got = O.volume(shape), []
    box = O.Bnd_Box()
    O.BRepBndLib.Add_s(shape, box)
    lo, hi = O._xyz(box.CornerMin()), O._xyz(box.CornerMax())
    limit = 1e-6 * vol + 1e-3
    for k in (0.0, 2e-6, 1e-5):
        t = gp_Trsf()
        t.SetScale(gp_Pnt(*((a + b) / 2 for a, b in zip(lo, hi))), 1 - k)
        try:
            m = _bool(O.BRepAlgoAPI_Cut, [BRepBuilderAPI_Transform(shape, t, True).Shape()], [tool])
            got.append(sum(abs(O.volume(s)) for s in O.subshapes(m, O.SOLID)))
        except (RuntimeError, ValueError):
            continue
        if got[-1] <= limit:
            break
    if not got:
        raise ValueError("no se puede comparar con la pieza")
    if min(got) <= limit:
        return max(got[-1], 2 * limit) if _peeps(shape, tool) else min(got)
    return got[0] if got[0] - min(got) < 1e-3 * vol else min(got)


def shadow(shape, fr: O.Frame, box):
    """(cara de la sombra en z = 0, ¿es exacta?)"""
    lo, hi = box
    size = 4 * O._reach(shape) + 4 * max(abs(c) for c in (*lo, *hi))
    plane = fr.plane()
    gplane, up = Geom_Plane(plane), []
    try:
        for f in O.subshapes(shape, O.FACE):
            for q in _pieces(TopoDS.Face(f), fr.n, size) or ():
                q = TopoDS.Face(q)
                if _faces_up(q, fr.n) > FLAT:
                    g = _project(q, fr, plane, gplane)
                    if g is not None:
                        up.append(g)
        got = _fuse(up) if up else None
        pad = 1.0
        if got is not None and _out(shape, _prism(got, fr, lo[2] - pad, hi[2] + pad)) <= 1e-6 * O.volume(shape) + 1e-3:
            return got, True
    except (ValueError, RuntimeError):                                                  # OCCT avisa con RuntimeError
        pass
    return _rect(fr, lo, hi), False


# ---------------------------------------------------------------------------------------------- leer
def _loops(face) -> list[list]:
    """Sus aristas en orden, primero las de fuera."""
    outer = BRepTools.OuterWire_s(face)
    ws = [outer, *(TopoDS.Wire(w) for w in O.subshapes(face, WIRE) if not w.IsSame(outer))]
    out = []
    for w in ws:
        ex, es = BRepTools_WireExplorer(w, face), []
        while ex.More():
            es.append(ex.Current())
            ex.Next()
        out.append(es)
    return out


def _mid(e):
    c = O.BRepAdaptor_Curve(e)
    p, v = gp_Pnt(), gp_Vec()
    c.D1((c.FirstParameter() + c.LastParameter()) / 2, p, v)
    return O._xyz(p), O._xyz(v)


def _get(data):
    """(estado, cuerpo, plano, caja, cara de la sombra, exacta), de memoria si ya se ha mirado."""
    st, b = _solid(data)
    fr = frame(data["n"])
    key = json.dumps([data["steps"], data.get("body"), fr.n], sort_keys=True)
    if key not in _SEEN:
        box = _box(b.shape, fr)
        _SEEN[key] = (box, *shadow(b.shape, fr, box))
        while len(_SEEN) > 24:
            _SEEN.popitem(last=False)
    return st, b, fr, *_SEEN[key]


def _inside(shape, p) -> bool:
    return BRepClass3d_SolidClassifier(shape, gp_Pnt(*p), 1e-6).State() == TopAbs_State.TopAbs_IN


def _features(shape, fr: O.Frame, box) -> dict:
    """Lo que no es contorno: agujeros y conos de frente, escalones, agujeros de lado y todo lo demás que haya que mecanizar."""
    lo, hi = box[0][2], box[1][2]
    tol = 1e-5 * max(1.0, hi - lo)
    out = {"holes": [], "cones": [], "levels": [], "side": [], "other": [], "axes": []}
    for f in O.subshapes(shape, O.FACE):
        f = TopoDS.Face(f)
        s = O.surface(f)
        kind = O.SURF.get(s.GetType(), "other")
        b0, b1 = _box(f, fr)
        c = [(b0[0] + b1[0]) / 2, (b0[1] + b1[1]) / 2]
        if kind == "plane":
            n = _dot(O.face_frame(f).n, fr.n)
            if abs(n) > 1 - 1e-9:
                z = b0[2]
                if (n > 0 and hi - z > tol) or (n < 0 and z - lo > tol):
                    out["levels"].append({"up": n > 0, "depth": hi - z if n > 0 else z - lo, "c": c, "size": [b1[0] - b0[0], b1[1] - b0[1]],
                                          "box": [[*b0[:2]], [*b1[:2]]], "area": abs(O.area(f)[0])})
            elif abs(n) > FLAT:
                out["other"].append({"kind": "plane", "c": c})
            continue
        if kind in ("cylinder", "cone"):
            g = s.Cylinder() if kind == "cylinder" else s.Cone()
            a, o = _unit(O._xyz(g.Axis().Direction())), O._xyz(g.Axis().Location())
            out["axes"].append([*o, *a])
            q = [_dot(o, fr.x), _dot(o, fr.y)]
            u = BRepTools.UVBounds_s(f)
            p, m = O.BRepAdaptor_Surface(f).Value((u[0] + u[1]) / 2, (u[2] + u[3]) / 2), None
            p = O._xyz(p)
            h = _dot(_sub(p, o), a)
            m = tuple(x - y - h * k for x, y, k in zip(p, o, a))
            r = math.sqrt(_dot(m, m))
            hollow = not _inside(shape, tuple(x - y / max(r, 1e-9) * min(r, 1e-3) for x, y in zip(p, m)))
            along = abs(_dot(a, fr.n))
            if along > 1 - 1e-9:
                if hollow:
                    row = {"c": q, "z": [b0[2] - lo, b1[2] - lo], "turn": u[1] - u[0]}
                    if kind == "cylinder":
                        out["holes"].append({**row, "r": g.Radius()})
                    else:
                        out["cones"].append({**row, "r": [min(b1[0] - b0[0], b1[1] - b0[1]) / 2]})
                elif kind == "cone":
                    out["other"].append({"kind": "cone", "c": c})
                continue
            if along < 1e-9 and kind == "cylinder" and hollow and u[1] - u[0] > TAU / 2 - 1e-6:
                out["side"].append({"r": g.Radius(), "o": list(o), "a": list(a)})
                continue
        elif kind in ("torus", "sphere"):
            g = s.Torus() if kind == "torus" else None
            if g:
                out["axes"].append([*O._xyz(g.Axis().Location()), *_unit(O._xyz(g.Axis().Direction()))])
        out["other"].append({"kind": kind, "c": c})
    return out


def _axis(shape) -> dict | None:
    """El eje de una pieza torneada: todas sus caras giran alrededor de él. {o, a, long, d}"""
    ax, flats = None, []
    for f in O.subshapes(shape, O.FACE):
        s = O.surface(TopoDS.Face(f))
        k = O.SURF.get(s.GetType())
        if k == "plane":
            flats.append(O._xyz(s.Plane().Axis().Direction()))
            continue
        if k not in ("cylinder", "cone", "torus"):
            return None
        g = {"cylinder": s.Cylinder, "cone": s.Cone, "torus": s.Torus}[k]().Axis()
        o, a = O._xyz(g.Location()), _unit(O._xyz(g.Direction()))
        if ax is None:
            ax = (o, a)
            continue
        w = _sub(o, ax[0])
        if abs(_dot(a, ax[1])) < 1 - 1e-9 or _dot(w, w) - _dot(w, ax[1]) ** 2 > 1e-6:
            return None
    if ax is None or any(abs(_dot(n, ax[1])) < 1 - 1e-9 for n in flats):
        return None
    lo, hi = _box(shape, frame(ax[1]))
    return {"o": list(ax[0]), "a": list(ax[1]), "long": hi[2] - lo[2], "d": max(hi[0] - lo[0], hi[1] - lo[1])}


def _outline(data, d, progress) -> dict:
    """{steps, body?, n?} → las direcciones posibles y lo que se ve por `n` (sin `n`, por donde es más delgada)."""
    st, b = _solid(data)
    dirs = [{"id": i, "n": list(n)} for i, n in (("top", (0, 0, 1)), ("front", (0, -1, 0)), ("side", (1, 0, 0)))]
    if data.get("n"):
        n = frame(data["n"]).n
        if not any(abs(_dot(n, x["n"])) > 1 - 1e-9 for x in dirs):
            dirs.append({"id": "face", "n": list(n)})
    else:                                                                               # inclinada en el espacio: su cara plana más grande
        flats = sorted((TopoDS.Face(f) for f in O.subshapes(b.shape, O.FACE) if O.SURF.get(O.surface(TopoDS.Face(f)).GetType()) == "plane"), key=lambda f: -abs(O.area(f)[0]))
        n = O.face_frame(flats[0]).n if flats else None
        if n and not any(abs(_dot(n, x["n"])) > 1 - 1e-6 for x in dirs):
            dirs.append({"id": "face", "n": list(n)})
    for x in dirs:
        lo, hi = _box(b.shape, frame(x["n"]))
        x["h"] = hi[2] - lo[2]
    best = min(dirs, key=lambda x: round(x["h"], 6))
    n = data.get("n") or best["n"]
    st, b, fr, box, face, exact = _get({**data, "n": n})
    loops = _loops(face)
    edges = []
    for e in loops[0]:
        p, v = _mid(e)
        edges.append({"e": _flat_edge(e, fr), "mid": [_dot(p, fr.x), _dot(p, fr.y)]})
    marks = [{"label": m["label"], "major": m["major"], "r": m["r"], "c": [_dot(m["at"], fr.x), _dot(m["at"], fr.y)], "along": abs(_dot(m["n"], fr.n)) > 1 - 1e-9}
             for m in O.threads(st.look(data.get("body") or st.first)) if not m.get("out")]
    return {"dirs": dirs, "best": best["id"], "n": list(fr.n), "x": list(fr.x), "y": list(fr.y), "lo": list(box[0]), "hi": list(box[1]), "exact": exact, "volume": O.volume(b.shape),
            "area": abs(O.area(face)[0]), "edges": edges, "voids": [[_flat_edge(e, fr) for e in lp] for lp in loops[1:]] if exact else [],
            "threads": marks, "turned": _axis(b.shape), **_features(b.shape, fr, box)}


# ---------------------------------------------------------------------------------------------- el bruto
def _strip(e, g: float, face, fr: O.Frame):
    """La franja de `g` mm por fuera de una arista del contorno."""
    p, v = _mid(e)
    v = _unit(v)
    n = _cross(v, fr.n)
    probe = tuple(a + 1e-4 * b for a, b in zip(p, n))
    if BRepClass_FaceClassifier(face, gp_Pnt2d(_dot(probe, fr.x), _dot(probe, fr.y)), 1e-7).State() == TopAbs_State.TopAbs_IN:
        n = tuple(-x for x in n)
    c = O.BRepAdaptor_Curve(e)
    a, z = c.FirstParameter(), c.LastParameter()
    A, Z = O._xyz(c.Value(a)), O._xyz(c.Value(z))
    kind = O.CURVE.get(O.curve(e).GetType())
    if kind == "line":
        q = [A, Z, tuple(x + g * y for x, y in zip(Z, n)), tuple(x + g * y for x, y in zip(A, n))]
        w = BRepBuilderAPI_MakeWire()
        for s, t in zip(q, q[1:] + q[:1]):
            w.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*s), gp_Pnt(*t)).Edge())
        return BRepBuilderAPI_MakeFace(fr.plane(), w.Wire(), True).Face()
    if kind == "circle":
        ci = O.curve(e).Circle()
        o, r = O._xyz(ci.Location()), ci.Radius()
        out = _dot(_sub(p, o), n) > 0
        r2 = r + g if out else max(r - g, 0.0)
        if z - a > TAU - 1e-9:
            return _disc(fr, o, r2) if out else None
        if r2 < 1e-6:
            es = [e, BRepBuilderAPI_MakeEdge(gp_Pnt(*Z), gp_Pnt(*o)).Edge(), BRepBuilderAPI_MakeEdge(gp_Pnt(*o), gp_Pnt(*A)).Edge()]
        else:
            t = gp_Trsf()
            t.SetScale(gp_Pnt(*o), r2 / r)
            f = TopoDS.Edge(BRepBuilderAPI_Transform(e, t, True).Shape())
            c = O.BRepAdaptor_Curve(f)
            es = [e, f, BRepBuilderAPI_MakeEdge(gp_Pnt(*A), c.Value(c.FirstParameter())).Edge(), BRepBuilderAPI_MakeEdge(gp_Pnt(*Z), c.Value(c.LastParameter())).Edge()]
        return _face(fr.plane(), _wires(es))
    side = 1 if _dot(_cross(v, n), fr.n) > 0 else -1                                    # otra curva: su paralela, a la micra
    off = Geom_OffsetCurve(Geom_TrimmedCurve(O.BRep_Tool.Curve_s(e, 0.0, 1.0), a, z), -side * g, gp_Dir(*fr.n))
    ap = GeomConvert_ApproxCurve(off, 1e-3, GeomAbs_Shape.GeomAbs_C1, 200, 8)
    if not ap.HasResult():
        raise ValueError("no se pueden dar creces a esa curva")
    cu = ap.Curve()
    P, Q = cu.Value(cu.FirstParameter()), cu.Value(cu.LastParameter())
    es = [e, BRepBuilderAPI_MakeEdge(cu).Edge()]
    if math.dist(A, Z) > JOIN:
        es += [BRepBuilderAPI_MakeEdge(gp_Pnt(*A), P).Edge(), BRepBuilderAPI_MakeEdge(gp_Pnt(*Z), Q).Edge()]
        return _face(fr.plane(), _wires(es))
    return BRepBuilderAPI_MakeFace(fr.plane(), _wires(es[1:])[0], True).Face()


def _disc(fr: O.Frame, o, r: float):
    c = O.gp_Circ(O.gp_Ax2(gp_Pnt(*o), gp_Dir(*fr.n), gp_Dir(*fr.x)), r)
    return BRepBuilderAPI_MakeFace(fr.plane(), BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(c).Edge()).Wire(), True).Face()


def _tip(e, at) -> tuple:
    """Hacia dónde sigue una arista desde ese extremo suyo."""
    c = O.BRepAdaptor_Curve(e)
    a, z = c.FirstParameter(), c.LastParameter()
    p, v = gp_Pnt(), gp_Vec()
    first = math.dist(O._xyz(c.Value(a)), at) < math.dist(O._xyz(c.Value(z)), at)
    c.D1(a if first else z, p, v)
    v = _unit(O._xyz(v))
    return v if first else tuple(-x for x in v)


def _corner(e1, e2, g1: float, g2: float, at, face, fr: O.Frame):
    """Lo que falta entre dos franjas en una esquina que sale; None si entra o es suave."""
    a, b = _tip(e1, at), _tip(e2, at)
    if _dot(a, b) < -1 + 1e-9:
        return None
    m = tuple(x + y for x, y in zip(a, b))
    k = math.sqrt(_dot(m, m))
    if k < 1e-6:
        return None
    probe = tuple(p + 1e-4 * x / k for p, x in zip(at, m))
    if BRepClass_FaceClassifier(face, gp_Pnt2d(_dot(probe, fr.x), _dot(probe, fr.y)), 1e-7).State() != TopAbs_State.TopAbs_IN:
        return None
    if _dot(a, b) > 0.5:                                                                # muy aguda: redonda, para no alargarla
        return _disc(fr, at, max(g1, g2))
    na = _cross(a, fr.n)
    na = na if _dot(na, b) < 0 else tuple(-x for x in na)
    nb = _cross(b, fr.n)
    nb = nb if _dot(nb, a) < 0 else tuple(-x for x in nb)
    s = _dot(a, b)                                                                      # el pico: a g1 de una recta y a g2 de la otra
    sn = math.sqrt(1 - s * s)
    x = tuple(p - (g2 / sn) * u - (g1 / sn) * w for p, u, w in zip(at, a, b))
    q = [at, tuple(p + g1 * u for p, u in zip(at, na)), x, tuple(p + g2 * u for p, u in zip(at, nb))]
    w = BRepBuilderAPI_MakeWire()
    for u, v in zip(q, q[1:] + q[:1]):
        w.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*u), gp_Pnt(*v)).Edge())
    return BRepBuilderAPI_MakeFace(fr.plane(), w.Wire(), True).Face()


def _blank(data, d, progress) -> dict:
    """{steps, body?, n, grow: [mm por arista de fuera], keep: [huecos tal cual], bore: [[x, y, r]], z: [abajo, arriba]} → su contorno."""
    st, b, fr, box, face, exact = _get(data)
    edges = [e for e in _loops(face)[0]]
    grow = data["grow"]
    if len(grow) != len(edges):
        raise ValueError("El contorno ha cambiado: vuelve a mirarlo")
    adds = [q for e, g in zip(edges, grow) if g > 1e-9 for q in [_strip(e, g, face, fr)] if q is not None]
    n = len(edges)
    for i in range(n if n > 1 else 0):
        j = (i + 1) % n
        if grow[i] > 1e-9 and grow[j] > 1e-9:
            v = [O._xyz(O.BRep_Tool.Pnt_s(TopoDS.Vertex(x))) for x in O.subshapes(edges[j], O.VERTEX)]
            u = [O._xyz(O.BRep_Tool.Pnt_s(TopoDS.Vertex(x))) for x in O.subshapes(edges[i], O.VERTEX)]
            for at in {tuple(p) for p in v for q in u if math.dist(p, q) < JOIN}:
                got = _corner(edges[i], edges[j], grow[i], grow[j], at, face, fr)
                if got is not None:
                    adds.append(got)
    outer = BRepBuilderAPI_MakeFace(fr.plane(), BRepTools.OuterWire_s(face), True).Face()
    outer = _fuse([outer, *adds]) if adds else outer
    loops = [_loops(outer)[0]]
    voids = _loops(face)[1:]
    holes = []
    for k in data.get("keep") or ():
        w = _wires(voids[k])
        holes.append((voids[k], BRepBuilderAPI_MakeFace(fr.plane(), w[0], True).Face()))
    for x, y, r in data.get("bore") or ():
        q = _disc(fr, O._xyz(fr.pt((x, y))), r)
        holes.append((_loops(q)[0], q))
    z0, z1 = data["z"]
    solid = _prism(BRepBuilderAPI_MakeFace(fr.plane(), BRepTools.OuterWire_s(outer), True).Face(), fr, z0, z1)
    for _es, q in holes:
        solid = _bool(O.BRepAlgoAPI_Cut, [solid], [_prism(q, fr, z0 - 1.0, z1 + 1.0)])
    got = O.subshapes(solid, O.SOLID)
    if len(got) != 1:
        raise ValueError("Con esos huecos el bruto se parte en trozos")
    b0, b1 = _box(solid, fr)
    vol = O.volume(solid)
    return {"loops": [[_flat_edge(e, fr) for e in es] for es in (*loops, *(es for es, _q in holes))], "size": [b1[0] - b0[0], b1[1] - b0[1]], "at": [b0[0], b0[1]],
            "volume": vol, "out": _out(b.shape, solid), "exact": exact, "tol": 1e-6 * O.volume(b.shape) + 1e-3}


OPS = {"laser_outline": _outline, "laser_blank": _blank}
