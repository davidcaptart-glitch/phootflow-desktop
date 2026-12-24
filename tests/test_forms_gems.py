"""FORMS: engastar gemas en una cara. Con el motor de verdad: una sola pieza, sin metal donde va la gema."""
import math
import unittest

from forms import doc as D
from forms import engine as E
from forms import gems as GM
from forms import store as ST  # noqa: F401
from tests import forms_parts as P


class Numbers(unittest.TestCase):
    def test_sizes_and_limits(self):
        f = {"face": {}, "start": [0, 0, 0], "d": [1, 0, 0], "count": 3, "w": 1.4, "w2": "a", "gap": 0.13}
        r = GM.resolve(f, {"a": 1.2})
        self.assertEqual([round(x, 3) for x in r["sizes"]], [1.4, 1.3, 1.2])
        for bad in ({"count": 0}, {"count": 2.5}, {"w": 0.1}, {"gap": -1}, {"hold": "pegamento"}, {"start": [0, 0]}, {"stone": {"table": 3}}):
            with self.assertRaises(ValueError):
                GM.resolve({**f, "w2": 1.0, **bad}, {})

    def test_the_ones_it_already_had(self):
        got = GM.standing({"gems": [{"id": "g1", "w": "p", "z": 10, "turn": 90}, {"id": "mal"}]}, {"p": 2})
        self.assertEqual(len(got), 1)
        self.assertLess(math.dist(got[0]["o"], (10, 0, 0)), 1e-9)


@unittest.skipUnless(P.HAS, P.WHY)
class Real(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def bar(self, h=3.0):
        part = D.new_part()
        sk, _p, _l = P.rect_sketch(-10, -3, 20, 6, "20", "6")
        D.add(part, "extrude", sketch=D.add(part, "sketch", plane="XY", sketch=sk), op="new", distance=h)
        return part

    def go(self, part, **kw):
        r = P.call(self.e, part)
        top = max((f for f in r["topology"]["faces"] if f["kind"] == "plane"), key=lambda f: f["center"][2])
        D.add(part, "gems", face=top["ref"], **{"start": [-4, 0, top["center"][2]], "d": [1, 0, 0], "w": 2.0, "gap": 0.2, "count": 3, **kw})
        return P.call(self.e, part)

    def test_each_setting_is_one_solid(self):
        for hold in GM.HOLDS:
            for make in (None, {"polish": 0.05, "extra": 0.3, "seat": "cut"}, {"polish": 0.05, "extra": 0.3, "seat": "leave"}):
                r = self.go(self.bar(), hold=hold, make=make)
                self.assertEqual(r["failed"], [], (hold, make))
                self.assertEqual((r["body"]["solids"], r["body"]["valid"]), (1, True), (hold, make))
                g = r["gems"]["f3"]
                self.assertEqual([round(x["o"][0], 4) for x in g["at"]], [-4, -1.8, 0.4])
                self.assertAlmostEqual(g["under"], 3 + GM.shape(hold, 2.0, GM.ROUND)["low"], 3)

    def test_it_says_how_many_and_how_big(self):
        r = self.go(self.bar(), count=9)
        self.assertIn("caben 7", r["failed"][0]["message"])
        r = self.go(self.bar(1.0), w=2.4, w2=2.4)
        big = r["failed"][0]["message"]
        self.assertIn("caben hasta de", big)
        fits = float(big.split("hasta de ")[1].split(" ")[0].replace(",", "."))
        self.assertEqual(self.go(self.bar(1.0), w=fits, w2=fits)["failed"], [])
        self.assertNotEqual(self.go(self.bar(1.0), w=fits + 0.03, w2=fits + 0.03)["failed"], [])

    def test_the_other_side_and_the_neighbours(self):
        part = self.bar()
        r = self.go(part, count=2, both=True)
        self.assertEqual((r["failed"], len(r["gems"]["f3"]["at"])), ([], 4))
        r = self.go(part, start=[-4.5, 1.9, 3], count=1)
        self.assertIn("pisa a otra", r["failed"][0]["message"])
        part = {**self.bar(), "gems": [{"id": "x", "w": 3, "z": 3, "turn": 0}]}
        self.assertIn("pisa a otra", self.go(part)["failed"][0]["message"])


if __name__ == "__main__":
    unittest.main()
