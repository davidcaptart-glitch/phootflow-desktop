"""Joyería: el anillo como receta de FORMS y sus avisos. Con el motor de sólidos, el anillo de verdad."""
import copy
import math
import os
import unittest

import numpy as np

from forms import doc as D
from forms import engine as E
from forms import export as X
from jewelry import checks as C
from jewelry import metals as ME
from jewelry import rings as R
from jewelry import stones as ST
from tests import forms_parts as P

SOL = {"size": 54, "stone": {"w": 6.5}}
BEZ = {**SOL, "setting": {"type": "bezel"}}


class Receta(unittest.TestCase):
    def test_every_choice_gives_a_recipe_forms_understands(self):
        for ring in ({"size": 54}, SOL, BEZ, {**SOL, "setting": {"type": "prongs", "count": 4}}):
            for b in R.BANDS:
                d = D.clean(R.document({**ring, "band": {"type": b}}))
                self.assertEqual([s["error"] for s in D.plan(D.first(d))["steps"] if "error" in s], [])

    def test_input_is_not_touched_and_defaults_are_said(self):
        a = copy.deepcopy(SOL)
        r = R.clean(a)
        self.assertEqual(a, SOL)
        self.assertEqual(r["setting"]["prong"], 0.9)
        self.assertEqual(R.clean(r), r)
        self.assertEqual((R.prong_for(2.5), R.prong_for(8)), (0.7, 1.0))
        self.assertEqual(R.title(SOL), "Solitario · talla 14")

    def test_what_cannot_be(self):
        for bad in ({"size": 20}, {"metal": "tin"}, {"band": {"type": "x"}}, {"band": {"thick": 0.1}}, {"band": {"width": "2"}}, {"setting": {"type": "bezel"}},
                    {**SOL, "setting": {"type": "none"}}, {**SOL, "setting": {"type": "prongs", "count": 5}}, {"stone": {"w": 14}},
                    {"stone": {"w": 5, "cut": "emerald"}}, {"stone": {"w": 5, "cut": "oval"}, "setting": {"type": "prongs", "count": 8}}, {"stone": {"w": 1}, "setting": {"type": "prongs", "count": 8}}, {"stone": {"w": 1}, "setting": {"type": "bezel"}},
                    {**SOL, "setting": {"type": "prongs", "tilt": float("nan")}}):
            with self.assertRaises(ValueError, msg=bad):
                R.clean(bad)


class Avisos(unittest.TestCase):
    LIM = {"gap": 0.4, "band": 1.2, "prong": 0.8, "seat": 0.5, "air": 0.4, "cover": 0.33, "wall": 0.45}

    def codes(self, ring, limits=None):
        return {i.code: i.level for i in C.ring(ring, limits)}

    def test_without_the_workshop_nothing_is_assumed(self):
        self.assertEqual(self.codes(SOL), dict.fromkeys(("band", "air", "prong", "seat", "cover", "gap"), C.MISSING))
        self.assertEqual(self.codes(BEZ), dict.fromkeys(("band", "air", "wall"), C.MISSING))
        self.assertEqual(self.codes({"size": 54}), {"band": C.MISSING})

    def test_each_warning_with_its_fault_and_not_without_it(self):
        self.assertEqual(self.codes(SOL, self.LIM), {})
        self.assertEqual(self.codes(BEZ, self.LIM), {})
        for code, ring in (("band", {**SOL, "band": {"thick": 1.1}}), ("prong", {**SOL, "setting": {"type": "prongs", "prong": 0.7}}),
                           ("seat", {**SOL, "setting": {"type": "prongs", "cut": 0.55}}), ("cover", {**SOL, "setting": {"type": "prongs", "cover": 0.2, "prong": 0.8, "cut": 0.1}}),
                           ("wall", {**BEZ, "setting": {"type": "bezel", "wall": 0.4}}), ("air", {**BEZ, "stone": {"w": 8}, "setting": {"type": "bezel", "air": 0.2}})):
            self.assertEqual(self.codes(ring, self.LIM), {code: C.ASK}, code)

    def test_a_limit_says_whose_it_is(self):
        i = C.ring({"size": 54, "band": {"thick": 1.1}}, {"band": {"value": 1.2, "source": "Mi taller"}})[0]
        self.assertEqual((i.source, i.limit, i.value), ("Mi taller", 1.2, 1.1))
        self.assertIn("1,10 mm", i.text)
        for bad in ({"band": -1}, {"seat": 25}, {"band": "1"}, {"otra": 1}):
            with self.assertRaises(ValueError):
                C.ring(SOL, bad)

    def test_stone_on_the_finger_is_red(self):
        got = C.ring({**SOL, "setting": {"type": "prongs", "air": 0}}, self.LIM)
        self.assertEqual((got[0].code, got[0].level), ("culet", C.STOP))

    def test_cover_is_what_was_asked_when_it_fits(self):
        self.assertAlmostEqual(C.cover(SOL), 0.4, places=6)

    def test_solid(self):
        ok = {"failed": [], "body": {"volume": 1.0, "valid": True, "solids": 1}, "bodies": [{}]}
        self.assertEqual(C.solid(ok), [])
        self.assertEqual([i.code for i in C.solid({**ok, "body": {**ok["body"], "solids": 2, "valid": False}})], ["invalid", "loose"])
        self.assertEqual([i.code for i in C.solid({"failed": [{"feature": "f1", "message": "x"}], "body": None})], ["engine", "empty"])


