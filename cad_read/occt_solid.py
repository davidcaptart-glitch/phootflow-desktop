"""El proceso que construye la pieza con OCCT: lo lanza `cad_read.solid`; nadie lo importa desde PhootFlow.

Lee `in.json` de su carpeta (la pieza neutra de `brep`) y deja `out.json` y, si vale, `pieza.brep`. No escribe nada más.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time


MAX_TOL = 0.02                          # mm: con más holgura que esto, una pieza no se da por buena. SolidWorks guarda hasta 0,015
NEAR = 0.01                             # mm: con menos separación que esto, dos piezas son la misma
SURE = 1e-5                             # mm: la precisión con que el archivo guarda sus puntos


def main() -> int:
    packages, folder = sys.argv[1:3]
    sys.path.insert(0, packages)
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))         # -I no la pone, y `occt_neutral` está al lado
    t = time.perf_counter()
    out = {}
    try:
        with open(os.path.join(folder, "in.json"), encoding="utf-8") as f:
            data = json.load(f)
        from OCP.BRepTools import BRepTools
        out["load_ms"] = round((time.perf_counter() - t) * 1000)
        if data.get("apart"):
            out["apart"] = apart(*data["apart"])
        elif data.get("neutral"):
            import occt_neutral
            out["parts"] = occt_neutral.parts([q for p in data["neutral"] for q in _shapes(p)])
        elif data.get("tree"):                          # los pasos de una pieza de FORMS, con el motor de FORMS (`cad_write.tree`)
            sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            from cad_write import occt_tree
            out["tree"] = occt_tree.describe(data["tree"], folder)
        elif data.get("index"):
            sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            from cad_write import occt_tree
            out["index"] = occt_tree.index(data["index"])
        elif data.get("step"):
            from OCP.STEPControl import STEPControl_StepModelType, STEPControl_Writer
            w = STEPControl_Writer()
            for q in (q for p in data["step"] for q in _shapes(p)):
                w.Transfer(q, STEPControl_StepModelType.STEPControl_AsIs)
            if int(w.Write(data["to"])) != 1:
                raise ValueError("no se ha podido escribir la forma")
        elif data.get("path"):
            shapes = _shapes(data["path"])
            out["solids"] = [measure(q) for q in shapes]
            for i, (q, info) in enumerate(zip(shapes, out["solids"])):
                info["ok"] = info["valid"] and info["open"] == 0 and info["volume"] > 0
                if data.get("save") and info["ok"]:
                    BRepTools.Write_s(q, os.path.join(folder, f"{i}.brep"))
        else:
            out["solids"] = []
            for i, s in enumerate(data["solids"]):
                shape, info = Build(s).run()
                out["solids"].append(info)
                if info["ok"]:
                    BRepTools.Write_s(shape, os.path.join(folder, f"{i}.brep"))
        out["ms"] = round((time.perf_counter() - t) * 1000)
    except Exception as e:                             # noqa: BLE001 - lo que diga OCCT llega como texto, nunca como una caída
        out["error"] = f"{type(e).__name__}: {e}"[:500]
    with open(os.path.join(folder, "out.json"), "w", encoding="utf-8") as f:
        json.dump(out, f)
    return 0


def _pnt(p):
    from OCP.gp import gp_Pnt
    return gp_Pnt(*p)


def _dir(d):
    from OCP.gp import gp_Dir
    return gp_Dir(*d)


def _ax2(s):
    from OCP.gp import gp_Ax2
    return gp_Ax2(_pnt(s["p"]), _dir(s["axis"]), _dir(s["x"]))


def _array(cls, values):
    a = cls(1, len(values))
    for i, v in enumerate(values, 1):
        a.SetValue(i, v)
    return a


def _curve(c):
    from OCP import collections as T
    from OCP.Geom import Geom_BSplineCurve, Geom_Circle, Geom_Ellipse, Geom_Line
    k = c["type"]
    if k == "line":
        return Geom_Line(_pnt(c["p"]), _dir(c["d"]))
    if k == "circle":
        return Geom_Circle(_ax2(c), c["r"])
    if k == "ellipse":
        return Geom_Ellipse(_ax2(c), c["r"], c["r2"])
    p = _array(T.Array1_gp_Pnt, [_pnt(q) for q in c["poles"]])
    kn, m = _array(T.Array1_double, c["knots"]), _array(T.Array1_int, c["mults"])
    if c.get("weights"):
        return Geom_BSplineCurve(p, _array(T.Array1_double, c["weights"]), kn, m, c["degree"], False)
    return Geom_BSplineCurve(p, kn, m, c["degree"], False)


def _surface(s):
    """(superficie, si su normal natural va al revés que la del archivo)."""
    from OCP import collections as T
    from OCP.Geom import (Geom_BSplineSurface, Geom_ConicalSurface, Geom_CylindricalSurface, Geom_OffsetSurface, Geom_Plane,
                          Geom_SphericalSurface, Geom_SurfaceOfLinearExtrusion, Geom_SurfaceOfRevolution, Geom_ToroidalSurface)
    from OCP.gp import gp_Ax1, gp_Ax3
    k = s["type"]
    if k == "revolution":               # el archivo pone la curva en u y el giro en v; OCCT, al revés
        return Geom_SurfaceOfRevolution(_curve(s["curve"]), gp_Ax1(_pnt(s["p"]), _dir(s["axis"]))), True
    if k == "extrusion":
        return Geom_SurfaceOfLinearExtrusion(_curve(s["curve"]), _dir(s["d"])), False
    if k == "offset":
        g, back = _surface(s["base"])
        return Geom_OffsetSurface(g, -s["d"] if back else s["d"]), back
    if k == "bspline":
        nu, nv = len(s["poles"]), len(s["poles"][0])
        p, w = T.Array2_gp_Pnt(1, nu, 1, nv), T.Array2_double(1, nu, 1, nv)
        for i in range(nu):
            for j in range(nv):
                p.SetValue(i + 1, j + 1, _pnt(s["poles"][i][j]))
                w.SetValue(i + 1, j + 1, s["weights"][i][j] if s.get("weights") else 1.0)
        return Geom_BSplineSurface(p, w, _array(T.Array1_double, s["uknots"]), _array(T.Array1_double, s["vknots"]),
                                   _array(T.Array1_int, s["umults"]), _array(T.Array1_int, s["vmults"]), s["udegree"], s["vdegree"],
                                   False, False), False
    a = gp_Ax3(_ax2(s))
    if k == "plane":
        return Geom_Plane(a), False
    if k == "cylinder":
        return Geom_CylindricalSurface(a, s["r"]), False
    if k == "cone":
        return Geom_ConicalSurface(a, math.atan2(s["sin"], s["cos"]), s["r"]), False
    if k == "sphere":
        return Geom_SphericalSurface(a, s["r"]), False
    if k == "torus":
        return Geom_ToroidalSurface(a, s["r"], s["r2"]), False
    raise ValueError(k)


class Build:
    """Una pieza neutra → un sólido de OCCT, compartiendo cada arista y cada vértice como en el archivo (sin coser)."""

    def __init__(self, s: dict):
        from OCP.BRep import BRep_Builder
        self.s, self.b, self.edges, self.points, self.worst = s, BRep_Builder(), {}, {}, 0.0
        self.changed, self.count = [], -1

    def vertex(self, i: int):
        from OCP.TopoDS import TopoDS_Vertex
        if i not in self.points:
            v, d = TopoDS_Vertex(), self.s["vertices"][i]
            self.b.MakeVertex(v, _pnt(d["p"]), max(SURE, d["tol"]))
            self.points[i] = v
        return self.points[i]

    def _at(self, c, i: int, t: float) -> None:
        """Lo que un vértice se separe de su curva agranda su tolerancia."""
        d = c.Value(t).Distance(_pnt(self.s["vertices"][i]["p"]))
        self.b.UpdateVertex(self.vertex(i), max(SURE, d * 1.01))
        self.worst = max(self.worst, d)

    def edge(self, i: int):
        from OCP.TopAbs import TopAbs_Orientation as O
        from OCP.TopoDS import TopoDS_Edge
        if i in self.edges:
            return self.edges[i]
        d = self.s["edges"][i]
        c = _curve(d["curve"])
        a, b = (d["b"], d["a"]) if d["flip"] else (d["a"], d["b"])
        t0, t1 = d["t"]
        e = TopoDS_Edge()
        self.b.MakeEdge(e, c, max(SURE, d["tol"], 3 * self.s.get("gap", self.s.get("approx", 0))))
        self._at(c, a, t0)
        self._at(c, b, t1)
        va, vb = self.vertex(a), self.vertex(b)
        if not t1 > t0:
            raise ValueError(f"la arista {i} ({d['curve']['type']}) no tiene largo: {t0:.9g} a {t1:.9g}")
        self.b.Add(e, va.Oriented(O.TopAbs_FORWARD))
        self.b.Add(e, vb.Oriented(O.TopAbs_REVERSED))
        self.b.Range(e, t0, t1)
        self.edges[i] = e
        return e

    def face(self, d: dict):
        from OCP.ShapeFix import ShapeFix_Face
        from OCP.TopAbs import TopAbs_Orientation as O
        from OCP.TopoDS import TopoDS_Face, TopoDS_Wire
        g, back = _surface(d["surface"])
        flip = d["flip"] != back
        f = TopoDS_Face()
        self.b.MakeFace(f, g, 1e-7)
        for loop in d["loops"]:
            w = TopoDS_Wire()
            self.b.MakeWire(w)
            for i, ahead in (reversed(loop) if flip else loop):
                go = ahead != self.s["edges"][i]["flip"]
                if flip:
                    go = not go
                self.b.Add(w, self.edge(i).Oriented(O.TopAbs_FORWARD if go else O.TopAbs_REVERSED))
            w.Closed(True)
            self.b.Add(f, w)
        fix = ShapeFix_Face(f)
        fix.SetPrecision(1e-6)
        fix.SetMaxTolerance(0.01)
        fix.FixOrientationMode = 1
        fix.Perform()
        if not d["loops"]:
            fix.FixAddNaturalBound()
        n, out = sum(len(q) for q in d["loops"]), fix.Result()
        if n and d["surface"]["type"] == "offset":
            out = self._tips(out)
        got = len(each(out, "EDGE"))
        if n and got != n:
            self.changed.append([self.count, n, got])
        return out, flip

    def _tips(self, shape):
        """Una superficie desfasada justo su radio se cierra en punta por dentro: ahí el contorno salta de un lado a otro sin moverse
        del sitio, y OCCT quiere una arista «degenerada» que lo diga. Solo si de verdad no se mueve más que la holgura permitida."""
        from OCP.BRep import BRep_Tool
        from OCP.BRepTools import BRepTools_WireExplorer
        from OCP import collections as T
        from OCP.Geom2d import Geom2d_BSplineCurve
        from OCP.TopAbs import TopAbs_Orientation as O
        from OCP.TopExp import TopExp
        from OCP.TopLoc import TopLoc_Location
        from OCP.TopoDS import TopoDS, TopoDS_Edge, TopoDS_Wire
        from OCP.gp import gp_Pnt2d
        faces = each(shape, "FACE")
        if len(faces) != 1:
            return shape
        f = TopoDS.Face(faces[0])
        way = f.Orientation()
        f = TopoDS.Face(f.Oriented(O.TopAbs_FORWARD))
        g, new, touched = BRep_Tool.Surface_s(f), f.EmptyCopied(), False
        for w in each(f, "WIRE"):
            w, edges = TopoDS.Wire(w), []
            x = BRepTools_WireExplorer(w, f)
            while x.More():
                edges.append(TopoDS.Edge(x.Current()))
                x.Next()
            if len(edges) != len(each(w, "EDGE")):          # el recorrido se para donde salta: en el orden del archivo
                edges = [TopoDS.Edge(e) for e in each(w, "EDGE")]
            ends = []
            for e in edges:
                c, a, b = _on(e, f)
                p, q = c.Value(a), c.Value(b)
                ends.append((q, p) if e.Orientation() == O.TopAbs_REVERSED else (p, q))
            out, some = TopoDS_Wire(), False
            self.b.MakeWire(out)
            for k, e in enumerate(edges):
                self.b.Add(out, e)
                p, q = ends[k][1], ends[(k + 1) % len(edges)][0]
                far = p.Distance(q)
                v = TopExp.LastVertex_s(e, True)
                if far < 1e-3 or not v.IsSame(TopExp.FirstVertex_s(edges[(k + 1) % len(edges)], True)):
                    continue
                at = BRep_Tool.Pnt_s(v)
                way2, off = _tip_path(g, p, q, at)
                if off > MAX_TOL:
                    continue
                n = len(way2)
                poles, knots, mults = T.Array1_gp_Pnt2d(1, n), T.Array1_double(1, n), T.Array1_int(1, n)
                for i, uv in enumerate(way2, 1):
                    poles.SetValue(i, gp_Pnt2d(*uv))
                    knots.SetValue(i, (i - 1) / (n - 1))
                    mults.SetValue(i, 2 if i in (1, n) else 1)
                t = TopoDS_Edge()
                self.b.MakeEdge(t)
                self.b.UpdateEdge(t, Geom2d_BSplineCurve(poles, knots, mults, 1, False), f, SURE)
                self.b.Degenerated(t, True)
                v = TopoDS.Vertex(v)
                self.b.UpdateVertex(v, max(BRep_Tool.Tolerance_s(v), off * 1.01))
                self.b.Add(t, v.Oriented(O.TopAbs_FORWARD))
                self.b.Add(t, v.Oriented(O.TopAbs_REVERSED))
                self.b.Range(t, 0.0, 1.0)
                self.b.Add(out, t)
                some = touched = True
            out.Closed(True)
            self.b.Add(new, out.Oriented(w.Orientation()) if some else w)
        return new.Oriented(way) if touched else shape

    def run(self):
        from OCP.BRepLib import BRepLib
        from OCP.TopoDS import TopoDS_Shell, TopoDS_Solid
        shells = {}                                 # una por grupo de caras que se tocan: si hay más de una, son huecos cerrados por dentro
        for d, k in zip(self.s["faces"], _groups(self.s["faces"])):
            if k not in shells:
                shells[k] = TopoDS_Shell()
                self.b.MakeShell(shells[k])
            self.count += 1
            f, flip = self.face(d)
            for q in each(f, "FACE"):
                self.b.Add(shells[k], q.Reversed() if flip else q)
        s = TopoDS_Solid()
        self.b.MakeSolid(s)
        for sh in shells.values():
            sh.Closed(True)
            self.b.Add(s, sh)
        BRepLib.SameParameter_s(s, 1e-6, False)
        info = measure(s)
        info["faces_file"] = len(self.s["faces"])
        info["changed"] = self.changed[:20]
        info["vertex_off"] = self.worst
        info["ok"] = info["valid"] and info["tol"] <= MAX_TOL and info["open"] == 0 and info["volume"] > 0 and info["faces"] == info["faces_file"]
        return s, info


def _groups(faces: list) -> list[int]:
    """A qué grupo pertenece cada cara: las que se van tocando por alguna arista."""
    up, seen = list(range(len(faces))), {}

    def top(k):
        while up[k] != k:
            up[k] = up[up[k]]
            k = up[k]
        return k
    for k, f in enumerate(faces):
        for i in (i for q in f["loops"] if isinstance(q, list) for i, _ in q):
            up[top(k)] = top(seen.setdefault(i, k))
    return [top(k) for k in range(len(faces))]


def _tip_path(g, p, q, at, n: int = 32):
    """El camino en la superficie de `p` a `q` que menos se aparta del punto `at`, y cuánto se aparta."""
    du, dv = q.X() - p.X(), q.Y() - p.Y()
    long = math.hypot(du, dv)
    a, b = -dv / long, du / long                            # a los lados del camino recto
    out, off, side = [], 0.0, 0.0

    def far(i, s):
        return g.Value(p.X() + du * i / n + a * s, p.Y() + dv * i / n + b * s).Distance(at)
    for i in range(n + 1):
        if 0 < i < n:
            step = 1e-3 * long
            while step > 1e-8 * long:
                here = far(i, side)
                if far(i, side + step) < here:
                    side += step
                elif far(i, side - step) < here:
                    side -= step
                else:
                    step /= 3
        else:
            side = 0.0
        out.append((p.X() + du * i / n + a * side, p.Y() + dv * i / n + b * side))
        off = max(off, far(i, side))
    for (u0, v0), (u1, v1) in zip(out, out[1:]):
        off = max(off, g.Value((u0 + u1) / 2, (v0 + v1) / 2).Distance(at))
    return out, off


def _on(e, f):
    """(la arista dibujada en la superficie de la cara, principio, fin)."""
    from OCP.BRep import BRep_Tool
    a, b = BRep_Tool.Range_s(e)
    c = BRep_Tool.CurveOnSurface_s(e, f, a, b)
    return (c[0] if isinstance(c, tuple) else c), a, b


def each(shape, kind: str) -> list:
    from OCP.TopAbs import TopAbs_ShapeEnum
    from OCP.TopExp import TopExp_Explorer
    x, out = TopExp_Explorer(shape, getattr(TopAbs_ShapeEnum, f"TopAbs_{kind}")), []
    while x.More():
        out.append(x.Current())
        x.Next()
    return out


def _mass(s):
    """[volumen, área] sumando cara a cara: lo recto, por su borde (`_straight`); lo demás, OCCT lo integra de dos maneras y las dos
    fallan a veces: la normal, hasta un 0,5 % con contornos complicados; la que pide precisión, un 0,002 % en superficies de giro. Donde no
    coinciden, decide una malla fina."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp_Domain, BRepGProp_Face, BRepGProp_Sinert, BRepGProp_Vinert
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.GeomAbs import GeomAbs_SurfaceType as G
    from OCP.TopAbs import TopAbs_Orientation as O
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Pnt
    faces, both, meshed = each(s, "FACE"), [], False
    for f in faces:
        f = TopoDS.Face(f)
        if BRepAdaptor_Surface(f).GetType() in (G.GeomAbs_Plane, G.GeomAbs_Cylinder, G.GeomAbs_SurfaceOfExtrusion):
            both.append([(q,) for q in _straight(f)])
            continue
        both.append([tuple(one(BRepGProp_Face(f), BRepGProp_Domain(f), gp_Pnt(0, 0, 0), *eps).Mass() for eps in ((), (1e-7,)))
                     for one in (BRepGProp_Vinert, BRepGProp_Sinert)])      # el recorrido del borde se gasta: uno nuevo cada vez
    size = [sum(abs(row[k][0]) for row in both) or 1.0 for k in (0, 1)]
    out = [0.0, 0.0]
    for f, row in zip(faces, both):
        pick = [pair[0] for pair in row]
        if any(abs(pair[0] - pair[-1]) > 1e-8 * size[k] for k, pair in enumerate(row)):
            meshed = True
            BRepMesh_IncrementalMesh(f, 2e-6 * size[1] ** 0.5 * 30, False, 0.1)
            at = TopLoc_Location()
            m = BRep_Tool.Triangulation_s(TopoDS.Face(f), at)
            if m is not None:
                move, flip = at.Transformation(), f.Orientation() == O.TopAbs_REVERSED
                p = [m.Node(i).Transformed(move).XYZ() for i in range(1, m.NbNodes() + 1)]
                vol = area = 0.0
                for i in range(1, m.NbTriangles() + 1):
                    a, b, c = (p[k - 1] for k in m.Triangle(i).Get())
                    n = b.Subtracted(a).Crossed(c.Subtracted(a))
                    vol += a.Dot(n) / 6
                    area += n.Modulus() / 2
                pick = [min(pair, key=lambda g: abs(g - real)) for pair, real in zip(row, (-vol if flip else vol, area))]
        out = [a + b for a, b in zip(out, pick)]
    if meshed:
        BRepTools.Clean_s(s)
    return out


