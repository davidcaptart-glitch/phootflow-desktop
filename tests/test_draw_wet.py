"""Pintura húmeda (draw.wet, fase 3b): difuminar y mezclar color, y acuarela que se multiplica y se seca."""
import unittest

import numpy as np

from draw import input as DI
from draw.brush import clean
from draw.library import Library
from draw.paint import Stroke, make_stroke
from draw.raster import TileSurface
from draw.wet import MixStroke, WaterStroke


def line(x0, y0, x1, y1, n=40, p=1.0):
    return [DI.Sample(x0 + (x1 - x0) * i / (n - 1), y0 + (y1 - y0) * i / (n - 1), p) for i in range(n)]


def px(s, x, y):
    return s.read(x, y, x + 1, y + 1)[0, 0].astype(int)


def red_band():
    s = TileSurface()
    st = Stroke(s, {"size": 30}, "#FF0000")
    st.add(line(10, 50, 400, 50))
    st.end()
    return s


class WetTest(unittest.TestCase):
    def test_kind_by_brush(self):
        s = TileSurface()
        self.assertIs(type(make_stroke(s, {"size": 10}, "#000000")), Stroke)
        self.assertIsInstance(make_stroke(s, {"size": 10, "mix": {"load": 0}}, "#000000"), MixStroke)
        self.assertIsInstance(make_stroke(s, {"size": 10, "water": {}}, "#000000"), WaterStroke)
        self.assertIs(type(make_stroke(s, {"size": 10, "mix": {}}, "#000000", erase=True)), Stroke)

    def test_clean(self):
        b, _ = clean({"id": "x", "name": "x", "mix": {"load": 5, "pull": -1}, "water": "no"})
        self.assertEqual((b["mix"]["load"], b["mix"]["pull"]), (1.0, 0.0))
        self.assertIsNone(b["water"])
        b, _ = clean({"id": "x", "name": "x", "water": {"bleed": 9}})
        self.assertEqual(b["water"], {"edge": 0.6, "bleed": 2.0, "multiply": True})

    def test_smudge_drags_color_and_undo(self):
        s = red_band()
        st = make_stroke(s, {"size": 30, "mix": {"load": 0.0, "pull": 0.5}}, "#0000FF")
        st.add(line(200, 10, 200, 120))
        st.flush()
        ed = st.end()
        below = px(s, 200, 90)
        self.assertGreater(below[0], 10)          # el rojo se arrastra hacia abajo
        self.assertEqual(below[2], 0)            # difuminar no pone color nuevo
        self.assertLess(px(s, 200, 50)[3], 255)  # y se lleva parte de la banda
        ed.undo(s)
        self.assertEqual(px(s, 200, 90)[3], 0)
        self.assertEqual(px(s, 200, 50)[0], 255)

    def test_oil_mixes(self):
        s = red_band()
        st = make_stroke(s, {"size": 30, "mix": {"load": 0.5, "pull": 0.3}}, "#0000FF")
        st.add(line(200, 50, 300, 50))
        st.end()
        r, g, b, a = px(s, 280, 50)
        self.assertGreater(r, 30)
        self.assertGreater(b, 30)                 # morado: mezcla del rojo de debajo y el azul nuevo
        self.assertGreaterEqual(a, 250)

    def test_lock_alpha_keeps_alpha(self):
        s = red_band()
        st = make_stroke(s, {"size": 60, "mix": {"load": 1.0}}, "#0000FF", lock_alpha=True)
        st.add(line(200, 0, 200, 120))
        st.end()
        self.assertEqual(px(s, 200, 100)[3], 0)   # fuera de la banda no aparece pintura

    def test_watercolor_multiplies_and_dries(self):
        s = red_band()
        st = make_stroke(s, {"size": 30, "hardness": 1, "water": {"edge": 0.0, "bleed": 0.0}}, "#00FF00")
        st.add(line(100, 0, 100, 120))
        st.end()
        self.assertLess(px(s, 100, 50)[:3].max(), 60)     # rojo × verde = casi negro
        s2 = TileSurface()
        dry = make_stroke(s2, {"size": 40, "hardness": 1, "water": {"edge": 0.0, "bleed": 0.6}}, "#0000FF")
        dry.add(line(100, 20, 100, 200))
        ed = dry.end()
        a = s2.read(0, 0, 200, 220)[..., 3]
        wet = make_stroke(TileSurface(), {"size": 40, "hardness": 1}, "#0000FF")
        wet.add(line(100, 20, 100, 200))
        wet.end()
        self.assertGreater(int((a > 0).sum()), int((wet.s.read(0, 0, 200, 220)[..., 3] > 0).sum()))  # sangra
        ed.undo(s2)
        self.assertFalse(s2.read(0, 0, 200, 220)[..., 3].any())

    def test_builtin_wet_brushes(self):
        import tempfile
        lib = Library(tempfile.mkdtemp())
        ids = set(lib.builtin)
        self.assertTrue({"pf.smudge", "pf.oil", "pf.watercolor"} <= ids)
        s = TileSurface()
        for bid, kind in (("pf.smudge", MixStroke), ("pf.oil", MixStroke), ("pf.watercolor", WaterStroke)):
            st = make_stroke(s, lib.get(bid), "#336699")
            self.assertIsInstance(st, kind)
            st.add(line(10, 10, 100, 100))
            st.end()
        self.assertTrue(np.any(s.read(0, 0, 120, 120)[..., 3]))


if __name__ == "__main__":
    unittest.main()
