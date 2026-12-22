"""sketch2d (3): recortar, alargar, empalmar y partir exactos."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sketch2d import edit as ED  # noqa: E402
from sketch2d import geom as GE  # noqa: E402
from sketch2d import model as M  # noqa: E402


def ends(sk, eid):
    return GE.curve(sk, M.get(sk, eid)).ends()


def close(a, b, eps=1e-12):
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= eps


class TrimTest(unittest.TestCase):
    def test_trim_middle_of_line(self):
        sk = M.new_sketch()
        h = M.add_line(sk, (0, 0), (30, 0))
        M.add_line(sk, (10, -5), (10, 5))
        M.add_line(sk, (20, -5), (20, 5))
        c = M.add_constraint(sk, "horizontal", [h])
        before = M.dumps(sk)
        out, rep = ED.trim(sk, h, (15, 0.1))
        self.assertEqual(M.dumps(sk), before)                        # el de entrada no cambia
        self.assertEqual(M.problems(out), [])
        self.assertEqual(rep["changed"], [h])
        new = rep["added"][0]
        self.assertEqual(M.get(out, new)["from"], h)
        self.assertTrue(close(ends(out, h)[1], (10, 0)))
        self.assertTrue(close(ends(out, new)[0], (20, 0)))
        self.assertIn(c, [x["id"] for x in out["constraints"]])      # sigue: el primer trozo conserva el id

    def test_trim_end_and_whole(self):
        sk = M.new_sketch()
        h = M.add_line(sk, (0, 0), (30, 0))
        M.add_line(sk, (10, -5), (10, 5))
        out, rep = ED.trim(sk, h, (25, 0))
        self.assertTrue(close(ends(out, h)[1], (10, 0)))
        lone = M.add_line(sk, (0, 50), (5, 50))
        M.add_dim(sk, "aligned", [lone])
        out, rep = ED.trim(sk, lone, (2, 50))
        self.assertIn(lone, rep["removed"])
        self.assertEqual(len(rep["dropped"]), 1)
        self.assertEqual(len(rep["removed"]), 3)                     # la línea y sus dos puntos

    def test_trim_circle_and_arc(self):
        sk = M.new_sketch()
        c = M.add_circle(sk, (0, 0), 10)
        M.add_line(sk, (-20, 0), (20, 0))
        out, rep = ED.trim(sk, c, (0, 10.2))                         # quita la mitad de arriba
        arc = M.get(out, c)
        self.assertEqual(arc["type"], "arc")
        cv = GE.curve(out, arc)
        self.assertAlmostEqual(cv.length(), 10 * math.pi, places=12)
        self.assertLess(cv.point(0.5)[1], 0)
        lone = M.add_circle(sk, (100, 0), 5)
        with self.assertRaises(ED.EditError):
            ED.trim(sk, lone, (105, 0))

    def test_trim_ellipse_and_bspline_exact(self):
        sk = M.new_sketch()
        bs = M.add_bspline(sk, [(-30, -20), (-10, 30), (10, -30), (30, 20)])
        M.add_line(sk, (-40, 0), (40, 0))
        old_bs = GE.curve(sk, M.get(sk, bs))
        out, rep = ED.trim(sk, bs, old_bs.point(0.5))
        self.assertEqual(M.problems(out), [])
        for eid in [bs] + [a for a in rep["added"] if M.get(out, a)["type"] == "bspline"]:
            cv = GE.curve(out, M.get(out, eid))
            for i in range(11):
                q = cv.point(cv.t0 + (cv.t1 - cv.t0) * i / 10)
                self.assertLess(old_bs.nearest(q)[2], 1e-9)
        sk2 = M.new_sketch()
        el = M.add_ellipse(sk2, (0, 0), (20, 0), 0.5)
        M.add_line(sk2, (-40, 0), (40, 0))
        out, rep = ED.trim(sk2, el, (0, 10.1))
        e = M.get(out, el)
        self.assertAlmostEqual((e["t1"] - e["t0"]) % (2 * math.pi), math.pi, places=9)


class SplitTest(unittest.TestCase):
    def test_split_bspline_keeps_shape(self):
        sk = M.new_sketch()
        bs = M.add_bspline(sk, [(0, 0), (10, 20), (30, 20), (40, 0), (50, 10)], weights=[1, 2, 1, 0.5, 1])
        old = GE.curve(sk, M.get(sk, bs))
        out, rep = ED.split(sk, bs, [0.3, 0.6])
        self.assertEqual(len(rep["added"]), 2)
        pieces = [GE.curve(out, M.get(out, i)) for i in [bs] + rep["added"]]
        self.assertAlmostEqual(sum(p.length() for p in pieces), old.length(), places=9)
        self.assertTrue(close(pieces[0].ends()[1], pieces[1].ends()[0], 1e-12))


class ExtendTest(unittest.TestCase):
    def test_extend_line_both_ways(self):
        sk = M.new_sketch()
        ln = M.add_line(sk, (0, 0), (5, 0))
        M.add_line(sk, (12, -5), (12, 5))
        M.add_line(sk, (-7, -5), (-7, 5))
        M.add_line(sk, (20, -5), (20, 5))
        out, rep = ED.extend(sk, ln, (4.9, 0))
        self.assertTrue(close(ends(out, ln)[1], (12, 0)))
        out, rep = ED.extend(out, ln, (0.1, 0))
        self.assertTrue(close(ends(out, ln)[0], (-7, 0)))

    def test_extend_arc_to_line(self):
        sk = M.new_sketch()
        arc = M.add_arc_angles(sk, (0, 0), 10, 0, math.pi / 4)
        M.add_line(sk, (-20, 0.0001), (0, 20))                       # la recta y = x + 0,0001 … corta a 135°±
        M.add_line(sk, (-5, 5), (-5, 15))
        out, rep = ED.extend(sk, arc, ends(sk, arc)[1])
        e = ends(out, arc)[1]
        self.assertAlmostEqual(math.hypot(*e), 10, places=12)
        self.assertAlmostEqual(e[0], -5, places=12)

    def test_nothing_to_reach(self):
        sk = M.new_sketch()
        ln = M.add_line(sk, (0, 0), (5, 0))
        with self.assertRaises(ED.EditError):
            ED.extend(sk, ln, (5, 0))

    def test_shared_endpoint_not_dragged(self):
        sk = M.new_sketch()
        p = M.add_point(sk, 5, 0)
        ln = M.add_line(sk, (0, 0), p)
        other = M.add_line(sk, p, (5, 9))
        M.add_line(sk, (12, -5), (12, 5))
        out, _ = ED.extend(sk, ln, (5, 0))
        self.assertTrue(close(ends(out, other)[0], (5, 0)))
        self.assertTrue(close(ends(out, ln)[1], (12, 0)))


class FilletTest(unittest.TestCase):
    def check_tangent(self, sk, arc_id, eid, T):
        arc = GE.curve(sk, M.get(sk, arc_id))
        cv = GE.curve(sk, M.get(sk, eid))
        t = cv.nearest(T)[0]
        d1 = cv.tangent(t)
        ta = arc.nearest(T)[0]
        d2 = arc.tangent(ta)
        cross = (d1[0] * d2[1] - d1[1] * d2[0]) / math.hypot(*d1) / math.hypot(*d2)
        self.assertAlmostEqual(cross, 0, places=10)

    def test_line_line_corner(self):
        sk = M.new_sketch()
        corner = M.add_point(sk, 0, 0)
        a = M.add_line(sk, (20, 0), corner)
        b = M.add_line(sk, corner, (0, 20))
        out, rep = ED.fillet(sk, a, b, 5, (15, 0), (0, 15))
        self.assertEqual(M.problems(out), [])
        arc = [i for i in rep["added"] if M.get(out, i)["type"] == "arc"][0]
        c = GE.curve(out, M.get(out, arc))
        self.assertTrue(close(c.c, (5, 5)))
        self.assertAlmostEqual(c.length(), 5 * math.pi / 2, places=12)
        self.assertTrue(close(ends(out, a)[1], (5, 0)))
        self.assertTrue(close(ends(out, b)[0], (0, 5)))
        used = {e[k] for e in out["entities"] for k in M.POINT_REFS.get(e["type"], ())}
        self.assertTrue(all(e["id"] in used for e in out["entities"] if e["type"] == "point"))   # sin puntos sueltos
        self.assertTrue(corner in rep["removed"] or corner in used)
        A = M.get(out, arc)
        self.assertEqual({A["s"], A["e"]}, {M.get(out, a)["b"], M.get(out, b)["a"]})   # puntos compartidos
        self.check_tangent(out, arc, a, (5, 0))

    def test_line_line_crossing_picks_quadrant(self):
        sk = M.new_sketch()
        a = M.add_line(sk, (-20, 0), (20, 0))
        b = M.add_line(sk, (0, -20), (0, 20))
        out, rep = ED.fillet(sk, a, b, 3, (-10, 0), (0, -10))
        arc = [i for i in rep["added"] if M.get(out, i)["type"] == "arc"][0]
        self.assertTrue(close(GE.curve(out, M.get(out, arc)).c, (-3, -3)))
        self.assertTrue(close(ends(out, a)[1], (-3, 0)))

    def test_line_arc_and_arc_arc(self):
        sk = M.new_sketch()
        ln = M.add_line(sk, (-30, 0), (30, 0))
        circ = M.add_circle(sk, (0, 12), 8)
        out, rep = ED.fillet(sk, ln, circ, 2, (-20, 0), (-8, 12))
        arc = [i for i in rep["added"] if M.get(out, i)["type"] == "arc"][0]
        fc = GE.curve(out, M.get(out, arc))
        self.assertAlmostEqual(fc.c[1], 2, places=12)
        self.assertAlmostEqual(math.hypot(fc.c[0], fc.c[1] - 12), 10, places=12)
        self.assertEqual(M.get(out, circ)["type"], "circle")          # el círculo no se recorta
        self.check_tangent(out, arc, ln, fc.point(0) if abs(fc.point(0)[1]) < 1e-9 else fc.point(1))
        sk = M.new_sketch()
        a1 = M.add_arc_angles(sk, (0, 0), 10, 0, math.pi)
        a2 = M.add_arc_angles(sk, (15, 0), 10, math.pi / 2, math.pi * 1.5)
        out, rep = ED.fillet(sk, a1, a2, 2, (-10, 0.1), (15, -10))
        self.assertEqual(M.problems(out), [])

    def test_errors(self):
        sk = M.new_sketch()
        a = M.add_line(sk, (0, 0), (10, 0))
        b = M.add_line(sk, (0, 5), (10, 5))
        with self.assertRaises(ED.EditError):
            ED.fillet(sk, a, b, 1, (5, 0), (5, 5))                    # paralelas a 5: no cabe r = 1
        el = M.add_ellipse(sk, (0, 0), (5, 0), 0.5)
        with self.assertRaises(ED.EditError):
            ED.fillet(sk, a, el, 1, (5, 0), (5, 0))

    def test_far_from_origin(self):
        sk = M.new_sketch()
        o = 100000.0
        corner = M.add_point(sk, o, o)
        a = M.add_line(sk, (o + 20, o), corner)
        b = M.add_line(sk, corner, (o + 20 * math.cos(1.1), o + 20 * math.sin(1.1)))
        out, rep = ED.fillet(sk, a, b, 4, (o + 15, o), (o + 15 * math.cos(1.1), o + 15 * math.sin(1.1)))
        arc = [i for i in rep["added"] if M.get(out, i)["type"] == "arc"][0]
        fc = GE.curve(out, M.get(out, arc))
        self.assertAlmostEqual(fc.c[1] - o, 4, delta=1e-9)
        self.assertAlmostEqual(fc.r, 4, delta=1e-9)


if __name__ == "__main__":
    unittest.main()
