"""La revisión de Events revela las fotos retocadas en Studio como Studio: un JPEG con la curva de las ya
reveladas (display) y la nitidez medida en los píxeles del original (native)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import app as A  # noqa: E402
import studio_engine as SE  # noqa: E402


class StudioReviewRender(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "foto.jpg")
        rng = np.random.default_rng(1)
        Image.fromarray(rng.integers(0, 255, (300, 3000, 3), dtype=np.uint8)).save(self.path, quality=90)
        self.calls = []
        self._render = SE.render
        SE.render = lambda lin, s, **kw: (self.calls.append((lin.shape, s, kw)), np.zeros((2, 2, 3)))[1]

    def tearDown(self):
        SE.render = self._render
        self.tmp.cleanup()

    def test_jpeg_uses_display_curve_and_native_size(self):
        A.render_studio_review(self.path, SE.new_settings(bw=True), bw=False)
        shape, s, kw = self.calls[-1]
        self.assertTrue(kw["display"])               # antes faltaba: el JPEG salía con la curva del RAW
        self.assertEqual(kw["native"], 3000)         # el original, no la vista de 1600 px
        self.assertFalse(kw["crop"])
        self.assertLessEqual(max(shape[:2]), 1600)
        self.assertFalse(s["bw"])                    # bw=False: en color

    def test_bw_kept_when_asked(self):
        A.render_studio_review(self.path, SE.new_settings(bw=True), bw=True)
        self.assertTrue(self.calls[-1][1]["bw"])


if __name__ == "__main__":
    unittest.main()
