"""STUDIO S7: prueba de color en pantalla (softproof.py) y su botón en Studio."""
import os
import shutil
import sys
import tempfile
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import softproof as SP  # noqa: E402


def _srgb_icc(folder: str) -> str:
    from PIL import ImageCms
    p = os.path.join(folder, "srgb_prueba.icc")
    with open(p, "wb") as f:
        f.write(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    return p


def _cmyk_icc() -> str:
    win = os.environ.get("WINDIR", r"C:\Windows")
    for n in ("RSWOP.icm", "USWebCoatedSWOP.icc"):
        p = os.path.join(win, "System32", "spool", "drivers", "color", n)
        if os.path.isfile(p):
            return p
    return ""


class Motor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.icc = _srgb_icc(self.tmp)
        self.img = np.random.default_rng(3).random((24, 32, 3)).astype(np.float32)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_srgb_es_la_misma(self):
        out = SP.proof(self.img, self.icc)
        self.assertEqual(out.shape, self.img.shape)
        self.assertLess(float(np.abs(out - self.img).max()), 3 / 255)
        self.assertFalse(SP.gamut(self.img, self.icc).any())
        self.assertIs(SP.view(self.img, None), self.img)
        self.assertIs(SP.view(self.img, {"icc": os.path.join(self.tmp, "no.icc")}), self.img)

    def test_lista_y_usable(self):
        with open(os.path.join(self.tmp, "roto.icc"), "wb") as f:
            f.write(b"no es un perfil")
        names = [p["path"] for p in SP.list_profiles([self.tmp])]
        self.assertEqual(names, [self.icc])
        self.assertFalse(SP.usable(os.path.join(self.tmp, "roto.icc")))

    @unittest.skipUnless(_cmyk_icc(), "sin perfil CMYK de Windows")
    def test_cmyk(self):
        icc = _cmyk_icc()
        g = np.linspace(0.05, 0.95, 12, dtype=np.float32)
        greys = np.stack([g, g, g], -1)[None]
        self.assertFalse(SP.gamut(greys, icc).any())                     # los grises se pueden imprimir
        vivid = np.array([[[0, 1, 0], [0, 0, 1], [1, 0, 1]]], np.float32)
        self.assertTrue(SP.gamut(vivid, icc).all())                      # el verde y el azul de pantalla, no
        self.assertGreater(float(np.abs(SP.proof(vivid, icc) - vivid).mean()), 0.05)
        paper = SP.proof(np.ones((2, 2, 3), np.float32), icc, paper=True)
        self.assertLess(float(paper.mean()), 1.0)                         # el blanco del papel no es el de la pantalla
        over = SP.view(vivid, {"icc": icc, "gamut": True})
        self.assertTrue(np.allclose(over[0, 0], (0.15, 0.55, 1.0)))


class Ventana(unittest.TestCase):
    def test_boton(self):
        import cv2

        import tests._qt_env  # noqa: F401
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        import studio
        tmp = tempfile.mkdtemp()
        try:
            photos = os.path.join(tmp, "fotos")
            os.makedirs(photos)
            img = np.zeros((80, 120, 3), np.uint8)
            img[:, :60] = (0, 200, 0)
            cv2.imwrite(os.path.join(photos, "a.png"), img)
            v = studio.StudioView(os.path.join(tmp, "cfg"))
            v.open_folder(photos)
            got = []
            v.rendered.connect(lambda n, im, info, draft: got.append(im))
            t0 = time.time()
            while not got and time.time() - t0 < 20:
                app.processEvents()
                time.sleep(0.02)
            self.assertTrue(got)
            v.set_proof({"icc": _srgb_icc(tmp), "intent": "relative", "bpc": True, "paper": False, "gamut": False})
            self.assertTrue(v.b_proof.isChecked())
            got.clear()
            t0 = time.time()
            while not [g for g in got if g is not None] and time.time() - t0 < 20:
                app.processEvents()
                time.sleep(0.02)
            self.assertTrue([g for g in got if g is not None])
            v.set_proof(None)
            self.assertFalse(v.b_proof.isChecked())
            v.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
