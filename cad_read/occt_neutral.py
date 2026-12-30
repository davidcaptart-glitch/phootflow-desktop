"""Lo contrario de `occt_solid`: de un sólido de OCCT a la pieza neutra de `brep`, para escribirla en otro formato.

Corre dentro del proceso del motor (sin numpy). `part(sólido)` → {faces, edges, vertices} en mm, como las de `brep`, y además:
- cada cara, su `shell` (0 = la de fuera, las demás son huecos cerrados) y `uv`: junto a cada arista con holgura, la curva dibujada
  en los parámetros de la superficie, ya en unidades de Parasolid (metros y radianes) y en el sentido del contorno;
- arista y vértice con `tol` > 0 no caen justo en su sitio: es lo que se separan, medido aquí.
Parasolid no lleva costuras: la arista por la que se cierra un cilindro se quita. Lo que no se sepa pasar es un `ValueError`.
"""
from __future__ import annotations

import math

EXACT = 4e-6                            # mm: Parasolid da por exacto lo que cae a menos de media millonésima de centímetro (5e-6 mm)
LEAST = 1e-5                            # mm: la holgura más pequeña que se escribe
STEPS = 24
MM = 1000.0
ROUND = ("plane", "cylinder", "cone", "sphere", "torus")


def _v(p) -> list:
    return [p.X(), p.Y(), p.Z()]


def _far(a, b) -> float:
    return math.dist(_v(a), _v(b))


def parts(shapes: list) -> list[dict]:
    return [part(s) for s in shapes]


def _ready(solid):
    """Superficies sencillas, a derechas y sin costuras que Parasolid no admita."""
    from occt_solid import each
    from OCP.BRepLib import BRepLib
    from OCP.GeomAbs import GeomAbs_C1
    from OCP.ShapeCustom import ShapeCustom
    from OCP.ShapeUpgrade import (
        ShapeUpgrade_ShapeDivideClosed,
        ShapeUpgrade_ShapeDivideContinuity,
    )
    from OCP.TopoDS import TopoDS
    BRepLib.BuildCurves3d_s(solid)
    s = solid                                           # cada arreglo, solo si hace falta: `ShapeCustom` tumba el proceso con algunas piezas
    if any(_simple(f) for f in each(s, "FACE")):
        s = ShapeCustom.SweptToElementary_s(s)
    if any(_left(f) for f in each(s, "FACE")):
        s = ShapeCustom.DirectFaces_s(s)
    if any(_sharp(f) for f in each(s, "FACE")):
        d = ShapeUpgrade_ShapeDivideContinuity(s)
        d.SetBoundaryCriterion(GeomAbs_C1)
        d.SetSurfaceCriterion(GeomAbs_C1)
        d.Perform()
        s = d.Result()
    if any(_shut(f) for f in each(s, "FACE")):
        d = ShapeUpgrade_ShapeDivideClosed(s)
        d.SetNbSplitPoints(1)
        d.Perform()
        s = d.Result()
    solids = each(s, "SOLID")
    if len(solids) != 1:
        raise ValueError("al prepararla no queda un sólido")
    out = TopoDS.Solid(solids[0])
    BRepLib.OrientClosedSolid_s(out)
    return out


def _geom(f):
    from OCP.BRep import BRep_Tool
    return _base(BRep_Tool.Surface_s(_face(f)))


def _simple(f) -> bool:
    """Un plano, un cilindro… guardado como barrido o como giro."""
    from OCP import Geom as G
    s = _geom(f)
    if isinstance(s, G.Geom_SurfaceOfLinearExtrusion):
        c = _base(s.BasisCurve())
        return isinstance(c, G.Geom_Line) or isinstance(c, G.Geom_Circle) and c.Position().Direction().IsParallel(s.Direction(), 1e-9)
    return isinstance(s, G.Geom_SurfaceOfRevolution) and isinstance(_base(s.BasisCurve()), (G.Geom_Line, G.Geom_Circle))


def _left(f) -> bool:
    from OCP import Geom as G
    s = _geom(f)
    return isinstance(s, G.Geom_ElementarySurface) and not s.Position().Direct()


def _sharp(f) -> bool:
    from OCP.BRep import BRep_Tool
    from OCP.GeomAbs import GeomAbs_C0
    return BRep_Tool.Surface_s(_face(f)).Continuity() == GeomAbs_C0


