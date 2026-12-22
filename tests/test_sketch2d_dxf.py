"""sketch2d (6): DXF sin librerías: leer de R12 en adelante y escribir R12 (exacto en líneas, círculos y arcos)."""
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sketch2d import dxf as DX
from sketch2d import vector_bridge as VB  # noqa: E402
from sketch2d import tol  # noqa: E402
from sketch2d import geom as GE  # noqa: E402
from sketch2d import model as M  # noqa: E402
from sketch2d import profile as PF  # noqa: E402


def dxf(entities, blocks="", units=4):
    head = ["0", "SECTION", "2", "HEADER"]
    if units is not None:
        head += ["9", "$INSUNITS", "70", str(units)]
    head += ["0", "ENDSEC"]
    if blocks:
        head += ["0", "SECTION", "2", "BLOCKS", *blocks.split("\n"), "0", "ENDSEC"]
    return "\n".join(head + ["0", "SECTION", "2", "ENTITIES", *entities.split("\n"), "0", "ENDSEC", "0", "EOF"])


def kinds(sk):
    return sorted(e["type"] for e in sk["entities"] if e["type"] != "point")


class ReadTest(unittest.TestCase):
    def test_basic_entities_and_layers(self):
        text = dxf("""0
LINE
8
CORTE
10
0
20
0
11
40
21
0
0
CIRCLE
8
AGUJEROS
10
20
20
10
40
4.5
0
ARC
10
60
20
0
40
10
50
90
51
180""")
        sk, rep = DX.parse(text)
        self.assertEqual(kinds(sk), ["arc", "circle", "line"])
        self.assertEqual({e.get("layer") for e in M.curves(sk)}, {"CORTE", "AGUJEROS", "0"})
        arc = GE.curve(sk, next(e for e in sk["entities"] if e["type"] == "arc"))
        self.assertAlmostEqual(arc.length(), 10 * math.pi / 2, places=12)
        self.assertEqual(rep["skipped"], {})

    def test_lwpolyline_slot_with_bulges_is_exact(self):
        """Ranura de 20 × 8 mm: dos rectas y dos semicírculos por bulge = 1."""
        text = dxf("""0
LWPOLYLINE
8
0
90
4
70
1
10
0
20
0
10
20
20
0
42
1
10
20
20
8
10
0
20
8
42
1""")
        sk, rep = DX.parse(text)
        self.assertEqual(kinds(sk), ["arc", "arc", "line", "line"])
        p = PF.profiles(sk)
        self.assertTrue(p.ok, p.issues)
        self.assertAlmostEqual(abs(p.loops[0].area), 20 * 8 + math.pi * 16, places=10)

    def test_bulge_small_and_negative(self):
        sk, _ = DX.parse(dxf("""0
LWPOLYLINE
90
2
70
0
10
0
20
0
42
-0.25
10
10
20
0"""))
        arc = GE.curve(sk, next(e for e in sk["entities"] if e["type"] == "arc"))
        self.assertAlmostEqual(abs(arc.sweep), 4 * math.atan(0.25), places=12)
        self.assertLess(arc.sweep, 0)
        self.assertAlmostEqual(arc.point(0.5)[1], 1.25, places=12)  # horario: centro abajo, abomba hacia arriba

    def test_ellipse_spline_point(self):
        sk, rep = DX.parse(dxf("""0
ELLIPSE
10
0
20
0
11
30
21
0
40
0.5
41
0
42
3.141592653589793
0
SPLINE
70
12
71
2
72
6
73
3
40
0
40
0
40
0
40
1
40
1
40
1
41
1
41
0.7071067811865476
41
1
10
1
20
0
10
1
20
1
10
0
20
1
0
POINT
10
5
20
5"""))
        self.assertEqual(kinds(sk), ["bspline", "ellipse"])
        bs = GE.curve(sk, next(e for e in sk["entities"] if e["type"] == "bspline"))
        self.assertAlmostEqual(math.hypot(*bs.point(0.37)), 1.0, places=14)     # cuarto de círculo racional
        el = GE.curve(sk, next(e for e in sk["entities"] if e["type"] == "ellipse"))
        self.assertAlmostEqual(el.point((el.t0 + el.t1) / 2)[1], 15, places=12)
        self.assertEqual(len([e for e in sk["entities"] if e["type"] == "point" and not M.users(sk, e["id"])]), 1)

    def test_insert_scaled_rotated_and_units(self):
        blocks = """0
BLOCK
2
TORNILLO
10
0
20
0
0
CIRCLE
10
0
20
0
40
1
0
LINE
10
-1
20
0
11
1
21
0
0
ENDBLK"""
        ents = """0
INSERT
2
TORNILLO
10
10
20
0
41
2
42
2
50
90"""
        sk, rep = DX.parse(dxf(ents, blocks, units=1))                     # pulgadas
        self.assertEqual(rep["units"], "in")
        c = next(e for e in sk["entities"] if e["type"] == "circle")
        self.assertAlmostEqual(c["r"], 2 * 25.4, places=12)
        self.assertAlmostEqual(M.xy(sk, c["c"])[0], 10 * 25.4, places=12)
        ln = GE.curve(sk, next(e for e in sk["entities"] if e["type"] == "line"))
        a, b = ln.ends()
        self.assertAlmostEqual(a[0], b[0], places=12)                      # girada 90°: vertical
        self.assertAlmostEqual(abs(a[1] - b[1]), 4 * 25.4, places=12)

    def test_extrusion_minus_z_arc(self):
        """Un arco con la normal hacia −z (espejo típico de AutoCAD) se ve reflejado en x."""
        sk, _ = DX.parse(dxf("""0
ARC
10
10
20
0
40
5
50
0
51
90
210
0
220
0
230
-1"""))
        arc = GE.curve(sk, next(e for e in sk["entities"] if e["type"] == "arc"))
        self.assertAlmostEqual(arc.c[0], -10, places=12)
        pts = sorted((round(p[0], 9), round(p[1], 9)) for p in arc.ends())
        self.assertEqual(pts, [(-15.0, 0.0), (-10.0, 5.0)])

    def test_dimension_and_unknown(self):
        sk, rep = DX.parse(dxf("""0
DIMENSION
70
1
13
0
23
0
14
40
24
0
11
20
21
5
42
40
0
HATCH
8
0"""))
        self.assertEqual(len(sk["dims"]), 1)
        d = sk["dims"][0]
        self.assertEqual((d["type"], d["value"]), ("aligned", 40.0))
        self.assertEqual(d["pts"][:2], [[0.0, 0.0], [40.0, 0.0]])
        self.assertEqual(rep["skipped"], {"HATCH": 1})
        self.assertEqual(M.problems(sk), [])

    LINE80 = """0
LINE
10
0
20
0
11
80
21
40"""

    def test_units_are_asked_never_assumed(self):
        for code in (None, 0, 99):
            with self.subTest(code=code):
                sk, rep = DX.parse(dxf(self.LINE80, units=code))
                self.assertIsNone(sk)                                 # no importa nada
                self.assertTrue(rep["needs_units"])
                self.assertIsNone(rep["units"])
                self.assertEqual(rep["unit_code"], code)
                h = rep["hint"]
                self.assertEqual(h["size"], [80.0, 40.0])
                opts = {o["units"]: o for o in h["options"]}
                self.assertEqual((opts["cm"]["w_mm"], opts["cm"]["h_mm"]), (800.0, 400.0))
                self.assertAlmostEqual(opts["in"]["w_mm"], 2032.0, places=9)
                self.assertIn("80 × 40 cm = 800 × 400 mm", opts["cm"]["label"])
                self.assertEqual(h["suggest"], "mm")
                sk, rep = DX.parse(dxf(self.LINE80, units=code), units="cm")   # lo que elige la persona
                self.assertFalse(rep["needs_units"])
                self.assertAlmostEqual(GE.curve(sk, M.curves(sk)[0]).length(), 10 * math.hypot(80, 40), places=9)
                self.assertIn("como se eligió", rep["notes"][0])
        sk, rep = DX.parse(dxf(self.LINE80, units=6), units="mm")      # manda $INSUNITS (metros)
        self.assertEqual(rep["units"], "m")
        self.assertIn("manda eso", rep["notes"][0])
        with self.assertRaises(DX.DxfError):
            DX.parse(dxf(self.LINE80, units=None), units="leguas")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.dxf")
            with open(p, "w") as f:
                f.write(dxf(self.LINE80, units=None))
            info = DX.probe(p)
            self.assertTrue(info["needs_units"])
            self.assertEqual(DX.read(p)[0], None)

    def test_all_unit_codes_exact(self):
        want = {1: 25.4, 2: 304.8, 3: 1609344, 4: 1, 5: 10, 6: 1000, 7: 1e6, 8: 2.54e-5, 9: 0.0254, 10: 914.4,
                11: 1e-7, 12: 1e-6, 13: 1e-3, 14: 100, 15: 1e4, 16: 1e5, 17: 1e12, 18: 1.495978707e14,
                21: 1200 / 3937 * 1000, 22: 1000 / 39.37, 23: 3600 / 3937 * 1000, 24: 6336 / 3937 * 1e6}
        for code, mm in want.items():
            with self.subTest(code=code):
                n = max(1.0, 1.0 / mm)                                   # que mida al menos 1 mm
                sk, rep = DX.parse(dxf("0\nLINE\n10\n0\n20\n0\n11\n%r\n21\n0" % n, units=code))
                self.assertFalse(rep["needs_units"])
                self.assertAlmostEqual(GE.curve(sk, M.curves(sk)[0]).length() / (mm * n), 1.0, places=12)
        self.assertEqual(sorted(DX.DXF_UNITS), list(range(1, 25)))

    BLOCKS_CYCLE = """0
BLOCK
2
A
10
0
20
0
0
LINE
10
0
20
0
11
1
21
0
0
INSERT
2
B
10
2
20
0
0
ENDBLK
0
BLOCK
2
B
10
0
20
0
0
INSERT
2
A
10
0
20
3
0
ENDBLK"""

    def test_cycles_and_limits_stop_with_clear_error(self):
        for blocks, first in ((self.BLOCKS_CYCLE, "A"), (self.BLOCKS_CYCLE.replace("2\nB\n10\n2", "2\nA\n10\n2"),
                                                          "A")):
            with self.subTest(blocks=blocks[:40]):
                with self.assertRaises(DX.DxfError) as cm:
                    DX.parse(dxf(f"0\nINSERT\n2\n{first}\n10\n0\n20\n0", blocks))
                self.assertIn("se inserta a sí mismo", str(cm.exception))
        # anidados sin ciclo, más hondo que MAX_DEPTH
        deep = []
        for k in range(DX.MAX_DEPTH + 2):
            deep += ["0", "BLOCK", "2", f"N{k}", "10", "0", "20", "0", "0", "INSERT", "2", f"N{k + 1}", "10", "0",
                     "20", "0", "0", "ENDBLK"]
        deep += ["0", "BLOCK", "2", f"N{DX.MAX_DEPTH + 2}", "10", "0", "20", "0", "0", "ENDBLK"]
        with self.assertRaises(DX.DxfError) as cm:
            DX.parse(dxf("0\nINSERT\n2\nN0\n10\n0\n20\n0", "\n".join(deep)))
        self.assertIn("anidados", str(cm.exception))
        # muchas inserciones (crecimiento en potencia sin ciclo): tope de inserciones o de elementos
        fan = []
        for k in range(6):
            fan += ["0", "BLOCK", "2", f"F{k}", "10", "0", "20", "0"]
            for j in range(12):
                fan += ["0", "INSERT", "2", f"F{k + 1}", "10", str(j * 10 ** k), "20", "0"]
            fan += ["0", "ENDBLK"]
        fan += ["0", "BLOCK", "2", "F6", "10", "0", "20", "0", "0", "POINT", "10", "0", "20", "0", "0", "ENDBLK"]
        import time
        t = time.perf_counter()
        with self.assertRaises(DX.DxfError):
            DX.parse(dxf("0\nINSERT\n2\nF0\n10\n0\n20\n0", "\n".join(fan)))
        self.assertLess(time.perf_counter() - t, 20)
        old = DX.MAX_ENTITIES
        DX.MAX_ENTITIES = 30
        try:
            many = "\n".join("0\nLINE\n10\n%d\n20\n0\n11\n%d.5\n21\n0" % (i, i) for i in range(40))
            with self.assertRaises(DX.DxfError) as cm:
                DX.parse(dxf(many))
            self.assertIn("30", str(cm.exception))
        finally:
            DX.MAX_ENTITIES = old
        old = DX.MAX_BYTES
        DX.MAX_BYTES = 100
        try:
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "big.dxf")
                with open(p, "w") as f:
                    f.write(dxf(self.LINE80))
                with self.assertRaises(DX.DxfError):
                    DX.read(p)
                with self.assertRaises(DX.DxfError):
                    DX.parse(dxf(self.LINE80))
        finally:
            DX.MAX_BYTES = old

    def test_bad_numbers_never_enter(self):
        bad = """0
LINE
10
nan
20
0
11
1
21
0
0
CIRCLE
10
inf
20
0
40
2
0
LINE
10
abc
20
0
11
1
21
0
0
LWPOLYLINE
90
2
10
0
20
-inf
10
1
20
1
0
LINE
10
1e308
20
0
11
-1e308
21
0
0
LINE
10
0
20
0
11
5
21
0"""
        sk, rep = DX.parse(dxf(bad, units=6))                            # 1e308 m se sale de rango en mm
        self.assertEqual(len(M.curves(sk)), 1)
        self.assertEqual(rep["skipped"].get("Números no válidos"), 5)
        for e in sk["entities"]:
            for v in (e.get("p") or []):
                self.assertTrue(math.isfinite(v))
        sk, rep = DX.parse(dxf(self.LINE80.replace("$INSUNITS", "x"), units=None).replace(
            "$INSUNITS\n70\nNone", "$INSUNITS\n70\nnan"))
        self.assertTrue(rep["needs_units"])                             # un código que no es número: se pregunta

    def test_binary(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "b.dxf")
            with open(p, "wb") as f:
                f.write(b"AutoCAD Binary DXF\r\n\x1a\x00")
            with self.assertRaises(DX.DxfError):
                DX.read(p)


