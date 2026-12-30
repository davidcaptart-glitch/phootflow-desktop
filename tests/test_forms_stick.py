"""FORMS para una joya: añadir formas y copias de otros diseños, y piedras en fila, en círculo y cubriendo una zona. Con el motor de verdad: una sola pieza."""
import math
import os
import tempfile
import unittest

import numpy as np

from forms import doc as D
from forms import engine as E
from forms import gems as GM
from forms import stick as SK
from tests import forms_parts as P


def ring(w=6.0, t=1.9):
    """Un aro plano alrededor de Y."""
    part = D.new_part()
    sk, _p, _l = P.rect_sketch(8.6, -w / 2, t, w, str(t), str(w))
    D.add(part, "revolve", sketch=D.add(part, "sketch", plane="XY", sketch=sk), op="new", axis="Y")
    return part


def ball(n=14, r=5.0, c=(0, 0, 0)):
    u, v = np.linspace(0, np.pi, n + 1), np.linspace(0, 2 * np.pi, 2 * n, endpoint=False)
    p = [(0, 0, 1.0), *((np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a)) for a in u[1:-1] for b in v), (0, 0, -1.0)]
    k, last, t = 2 * n, len(p) - 1, []
    for j in range(k):
        t += [(0, 1 + j, 1 + (j + 1) % k), (last, 1 + (n - 2) * k + (j + 1) % k, 1 + (n - 2) * k + j)]
        for i in range(n - 2):
            a, b = 1 + i * k + j, 1 + i * k + (j + 1) % k
            t += [(a, a + k, b), (b, a + k, b + k)]
    return np.array(p) * r + np.array(c), np.array(t)


class Numbers(unittest.TestCase):
    F = {"face": {}, "p": [0, 0, 10], "d": [1, 0, 0]}

    def test_sizes(self):
        r = SK.resolve({**self.F, "shape": "star", "size": "a", "count": 3, "shrink": 0.5}, {"a": 4})
        self.assertEqual(r["sizes"], [4, 2, 1])
        for bad in ({"shape": "gato"}, {"size": 0}, {"sink": 5}, {"count": 0}, {"count": 2.5}, {"shape": "own"}, {"shape": "own", "file": "../x.brep"}, {"p": [0]}, {"count": 9, "shrink": 0.4}):
            with self.assertRaises(ValueError, msg=str(bad)):
                SK.resolve({**self.F, **bad}, {})

    def test_every_outline_turns_the_same_way(self):
        for k in SK.SHAPES:
            p = np.array(SK.outline(k))
            x, y = p.T
            self.assertGreater(float(x @ np.roll(y, -1) - y @ np.roll(x, -1)), 0, k)

    def test_ways_to_spread(self):
        f = {"face": {}, "start": [0, 0, 0], "d": [1, 0, 0], "w": 1.2, "gap": 0.1}
        self.assertEqual(GM.resolve({**f, "cut": "oval"}, {})["stone"]["long"], 1.4)
        for bad in ({"cut": "corazón"}, {"spread": {"kind": "por ahí"}}, {"spread": {"kind": "zone", "long": 0.5, "wide": 3}}, {"hold": "rail", "spread": {"kind": "zone", "long": 5, "wide": 3}}):
            with self.assertRaises(ValueError, msg=str(bad)):
                GM.resolve({**f, **bad}, {})


@unittest.skipUnless(P.HAS, P.WHY)
class Real(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()
        cls.d = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()
        cls.d.cleanup()

    def go(self, kind, part=None, bad="", **kw):
        part = part or ring()
        r = P.call(self.e, part)
        f = max((f for f in r["topology"]["faces"] if f["kind"] == "cylinder"), key=lambda f: f["area"])
        fid = D.add(part, kind, face=f["ref"], **{"start" if kind == "gems" else "p": [0, 0, 10.5], "d": [1, 0, 0], **kw})
        was, r = r, self.e.call("rebuild", {**D.plan(part, files=self.d.name), "topology": True})
        if bad:
            self.assertIn(bad, r["failed"][0]["message"])
            return None
        self.assertEqual(r["failed"], [], kw)
        self.assertEqual((r["body"]["solids"], r["body"]["valid"]), (1, True), kw)
        return part, fid, r["body"]["volume"] - was["body"]["volume"], (r.get("gems") or r.get("sticks"))[fid]

    def test_shapes_are_one_piece_with_the_ring(self):
        for k in SK.SHAPES:
            self.assertGreater(self.go("stick", shape=k, size=10 if k == "rope" else 3, sink=0.5)[2], 0.1, k)

    def test_repeated_and_on_the_other_side(self):
        one = self.go("stick", p=[5, 0, 9.2], shape="ball", size=1.4)
        many = self.go("stick", p=[5, 0, 9.2], shape="ball", size=1.4, count=3, shrink=0.8, both=True)
        self.assertEqual((one[3]["count"], many[3]["count"]), (1, 6))
        self.assertGreater(self.go("stick", shape="ball", size=1.4, round=True)[3]["count"], 30)

    def test_what_would_be_loose_is_said(self):
        self.go("stick", bad="húndelo un poco más", shape="ball", size=2, sink=0)
        self.go("stick", bad="caben 3", shape="ball", size=1, count=30, d=[0, 1, 0])

    def test_a_copy_of_another_design(self):
        from forms import export as X
        from forms import stick_copy as SC
        got = SC.from_mesh(self.e, [ball(), ball(r=3, c=(0, 0, 6))], self.d.name, "Figura", {})
        self.assertTrue(any("unido" in n for n in got["notes"]))
        path = os.path.join(self.d.name, "bola.stl")
        X.write_stl(path, *ball())
        with open(path, "rb") as f:
            was = f.read()
        for c in (got, SC.from_file(self.e, path, self.d.name)):
            self.assertRegex(c["file"], SK.FILE)
            self.assertGreater(self.go("stick", shape="own", file=c["file"], name=c["name"], size=4, sink=0.8)[2], 5)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), was)
        with self.assertRaisesRegex(ValueError, "sueltas"):
            SC.from_mesh(self.e, [ball(), ball(c=(0, 0, 30))], self.d.name, "x", {})
        with self.assertRaises(ValueError):
            SC.from_file(self.e, os.path.join(self.d.name, "x.txt"), self.d.name)

    def test_stones_of_every_cut_in_every_setting(self):
        for cut in GM.CUTS:
            for hold in GM.HOLDS:
                g = self.go("gems", cut=cut, hold=hold, w=2.0, count=2, gap=0.8)[3]
                self.assertEqual((len(g["at"]), g["at"][0]["cut"]), (2, cut))
                self.assertAlmostEqual(math.dist(g["at"][0]["x"], (1, 0, 0)), 0, 3)

    def test_all_round_a_zone_and_around_another(self):
        g = self.go("gems", w=2.0, hold="rail", spread={"kind": "round"})[3]
        self.assertGreater(len(g["at"]), 25)
        g = self.go("gems", w=1.6, spread={"kind": "zone", "long": 9, "wide": 5.6})[3]
        self.assertGreater(len(g["at"]), 10)
        part, fid, _v, _g = self.go("gems", w=4.0, hold="bezel")
        D.add(part, "gems", face={}, start=[0, 0, 0], d=[1, 0, 0], w=1.2, gap=0.12, spread={"kind": "about", "gem": fid + "-0"})
        r = P.call(self.e, part)
        self.assertEqual((r["failed"], r["body"]["solids"], r["body"]["valid"]), ([], 1, True))
        self.assertGreater(len(list(r["gems"].values())[1]["at"]), 8)


if __name__ == "__main__":
    unittest.main()
