"""CMYK común (`color_cmyk`) en las exportaciones de Graphics y `export_formats`."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import color_cmyk as CC  # noqa: E402
import export_formats as EF  # noqa: E402
import graphics_engine as G  # noqa: E402

RSWOP = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "spool", "drivers", "color", "RSWOP.icm")
SRGB = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "spool", "drivers", "color",
                    "sRGB Color Space Profile.icm")


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def design():
    d = G.new_design(300, 200, name="Prueba")
    d["bg"] = "#FFFFFF"
    d["elements"].append(G.base_el("shape", 0, 0, 150, 200, shape="rect", fill="#000000"))
    d["elements"].append(G.base_el("shape", 150, 0, 150, 200, shape="rect", fill="#808080"))
    return d


class CmykTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_simple_matches_qt(self):
        for hx in ("#000000", "#FFFFFF", "#808080", "#F50D8A", "#1F2534", "#33CC66"):
            q = QColor(hx).toCmyk()
            ours = CC.color(hx)
            qt = (q.cyanF(), q.magentaF(), q.yellowF(), q.blackF())
            for a, b in zip(ours, qt):
                self.assertAlmostEqual(a, b, delta=0.01, msg=hx)
        arr = np.array([[[0, 0, 0], [128, 128, 128], [245, 13, 138]]], np.uint8)
        got = CC.simple_array(arr)[0].astype(float) / 255
        for px, hx in zip(got, ("#000000", "#808080", "#F50D8A")):
            np.testing.assert_allclose(px, CC.color(hx), atol=0.01)

    def test_black_is_k_only(self):
        """El camino de Pillow sacaba el negro con C=M=Y=100 % y K=0."""
        im = CC.to_cmyk_image(np.zeros((4, 4, 3), np.uint8))
        self.assertEqual(im.mode, "CMYK")
        self.assertEqual(tuple(np.asarray(im)[0, 0]), (0, 0, 0, 255))
        self.assertLessEqual(CC.total_ink(np.asarray(im)), 100.0)
        rgba = np.zeros((2, 2, 4), np.uint8)
        self.assertEqual(tuple(np.asarray(CC.to_cmyk_image(rgba))[0, 0]), (0, 0, 0, 0), "transparente = blanco")

    def test_graphics_tiff_and_image_pdf(self):
        d = design()
        tif = os.path.join(self.tmp.name, "a.tif")
        G.export_raster(d, tif, G.ImageCache(), cmyk=True)
        with Image.open(tif) as im:
            self.assertEqual(im.mode, "CMYK")
            a = np.asarray(im)
            self.assertEqual(tuple(a[100, 40]), (0, 0, 0, 255))
            c, m, y, k = a[100, 260]
            self.assertEqual((c, m, y), (0, 0, 0), "gris solo con negro")
            self.assertTrue(120 <= k <= 135)
        pdf = os.path.join(self.tmp.name, "a.pdf")
        G.export_image_pdf(d, pdf, G.ImageCache(), cmyk=True)
        self.assertIn(b"/DeviceCMYK", read(pdf))

    def test_print_icc_only_cmyk(self):
        d = design()
        self.assertEqual(G.print_icc(d), "")
        d["icc"] = os.path.join(self.tmp.name, "no.icc")
        self.assertEqual(G.print_icc(d), "")
        if os.path.isfile(SRGB):
            self.assertEqual(G.print_icc(d, SRGB), "", "un perfil RGB no vale")

    @unittest.skipUnless(os.path.isfile(RSWOP), "sin RSWOP.icm")
    def test_with_profile(self):
        self.assertTrue(CC.is_cmyk_profile(RSWOP))
        c = CC.color("#000000", RSWOP)
        self.assertGreater(c[3], 0.8)
        self.assertLess(sum(c) * 100, 400)
        d = design()
        d["icc"] = RSWOP
        tif = os.path.join(self.tmp.name, "b.tif")
        G.export_raster(d, tif, G.ImageCache(), cmyk=True)
        with Image.open(tif) as im:
            self.assertEqual(im.mode, "CMYK")
            self.assertTrue(im.info.get("icc_profile"), "el perfil va incrustado")
            self.assertLess(CC.total_ink(np.asarray(im)), 350.0)
        vec = {"viewbox": (10, 10), "paths": [{"fill": "#F50D8A", "d": "M0 0 L10 0 L10 10 Z"}]}
        a = EF.vector_pdf(vec, os.path.join(self.tmp.name, "v1.pdf"), 10, True)
        b = EF.vector_pdf(vec, os.path.join(self.tmp.name, "v2.pdf"), 10, True, icc=RSWOP)
        self.assertNotEqual(read(a), read(b), "el perfil cambia las tintas")


if __name__ == "__main__":
    unittest.main()