def _face(f):
    from OCP.TopoDS import TopoDS
    return TopoDS.Face(f)


def _shut(f) -> bool:
    """Se cierra sobre sí misma por una costura que no se puede quitar: habrá que partirla."""
    from occt_solid import each
    from OCP.BRep import BRep_Tool
    from OCP.TopoDS import TopoDS
    f = _face(f)
    if not any(BRep_Tool.IsClosed_s(TopoDS.Edge(e), f) for e in each(f, "EDGE")):
        return False
    s = _surface(f)[0]
    if s["type"] in ROUND:
        return False
    if s["type"] == "extrusion":
        return s["curve"]["type"] not in ("circle", "ellipse")
    if s["type"] == "revolution":
        return any(BRep_Tool.IsClosed_s(TopoDS.Edge(e), f) and not _along(TopoDS.Edge(e), f) for e in each(f, "EDGE"))
    return True


def _along(e, f) -> bool:
    """La costura de una superficie de revolución que va a lo largo del perfil (y no por donde se cierra el perfil)."""
    c, lo, hi = _flat(e, f)
    a, b = c.Value(lo), c.Value(hi)
    return abs(b.Y() - a.Y()) > abs(b.X() - a.X())


def _base(g):
    from OCP.Geom import Geom_RectangularTrimmedSurface, Geom_TrimmedCurve
    while isinstance(g, (Geom_RectangularTrimmedSurface, Geom_TrimmedCurve)):
        g = g.BasisSurface() if isinstance(g, Geom_RectangularTrimmedSurface) else g.BasisCurve()
    return g


