"""Joyería: tallas de anillo, piedras y metales. Sin motor de sólidos ni red."""
import json
import math
import os
import unittest
from collections import Counter

import numpy as np

from jewelry import metals as ME
from jewelry import sizes as SZ
from jewelry import stones as ST


class Tallas(unittest.TestCase):
    def test_known_sizes(self):
        for mm, es, us, uk in ((48, "8", "4½", "I½"), (52, "12", "6", "L½"), (54, "14", "6¾", "N"), (60, "20", "9¼", "S")):
            self.assertEqual((SZ.label(mm, "es"), SZ.label(mm, "us"), SZ.label(mm, "uk")), (es, us, uk), mm)
        self.assertEqual(SZ.label(54, "d"), "17,19")
        self.assertEqual(SZ.label(54.5, "mm"), "54,5")

    def test_there_and_back(self):
        for system in SZ.SYSTEMS:
            step = {"us": 0.25 * 0.8128 * math.pi, "uk": 0.625, "d": 0.01 * math.pi}.get(system, 0.1)
            for mm in np.arange(40, 76, 0.37):
                self.assertLessEqual(abs(SZ.parse(SZ.label(float(mm), system), system) - mm), step / 2 + 1e-9, (system, mm))

    def test_as_people_write_them(self):
        for text, system, mm in (("14", "es", 54), ("14,5", "es", 54.5), ("n", "uk", 53.75), ("N 1/2", "uk", 54.375), ("Z+1", "uk", 70), ("6 1/2", "us", 53.134),
                                 ("6.5", "us", 53.134), ("17,2", "d", 54.035)):
            self.assertAlmostEqual(SZ.parse(text, system), mm, places=2, msg=text)

    def test_what_is_not_a_ring(self):
        for text, system in (("", "es"), ("grande", "es"), ("-3", "es"), ("540", "mm"), ("5", "mm"), ("NN", "uk"), (".", "us"), ("nan", "mm"), ("4", "xx")):
            with self.assertRaises(ValueError, msg=text):
                SZ.parse(text, system)


class Piedras(unittest.TestCase):
    def test_every_cut_is_a_closed_convex_solid(self):
        for cut in ("brilliant", "oval", "emerald", "baguette"):
            for girdle in (True, False):
                fs = ST.facets({"cut": cut, "w": 5}, girdle)
                pts = np.concatenate(fs)
                edges = Counter()
                for q in fs:
                    n = ST._normal(q)
                    self.assertLess(np.abs((q - q[0]) @ n).max(), 1e-9, (cut, "faceta torcida"))
                    self.assertLess(((pts - q[0]) @ n).max(), 1e-9, (cut, "no es convexa o mira hacia dentro"))
                    k = [tuple(np.round(p, 7) + 0.0) for p in q]
                    edges.update(zip(k, k[1:] + k[:1]))
                self.assertTrue(all(c == 1 and edges[(b, a)] == 1 for (a, b), c in edges.items()), (cut, "abierta"))
                self.assertAlmostEqual(np.ptp(pts[:, 0]), ST.clean({"cut": cut, "w": 5})["l"], places=9)
                self.assertAlmostEqual(np.ptp(pts[:, 1]), 5, places=9)

    def test_brilliant_has_57_facets_and_its_proportions(self):
        self.assertEqual(len(ST.facets({"w": 6.5}, girdle=False)), 57)
        self.assertEqual(len(ST.facets({"w": 6.5})), 57 + 16)
        h = ST.heights({"w": 10})
        self.assertAlmostEqual(h["top"] - h["culet"], 6.23)
        self.assertAlmostEqual(math.degrees(math.atan2(h["top"] - h["edge"], 5 * 0.47)), 34.5, delta=0.15)
        self.assertAlmostEqual(math.degrees(math.atan2(-h["edge"] - h["culet"], 5)), 40.75, delta=0.05)

    def test_carats(self):
        lo, hi = ST.carats({"w": 6.5})
        self.assertLess(lo, hi)
        self.assertAlmostEqual((lo + hi) / 2, 6.5 ** 3 * 0.623 * 0.0061, delta=0.05)          # la regla del oficio para el brillante
        self.assertAlmostEqual(ST.carats({"w": 13})[0] / lo, 8, places=6)
        self.assertGreater(ST.carats({"w": 6.5, "gem": "zirconia"})[0], hi * 1.4)
        self.assertIsNone(ST.carats({"w": 6.5, "gem": "peridot"}))
        self.assertGreater(ST.volume({"cut": "oval", "w": 5, "l": 7}), ST.volume({"cut": "oval", "w": 5, "l": 6}))

    def test_cabochon(self):
        s = {"cut": "cabochon", "w": 6, "l": 8, "gem": "amethyst"}
        pos, tri, nrm = ST.mesh(s)
        v = np.einsum("ij,ij->i", pos[tri[:, 0]], np.cross(pos[tri[:, 1]], pos[tri[:, 2]])).sum() / 6
        self.assertAlmostEqual(v / ST.volume(s), 1, delta=0.005)
        self.assertTrue(np.allclose(np.linalg.norm(nrm, axis=1), 1))

    def test_render_knows_the_stones(self):
        from render3d import pbr
        for cut in ("brilliant", "oval", "emerald", "baguette"):
            pos, tri, nrm = ST.mesh({"cut": cut, "w": 5})
            got = pbr.gem_planes({"pos": pos, "tri": tri, "nrm": nrm})
            self.assertIsNotNone(got, cut)
            self.assertEqual(len(got), len(ST.facets({"cut": cut, "w": 5}, False)), cut)

    def test_nothing_invented(self):
        for g in ST.gems():
            m = ST.material({"w": 5, "gem": g["id"]})
            self.assertEqual("look" in m or m["material"] is not None, bool(g["ri"] or g.get("look")), g["id"])
        self.assertIsNone(ST.material({"w": 5, "gem": "moissanite"})["material"])

    def test_bad_stones(self):
        for s in ({}, {"w": 0}, {"w": "5"}, {"w": 5, "cut": "x"}, {"w": 5, "gem": "x"}, {"w": 5, "l": 9}, {"w": 5, "l": 3, "cut": "oval"},
                  {"w": 5, "table": 0.99}, {"w": float("nan")}):
            with self.assertRaises(ValueError, msg=s):
                ST.clean(s)


class Metales(unittest.TestCase):
    def test_range_or_the_workshop_alloy(self):
        w = ME.weight(226, "gold750y")
        self.assertAlmostEqual(w.low, 3.354, places=3)
        self.assertAlmostEqual(w.high, 3.643, places=3)
        self.assertEqual(w.text(), "3,35 – 3,64 g")
        self.assertEqual(ME.weight(226, "silver925").text(), "2,35 g")
        self.assertEqual(ME.weight(200, "gold750y", 15.5).text(), "3,10 g")

    def test_unknown_density_is_said(self):
        w = ME.weight(200, "gold750w")
        self.assertFalse(w.known)
        self.assertIn("falta la densidad", w.text())
        self.assertAlmostEqual(ME.weight(200, "gold750w", 15).low, 3.0)
        for bad in (0, 15500, float("nan"), "15"):
            with self.assertRaises(ValueError):
                ME.weight(200, "gold750w", bad)

    def test_looks_exist_in_render(self):
        with open(os.path.join(os.path.dirname(ME.PATH), "..", "render3d", "materiales.json"), encoding="utf-8") as f:
            have = {m["id"] for m in json.load(f)}
        for x in [*ME.all_metals(), *ST.gems()]:
            if x.get("look"):
                self.assertIn(x["look"], have)


if __name__ == "__main__":
    unittest.main()
