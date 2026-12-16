"""Degradados del proveedor Clásico (ai_core/vectorize/gradients.py): máscaras de trazado, ajuste por zona,
fusión de franjas, y lo que reciben VECTOR y Graphics."""
import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ai_core.vectorize import gradients as GR  # noqa: E402
from ai_core.vectorize import render as R  # noqa: E402
from ai_core.vectorize.engine import VectorizeEngine  # noqa: E402


def sky(w=480, h=320):
    t = np.linspace(0, 1, h)[:, None, None]
    img = (((1 - t) * np.array([40, 90, 200]) + t * np.array([250, 170, 90])) * np.ones((1, w, 1))).astype(np.uint8)
    cv2.circle(img, (int(w * 0.72), int(h * 0.3)), h // 9, (255, 240, 200), -1)
    return img


def flat_logo(w=320, h=240):
    img = np.full((h, w, 3), 255, np.uint8)
    cv2.rectangle(img, (40, 40), (150, 200), (230, 60, 40), -1)
    cv2.circle(img, (230, 120), 60, (30, 90, 200), -1)
    return img


class TestMasks(unittest.TestCase):
    def test_path_mask_evenodd(self):
        m = GR.path_mask("M 10 10 L 90 10 L 90 90 L 10 90 Z M 30 30 L 70 30 L 70 70 L 30 70 Z", 100, 100)
        self.assertTrue(m[20, 20])
        self.assertFalse(m[50, 50])            # el agujero
        self.assertAlmostEqual(m.sum(), 80 * 80 - 40 * 40, delta=400)

    def test_visible_regions_of_stacked_layers(self):
        vec = {"viewbox": [100, 100], "paths": [
            {"fill": "#FFFFFF", "d": "M 0 0 L 100 0 L 100 100 L 0 100 Z"},
            {"fill": "#000000", "d": "M 20 20 L 80 20 L 80 80 L 20 80 Z"}]}
        base, top = GR.visible_regions(vec, 100, 100)
        self.assertFalse(base[50, 50])         # tapado por la de encima
        self.assertTrue(top[50, 50] and base[5, 5])
        self.assertFalse((base & top).any())


class TestFit(unittest.TestCase):
    def test_gradient_region_and_flat_region(self):
        img = sky()
        g = GR.fit_region(img, np.ones(img.shape[:2], bool))
        self.assertIsNotNone(g)
        self.assertGreater(abs(g["y2"] - g["y1"]), abs(g["x2"] - g["x1"]) * 5)   # vertical
        self.assertEqual(len(g["stops"]), len(GR.KNOTS))
        flat = np.full((100, 100, 3), (200, 40, 40), np.uint8)
        self.assertIsNone(GR.fit_region(flat, np.ones((100, 100), bool)))


class TestEngine(unittest.TestCase):
    def setUp(self):
        import masks
        self._masks = masks._CFG.get("model_dir")
        masks._CFG["model_dir"] = None
        self.tmp = tempfile.TemporaryDirectory()
        self.eng = VectorizeEngine(os.path.join(self.tmp.name, "v"))

    def tearDown(self):
        import masks
        masks._CFG["model_dir"] = self._masks
        self.eng.shutdown()
        self.tmp.cleanup()

    def run_job(self, img, profile, **params):
        job = self.eng.submit(img, profile, module="vector", params=params or None)
        rec = self.eng.wait(job.id, 120)
        self.assertEqual(rec["status"], "done", rec.get("error"))
        return rec

    def test_sky_becomes_one_gradient(self):
        img = sky()
        rec = self.run_job(img, "faithful")
        m = rec["metrics"]
        self.assertGreaterEqual(m["gradients"], 1)
        self.assertLessEqual(m["paths"], 3)              # sin las franjas del k-medias
        prev = R.render(self.eng.clean_svg(rec["id"]), img.shape[1], img.shape[0], (255, 255, 255))
        self.assertGreater(R.ssim(img, prev), 0.98)
        self.assertGreater(m["fidelity"], 97)
        plain = self.run_job(img, "faithful", gradients=False)   # la casilla del diálogo
        self.assertEqual(plain["metrics"]["gradients"], 0)
        self.assertGreater(plain["metrics"]["paths"], m["paths"] + 4)

    def test_flat_colors_stay_flat(self):
        rec = self.run_job(flat_logo(), "faithful")
        self.assertEqual(rec["metrics"]["gradients"], 0)
        self.assertNotIn("linearGradient", self.eng.clean_svg(rec["id"]))

    def test_imports(self):
        import vector_model as VM
        rec = self.run_job(sky(), "faithful")
        g, _ = self.eng.import_as(rec["id"], "vector_nodes", module="vector")
        fills = [(n.get("style") or {}).get("fill") for n, *_ in VM.walk(g) if n.get("type") == "path"]
        self.assertTrue(any(isinstance(f, dict) and f.get("type") == "linear" for f in fills))
        vec = self.eng.import_as(rec["id"], "graphics_vector", module="graphics")
        self.assertGreaterEqual(vec["gradients"], 1)
        self.assertTrue(all(p["fill"].startswith("#") for p in vec["paths"]))   # el color medio, de respaldo
        gp = [p for p in vec["paths"] if p.get("grad")]
        self.assertEqual(len(gp), vec["gradients"])
        self.assertEqual(gp[0]["grad"]["type"], "linear")
        self.assertGreaterEqual(len(gp[0]["grad"]["stops"]), 2)


class TestGraphicsPaint(unittest.TestCase):
    """graphics_engine pinta el degradado de cada trazado: en el lienzo y en lo que exporta (todo pasa por
    paint_element)."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def el(self, grad=True):
        import graphics_engine as G
        sp = {"fill": "#808080", "d": "M 0 0 L 100 0 L 100 50 L 0 50 Z"}
        if grad:
            sp["grad"] = {"type": "linear", "x1": 0, "y1": 0, "x2": 100, "y2": 0,
                          "stops": [{"o": 0, "c": "#FF0000"}, {"o": 1, "c": "#0000FF"}]}
        return G.base_el("vector", 0, 0, 200, 100, viewbox=[100, 50], paths=[sp])

    def paint(self, el):
        import graphics_engine as G
        from PySide6.QtGui import QImage, QPainter
        img = QImage(200, 100, QImage.Format_ARGB32)
        img.fill(0xFFFFFFFF)
        p = QPainter(img)
        G.paint_element(p, el, G.ImageCache())
        p.end()
        return img

    def test_paints_gradient_and_flat_fallback(self):
        img = self.paint(self.el())
        left, right = img.pixelColor(5, 50), img.pixelColor(195, 50)
        self.assertGreater(left.red(), 200)
        self.assertLess(left.blue(), 60)
        self.assertGreater(right.blue(), 200)
        self.assertLess(right.red(), 60)
        flat = self.paint(self.el(grad=False))                 # sin degradado: como siempre
        self.assertEqual(flat.pixelColor(100, 50).name(), "#808080")

    def test_set_path_fill_drops_gradient(self):
        import graphics_engine as G
        el = self.el()
        G.set_path_fill(el["paths"][0], "#00FF00")
        self.assertNotIn("grad", el["paths"][0])
        self.assertEqual(self.paint(el).pixelColor(100, 50).name(), "#00ff00")

    def test_props_color_drops_gradient(self):
        import types
        from graphics_view_props import PropsMixin
        el = self.el()
        el["id"] = "v1"
        host = types.SimpleNamespace(items={"v1": types.SimpleNamespace(update=lambda: None)},
                                     commit=lambda coalesce=None: None)
        PropsMixin._set_path(host, el, 0, "fill", "#00FF00")     # elegir un color en Propiedades
        self.assertEqual(el["paths"][0], {"fill": "#00FF00", "d": el["paths"][0]["d"]})
        el = self.el()
        el["id"] = "v1"
        PropsMixin._set_path(host, el, 0, "stroke", "#000000")   # el trazo no toca el degradado
        self.assertIn("grad", el["paths"][0])

    def test_restyle_recolors_stops(self):
        import graphics_engine as G
        import graphics_magic as M
        d = G.new_design(200, 100)
        d["elements"].append(self.el())
        before = [st["c"] for st in d["elements"][0]["paths"][0]["grad"]["stops"]]
        M.restyle(d, M.STYLES[0])
        after = [st["c"] for st in d["elements"][0]["paths"][0]["grad"]["stops"]]
        self.assertNotEqual(before, after)
        self.assertTrue(all(c.startswith("#") for c in after))

    def test_bad_gradient_falls_back(self):
        el = self.el()
        el["paths"][0]["grad"] = {"type": "linear", "stops": [{"o": 0, "c": "#FF0000"}, {"o": 1, "c": "#0000FF"}]}
        self.assertEqual(self.paint(el).pixelColor(100, 50).name(), "#808080")

    def test_svg_export_keeps_gradient(self):
        import tempfile
        import graphics_engine as G
        d = G.new_design(200, 100)
        d["elements"].append(self.el())
        path = os.path.join(tempfile.mkdtemp(), "t.svg")
        G.export_svg(d, path, G.ImageCache())
        with open(path, encoding="utf-8") as f:
            self.assertIn("linearGradient", f.read())


if __name__ == "__main__":
    unittest.main()
