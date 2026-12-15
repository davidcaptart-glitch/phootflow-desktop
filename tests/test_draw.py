"""Drawing & Illustration Engine, fase 1a (sin Qt): entrada, puntas, toques, teselas y trazos."""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from draw import dabs as DB  # noqa: E402
from draw import input as DI  # noqa: E402
from draw import tips as DT  # noqa: E402
from draw.paint import Stroke  # noqa: E402
from draw.raster import TILE, TileSurface  # noqa: E402


def line(x0, y0, x1, y1, n=50, p0=1.0, p1=1.0):
    return [DI.Sample(x0 + (x1 - x0) * i / (n - 1), y0 + (y1 - y0) * i / (n - 1), p0 + (p1 - p0) * i / (n - 1))
            for i in range(n)]


class TestInput(unittest.TestCase):
    def test_curve_monotone_and_ends(self):
        for c in (DI.PressureCurve(), DI.PressureCurve.soft(), DI.PressureCurve.firm(),
                  DI.PressureCurve.from_strokes([0.1, 0.15, 0.2], [0.6, 0.7, 0.8])):
            v = [c(p / 50) for p in range(51)]
            self.assertTrue(all(b >= a - 1e-6 for a, b in zip(v, v[1:])))
            self.assertAlmostEqual(v[0], 0.0, places=3)
            self.assertAlmostEqual(v[-1], 1.0, places=3)
        self.assertGreater(DI.PressureCurve.soft()(0.3), DI.PressureCurve.firm()(0.3))

    def test_threshold(self):
        d = DI.DeviceProfile("x", declared={"pressure"}, threshold=0.1)
        self.assertEqual(d.pressure(0.05), 0.0)
        self.assertGreater(d.pressure(0.2), 0.0)
        self.assertAlmostEqual(d.pressure(1.0), 1.0, places=3)

    def test_declared_but_constant_tilt_is_dropped(self):
        """Driver que declara inclinación y manda siempre 0 (pasa con algunas marcas)."""
        d = DI.DeviceProfile("xp", "XP-Pen falsa", declared={"pressure", "tilt"})
        for i in range(DI.OBSERVE_MIN + 5):
            d.observe(0.2 + 0.01 * i, 0.0, 0.0)
        self.assertTrue(d.has("pressure"))
        self.assertFalse(d.has("tilt"))
        self.assertEqual(d.sample(1, 2, 0.5, tilt_x=30).tilt_x, 0.0)
        self.assertIn("tilt", d.report()["declared_but_constant"])

    def test_real_tilt_kept(self):
        d = DI.DeviceProfile("w", declared={"pressure", "tilt"})
        for i in range(DI.OBSERVE_MIN + 5):
            d.observe(0.5, i - 10.0, 5.0)
        self.assertTrue(d.has("tilt"))
        self.assertEqual(d.sample(0, 0, 0.5, tilt_x=12).tilt_x, 12)

    def test_no_pressure_device(self):
        self.assertEqual(DI.MOUSE.pressure(0.1), 1.0)

    def test_eraser_by_tip_or_button(self):
        tip = DI.DeviceProfile("a", declared={"pressure"}, eraser="tip")
        self.assertTrue(tip.sample(0, 0, tip_eraser=True).eraser)
        btn = DI.DeviceProfile("b", declared={"pressure"}, eraser="none", buttons={"1": "eraser"})
        self.assertFalse(btn.sample(0, 0, tip_eraser=True).eraser)
        self.assertTrue(btn.sample(0, 0, buttons=1).eraser)
        self.assertFalse(btn.sample(0, 0, buttons=2).eraser)

    def test_store_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            st = DI.DeviceStore(d)
            p = st.get("wacom-1", "Wacom falsa", declared=("pressure", "tilt", "nada"))
            p.curve = DI.PressureCurve.soft()
            p.threshold = 0.05
            p.buttons = {"1": "eraser", "2": "malo"}
            st.save()
            q = DI.DeviceStore(d).profiles["wacom-1"]
            self.assertEqual(q.declared, {"pressure", "tilt"})
            self.assertEqual(q.curve.to_dict(), p.curve.to_dict())
            self.assertEqual(q.buttons, {"1": "eraser"})
            self.assertAlmostEqual(q.threshold, 0.05)

    def test_store_damaged_file(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "dibujo"))
            with open(os.path.join(d, "dibujo", "dispositivos.json"), "w") as f:
                f.write("{no")
            self.assertEqual(DI.DeviceStore(d).profiles, {})