def _straight(f, parts: int = 48) -> list:
    """[volumen contra el origen, área] de un plano, un cilindro o una pared extruida. Las dos cuentas de OCCT fallan con perfiles
    muy partidos (hasta un 24 % en el diente de un engranaje) y mallarlos es lentísimo; pero ahí lo que hay que sumar solo depende de
    `u`, así que basta con recorrer el borde."""
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_Orientation as O
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Pnt, gp_Pnt2d, gp_Vec, gp_Vec2d
    x3, x1 = math.sqrt(3 / 7 + 2 / 7 * math.sqrt(1.2)) / 2, math.sqrt(3 / 7 - 2 / 7 * math.sqrt(1.2)) / 2
    w3, w1 = (18 - math.sqrt(30)) / 72, (18 + math.sqrt(30)) / 72
    back = f.Orientation() == O.TopAbs_REVERSED
    f = TopoDS.Face(f.Oriented(O.TopAbs_FORWARD))
    g, vol, area = BRep_Tool.Surface_s(f), 0.0, 0.0
    q, t, p, du, dv = gp_Pnt2d(), gp_Vec2d(), gp_Pnt(), gp_Vec(), gp_Vec()
    for e in each(f, "EDGE"):
        c, a, b = _on(TopoDS.Edge(e), f)
        way = -1 if e.Orientation() == O.TopAbs_REVERSED else 1
        cuts = {a + (b - a) * k / parts for k in range(parts + 1)}          # y además donde la curva cambia de tramo
        for z in (c, BRep_Tool.Curve_s(TopoDS.Edge(e), 0.0, 1.0)):
            z = getattr(z, "BasisCurve", lambda z=z: z)()
            if hasattr(z, "NbKnots"):
                cuts |= {q for q in (z.Knot(k) for k in range(1, z.NbKnots() + 1)) if a < q < b}
        cuts = sorted(cuts)
        for lo, hi in zip(cuts, cuts[1:]):
            h = (hi - lo) * way
            for x, w in ((-x3, w3), (-x1, w1), (x1, w1), (x3, w3)):
                c.D1((lo + hi) / 2 + x * (hi - lo), q, t)
                if abs(t.X()) < 1e-14:
                    continue
                g.D1(q.X(), q.Y(), p, du, dv)
                n, s = du.Crossed(dv), -q.Y() * t.X() * w * h
                vol += s * gp_Vec(p.XYZ()).Dot(n) / 3
                area += s * n.Magnitude()
    return [-vol if back else vol, area]


