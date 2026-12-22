"""sketch2d (1): documento de croquis y geometría exacta de cada entidad."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sketch2d import geom as GE  # noqa: E402
from sketch2d import model as M  # noqa: E402
from sketch2d import tol  # noqa: E402


class ModelTest(unittest.TestCase):
    def test_entities_and_shared_points(self):
        sk = M.new_sketch()
        a = M.add_point(sk, 0, 0)
        b = M.add_point(sk, 40, 0)
        ln = M.add_line(sk, a, b)
        c = M.add_circle(sk, a, 9.5)
        arc = M.add_arc_angles(sk, a, 20, 0, math.pi / 2)
        el = M.add_ellipse(sk, (100, 0), (30, 0), 0.5)
        bs = M.add_bspline(sk, [(0, 0), (10, 20), (30, 20), (40, 0)])
        self.assertEqual(M.problems(sk), [])
        self.assertEqual(sorted(M.users(sk, a)), sorted([ln, c, arc]))
        self.assertEqual(len({e["id"] for e in sk["entities"]}), len(sk["entities"]))
        self.assertEqual(M.get(sk, bs)["knots"], [0, 0, 0, 0, 1, 1, 1, 1])
        self.assertEqual(M.get(sk, el)["ratio"], 0.5)

    def test_rejects_bad_geometry(self):
        sk = M.new_sketch()
        with self.assertRaises(ValueError):
            M.add_line(sk, (0, 0), (0, 0))
        with self.assertRaises(ValueError):
            M.add_circle(sk, (0, 0), 0)
        with self.assertRaises(ValueError):
            M.add_arc(sk, (0, 0), (10, 0), (0, 11))
        with self.assertRaises(ValueError):
            M.add_ellipse(sk, (0, 0), (10, 0), 1.5)
        with self.assertRaises(ValueError):
            M.add_bspline(sk, [(0, 0), (1, 1)], degree=3)
        with self.assertRaises(ValueError):
            M.new_sketch("furlongs")

    def test_ids_never_reused(self):
        sk = M.new_sketch()
        p = M.add_point(sk, 0, 0)
        sk["entities"] = [e for e in sk["entities"] if e["id"] != p]
        self.assertNotEqual(M.add_point(sk, 1, 1), p)

    def test_constraints_and_dims_as_data(self):
        sk = M.new_sketch()
        c = M.add_circle(sk, (0, 0), 9.5)
        ln = M.add_line(sk, (-20, 9.5), (20, 9.5))
        k = M.add_constraint(sk, "tangent", [c, ln])
        k2 = M.add_constraint(sk, "radius", [c], {"expr": "talla / (2 * pi)"})
        d = M.add_dim(sk, "diameter", [c], at=(12, 8))
        self.assertEqual(sk["dims"][0]["id"], d)
        self.assertEqual(sk["dims"][0]["value"], 19.0)
        self.assertEqual([x["id"] for x in sk["constraints"]], [k, k2])
        self.assertFalse(sk["dims"][0]["driving"])
        M.add_dim(sk, "aligned", [ln])
        self.assertAlmostEqual(sk["dims"][-1]["value"], 40.0)
        sk["constraints"].append({"id": "c99", "type": "tangent", "of": ["nada"]})
        self.assertTrue(any("nada" in p for p in M.problems(sk)))
        with self.assertRaises(ValueError):
            M.add_constraint(sk, "magia", [c])

    def test_json_roundtrip_bit_exact_and_unknown_keys(self):
        sk = M.new_sketch()
        M.add_arc_angles(sk, (123456.789012345, -0.1), 1 / 3, 0.1, 2.0)
        M.add_bspline(sk, [(0.1, 0.2), (1 / 7, 3), (5, math.pi), (6, 0)], weights=[1, 0.7, 1.3, 1])
        sk["entities"][0]["future"] = {"x": 1}
        sk["extra"] = "se conserva"
        back = M.loads(M.dumps(sk))
        self.assertEqual(back["entities"], sk["entities"])
        self.assertEqual(back["extra"], "se conserva")
        self.assertEqual(back["next"], sk["next"])
        self.assertEqual(M.problems(back), [])

    def test_problems_reports_broken_refs(self):
        sk = M.new_sketch()
        M.add_line(sk, (0, 0), (1, 0))
        sk["entities"][-1]["b"] = "e99"
        sk["entities"].append({"id": "e50", "type": "spline3d"})
        msgs = " ".join(M.problems(sk))
        self.assertIn("«b»", msgs)
        self.assertIn("spline3d", msgs)


class GeomTest(unittest.TestCase):
    def sk(self):
        return M.new_sketch()

    def test_line(self):
        sk = self.sk()
        cv = GE.curve(sk, M.get(sk, M.add_line(sk, (1, 1), (4, 5))))
        self.assertEqual(cv.length(), 5.0)
        self.assertEqual(cv.point(0.5), (2.5, 3.0))
        t, q, d = cv.nearest((4, 1))
        self.assertAlmostEqual(d, 2.4, places=12)
        self.assertEqual(cv.bbox(), (1, 1, 4, 5))

    def test_arc_and_circle_exact(self):
        sk = self.sk()
        arc = GE.curve(sk, M.get(sk, M.add_arc_angles(sk, (10, 10), 5, math.radians(-30), math.radians(120))))
        self.assertAlmostEqual(arc.length(), 5 * math.radians(150), places=12)
        x0, y0, x1, y1 = arc.bbox()
        self.assertAlmostEqual(y1, 15, places=12)           # pasa por 90°
        self.assertAlmostEqual(x1, 15, places=12)           # y por 0°
        self.assertAlmostEqual(x0, 10 + 5 * math.cos(math.radians(120)), places=12)
        self.assertAlmostEqual(y0, 10 + 5 * math.sin(math.radians(-30)), places=12)
        cw = GE.curve(sk, M.get(sk, M.add_arc_angles(sk, (0, 0), 5, 0, math.pi / 2, ccw=False)))
        self.assertAlmostEqual(cw.length(), 5 * 1.5 * math.pi, places=12)
        self.assertAlmostEqual(cw.bbox()[1], -5, places=12)
        circ = GE.curve(sk, M.get(sk, M.add_circle(sk, (3, 4), 2)))
        self.assertAlmostEqual(circ.length(), 4 * math.pi, places=12)
        self.assertEqual(circ.nearest((3, 10))[2], 4.0)

    def test_ellipse(self):
        sk = self.sk()
        a, b = 30.0, 10.0
        el = GE.curve(sk, M.get(sk, M.add_ellipse(sk, (0, 0), (a, 0), b / a)))
        h = ((a - b) / (a + b)) ** 2   # Ramanujan II, error < 1e-10 relativo para esta excentricidad
        ram = math.pi * (a + b) * (1 + 3 * h / (10 + math.sqrt(4 - 3 * h)))
        self.assertAlmostEqual(el.length(), ram, delta=ram * 1e-7)
        rot = GE.curve(sk, M.get(sk, M.add_ellipse(sk, (0, 0), (a * math.cos(0.5), a * math.sin(0.5)), b / a)))
        x0, y0, x1, y1 = rot.bbox()
        hx = math.sqrt((a * math.cos(0.5)) ** 2 + (b * math.sin(0.5)) ** 2)
        self.assertAlmostEqual(x1, hx, places=10)
        self.assertAlmostEqual(-x0, hx, places=10)
        t, q, d = el.nearest((0, 25))
        self.assertAlmostEqual(d, 15, places=8)

    def test_bspline_matches_bezier(self):
        """Una B-spline cúbica sujeta de 4 polos es la Bézier de esos polos."""
        sk = self.sk()
        P = [(0, 0), (10, 20), (30, 20), (40, 0)]
        bs = GE.curve(sk, M.get(sk, M.add_bspline(sk, P)))
        for t in (0, 0.2, 0.5, 0.77, 1):
            mt = 1 - t
            bx = mt ** 3 * P[0][0] + 3 * mt * mt * t * P[1][0] + 3 * mt * t * t * P[2][0] + t ** 3 * P[3][0]
            by = mt ** 3 * P[0][1] + 3 * mt * mt * t * P[1][1] + 3 * mt * t * t * P[2][1] + t ** 3 * P[3][1]
            px, py = bs.point(t)
            self.assertAlmostEqual(px, bx, places=12)
            self.assertAlmostEqual(py, by, places=12)
            dx = 3 * (mt * mt * (P[1][0] - P[0][0]) + 2 * mt * t * (P[2][0] - P[1][0]) + t * t * (P[3][0] - P[2][0]))
            self.assertAlmostEqual(bs.tangent(t)[0], dx, places=10)
        self.assertAlmostEqual(bs.bbox()[3], 15, places=9)    # máximo de la Bézier: 0,75·20

    def test_rational_bspline_is_exact_arc(self):
        """Cuarto de círculo como NURBS cuadrática con peso √2/2: cada punto a radio 1."""
        sk = self.sk()
        w = math.sqrt(2) / 2
        bs = GE.curve(sk, M.get(sk, M.add_bspline(sk, [(1, 0), (1, 1), (0, 1)], degree=2, weights=[1, w, 1])))
        for i in range(11):
            x, y = bs.point(i / 10)
            self.assertAlmostEqual(math.hypot(x, y), 1.0, places=14)
        self.assertAlmostEqual(bs.length(), math.pi / 2, places=11)

    def test_far_from_origin(self):
        """A 100 m del origen la geometría sigue exacta a la micra."""
        sk = self.sk()
        cx, cy = 100000.0, -100000.0
        arc = GE.curve(sk, M.get(sk, M.add_arc_angles(sk, (cx, cy), 7.25, 0.3, 2.9)))
        self.assertAlmostEqual(arc.length(), 7.25 * 2.6, delta=1e-9)
        t, q, d = arc.nearest((cx + 20 * math.cos(1.0), cy + 20 * math.sin(1.0)))
        self.assertAlmostEqual(d, 20 - 7.25, delta=1e-9)

    def test_sketch_bbox_and_measure(self):
        sk = self.sk()
        M.add_circle(sk, (0, 0), 10)
        M.add_line(sk, (-5, -20), (30, 5), construction=True)
        self.assertEqual(GE.bbox(sk), (-10, -10, 10, 10))
        self.assertEqual(GE.bbox(sk, include_construction=True), (-10, -20, 30, 10))
        self.assertEqual(tol.UNITS["mm"], 1.0)


if __name__ == "__main__":
    unittest.main()