class TestTips(unittest.TestCase):
    def test_round_tip_area_and_center(self):
        a, x0, y0 = DT.tip_at(50.0, 50.0, 10.0, hardness=1.0)
        self.assertAlmostEqual(float(a.sum()), np.pi * 100, delta=6)
        ys, xs = np.nonzero(a > 0.5)
        self.assertAlmostEqual(xs.mean() + x0 + 0.5, 50.0, delta=0.3)
        self.assertAlmostEqual(ys.mean() + y0 + 0.5, 50.0, delta=0.3)

    def test_soft_tip_less_ink(self):
        hard = DT.tip_at(0, 0, 20, 1.0)[0].sum()
        soft = DT.tip_at(0, 0, 20, 0.0)[0].sum()
        self.assertLess(soft, hard * 0.6)

    def test_ellipse(self):
        a = DT.tip_at(0, 0, 20, 1.0, ratio=0.25, angle=0)[0]
        self.assertGreater((a > 0.5).any(0).sum(), 2.5 * (a > 0.5).any(1).sum())

    def test_cached_read_only(self):
        a = DT.tip_at(3.1, 4.2, 5.0)[0]
        self.assertFalse(a.flags.writeable)


class TestDabs(unittest.TestCase):
    def test_spacing(self):
        p = DB.DabPath({"size": 20, "spacing": 0.25, "min_size": 1.0})
        d = p.add(line(0, 0, 100, 0, 200))
        self.assertEqual(len(d), 21)  # cada 5 px + el primero
        self.assertAlmostEqual(d[1].x - d[0].x, 5.0, places=4)

    def test_spacing_across_calls(self):
        a = DB.DabPath({"size": 20, "spacing": 0.25, "min_size": 1.0})
        b = DB.DabPath({"size": 20, "spacing": 0.25, "min_size": 1.0})
        pts = line(0, 0, 100, 0, 200)
        whole = [d.x for d in a.add(pts)]
        parts = [d.x for i in range(0, 200, 7) for d in b.add(pts[i:i + 7])]
        np.testing.assert_allclose(whole, parts, atol=1e-6)

    def test_pressure_size(self):
        d = DB.DabPath({"size": 20, "min_size": 0.0}).add(line(0, 0, 200, 0, 100, 0.1, 1.0))
        self.assertLess(d[0].r, d[-1].r)
        self.assertAlmostEqual(d[-1].r, 10.0, delta=0.5)

    def test_zero_pressure_no_dabs(self):
        self.assertEqual(DB.DabPath({}).add(line(0, 0, 50, 0, 20, 0.0, 0.0)), [])