def measure(s) -> dict:
    """Volumen, área, caras, tolerancia, si es válido y cuántas aristas no separan dos caras (0 = cerrado)."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRep import BRep_Tool
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopoDS import TopoDS
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as IndexedMap
    v, a, box = *_mass(s), Bnd_Box()
    BRepBndLib.AddOptimal_s(s, box, False, False)
    bad, table = [], IndexedMap()
    uses: dict = {}
    faces = each(s, "FACE")
    for k, f in enumerate(faces):
        if not BRepCheck_Analyzer(f).IsValid():
            bad.append([k, *why(f)])
        for e in each(f, "EDGE"):
            if not BRep_Tool.Degenerated_s(TopoDS.Edge(e)):
                uses.setdefault(table.Add(e), []).append(e.Orientation())
    loose = [k for k, o in uses.items() if len(o) != 2 or o[0] == o[1]]
    tol = max((BRep_Tool.Tolerance_s(TopoDS.Edge(e)) for e in each(s, "EDGE")), default=0.0)
    return {"volume": v, "area": a, "faces": len(faces), "valid": BRepCheck_Analyzer(s).IsValid(), "bad": bad[:20],
            "open": len(loose), "where": [_ends(TopoDS.Edge(table.FindKey(k))) for k in loose[:10]], "edges": len(uses), "tol": tol,
            "box": [round(q.Coord(i), 6) for q in (box.CornerMin(), box.CornerMax()) for i in (1, 2, 3)]}


def _ends(e) -> list:
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    c = BRepAdaptor_Curve(e)
    return [[round(c.Value(t).Coord(i), 4) for i in (1, 2, 3)] for t in (c.FirstParameter(), c.LastParameter())]


def why(face) -> list[str]:
    """Qué no le gusta a OCCT de una cara."""
    from OCP.BRepCheck import BRepCheck_Face, BRepCheck_Wire
    from OCP.TopoDS import TopoDS, TopoDS_Edge
    f, out = TopoDS.Face(face), set()
    c = BRepCheck_Face(f)
    out |= {c.IntersectWires(), c.ClassifyWires(), c.OrientationOfWires()}
    for w in each(f, "WIRE"):
        c = BRepCheck_Wire(TopoDS.Wire(w))
        out |= {c.Orientation(f), c.Closed(), c.SelfIntersect(f, TopoDS_Edge(), TopoDS_Edge())}
    return sorted(s.name.replace("BRepCheck_", "") for s in out if s.name != "BRepCheck_NoError")


SAMPLES = 1500                          # puntos por pieza al medir la distancia entre dos


def apart(ours: list, path) -> list[float]:
    """Lo más que se separan dos piezas, en mm: de puntos de la primera a la segunda y al revés. Es la comparación que vale: no
    depende de cómo integre OCCT los volúmenes."""
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Shape

    def join(shapes):
        c, b = TopoDS_Compound(), BRep_Builder()
        b.MakeCompound(c)
        for s in shapes:
            b.Add(c, s)
        return c
    a = []
    for p in ours:
        if not p.lower().endswith(".brep"):
            a += _shapes(p)
            continue
        a.append(TopoDS_Shape())
        BRepTools.Read_s(a[-1], p, BRep_Builder())
    a, b = join(a), join([s for p in ([path] if isinstance(path, str) else path) for s in _shapes(p)])
    out = []
    for one, two in ((a, b), (b, a)):
        BRepMesh_IncrementalMesh(one, 0.05, False, 0.3)
        faces, worst = each(one, "FACE"), 0.0
        most = max(4, SAMPLES // max(1, len(faces)))
        look = BRepExtrema_DistShapeShape()
        look.LoadS2(two)
        for f in faces:
            at = TopLoc_Location()
            m = BRep_Tool.Triangulation_s(TopoDS.Face(f), at)
            n = m.NbNodes() if m is not None else 0
            for i in range(1, n + 1, max(1, n // most)):
                p = m.Node(i).Transformed(at.Transformation())
                look.LoadS1(BRepBuilderAPI_MakeVertex(p).Vertex())
                look.Perform()
                d = look.Value()
                worst = max(worst, d if d <= NEAR else min(d, _onto(p, two)))
        out.append(worst)
    return out


def _onto(p, shape) -> float:
    """La distancia de un punto a la cara que lo tiene justo encima: la función general se la salta cuando cae en un borde."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.TopAbs import TopAbs_State
    from OCP.TopoDS import TopoDS
    best = math.inf
    for f in map(TopoDS.Face, each(shape, "FACE")):
        q = GeomAPI_ProjectPointOnSurf(p, BRep_Tool.Surface_s(f))
        if q.NbPoints() and q.LowerDistance() < min(best, NEAR):
            c = BRepClass_FaceClassifier()
            c.Perform(f, q.NearestPoint(), MAX_TOL / 2)
            if c.State() != TopAbs_State.TopAbs_OUT:
                best = q.LowerDistance()
    return best


def _shapes(path: str) -> list:
    """Los sólidos de un STEP, un IGES o un `.brep` del motor."""
    if path.lower().endswith(".brep"):
        from OCP.BRep import BRep_Builder
        from OCP.BRepTools import BRepTools
        from OCP.TopoDS import TopoDS_Shape
        s = TopoDS_Shape()
        if not BRepTools.Read_s(s, path, BRep_Builder()):
            raise ValueError("no se puede leer la pieza")
        return each(s, "SOLID")
    if path.lower().endswith((".stp", ".step")):
        from OCP.STEPControl import STEPControl_Reader as R
    else:
        from OCP.IGESControl import IGESControl_Reader as R
    r = R()
    if int(r.ReadFile(path)) != 1:
        raise ValueError("no se puede leer el archivo de comparación")
    r.TransferRoots()
    s = r.OneShape()
    got = each(s, "SOLID")
    if not got:
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
        from OCP.TopoDS import TopoDS
        w = BRepBuilderAPI_Sewing(0.01)
        w.Add(s)
        w.Perform()
        got = [BRepBuilderAPI_MakeSolid(TopoDS.Shell(q)).Solid() for q in each(w.SewedShape(), "SHELL")]
    return got


if __name__ == "__main__":
    sys.exit(main())