# ------------------------------------------------------------------------------------------------------------ geometría
def _surface(f):
    """(superficie neutra, de los parámetros de OCCT a los de Parasolid, si su normal va al revés que la de OCCT)."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepTools import BRepTools
    s = _base(BRep_Tool.Surface_s(f))
    box = None
    if s.IsUPeriodic() or s.IsVPeriodic():
        box = BRepTools.UVBounds_s(f)
    return _translate(s, box)


def _translate(s, box):
    from OCP import Geom as G
    from OCP.GeomConvert import GeomConvert
    k = 1 / MM
    if isinstance(s, G.Geom_ElementarySurface):
        at = s.Position()
        if not at.Direct():
            raise ValueError("superficie a izquierdas")
        out = {"p": _v(at.Location()), "axis": _v(at.Direction()), "x": _v(at.XDirection())}
        if isinstance(s, G.Geom_Plane):
            return {"type": "plane", **out}, lambda u, v: (u * k, v * k), False
        if isinstance(s, G.Geom_CylindricalSurface):
            return {"type": "cylinder", **out, "r": s.Radius()}, lambda u, v: (u, v * k), False
        if isinstance(s, G.Geom_ConicalSurface):
            a = s.SemiAngle()
            sin, cos = math.sin(a), math.cos(a)
            if a > 0:
                return {"type": "cone", **out, "r": s.RefRadius(), "sin": sin, "cos": cos}, lambda u, v: (u, v * cos * k), False
            out["axis"] = [-q for q in out["axis"]]     # el de Parasolid se abre siempre hacia donde apunta el eje
            return {"type": "cone", **out, "r": s.RefRadius(), "sin": -sin, "cos": cos}, lambda u, v: (-u, -v * cos * k), False
        if isinstance(s, G.Geom_SphericalSurface):
            return {"type": "sphere", **out, "r": s.Radius()}, lambda u, v: (u, v), False
        if isinstance(s, G.Geom_ToroidalSurface):
            return {"type": "torus", **out, "r": s.MajorRadius(), "r2": s.MinorRadius()}, lambda u, v: (u, v), False
    if isinstance(s, G.Geom_SurfaceOfLinearExtrusion):
        c, su = _section(_base(s.BasisCurve()))
        return {"type": "extrusion", "d": _v(s.Direction()), "curve": c}, lambda u, v: (u * su, v * k), False
    if isinstance(s, G.Geom_SurfaceOfRevolution):
        c, su = _section(_base(s.BasisCurve()))
        axis = s.Axis()                                 # Parasolid pone primero el perfil y luego el giro: la normal cambia de lado
        return {"type": "revolution", "p": _v(axis.Location()), "axis": _v(axis.Direction()), "curve": c}, lambda u, v: (v * su, u), True
    if isinstance(s, G.Geom_OffsetSurface):
        base, to, back = _translate(_base(s.BasisSurface()), box)
        return {"type": "offset", "base": base, "d": s.Offset() * (-1 if back else 1)}, to, back
    if isinstance(s, G.Geom_BezierSurface):
        s = GeomConvert.SurfaceToBSplineSurface_s(s)
    if isinstance(s, G.Geom_BSplineSurface):
        return _bsurface(s, box), lambda u, v: (u, v), False
    raise ValueError(f"superficie {s.DynamicType().Name()}")


def _bsurface(s, box) -> dict:
    s = s.Copy()
    if s.IsUPeriodic() or s.IsVPeriodic():
        b = list(s.Bounds()) if box is None else list(box)
        full = s.Bounds()
        for i, closed in ((0, s.IsUPeriodic()), (2, s.IsVPeriodic())):
            if not closed:
                b[i:i + 2] = full[i:i + 2]
        s.Segment(*b, 1e-9, 1e-9)
        if s.IsUPeriodic():
            s.SetUNotPeriodic()
        if s.IsVPeriodic():
            s.SetVNotPeriodic()
    nu, nv = s.NbUPoles(), s.NbVPoles()
    rational = s.IsURational() or s.IsVRational()
    return {"type": "bspline", "udegree": s.UDegree(), "vdegree": s.VDegree(),
            "poles": [[_v(s.Pole(i, j)) for j in range(1, nv + 1)] for i in range(1, nu + 1)],
            "weights": [[s.Weight(i, j) for j in range(1, nv + 1)] for i in range(1, nu + 1)] if rational else None,
            "uknots": [s.UKnot(i) for i in range(1, s.NbUKnots() + 1)], "umults": [s.UMultiplicity(i) for i in range(1, s.NbUKnots() + 1)],
            "vknots": [s.VKnot(i) for i in range(1, s.NbVKnots() + 1)], "vmults": [s.VMultiplicity(i) for i in range(1, s.NbVKnots() + 1)]}


def _section(c):
    """(perfil de una superficie, por cuánto se multiplica su parámetro)."""
    from OCP import Geom as G
    from OCP.GeomConvert import GeomConvert
    if isinstance(c, G.Geom_Line):
        return _curve(c), 1 / MM
    if isinstance(c, (G.Geom_Circle, G.Geom_Ellipse, G.Geom_BSplineCurve)):
        return _curve(c), 1
    if isinstance(c, G.Geom_BezierCurve):
        return _curve(GeomConvert.CurveToBSplineCurve_s(c)), 1
    raise ValueError(f"perfil {c.DynamicType().Name()}")


def _curve(c, lo=None, hi=None) -> dict:
    """Una curva neutra; `lo` y `hi`, el trozo que se usa: hace falta para las que no son de las cuatro clases."""
    from OCP import Geom as G
    from OCP.GeomConvert import GeomConvert
    if isinstance(c, G.Geom_Line):
        q = c.Lin()
        return {"type": "line", "p": _v(q.Location()), "d": _v(q.Direction())}
    if isinstance(c, (G.Geom_Circle, G.Geom_Ellipse)):
        at = c.Position()
        out = {"p": _v(at.Location()), "axis": _v(at.Direction()), "x": _v(at.XDirection())}
        if isinstance(c, G.Geom_Circle):
            return {"type": "circle", **out, "r": c.Radius()}
        return {"type": "ellipse", **out, "r": c.MajorRadius(), "r2": c.MinorRadius()}
    if isinstance(c, G.Geom_BSplineCurve):
        c = c.Copy()
        if lo is not None:
            if not c.IsPeriodic():
                lo, hi = max(lo, c.FirstParameter()), min(hi, c.LastParameter())
            c.Segment(lo, hi, 1e-9)
    elif lo is not None:
        c = GeomConvert.CurveToBSplineCurve_s(G.Geom_TrimmedCurve(c, lo, hi, True, True))
    else:
        raise ValueError(f"curva {c.DynamicType().Name()}")
    if c.IsPeriodic():
        c.SetNotPeriodic()
    return {"type": "bspline", **_poles(c, _v)}


def _poles(c, point) -> dict:
    n, k = c.NbPoles(), c.NbKnots()
    return {"degree": c.Degree(), "poles": [point(c.Pole(i)) for i in range(1, n + 1)],
            "weights": [c.Weight(i) for i in range(1, n + 1)] if c.IsRational() else None,
            "knots": [c.Knot(i) for i in range(1, k + 1)], "mults": [c.Multiplicity(i) for i in range(1, k + 1)]}


def _flat(e, f):
    """La curva de una arista en los parámetros de la cara, y su principio y su fin."""
    from OCP.BRep import BRep_Tool
    lo, hi = BRep_Tool.Range_s(e, f)
    c = BRep_Tool.CurveOnSurface_s(e, f, lo, hi)
    if c is None:
        raise ValueError("una arista no está dibujada en su cara")
    return c, lo, hi


def _drawn(c, lo, hi, to, forward: bool) -> dict:
    """Esa curva como B-spline en los parámetros de Parasolid, en el sentido del contorno."""
    from OCP.Geom2d import Geom2d_TrimmedCurve
    from OCP.Geom2dConvert import Geom2dConvert
    b = Geom2dConvert.CurveToBSplineCurve_s(Geom2d_TrimmedCurve(c, lo, hi, True, True))
    if b.IsPeriodic():
        b.SetNotPeriodic()
    if not forward:
        b.Reverse()
    return _poles(b, lambda p: list(to(p.X(), p.Y())))


# --------------------------------------------------------------------------------------------------------------- pieza
def _cut(seq: list, seam) -> list[list]:
    """Un contorno de OCCT sin sus costuras: cada una lo parte en dos."""
    for i, (e, _) in enumerate(seq):
        if seam(e):
            j = next((j for j in range(i + 1, len(seq)) if seq[j][0].IsSame(e)), None)
            if j is None:                               # un toro entero lleva dos cruzadas: al cortar por una, la otra queda sin pareja
                return _cut(seq[:i] + seq[i + 1:], seam)
            return _cut(seq[i + 1:j], seam) + _cut(seq[j + 1:] + seq[:i], seam)
    return [seq] if seq else []


def _two(uses: list) -> None:
    """Una arista de un sólido la usan dos caras, una en cada sentido."""
    if len(uses) > 2:
        raise ValueError("la pieza se toca a sí misma en una línea, y Parasolid no lo admite")
    if len(uses) != 2 or uses[0][3] == uses[1][3]:
        raise ValueError("una arista no separa dos caras")


def part(solid) -> dict:
    from occt_solid import each
    from OCP.BRep import BRep_Tool
    from OCP.BRepClass3d import BRepClass3d
    from OCP.BRepTools import BRepTools_WireExplorer
    from OCP.ShapeAnalysis import ShapeAnalysis_Surface
    from OCP.TopAbs import TopAbs_FORWARD, TopAbs_REVERSED
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    solid = _ready(solid)
    outer = BRepClass3d.OuterShell_s(solid)
    shells = sorted(each(solid, "SHELL"), key=lambda s: not s.IsSame(outer))
    faces, raw, points = [], [], []                 # raw: {e, uses: [(cara, sitio en su contorno, va en su sentido)]}
    index, vid = {}, {}

    def key(s, table, new):
        for i in table.setdefault(hash(s), []):
            if new[i][0].IsSame(s):
                return i
        table[hash(s)].append(len(new))
        new.append([s, []])
        return len(new) - 1

    def vertex(v):
        return key(v, vid, points)
    topo = []
    for n, sh in enumerate(shells):
        for f in each(sh, "FACE"):
            f = _face(f)
            surface, to, back = _surface(f)
            rev = f.Orientation() == TopAbs_REVERSED
            plain = TopoDS.Face(f.Oriented(TopAbs_FORWARD))
            loops = []
            for w in each(plain, "WIRE"):
                x, seq = BRepTools_WireExplorer(TopoDS.Wire(w), plain), []
                while x.More():
                    e = x.Current()
                    seq.append((e, e.Orientation() == TopAbs_FORWARD))
                    x.Next()
                if len(seq) != len(each(w, "EDGE")):
                    raise ValueError("un contorno que no se deja recorrer")
                for q in _cut(seq, lambda e, plain=plain: BRep_Tool.IsClosed_s(e, plain)):
                    real = [(e, d) for e, d in q if not BRep_Tool.Degenerated_s(e)]
                    if not real:
                        if surface["type"] == "cone":
                            loops.append({"vertex": vertex(TopExp.FirstVertex_s(q[0][0]))})
                        continue
                    if rev:
                        real = [(e, not d) for e, d in reversed(real)]
                    loops.append([[key(e, index, raw), d] for e, d in real])
            k = len(faces)
            for a, q in enumerate(loops):
                if isinstance(q, list):
                    for b, (i, d) in enumerate(q):
                        raw[i][1].append((k, a, b, d))
            faces.append({"surface": surface, "flip": rev != back, "loops": loops, "shell": n})
            topo.append((plain, to, ShapeAnalysis_Surface(BRep_Tool.Surface_s(plain))))
    edges, ends, used = [], [], {}
    for e, uses in raw:
        _two(uses)
        e = TopoDS.Edge(e.Oriented(TopAbs_FORWARD))
        lo, hi = BRep_Tool.Range_s(e)
        c = BRep_Tool.Curve_s(e, lo, hi)
        if c is None:
            raise ValueError("una arista sin curva")
        ts = [lo + (hi - lo) * i / STEPS for i in range(STEPS + 1)]
        at = [c.Value(t) for t in ts]
        off, drift, tips = 0.0, 0.0, []
        for k, *_ in uses:
            plain, _, tool = topo[k]
            flat, a, b = _flat(e, plain)
            s = tool.Surface()
            uv = [flat.Value(a + (b - a) * i / STEPS) for i in range(STEPS + 1)]
            on = [s.Value(q.X(), q.Y()) for q in uv]
            gap = [_far(p, q) for p, q in zip(on, at)]
            drift += max(gap)
            tips += [on[0], on[-1]]
            for g, p, q in zip(gap, at, uv):
                if g > EXACT:
                    tool.NextValueOfUV(q, p, 1e-9)
                    g = min(g, tool.Gap())
                off = max(off, g)
        va, vb = (vertex(q) for q in (TopExp.FirstVertex_s(e), TopExp.LastVertex_s(e)))
        tol = 0.0 if off <= EXACT else max(LEAST, drift * 1.05)
        curve = None
        if not tol:
            curve = _curve(_base(c), lo, hi)
            tips = [at[0], at[-1]]
        else:
            for k, a, b, d in uses:
                f = faces[k]
                f.setdefault("uv", {})[f"{a},{b}"] = _drawn(*_flat(e, topo[k][0]), topo[k][1], d)
        edges.append({"curve": curve, "flip": False, "a": va, "b": vb, "tol": tol, "range": [lo, hi]})
        ends.append((tips[::2], tips[1::2]) if tol else ([tips[0]], [tips[1]]))
        for v in (va, vb):
            used[v] = used.get(v, 0) + 1
    out = [{"p": _v(BRep_Tool.Pnt_s(TopoDS.Vertex(v))), "tol": 0.0} for v, _ in points]
    corner = {q["vertex"] for f in faces for q in f["loops"] if isinstance(q, dict)}
    for e, (a, b) in zip(edges, ends):
        if e["a"] == e["b"] and used[e["a"]] == 2 and e["a"] not in corner and not e["tol"] and e["curve"]["type"] in ("circle", "ellipse"):
            e["a"] = e["b"] = None                      # una vuelta entera no necesita vértice
            continue
        for v, tips in ((e["a"], a), (e["b"], b)):
            d = max(math.dist(out[v]["p"], _v(p)) for p in tips)
            if d > EXACT or e["tol"]:
                out[v]["tol"] = max(out[v]["tol"], LEAST, e["tol"], d * 1.05)
    keep = sorted(corner | {v for e in edges for v in (e["a"], e["b"]) if v is not None})
    new = {v: i for i, v in enumerate(keep)}
    for e in edges:
        e["a"], e["b"] = new.get(e["a"]), new.get(e["b"])
    for f in faces:
        f["loops"] = [{"vertex": new[q["vertex"]]} if isinstance(q, dict) else q for q in f["loops"]]
    return {"faces": faces, "edges": edges, "vertices": [out[v] for v in keep]}
