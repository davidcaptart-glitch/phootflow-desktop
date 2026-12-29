"""El proceso que construye la pieza con OCCT: lo lanza `cad_read.solid`; nadie lo importa desde PhootFlow.

Lee `in.json` de su carpeta (la pieza neutra de `brep`) y deja `out.json` y, si vale, `pieza.brep`. No escribe nada más.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time


MAX_TOL = 0.01                          # mm: con más holgura que esto, una pieza no se da por buena
SURE = 1e-5                             # mm: la precisión con que el archivo guarda sus puntos


def main() -> int:
    packages, folder = sys.argv[1:3]
    sys.path.insert(0, packages)
    t = time.perf_counter()
    out = {}
    try:
        with open(os.path.join(folder, "in.json"), encoding="utf-8") as f:
            data = json.load(f)
        from OCP.BRepTools import BRepTools
        out["load_ms"] = round((time.perf_counter() - t) * 1000)
        if data.get("path"):
            out["solids"] = other(data["path"])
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
        self.b.MakeEdge(e, c, max(SURE, d["tol"], 3 * self.s.get("approx", 0)))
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
        n = sum(len(q) for q in d["loops"])
        got = len(each(fix.Result(), "EDGE"))
        if n and got != n:
            self.changed.append([self.count, n, got])
        return fix.Result(), flip

    def run(self):
        from OCP.BRepLib import BRepLib
        from OCP.TopoDS import TopoDS_Shell, TopoDS_Solid
        sh = TopoDS_Shell()
        self.b.MakeShell(sh)
        for d in self.s["faces"]:
            self.count += 1
            f, flip = self.face(d)
            for q in each(f, "FACE"):
                self.b.Add(sh, q.Reversed() if flip else q)
        sh.Closed(True)
        s = TopoDS_Solid()
        self.b.MakeSolid(s)
        self.b.Add(s, sh)
        BRepLib.SameParameter_s(s, 1e-6, False)
        info = measure(s)
        info["faces_file"] = len(self.s["faces"])
        info["changed"] = self.changed[:20]
        info["vertex_off"] = self.worst
        info["ok"] = info["valid"] and info["tol"] <= MAX_TOL and info["open"] == 0 and info["volume"] > 0 and info["faces"] == info["faces_file"]
        return s, info


def each(shape, kind: str) -> list:
    from OCP.TopAbs import TopAbs_ShapeEnum
    from OCP.TopExp import TopExp_Explorer
    x, out = TopExp_Explorer(shape, getattr(TopAbs_ShapeEnum, f"TopAbs_{kind}")), []
    while x.More():
        out.append(x.Current())
        x.Next()
    return out


def measure(s) -> dict:
    """Volumen, área, caras, tolerancia, si es válido y cuántas aristas no separan dos caras (0 = cerrado)."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRep import BRep_Tool
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopoDS import TopoDS
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as IndexedMap
    v, a, box = GProp_GProps(), GProp_GProps(), Bnd_Box()
    BRepGProp.VolumeProperties_s(s, v)              # sin pedir precisión: el modo que la pide se desvía 2e-5 en superficies de giro
    BRepGProp.SurfaceProperties_s(s, a)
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
    return {"volume": v.Mass(), "area": a.Mass(), "faces": len(faces), "valid": BRepCheck_Analyzer(s).IsValid(), "bad": bad[:20],
            "open": len(loose), "where": [_ends(TopoDS.Edge(table.FindKey(k))) for k in loose[:10]], "edges": len(uses), "tol": tol,
            "box": [round(q.Coord(i), 6) for q in (box.CornerMin(), box.CornerMax()) for i in (1, 2, 3)], "centre": [v.CentreOfMass().Coord(i) for i in (1, 2, 3)]}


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


def other(path: str) -> list:
    """Los sólidos de un STEP o un IGES, medidos igual: para comparar."""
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
    return [measure(q) for q in got]


if __name__ == "__main__":
    sys.exit(main())
