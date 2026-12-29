"""Una capa con modo de fusión sobre lo transparente se ve tal cual (Photoshop, W3C): antes casi desaparecía.

Encontrado con los 31 PSD `blend-modes` de psd-tools: elipses con modo «Tono», «Color», «Superponer»… sobre un lienzo
vacío. Con un lienzo opaco el resultado no cambia."""
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401
import cv2
import numpy as np

import edits_engine as EE

W = H = 64


class BlendOverTransparent(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.canvas = os.path.join(self.d, "lienzo.png")
        cv2.imwrite(self.canvas, np.full((H, W, 3), 255, np.uint8))

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def doc(self, mode: str, empty: bool, under=None):
        doc = EE.new_doc(dict(EE.ORIGINAL))
        doc["layers"] = []
        if empty:
            doc["layers"].append(EE.new_layer("background", mode="empty"))
        for k, (rgba, blend) in enumerate((under or []) + [(self.square((40, 120, 220)), mode)]):
            p = os.path.join(self.d, f"c{k}.png")
            cv2.imwrite(p, cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
            lay = EE.new_layer("image", path=p, width=100.0, x=0.0, y=0.0, anchor="lt")
            lay["blend"] = blend
            doc["layers"].append(lay)
        return EE.normalize(doc)

    def square(self, rgb, half=False):
        a = np.zeros((H, W, 4), np.uint8)
        sl = (slice(0, H), slice(0, W // 2)) if half else (slice(0, H), slice(0, W))
        a[sl] = (*rgb, 255)
        return a

    def render(self, doc):
        img, a = EE.render_final(self.d, self.canvas, doc)
        return (np.clip(img, 0, 1) * 255 + 0.5).astype(int), a

    def test_alone_on_transparent_it_shows_as_it_is(self):
        for mode in ("hue", "color", "overlay", "multiply", "screen", "difference", "soft_light"):
            with self.subTest(mode=mode):
                img, a = self.render(self.doc(mode, True))
                self.assertLessEqual(np.abs(img[H // 2, W // 2] - (40, 120, 220)).max(), 1)
                self.assertGreater(float(a[H // 2, W // 2]), 0.99)

    def test_over_something_it_still_blends(self):
        red = (self.square((220, 30, 30), half=True), "normal")
        img, _ = self.render(self.doc("multiply", True, [red]))
        left, right = img[H // 2, 4], img[H // 2, W - 4]
        self.assertLessEqual(np.abs(right - (40, 120, 220)).max(), 1)         # sin nada debajo: tal cual
        want = np.round(np.array((220, 30, 30)) * np.array((40, 120, 220)) / 255)
        self.assertLessEqual(np.abs(left - want).max(), 2)                     # encima del rojo: multiplica

    def test_opaque_canvas_is_unchanged(self):
        import edits_adjust as A
        img, a = self.render(self.doc("overlay", False))
        self.assertIsNone(a)
        base = np.full((1, 1, 3), 1.0, np.float32)
        top = np.array((40, 120, 220), np.float32).reshape(1, 1, 3) / 255
        want = (np.clip(A.blend(base, top, "overlay"), 0, 1) * 255 + 0.5).astype(int)[0, 0]
        self.assertLessEqual(np.abs(img[H // 2, W // 2] - want).max(), 1)   # sobre el blanco del lienzo, como siempre

    def test_blend_over_formula(self):
        below = np.full((2, 2, 3), 0.5, np.float32)
        top = np.full((2, 2, 3), 0.2, np.float32)
        same = EE.blend_over(below, top, "multiply")
        self.assertTrue(np.allclose(same, 0.1))
        ba = np.array([[0.0, 1.0], [0.5, 0.25]], np.float32)
        out = EE.blend_over(below, top, "multiply", ba)
        self.assertTrue(np.allclose(out[0, 0], 0.2) and np.allclose(out[0, 1], 0.1) and np.allclose(out[1, 0], 0.15))


if __name__ == "__main__":
    unittest.main()