class TestStroke(unittest.TestCase):
    def test_paint_color_and_opacity_cap(self):
        s = TileSurface()
        st = Stroke(s, {"size": 20, "hardness": 1, "opacity": 0.5, "flow": 1}, "#FF0000")
        pts = line(10, 50, 200, 50, 80)
        st.add(pts)
        st.add(list(reversed(pts)))   # repasar dentro del mismo trazo no supera la opacidad
        e = st.end()
        self.assertIsNotNone(e)
        px = s.read_straight(100, 50, 101, 51)[0, 0]
        self.assertEqual(tuple(px[:3]), (255, 0, 0))
        self.assertAlmostEqual(int(px[3]), 128, delta=1)

    def test_flow_builds_up(self):
        s = TileSurface()
        st = Stroke(s, {"size": 30, "hardness": 1, "flow": 0.1, "spacing": 0.05}, "#000000")
        st.add(line(0, 20, 300, 20, 100))
        st.end()
        a1 = int(s.read(150, 20, 151, 21)[0, 0, 3])
        self.assertGreater(a1, 60)
        self.assertLess(a1, 255)

    def test_crosses_tiles_and_negative(self):
        s = TileSurface()
        st = Stroke(s, {"size": 8, "hardness": 1}, "#00FF00")
        st.add(line(-300, -10, 600, 10, 300))
        st.end()
        self.assertGreaterEqual(len(s.tiles), 4)
        b = s.bounds()
        self.assertLess(b[0], -290)
        self.assertGreater(b[2], 590)
        self.assertEqual(int(s.read(-200, -8, -199, -7)[0, 0, 1]), 255)

    def test_undo_redo(self):
        s2 = TileSurface()
        st = Stroke(s2, {"size": 10}, "#0000FF")
        st.add(line(0, 5, 100, 5))
        e1 = st.end()
        snap1 = s2.read(-20, -20, 300, 300).copy()
        st = Stroke(s2, {"size": 30}, "#FF00FF")
        st.add(line(0, 0, 400, 300))
        e2 = st.end()
        snap2 = s2.read(-20, -20, 300, 300).copy()
        e2.undo(s2)
        np.testing.assert_array_equal(s2.read(-20, -20, 300, 300), snap1)
        e2.redo(s2)
        np.testing.assert_array_equal(s2.read(-20, -20, 300, 300), snap2)
        e2.undo(s2)
        e1.undo(s2)
        self.assertEqual(s2.tiles, {})
        self.assertGreater(e2.nbytes(), 0)

    def test_erase_and_prune(self):
        s = TileSurface()
        st = Stroke(s, {"size": 10, "hardness": 1}, "#000000")
        st.add(line(10, 10, 40, 10, 10))
        st.end()
        self.assertEqual(len(s.tiles), 1)
        er = Stroke(s, {"size": 60, "hardness": 1, "opacity": 1}, erase=True)
        er.add(line(0, 10, 60, 10, 20))
        e = er.end()
        self.assertEqual(s.tiles, {})            # quedó vacía: se quita
        e.undo(s)
        self.assertEqual(len(s.tiles), 1)
        # borrar donde no hay nada no crea teselas ni deshacer
        er = Stroke(s, {"size": 60}, erase=True)
        er.add(line(2000, 2000, 2100, 2000))
        self.assertIsNone(er.end())

    def test_lock_alpha(self):
        s = TileSurface()
        st = Stroke(s, {"size": 10, "hardness": 1}, "#000000")
        st.add(line(10, 50, 100, 50, 30))
        st.end()
        alpha = s.read(0, 0, 256, 256)[..., 3].copy()
        st = Stroke(s, {"size": 80, "hardness": 1}, "#FF0000", lock_alpha=True)
        st.add(line(0, 50, 120, 50, 30))
        st.end()
        after = s.read(0, 0, 256, 256)
        np.testing.assert_array_equal(after[..., 3], alpha)
        self.assertEqual(tuple(s.read_straight(50, 50, 51, 51)[0, 0]), (255, 0, 0, 255))

    def test_flush_rect(self):
        s = TileSurface()
        st = Stroke(s, {"size": 10, "hardness": 1}, "#000000")
        st.add(line(100, 100, 120, 100, 5))
        box = st.flush()
        self.assertLessEqual(box[0], 95)
        self.assertGreaterEqual(box[2], 125)
        self.assertIsNone(st.flush())

    def test_empty_surface_memory(self):
        s = TileSurface()
        self.assertEqual(s.nbytes(), 0)
        self.assertIsNone(s.bounds())
        self.assertEqual(TILE, 256)


if __name__ == "__main__":
    unittest.main()
