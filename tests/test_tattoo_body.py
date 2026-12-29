"""Tatuajes en el cuerpo común: brazo, espalda y brazalete, al derecho y con el codo doblado. Se salta sin los archivos del cuerpo."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from body3d import figure as F  # noqa: E402
from body3d import source as S  # noqa: E402
from body3d import wear as W  # noqa: E402
from tattoo import body as B  # noqa: E402
from tattoo.surface import OtherMesh, SurfaceError  # noqa: E402

BENT = {"elbow.": 110, "arm_out.": 35, "arm_forward.": 35}


@unittest.skipUnless(S.ready(), "sin los archivos del cuerpo")
class Cuerpo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = {"bodymaps": []}
        cls.b = B.Body(B.add(cls.doc, {"sex": "male"}))
        cls.sh, cls.el, cls.wr = (cls.b.joint(f"{x}.L") for x in ("upperarm01", "lowerarm01", "wrist"))
        a = cls.b.hit(cls.el + (cls.sh - cls.el) * 0.12, (1, 0, 0.15), cls.sh - cls.wr)
        cls.arm = cls.b.surface.lay(a, 120, 470)

    def test_only_adults(self):
        self.assertTrue(self.doc["bodymaps"][0]["adult"])
        with self.assertRaises(F.BodyError):
            B.add({"bodymaps": []}, {"height_mm": 1200})
        with self.assertRaises(SurfaceError):
            B.Body({**self.doc["bodymaps"][0], "adult": False})

    def test_arm(self):
        r = self.b.report(self.arm)
        self.assertLess(r["worst"], 0.12)
        self.assertAlmostEqual(r["real_mm"][0], 120, delta=2.5)
        self.assertAlmostEqual(r["real_mm"][1], 470, delta=4)
        q = self.b.report(self.arm, pose=BENT)
        self.assertEqual(q["real_mm"], r["real_mm"])                                         # el tatuaje es el mismo; cambia la piel
        self.assertGreater(q["longer"], 0.2)
        self.assertGreater(q["creased_mm2"], 100)
        self.assertLess(self.b.report(self.arm, pose={"elbow.": 30})["creased_mm2"], 50)

    def test_back(self):
        a = self.b.hit(self.b.joint("spine02") + [0, 40, 0], (0, 0, -1))
        y, x = np.mgrid[-1:1:72j, -1:1:60j]
        round_ = np.dstack([np.zeros((72, 60, 3), np.uint8), ((x * x + y * y < 1) * 255).astype(np.uint8)])
        r = self.b.report(self.b.surface.lay(a, 300, 360), round_, BENT)
        self.assertLess(r["worst"], 0.08)
        self.assertLess(r["longer"], 0.2)
        self.assertEqual(r["missing_mm2"], 0)

    def test_band_closes(self):
        w = self.b.around("lowerarm01.L", "wrist.L", 0.55)
        self.assertTrue(170 < w < 250, w)
        p = self.b.band("lowerarm01.L", "wrist.L", 0.55, 30)
        self.assertAlmostEqual(p.size[0], w, places=3)
        r = self.b.report(p, pose=BENT)
        self.assertLess(r["worst"], 0.12)
        self.assertLess(r["twice_mm2"] + r["missing_mm2"], 0.01 * w * 30)
        self.assertAlmostEqual(r["real_mm"][0], w, delta=0.02 * w)
        self.assertAlmostEqual(r["real_mm"][1], 30, delta=1)
        self.assertGreater(p.point((0, 0))[2], p.point((w / 2 - 1, 0))[2])                   # el centro, delante
        n = (self.wr - self.el) / np.linalg.norm(self.wr - self.el)
        self.assertLess(np.ptp([p.point((x, 5)) @ n for x in np.linspace(-w / 2 + 1, w / 2 - 1, 9)]), 0.5)      # a nivel
        self.assertLess(p.point((0, 10)) @ n, p.point((0, -10)) @ n)                         # derecho hacia el codo
        q = {"size_mm": [w, 30], "band": {"bone": "lowerarm01.L", "to": "wrist.L", "at": 0.55}}
        np.testing.assert_allclose(self.b.lay(q).at, p.at)
        for y in (-12, 0, 12):                                                               # los dos cabos se encuentran, también con el codo doblado
            for s in (None, self.b.posed(BENT)):
                self.assertLess(np.linalg.norm(p.point((-w / 2 + 0.2, y), s) - p.point((w / 2 - 0.2, y), s)), 1)

    def test_not_on_the_clothes(self):
        self.assertIsNone(self.b.hit(self.b.joint("upperleg01.L") - [0, 20, 0], (0, 0, 1)))

    def test_scene_moves_the_ink(self):
        red = np.zeros((47, 12, 4), np.uint8)
        red[..., 0], red[..., 3] = 200, 255
        flat, bent = self.b.scene([(self.arm, red, 1.0)], ppmm=1.0), self.b.scene([(self.arm, red, 1.0)], BENT, ppmm=1.0)
        a, b = (next(s["meshes"][n["mesh"]]["prims"] for n in s["nodes"] if n["name"] == W.SKIN) for s in (flat, bent))
        self.assertEqual(len(a), 2)
        np.testing.assert_array_equal(a[1]["uv"], b[1]["uv"])
        want = self.b._model(BENT)["skin"]
        own = want["tri"][np.unique(self.arm.faces)].reshape(-1)
        np.testing.assert_allclose(b[1]["pos"], want["pos"][own])
        self.assertGreater(np.abs(a[1]["pos"] - b[1]["pos"]).max(), 100)
        self.assertEqual(len(a[0]["tri"]) + len(a[1]["tri"]), len(want["tri"]))

    def test_complexion_keeps_the_place(self):
        w = self.b.hit("lowerarm01.L", (1, 0, 0))
        big = B.Body(B.add({"bodymaps": []}, {"sex": "male", "weight": 1, "height_mm": 1900}))
        p = big.surface.frame(w)[0]
        self.assertLess(np.linalg.norm(p - big.joint("lowerarm01.L")), 90)
        her = B.Body(B.add({"bodymaps": []}, {"sex": "female"}))                              # la misma malla de piel en mujer y hombre (D-532)
        self.assertLess(np.linalg.norm(her.surface.frame(w)[0] - her.joint("lowerarm01.L")), 90)
        with self.assertRaises(OtherMesh):
            her.surface.frame({**w, "topo": "otra"})


if __name__ == "__main__":
    unittest.main()
