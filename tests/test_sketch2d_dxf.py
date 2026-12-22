"""sketch2d (6): DXF sin librerías: leer de R12 en adelante y escribir R12 (exacto en líneas, círculos y arcos)."""
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sketch2d import dxf as DX  # noqa: E402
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

    def test_units_are_asked_never_assumed(self):
        line = """0
LINE
10
0
20
0
11
120
21
0"""
        for units in (None, 0, 99):
            with self.subTest(units=units):
                with self.assertRaises(DX.DxfUnitsNeeded) as cm:
                    DX.parse(dxf(line, units=units))
                self.assertEqual(cm.exception.info["size"], [120.0, 0.0])
                self.assertEqual(cm.exception.info["suggest"], "mm")
                sk, rep = DX.parse(dxf(line, units=units), units="cm")
                self.assertEqual(rep["units"], "cm")
                self.assertAlmostEqual(GE.curve(sk, M.curves(sk)[0]).length(), 1200, places=9)
                self.assertIn("como se eligió", rep["notes"][0])
        sk, rep = DX.parse(dxf(line, units=6), units="mm")             # manda $INSUNITS (metros)
        self.assertEqual(rep["units"], "m")
        self.assertAlmostEqual(GE.curve(sk, M.curves(sk)[0]).length(), 120000, places=6)
        self.assertIn("manda eso", rep["notes"][0])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.dxf")
            with open(p, "w") as f:
                f.write(dxf(line, units=None))
            info = DX.probe(p)
            self.assertEqual((info["units"], info["ask_units"], info["suggest"]), (None, True, "mm"))
            with open(p, "w") as f:
                f.write(dxf(line, units=4))
            self.assertEqual(DX.probe(p)["ask_units"], False)

    def test_limits_for_files_from_outside(self):
        # un bloque que se inserta a sí mismo: para en MAX_DEPTH y lo dice
        blocks = """0
BLOCK
2
B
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
ENDBLK"""
        sk, rep = DX.parse(dxf("""0
INSERT
2
B
10
0
20
0""", blocks))
        self.assertEqual(len(M.curves(sk)), DX.MAX_DEPTH)
        self.assertTrue(any("anidados" in k for k in rep["skipped"]))
        many = "\n".join("0\nLINE\n10\n%d\n20\n0\n11\n%d.5\n21\n0" % (i, i) for i in range(40))
        old = DX.MAX_ENTITIES
        DX.MAX_ENTITIES = 30
        try:
            sk, rep = DX.parse(dxf(many))
        finally:
            DX.MAX_ENTITIES = old
        self.assertTrue(rep["truncated"])
        self.assertLessEqual(len(sk["entities"]), 32)
        old = DX.MAX_BYTES
        DX.MAX_BYTES = 100
        try:
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "big.dxf")
                with open(p, "w") as f:
                    f.write(dxf(many))
                with self.assertRaises(DX.DxfError):
                    DX.read(p)
        finally:
            DX.MAX_BYTES = old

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


if __name__ == "__main__":
    unittest.main()
