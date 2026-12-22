"""FORMS: dibujar en el suelo y en las caras, y las operaciones que nacen de un gesto (sin ventana)."""
import math
import unittest

from forms import doc as D
from forms import engine as E
from forms import gestures as G
from forms import session as SS
from tests import forms_parts as P

MESH = {"deflection": 0.05, "angle": 10.0}


class SinMotor(unittest.TestCase):
    def test_arc_by_three_points(self):
        o, r, ccw = G.arc_by((1, 0), (-1, 0), (0, 1))
        self.assertAlmostEqual(math.hypot(*o), 0)
        self.assertAlmostEqual(r, 1)
        self.assertTrue(ccw)
        self.assertFalse(G.arc_by((1, 0), (-1, 0), (0, -1))[2])
        self.assertIsNone(G.arc_by((0, 0), (10, 0), (5, 0)))

    def test_polygon_follows_its_radius(self):
        p = D.new_part()
        f = D.get(p, G.draw_polygon(p, "XY", (5, 5), (15, 5), 6))
        self.assertEqual(D.plan(p)["steps"][0].get("error"), None)
        f["sketch"]["dims"][0]["value"] = 20
        s = D.plan(p)["steps"][0]
        self.assertIsNone(s.get("error"))
        self.assertAlmostEqual(s["regions"][0]["area"], 1.5 * math.sqrt(3) * 400, places=4)

    def test_what_makes_no_sense_is_said(self):
        p = D.new_part()
        for fn in (lambda: G.draw_polygon(p, "XY", (0, 0), (1, 0), 2), lambda: G.draw_path(p, "XY", [(0, 0)], [], False),
                   lambda: G.drill(p, "XY", (0, 0), 5), lambda: G.groove(p, "XY", (0, 0), (5, 0), 3),
                   lambda: G.round_edges(p, [], 2)):
            self.assertRaises(G.GestureError, fn)
        self.assertEqual(p["features"], [])


@unittest.skipUnless(P.HAS, P.WHY)
class ConMotor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        self.s = SS.Session(self.e, D.new_form("Pieza"), MESH)

    def do(self, fn, body=True):
        r = self.s.change("x", fn)
        self.assertEqual(r["failed"], [])
        if body:
            self.assertTrue(r["body"]["valid"])
            return r["body"]["volume"]

    def top(self):
        return max((f for f in self.s.shown["topology"]["faces"] if f["kind"] == "plane" and f["frame"]["n"][2] > 0.9),
                   key=lambda f: f["center"][2])

    def test_from_nothing_to_a_part(self):
        ids = []
        self.do(lambda p: ids.append(G.draw_rect(p, "XY", (0, 0), (60, 40))), body=False)
        self.assertIn(ids[0], self.s.result["frames"])                          # se ve aunque no haya sólido
        self.assertAlmostEqual(self.do(lambda p: G.pull(p, ids[0], 10)), 24000)
        v = self.do(lambda p: G.drill(p, self.top(), (10, 10), 6))
        self.assertAlmostEqual(v, 24000 - 90 * math.pi, places=4)
        v2 = self.do(lambda p: G.groove(p, self.top(), (25, 20), (45, 20), 8, 4))
        self.assertAlmostEqual(v - v2, 4 * (20 * 8 + 16 * math.pi), places=4)
        side = [e for e in self.s.shown["topology"]["edges"] if e["kind"] == "line" and abs(e["length"] - 10) < 1e-6]
        self.assertEqual(len(side), 4)
        v3 = self.do(lambda p: G.round_edges(p, side[:1], 5))
        self.assertAlmostEqual(v2 - v3, 10 * (25 - 25 * math.pi / 4), places=4)
        self.assertLess(self.do(lambda p: G.bevel(p, side[1:2], 3)), v3)

    def test_path_with_an_arc(self):
        ids = []
        pts = [(0, 0), (40, 0), (40, 20), (0, 20)]
        self.do(lambda p: ids.append(G.draw_path(p, "XY", pts, [None, (50, 10), None, None], True)), body=False)
        self.assertAlmostEqual(self.do(lambda p: G.pull(p, ids[0], 5)), 5 * (800 + 50 * math.pi), places=4)

    def test_one_contour_of_several(self):
        ids = []
        self.do(lambda p: ids.append(G.draw_rect(p, "XY", (0, 0), (20, 20))), body=False)
        self.do(lambda p: G.pull(p, ids[0], 5))

        def two(p):
            ids.append(G.draw_circle(p, self.top(), (5, 5), 2))
        self.do(two)
        ring = D.sketch_step(D.get(self.s.part, ids[1]), {})
        pick = [e["id"] for e in ring["loops"][ring["regions"][0]["outer"]]]
        self.assertAlmostEqual(self.do(lambda p: G.pull(p, ids[1], -3, pick)), 2000 - 12 * math.pi, places=4)

    def test_spin_and_hollow(self):
        ids = []
        self.do(lambda p: ids.append(G.draw_rect(p, "XZ", (10, 0), (20, 30))), body=False)
        self.assertAlmostEqual(self.do(lambda p: G.spin(p, ids[0], "Y")), math.pi * 300 * 30, places=3)
        self.s = SS.Session(self.e, D.new_form("Caja", P.plate()[0]), MESH)
        self.s.rebuild()
        self.assertLess(self.do(lambda p: G.hollow(p, [self.top()], 1.5)), 60 * 40 * 8 / 2)


if __name__ == "__main__":
    unittest.main()
