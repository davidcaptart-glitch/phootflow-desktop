"""Mide qué caras admite OCCT para un dibujo hundido o en relieve (D-392) y escribe la tabla.

    python tools/medir_relieve_forms.py [docs/hoja_de_ruta/forms_relieve_caras.md]

Lanza el Python del motor: es quien tiene OCCT.
"""
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def shapes():
    """Una O de curvas, una E de rectas y una S cerrada: 34 × 10 mm. {"outer", "holes"} en Bézier, contrario a las agujas por fuera."""
    k = 0.5522847498

    def oval(cx, cy, a, b, turn=1):
        q = [((a, 0), (a, b * k), (a * k, b), (0, b)), ((0, b), (-a * k, b), (-a, b * k), (-a, 0)),
             ((-a, 0), (-a, -b * k), (-a * k, -b), (0, -b)), ((0, -b), (a * k, -b), (a, -b * k), (a, 0))]
        q = [tuple((cx + x, cy + y) for x, y in s) for s in q]
        return q if turn > 0 else [s[::-1] for s in reversed(q)]

    def poly(ps):
        return [(ps[i], ps[(i + 1) % len(ps)]) for i in range(len(ps))]

    e = poly([(-3, -5), (3, -5), (3, -3.4), (-1.2, -3.4), (-1.2, -0.8), (2.2, -0.8), (2.2, 0.8), (-1.2, 0.8), (-1.2, 3.4), (3, 3.4), (3, 5), (-3, 5)])
    s = [((9, -4), (13, -7), (18, -3), (14, 0)), ((14, 0), (11, 2), (12, 4), (16, 3)), ((16, 3), (17, 5)), ((17, 5), (11, 7), (8, 3), (12, 0)),
         ((12, 0), (15, -2), (13, -4.5), (10, -2)), ((10, -2), (9, -4))]
    return [{"outer": oval(-12, 0, 5, 5), "holes": [oval(-12, 0, 3, 3.2, -1)]}, {"outer": e, "holes": []}, {"outer": s, "holes": []}]


def area(rs):
    import forms.occt_relief as R
    t = 0.0
    for r in rs:
        for lp in (r["outer"], *r["holes"]):
            ps = [R.bez(s, i / 40) for s in lp for i in range(40)]
            t += sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ps, ps[1:] + ps[:1])) / 2
    return t


