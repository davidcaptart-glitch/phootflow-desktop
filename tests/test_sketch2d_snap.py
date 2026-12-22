"""sketch2d (2): intersecciones exactas e imanes."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sketch2d import geom as GE  # noqa: E402
from sketch2d import intersect as IX  # noqa: E402
from sketch2d import model as M  # noqa: E402
from sketch2d import snap as SN  # noqa: E402


def cv(sk, eid):
    return GE.curve(sk, M.get(sk, eid))


class IntersectTest(unittest.TestCase):
    def test_line_line(self):
        sk = M.new_sketch()
        a = cv(sk, M.add_line(sk, (0, 0), (10, 10)))
        b = cv(sk, M.add_line(sk, (0, 10), (10, 0)))
        h = IX.intersect(a, b)
        self.assertEqual(len(h), 1)
        self.assertEqual(h[0].p, (5.0, 5.0))
        c = cv(sk, M.add_line(sk, (20, 0), (30, 10)))
        self.assertEqual(IX.intersect(a, c), [])                    # paralelas
        d = cv(sk, M.add_line(sk, (12, 0), (12, 1)))
        self.assertEqual(IX.intersect(a, d), [])
        self.assertAlmostEqual(IX.intersect(a, d, bounded=False)[0].t1, 1.2)

    def test_line_circle_and_arc(self):
        sk = M.new_sketch()
        c = cv(sk, M.add_circle(sk, (0, 0), 5))
        ln = cv(sk, M.add_line(sk, (-10, 3), (10, 3)))
        pts = sorted(h.p for h in IX.intersect(ln, c))
        self.assertEqual(len(pts), 2)
        self.assertAlmostEqual(pts[0][0], -4, places=13)
        self.assertAlmostEqual(pts[1][0], 4, places=13)
        tangent = cv(sk, M.add_line(sk, (-10, 5), (10, 5)))
        self.assertEqual(len(IX.intersect(tangent, c)), 1)
        arc = cv(sk, M.add_arc_angles(sk, (0, 0), 5, 0, math.pi / 2))   # solo el cuadrante de arriba a la derecha
        hs = IX.intersect(ln, arc)
        self.assertEqual(len(hs), 1)
        self.assertAlmostEqual(hs[0].p[0], 4, places=13)
        self.assertEqual(len(IX.intersect(arc, ln)), 1)              # en el otro orden

    def test_arc_arc(self):
        sk = M.new_sketch()
        a = cv(sk, M.add_circle(sk, (0, 0), 5))
        b = cv(sk, M.add_circle(sk, (8, 0), 5))
        hs = IX.intersect(a, b)
        self.assertEqual(sorted((round(x, 12), round(y, 12)) for _, _, (x, y) in
                                [(h.t1, h.t2, h.p) for h in hs]), [(4.0, -3.0), (4.0, 3.0)])
        far = cv(sk, M.add_circle(sk, (30, 0), 5))
        self.assertEqual(IX.intersect(a, far), [])

    def test_numeric_ellipse_and_bspline(self):
        sk = M.new_sketch()
        el = cv(sk, M.add_ellipse(sk, (0, 0), (10, 0), 0.5))
        ln = cv(sk, M.add_line(sk, (-20, 2), (20, 2)))
        hs = IX.intersect(ln, el)
        self.assertEqual(len(hs), 2)
        x = 10 * math.sqrt(1 - (2 / 5) ** 2)
        self.assertAlmostEqual(abs(hs[0].p[0]), x, places=9)
        bs = cv(sk, M.add_bspline(sk, [(-12, -6), (-4, 12), (4, -12), (12, 6)]))
        hs = IX.intersect(bs, el)
        self.assertTrue(hs)
        for h in hs:
            self.assertLess(math.hypot(h.p[0] - bs.point(h.t1)[0], h.p[1] - bs.point(h.t1)[1]), 1e-9)
            self.assertLess(math.hypot(h.p[0] - el.point(h.t2)[0], h.p[1] - el.point(h.t2)[1]), 1e-9)

    def test_self_intersection(self):
        sk = M.new_sketch()
        loop = cv(sk, M.add_bspline(sk, [(0, 0), (20, 20), (20, -20), (0, 20)]))
        self.assertEqual(len(IX.self_intersect(loop)), 1)

    def test_far_from_origin_exact(self):
        sk = M.new_sketch()
        o = 100000.0
        a = cv(sk, M.add_circle(sk, (o, o), 5))
        b = cv(sk, M.add_circle(sk, (o + 8, o), 5))
        ys = sorted(h.p[1] - o for h in IX.intersect(a, b))
        self.assertAlmostEqual(ys[0], -3, delta=1e-9)
        self.assertAlmostEqual(ys[1], 3, delta=1e-9)


class SnapTest(unittest.TestCase):
    def setUp(self):
        sk = M.new_sketch()
        self.ln = M.add_line(sk, (0, 0), (10, 0))
        self.ln2 = M.add_line(sk, (5, -5), (5, 5))
        self.circ = M.add_circle(sk, (30, 0), 4)
        self.arc = M.add_arc_angles(sk, (60, 0), 10, 0, math.pi / 2)
        self.sk = sk

    def near(self, p, r=0.5, **kw):
        return SN.snap(self.sk, p, r, **kw)

    def test_basic_kinds(self):
        s = self.near((10.2, 0.1))
        self.assertEqual((s.kind, s.p), ("endpoint", (10.0, 0.0)))
        s = self.near((5.1, 0.2))
        self.assertEqual((s.kind, s.p), ("intersection", (5.0, 0.0)))
        s = self.near((5.1, 0.1), kinds=["midpoint"])
        self.assertEqual((s.kind, s.p), ("midpoint", (5.0, 0.0)))
        s = self.near((30.1, 0.1))
        self.assertEqual((s.kind, s.p), ("center", (30.0, 0.0)))
        s = self.near((34.2, 0.1))
        self.assertEqual(s.kind, "quadrant")
        self.assertAlmostEqual(s.p[0], 34, places=12)
        s = self.near((60 + 10 * math.cos(0.3) + 0.1, 10 * math.sin(0.3)), kinds=["nearest"])
        self.assertAlmostEqual(math.hypot(s.p[0] - 60, s.p[1]), 10, places=12)

    def test_arc_midpoint_and_quadrants(self):
        m = 60 + 10 * math.cos(math.pi / 4), 10 * math.sin(math.pi / 4)
        s = self.near((m[0] + 0.1, m[1]))
        self.assertEqual(s.kind, "midpoint")
        self.assertAlmostEqual(s.p[0], m[0], places=12)
        s = self.near((60, 10.2))
        self.assertIn(s.kind, ("endpoint", "quadrant"))
        self.assertIsNone(self.near((50, 0.1), kinds=["quadrant"]))   # 180° no está en el arco

    def test_tangent_from_point(self):
        q = (30, 10)
        s = SN.snap(self.sk, (33, 1.6), 1.0, ref=q, kinds=["tangent"])
        self.assertIsNotNone(s)
        c, r = (30, 0), 4
        v = (s.p[0] - c[0], s.p[1] - c[1])
        w = (s.p[0] - q[0], s.p[1] - q[1])
        self.assertAlmostEqual(math.hypot(*v), r, places=12)
        self.assertAlmostEqual(v[0] * w[0] + v[1] * w[1], 0, places=10)

    def test_tangent_to_ellipse(self):
        sk = M.new_sketch()
        M.add_ellipse(sk, (0, 0), (10, 0), 0.5)
        q = (0, 20)
        cs = SN.candidates(sk, (8, 3), 5, ref=q, kinds=["tangent"])
        self.assertTrue(cs)
        el = GE.curve(sk, sk["entities"][-1])
        t = cs[0].t
        d1 = el.tangent(t)
        w = (cs[0].p[0] - q[0], cs[0].p[1] - q[1])
        self.assertAlmostEqual((w[0] * d1[1] - w[1] * d1[0]) / math.hypot(*d1) / math.hypot(*w), 0, places=9)

    def test_perpendicular(self):
        s = SN.snap(self.sk, (7, 0.3), 0.5, ref=(7, 8), kinds=["perpendicular"])
        self.assertEqual(s.p, (7.0, 0.0))
        s = SN.snap(self.sk, (33, 3), 1.0, ref=(40, 7), kinds=["perpendicular"])
        d = (s.p[0] - 30, s.p[1])
        self.assertAlmostEqual(d[0] * 7 - d[1] * 10, 0, places=10)   # en la recta centro → ref

    def test_extension(self):
        s = self.near((14, 0.2), kinds=["extension"])
        self.assertEqual(s.p, (14.0, 0.0))
        self.assertAlmostEqual(s.t, 1.4)
        s = self.near((50.3, 1.5), r=1, kinds=["extension"])        # círculo del arco, pasado su final
        self.assertAlmostEqual(math.hypot(s.p[0] - 60, s.p[1]), 10, places=12)

    def test_exclude_and_far(self):
        self.assertIsNone(self.near((200, 200)))
        s = SN.snap(self.sk, (10.2, 0.1), 0.5, exclude=[self.ln])
        self.assertIsNone(s)


if __name__ == "__main__":
    unittest.main()