class WriteTest(unittest.TestCase):
    def sketch(self, o=0.0):
        sk = M.new_sketch()
        M.add_line(sk, (o, o), (o + 40.123456789, o + 1 / 3), layer="CORTE")
        M.add_circle(sk, (o + 20, o + 30), 9.5)
        M.add_arc_angles(sk, (o + 60, o), 12, 0.3, 2.4)
        M.add_arc_angles(sk, (o + 90, o), 7, 2.0, 0.5, ccw=False)
        M.add_ellipse(sk, (o, o + 60), (15 * math.cos(0.4), 15 * math.sin(0.4)), 0.4)
        M.add_bspline(sk, [(o + 110, o), (o + 120, o + 20), (o + 130, o - 5), (o + 140, o + 10)])
        M.add_point(sk, o + 5, o - 5)
        M.add_line(sk, (o, o + 100), (o + 10, o + 100), construction=True)
        M.add_dim(sk, "aligned", [sk["entities"][2]["id"]])
        return sk

    def test_roundtrip_exact_and_approx(self):
        for o in (0.0, 100000.0):
            with self.subTest(origin=o), tempfile.TemporaryDirectory() as d:
                sk = self.sketch(o)
                path = os.path.join(d, "c.dxf")
                rep = DX.write(sk, path, chord_mm=0.01)
                self.assertEqual((rep["exact"], rep["approx"], rep["points"]), (4, 2, 1))
                self.assertEqual(rep["dims_skipped"], 1)
                self.assertTrue(any("0.01 mm" in n for n in rep["notes"]))
                back, rrep = DX.read(path)
                self.assertEqual(rrep["units"], "mm")
                self.assertEqual(sorted(e["type"] for e in back["entities"] if e["type"] in ("circle", "arc")),
                                 ["arc", "arc", "circle"])
                for e in M.curves(sk, include_construction=False):
                    cv = GE.curve(sk, e)
                    for i in range(33):
                        q = cv.point(cv.t0 + (cv.t1 - cv.t0) * i / 32)
                        dist = min(GE.curve(back, f).nearest(q)[2] for f in M.curves(back))
                        # exacto: los números van con todos sus dígitos (a 100 m, el redondeo de los grados del arco)
                        limit = 1e-9 if e["type"] in ("line", "circle", "arc") else 0.0101
                        self.assertLess(dist, limit, e["type"])
                self.assertIn("CORTE", {e.get("layer") for e in back["entities"]})
                self.assertFalse(any(e.get("layer") == DX.CONSTRUCTION_LAYER for e in back["entities"]))

    def test_construction_and_layer_table(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.dxf")
            DX.write(self.sketch(), path, include_construction=True)
            with open(path, encoding="cp1252") as f:
                text = f.read()
            self.assertIn("AC1009", text)
            self.assertIn(DX.CONSTRUCTION_LAYER, text)
            self.assertIn("\nCORTE\n", text)
            self.assertFalse(os.path.exists(path + ".part"))


class WriteProblemsTest(unittest.TestCase):
    def test_write_reports_problems(self):
        sk = M.new_sketch()
        c, a, b = M.add_point(sk, 0, 0), M.add_point(sk, 10, 0), M.add_point(sk, -10, 0)
        M.add_arc(sk, c, a, b)
        M.move_point(sk, b, -12, 0)
        with tempfile.TemporaryDirectory() as d:
            rep = DX.write(sk, os.path.join(d, "a.dxf"))
        self.assertTrue(rep["problems"])
        self.assertTrue(any(n.startswith("Antes de exportar") for n in rep["notes"]))


class LargeFileTest(unittest.TestCase):
    """Planos grandes: lo mismo que sin índices, progreso, cancelar y traer solo una parte si se pide."""

    @staticmethod
    def plan(n, seed=3):
        import random
        r = random.Random(seed)
        out = []
        for i in range(n // 4):                                   # cuadrados que comparten extremos
            x, y = (i % 30) * 20.0, (i // 30) * 20.0
            pts = [(x, y), (x + 10, y), (x + 10, y + 10), (x, y + 10)]
            for k in range(4):
                a, b = pts[k], pts[(k + 1) % 4]
                out.append("0\nLINE\n10\n%r\n20\n%r\n11\n%r\n21\n%r" % (a + b))
        for _ in range(n // 4):                                   # sueltas que se cruzan con todo
            x, y = r.uniform(0, 600), r.uniform(0, 300)
            out.append("0\nLINE\n10\n%r\n20\n%r\n11\n%r\n21\n%r" % (x, y, x + r.uniform(-30, 30),
                                                                      y + r.uniform(-30, 30)))
        out.append("0\nCIRCLE\n10\n5\n20\n5\n40\n3")
        out.append("0\nARC\n10\n10\n20\n0\n40\n10\n50\n0\n51\n90")
        return dxf("\n".join(out))

    def test_same_sketch_as_without_index(self):
        txt = self.plan(800)
        fast, _ = DX.parse(txt)
        old = VB.PointIndex.find
        VB.PointIndex.find = lambda self, xy: next(                   # la búsqueda de antes: todos, en orden
            (x["id"] for x in self.sk["entities"] if x["type"] == "point"
             and math.hypot(x["p"][0] - xy[0], x["p"][1] - xy[1]) <= tol.LINEAR), None)
        try:
            slow, _ = DX.parse(txt)
        finally:
            VB.PointIndex.find = old
        self.assertEqual(M.dumps(fast), M.dumps(slow))

    def test_same_profiles_as_all_against_all(self):
        from sketch2d import profile as PF
        sk, _ = DX.parse(self.plan(800))
        a = PF.profiles(sk)
        PF.FAST = False
        try:
            b = PF.profiles(sk)
        finally:
            PF.FAST = True
        key = lambda p: ([(L.edges, round(L.area, 9), L.depth, L.parent) for L in p.loops],
                         [(r.outer, r.holes) for r in p.regions],
                         [(i.kind, tuple(round(v, 9) for v in i.p), i.ents, i.message) for i in p.issues])
        self.assertEqual(key(a), key(b))
        self.assertTrue(a.loops and a.issues)

    def test_speed_10000_lines(self):
        import time
        from sketch2d import profile as PF
        txt = self.plan(10000)
        t = time.perf_counter()
        sk, _ = DX.parse(txt)
        PF.profiles(sk)
        M.problems(sk)
        self.assertLess(time.perf_counter() - t, 15)               # medido ≈ 2 s; margen para equipos lentos

    def test_progress_cancel_partial(self):
        txt = self.plan(4000)
        seen = []
        DX.parse(txt, progress=lambda d, n: seen.append((d, n)))
        self.assertEqual(seen[-1][0], seen[-1][1])
        self.assertTrue(all(a[0] <= b[0] for a, b in zip(seen, seen[1:])))
        calls = []
        with self.assertRaises(DX.DxfCancelled):
            DX.parse(txt, progress=lambda d, n: calls.append(d) or len(calls) < 3)
        old = DX.MAX_ENTITIES
        DX.MAX_ENTITIES = 500
        try:
            with self.assertRaises(DX.DxfError) as cm:
                DX.parse(txt)
            self.assertIn("no sirve para fabricar", str(cm.exception))
            sk, rep = DX.parse(txt, partial=True)
            self.assertTrue(rep["truncated"])
            self.assertLessEqual(len(sk["entities"]), 500)
            self.assertIn("Solo se ha traído una parte", rep["notes"][-1])
            sk, rep = DX.parse(dxf("0\nLINE\n10\n0\n20\n0\n11\n1\n21\n0"))
            self.assertFalse(rep["truncated"])
        finally:
            DX.MAX_ENTITIES = old


if __name__ == "__main__":
    unittest.main()