def inside():
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol,
                                 BRepPrimAPI_MakeSphere, BRepPrimAPI_MakeTorus)
    from OCP.collections import HArray1_gp_Pnt
    from OCP.GeomAPI import GeomAPI_Interpolate
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

    import forms.occt_ops as O
    import forms.occt_relief as R

    def curve(ps):
        h = HArray1_gp_Pnt(1, len(ps))
        for i, p in enumerate(ps, 1):
            h.SetValue(i, gp_Pnt(*p))
        g = GeomAPI_Interpolate(h, False, 1e-7)
        g.Perform()
        return BRepBuilderAPI_MakeEdge(g.Curve()).Edge()

    def line(a, b):
        return BRepBuilderAPI_MakeEdge(gp_Pnt(*a), gp_Pnt(*b)).Edge()

    def face(es):
        w = BRepBuilderAPI_MakeWire()
        for e in es:
            w.Add(e)
        return BRepBuilderAPI_MakeFace(w.Wire(), True).Face()

    wall = face([curve([(-40, 0, 0), (-20, -9, 0), (5, -4, 0), (25, -10, 0), (40, 0, 0)]), line((40, 0, 0), (40, 30, 0)), line((40, 30, 0), (-40, 30, 0)),
                 line((-40, 30, 0), (-40, 0, 0))])
    vase = face([curve([(25, 0, 0), (34, 0, 20), (30, 0, 45), (22, 0, 60)]), line((22, 0, 60), (0, 0, 60)), line((0, 0, 60), (0, 0, 0)), line((0, 0, 0), (25, 0, 0))])
    box = BRepPrimAPI_MakeBox(gp_Pnt(-40, -20, 0), 80.0, 40.0, 30.0).Shape()
    fl = BRepFilletAPI_MakeFillet(box)
    for e in O.subshapes(box, O.EDGE):
        fl.Add(12.0, O.TopoDS.Edge(e))
    blob = BRepFilletAPI_MakeFillet(BRepAlgoAPI_Fuse(BRepPrimAPI_MakeCylinder(30, 20).Shape(), BRepPrimAPI_MakeSphere(gp_Pnt(0, 0, 20), 24).Shape()).Shape())
    del blob
    tube = BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(40, 40).Shape(), BRepPrimAPI_MakeCylinder(32, 40).Shape()).Shape()
    up = gp_Dir(0, 0, 1)
    cases = [
        ("Plano", box, (0, 0, 30)), ("Cilindro Ø 80 por fuera", BRepPrimAPI_MakeCylinder(40, 40).Shape(), (0, -40, 20)),
        ("Cilindro Ø 24 por fuera", BRepPrimAPI_MakeCylinder(12, 40).Shape(), (0, -12, 20)),
        ("Cilindro Ø 64 por dentro (un tubo, un aro)", tube, (0, 32, 20)),
        ("Cono 40 → 25", BRepPrimAPI_MakeCone(40, 25, 40).Shape(), (0, -32.5, 20)), ("Cono 10 → 40", BRepPrimAPI_MakeCone(10, 40, 40).Shape(), (0, -25, 20)),
        ("Pared curva (croquis con una curva libre)", BRepPrimAPI_MakePrism(wall, gp_Vec(0, 0, 40)).Shape(), (0, -5, 20)),
        ("Esfera Ø 80", BRepPrimAPI_MakeSphere(40).Shape(), (0, -40, 0)), ("Esfera Ø 40", BRepPrimAPI_MakeSphere(20).Shape(), (0, -20, 0)),
        ("Rosco 60 / 18", BRepPrimAPI_MakeTorus(60, 18).Shape(), (0, -78, 0)),
        ("Jarrón (una curva que gira)", BRepPrimAPI_MakeRevol(vase, gp_Ax1(gp_Pnt(0, 0, 0), up)).Shape(), (0, -33, 28)),
        ("Redondeo de 12 en una caja", fl.Shape(), (0, -20 + 12 * (1 - math.sqrt(.5)), 30 - 12 * (1 - math.sqrt(.5)))),
    ]
    rs, rows = shapes(), []
    flat = area(rs)
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    want = os.environ.get("PF_ONLY", "")
    for name, shape, at in cases:
        if want and want not in name:
            continue
        b = O.Body(shape)
        v = BRepBuilderAPI_MakeVertex(gp_Pnt(*at)).Vertex()
        f = min((x for x, _ in b.faces()), key=lambda x: BRepExtrema_DistShapeShape(v, x).Value())
        for way in ("wrap", "straight"):
            for op, lo, hi in (("Hundido", -1.0, R.SKIN), ("Relieve", -R.SKIN, 1.0)):
                t0 = time.perf_counter()
                try:
                    g = R.Ground(f, at, way=way)
                    if g.way != way:
                        if g.kind != "plane":
                            rows.append((name, g.kind, way, op, "No se desenrolla", 0, 0, 0))
                        continue
                    ts = [R.tool(g, r, lo, hi, "r", i) for i, r in enumerate(rs)]
                    bad = [i for i, t in enumerate(ts) if not t.ok()]
                    mk = (BRepAlgoAPI_Cut if op == "Hundido" else BRepAlgoAPI_Fuse)
                    n = b
                    for t in ts:
                        m = mk(n.shape, t.shape)
                        n = O.carry(n, m, m.Shape(), (t,))
                    got = abs(n.volume() - b.volume())
                    solids = len(O.subshapes(n.shape, O.SOLID))
                    say = "Sí" if n.ok() and not bad and solids == 1 else f"Mal: válido={n.ok()} piezas={solids} manchas={bad}"
                    rows.append((name, g.kind, way, op, say, got, 100 * (got / flat - 1), time.perf_counter() - t0))
                except Exception as e:                         # noqa: BLE001 - se mide justo qué falla
                    rows.append((name, "", way, op, f"No: {type(e).__name__} {e}"[:150], 0, 0, time.perf_counter() - t0))
                print("|".join(str(x) if not isinstance(x, float) else f"{x:.3f}" for x in rows[-1]), flush=True)


if __name__ == "__main__":
    if os.environ.get("PF_INSIDE"):
        sys.path[:0] = [ROOT, os.environ["PF_INSIDE"]]
        inside()
    else:
        sys.path.insert(0, ROOT)
        import forms.engine as E
        d = E.find()
        p = subprocess.run([E.python_of(d), os.path.abspath(__file__)], env={**os.environ, "PF_INSIDE": d, "PYTHONIOENCODING": "utf-8"}, capture_output=True,
                           text=True, encoding="utf-8", timeout=600)
        print(p.stdout, p.stderr[-3000:])