@unittest.skipUnless(P.HAS, P.WHY)
class Solido(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def make(self, ring, part=None, **kw):
        r = self.e.call("rebuild", {**D.plan(part or R.build(ring)), "topology": False, **kw})
        self.assertEqual(C.solid(r), [], ring)
        return r

    def points(self, ring):
        r = self.make(ring, mesh={"deflection": 0.01, "angle": 6, "f64": True})
        return X.read_mesh(os.path.join(r["dir"], r["mesh"]["file"]), r["mesh"])

    def test_plain_bands_weigh_what_the_formula_says(self):
        for size in (46, 54, 70):
            a, b, w = size / 2 / math.pi, size / 2 / math.pi + 1.7, 2.2
            v = self.make({"size": size, "band": {"type": "flat"}})["body"]["volume"]
            self.assertAlmostEqual(v, math.pi * (b * b - a * a) * w, places=5)
            for t in ("half_round", "comfort"):
                self.assertLess(self.make({"size": size, "band": {"type": t}})["body"]["volume"], v)

    def test_size_and_stone_in_the_real_solid(self):
        """El hueco del dedo mide su talla y dentro de la piedra no hay metal."""
        for ring in ({**SOL, "size": 46}, BEZ, {"size": 60, "stone": {"w": 3}, "setting": {"type": "prongs", "count": 4}}, {"size": 46, "stone": {"w": 10}}):
            pos, tri = self.points(ring)
            self.assertTrue(X.check(pos, tri)["closed"])
            self.assertAlmostEqual(2 * math.pi * np.hypot(pos[:, 0], pos[:, 2]).min(), ring["size"], delta=0.01)
            at = R.stone_at(ring)
            h, w = ST.heights(at["stone"]), at["stone"]["w"] / 2
            z, rad = pos[:, 2] - at["z"], np.hypot(pos[:, 0], pos[:, 1])
            edge = np.interp(z, [h["culet"], -h["edge"], h["edge"], h["top"]], [0, w, w, at["stone"]["table"] * w], left=0, right=0)
            self.assertGreater((rad - edge).min(), -0.01)
            self.assertLess(np.abs(rad - edge)[(z > -h["edge"] - 0.2) & (z < h["top"])].min(), 0.01)      # y la toca

    def test_changing_a_measure_in_forms_redoes_the_ring(self):
        p = R.build(SOL)
        for k, v in (("talla", 60.0), ("piedra", 7.0), ("garra", 1.1), ("ancho", 3.0)):
            D.set_param(p, k, v)
            r = self.make(None, p)
        same = self.make({"size": 60, "band": {"width": 3.0}, "stone": {"w": 7}, "setting": {"type": "prongs", "prong": 1.1}})
        self.assertAlmostEqual(r["body"]["volume"], same["body"]["volume"], places=4)

    def test_weight_of_the_ring(self):
        v = self.make(SOL)["body"]["volume"]
        w = ME.weight(v, "gold750y")
        self.assertTrue(2.9 < w.low < w.high < 3.5, w)


if __name__ == "__main__":
    unittest.main()
