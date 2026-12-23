"""El croquis en 3D de la pieza soldada (D-292): relaciones, cotas que mandan, lo que falta y lo que choca. Sin Qt ni motor."""
import copy
import math
import unittest

from forms import weld as W
from forms import weld_sketch as WS
from tests.test_forms_weld import table


class Croquis(unittest.TestCase):
    def two(self):
        w = W.new_weld()
        a, b = W.add_line(w, (0, 0, 0), (100, 0, 0)), W.add_line(w, (100, 0, 0), (150, 80, 10))
        WS.infer(w)
        return w, a, b

    def test_a_dimension_rules_the_frame(self):
        _d, w, _m = table()
        before = W.xyz(w)
        self.assertEqual(WS.infer(w), 12)                                          # 11 líneas por su eje y un punto fijo
        self.assertEqual(W.xyz(w), before)
        line = w["lines"][0]["id"]
        WS.add(w, "length", [line], 1500, start=WS.stretch(w, line, 1500))
        long, turned = WS.moved(w, before, W.xyz(w))
        self.assertEqual((len(long), turned), (3, []))
        s = W.solve(w)
        self.assertEqual(s["errors"], {})
        self.assertEqual({r["name"]: r["length"] for r in W.cutlist(w, s)["rows"]}["Travesaño largo"], 1420)

    def test_what_clashes_is_said_and_nothing_moves(self):
        _d, w, _m = table()
        WS.infer(w)
        a, b = w["lines"][0]["id"], w["lines"][2]["id"]
        first = WS.add(w, "length", [a], 1200)
        was = copy.deepcopy(w)
        with self.assertRaises(WS.Clash) as e:
            WS.add(w, "length", [b], 1400)
        self.assertIn(first, e.exception.rules)
        with self.assertRaisesRegex(ValueError, "no hace falta"):
            WS.add(w, "parallel", [a, b])
        self.assertEqual(w, was)

    def test_relations(self):
        w, a, b = self.two()
        WS.add(w, "angle", [a, b], 120)
        self.assertAlmostEqual(WS.angle(w, a, b, W.xyz(w)), 120, 6)
        WS.add(w, "equal", [a, b])
        p = W.xyz(w)
        n = [math.dist(p[x["a"]], p[x["b"]]) for x in w["lines"]]
        self.assertAlmostEqual(*n, 6)
        self.assertGreater(WS.solved(w)[1].dof, 0)
        self.assertNotIn(w["lines"][0]["a"], WS.solved(w)[1].free)
        w, a, b = self.two()
        WS.add(w, "perpendicular", [a, b])
        self.assertAlmostEqual(WS.angle(w, a, b, W.xyz(w)), 90, 6)

    def test_a_parameter_moves_it_and_a_bad_one_does_not(self):
        w, a, _b = self.two()
        WS.add(w, "length", [a], {"expr": "ancho"}, {"ancho": 100})
        n = w["lines"][0]["b"]
        self.assertEqual(W.xyz(w, {"ancho": 250})[n], (250, 0, 0))
        self.assertEqual(W.xyz(w, {"ancho": -1})[n], (100, 0, 0))
        self.assertEqual(len(W.solve(w, {"ancho": -1})["errors"]), 1)

    def test_split_remove_and_merge_keep_it_sound(self):
        _d, w, m = table()
        WS.infer(w)
        line = W.find(w, m["long"])["line"]
        WS.add(w, "length", [line], 1200)
        W.split(w, m["long"], 500)
        self.assertEqual([r["type"] for r in w["rules"] if r["type"] in WS.DIMS], ["distance"])
        self.assertTrue(WS.solved(w)[1].ok)
        W.remove(w, line)
        self.assertFalse(any(line in r["of"] for r in w["rules"]))
        W.clean(copy.deepcopy(w))
        w, _a, b = self.two()
        c = W.add_line(w, (0, 50, 0), (150, 90, 10))
        WS.merge(w, W.find(w, b)["b"], W.find(w, c)["b"])
        self.assertEqual(len(w["points"]), 4)

    def test_damaged(self):
        w, a, _b = self.two()
        w["rules"].append({"id": "r99", "type": "length", "of": ["l77"], "value": 3})
        with self.assertRaisesRegex(ValueError, "dañada"):
            W.clean(w)


if __name__ == "__main__":
    unittest.main()
