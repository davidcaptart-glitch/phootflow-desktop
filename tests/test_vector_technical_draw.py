"""Dibujar en la capa técnica (D-216, pieza 3): el motor sin ventana."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_technical as VTE  # noqa: E402
import vector_technical_draw as TD  # noqa: E402
from sketch2d import geom as GE  # noqa: E402
from sketch2d import model as SM  # noqa: E402


class EvaluateTest(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(TD.evaluate("120/4"), 30)
        self.assertEqual(TD.evaluate("2*(30+5)"), 70)
        self.assertEqual(TD.evaluate("12,5"), 12.5)
        self.assertEqual(TD.evaluate("-3+1"), -2)
        self.assertEqual(TD.evaluate("6×2"), 12)

    def test_rejects_anything_else(self):
        for bad in ("", "abc", "__import__('os')", "2**1000000", "1/0", "1e999", "(1", "True"):
            self.assertIsNone(TD.evaluate(bad), bad)


class DraftTest(unittest.TestCase):
    def test_line_chain_and_typed(self):
        d = TD.Draft("tec_line")
        self.assertEqual(d.click((0, 0)), [])
        d.move((10, 1))
        for ch in "120/4":
            d.type_char(ch)
        d.next_field()
        d.type_char("9"), d.type_char("0")
        ents = d.click()                       # Intro: lo escrito manda (30 mm a 90°)
        self.assertEqual(len(ents), 1)
        a, b = ents[0]["a"], ents[0]["b"]
        self.assertAlmostEqual(b[0] - a[0], 0, places=12)
        self.assertAlmostEqual(b[1] - a[1], 30, places=12)
        self.assertEqual(d.pts, [tuple(b)])    # encadena
        d.move((30, 30))
        self.assertIn("mm", d.measure())
        self.assertEqual(d.click((30, 30))[0]["a"], b)

    def test_length_keeps_mouse_direction(self):
        d = TD.Draft("tec_line")
        d.click((0, 0))
        d.move((3, 4))
        for ch in "10":
            d.type_char(ch)
        e = d.click()[0]
        self.assertAlmostEqual(e["b"][0], 6), self.assertAlmostEqual(e["b"][1], 8)

    def test_circle_and_construction(self):
        d = TD.Draft("tec_circle", construction=True)
        d.click((5, 5))
        d.move((9, 5))
        d.type_char("2"), d.type_char("5")
        e = d.click()[0]
        self.assertEqual(e["type"], "circle")
        self.assertEqual(e["r"], 25)
        self.assertTrue(e["construction"])

    def test_arc_direction_follows_mouse(self):
        for sign, path in ((1, [(0, 10), (-10, 0)]), (-1, [(0, -10), (-10, 0)])):
            d = TD.Draft("tec_arc")
            d.click((0, 0))
            d.click((10, 0))
            for p in path:
                d.move(p)
            e = d.click((-10, 0.0))[0]
            self.assertAlmostEqual(abs(e["sweep"]), math.pi, places=9)
            self.assertEqual(math.copysign(1, e["sweep"]), sign)
            self.assertAlmostEqual(e["r"], 10)

    def test_arc_typed_angle(self):
        d = TD.Draft("tec_arc")
        d.click((0, 0))
        d.click((10, 0))
        d.move((7, 7))
        d.next_field()
        d.type_char("4"), d.type_char("5")
        e = d.click()[0]
        self.assertAlmostEqual(e["sweep"], math.pi / 4)

    def test_ellipse(self):
        d = TD.Draft("tec_ellipse")
        d.click((0, 0))
        d.click((20, 0))
        e = d.click((3, 8))[0]
        self.assertEqual(e["type"], "ellipse")
        self.assertAlmostEqual(math.hypot(*e["A"][:2]), 20)
        self.assertAlmostEqual(math.hypot(*e["A"][2:]), 8)

    def test_spline_passes_through_points(self):
        pts = [(0, 0), (10, 5), (20, -3), (35, 4), (40, 0)]
        d = TD.Draft("tec_spline")
        for p in pts:
            d.click(p)
        e = d.finish()[0]
        e["id"] = "s"
        sk = SM.new_sketch()
        from sketch2d import vector_bridge as VB
        VB.add_inline(sk, e)
        cv = GE.curve(sk, sk["entities"][-1])
        for p in pts:
            q = cv.point(cv.nearest(p)[0]) if hasattr(cv, "nearest") else None
            self.assertLess(math.dist(q, p), 1e-9)

    def test_point_typed(self):
        d = TD.Draft("tec_point")
        d.type_char("5"), d.next_field(), d.type_char("7")
        self.assertEqual(d.click()[0]["p"], [5.0, 7.0])

    def test_same_point_does_nothing(self):
        d = TD.Draft("tec_line")
        d.click((1, 1))
        self.assertEqual(d.click((1, 1)), [])


class AddTest(unittest.TestCase):
    def test_add_and_read_back_exact(self):
        doc = VM.new_document(400, 300)
        h = VH.History()
        with h.begin("capa") as tx:
            lid = VTE.new_layer(tx, doc)
        lay = VM.find(doc, lid)[0]
        ents = [{"type": "line", "a": [10, 10], "b": [130, 10]},
                {"type": "arc", "c": [50, 50], "r": 20, "a0": 0.3, "sweep": -2.0},
                {"type": "circle", "c": [70, 40], "r": 12.5, "construction": True},
                {"type": "point", "p": [3, 4]}]
        with h.begin("dibujar") as tx:
            ids = TD.add_entities(tx, doc, lay, ents)
        self.assertEqual(len(ids), 3)
        sk = TD.layer_sketch(doc, lay)
        lines = [e for e in sk["entities"] if e["type"] == "line"]
        self.assertEqual([SM.xy(sk, lines[0]["a"]), SM.xy(sk, lines[0]["b"])][1][0], 130)
        circ = next(e for e in sk["entities"] if e["type"] == "circle")
        self.assertAlmostEqual(circ["r"], 12.5, places=12)
        self.assertTrue(circ.get("construction"))
        arc = next(e for e in sk["entities"] if e["type"] == "arc")
        self.assertFalse(arc["ccw"])
        self.assertTrue(any(e["type"] == "point" and not SM.users(sk, e["id"]) for e in sk["entities"]))
        h.undo()
        self.assertEqual(VM.find(doc, lid)[0]["children"], [])

    def test_snap_names(self):
        sk = SM.new_sketch()
        SM.add_line(sk, (0, 0), (10, 0))
        p, name, s = TD.snap_at(sk, (10.2, 0.1), 1.0)
        self.assertEqual(name, "Extremo")
        self.assertEqual(tuple(p), (10.0, 0.0))
        p, name, s = TD.snap_at(sk, (50, 50), 1.0)
        self.assertEqual(name, "")


if __name__ == "__main__":
    unittest.main()
