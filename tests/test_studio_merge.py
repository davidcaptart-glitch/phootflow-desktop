"""STUDIO S8: combinar fotos en panorama (panorama.py) y en HDR (stack.py) desde Studio (studio_merge.py)."""
import os
import shutil
import sys
import tempfile
import time
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import panorama as PN  # noqa: E402


def _scene(h=900, w=2600, seed=0):
    """Escena lineal con detalle por todas partes (manchas de colores sobre ruido suave)."""
    rng = np.random.default_rng(seed)
    big = cv2.GaussianBlur(rng.random((h, w, 3)).astype(np.float32), (0, 0), 3) * 0.5
    for _ in range(w // 5):
        x, y = rng.integers(0, w), rng.integers(0, h)
        cv2.circle(big, (int(x), int(y)), int(rng.integers(3, 30)), tuple(float(c) for c in rng.random(3) * 0.8), -1)
    return big


def _srgb8(lin):
    x = np.clip(lin, 0, 1)
    s = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    return (s * 255 + 0.5).astype(np.uint8)[..., ::-1]


class Panorama(unittest.TestCase):
    def test_unir_e_igualar(self):
        big = _scene()
        fr = [big[:, 0:1100].copy(), big[:, 750:1850].copy() * 1.3, big[:, 1500:2600].copy()]
        pano, rep = PN.stitch(fr, "cylindrical")
        self.assertTrue(rep["cropped"])
        w, h = rep["size"]
        self.assertGreater(w, 2000)                              # las tres juntas, no una sola
        self.assertGreater(h, 800)
        self.assertAlmostEqual(float(pano.mean()), float(big.mean()), delta=0.01)   # la del medio, igualada
        # el centro del panorama está en la escena original (sin costuras ni fantasmas)
        c = pano[h // 2 - 100:h // 2 + 100, w // 2 - 150:w // 2 + 150]
        r = cv2.matchTemplate(big, c, cv2.TM_CCOEFF_NORMED)
        self.assertGreater(float(r.max()), 0.9)

    def test_sin_recortar_y_errores(self):
        big = _scene(600, 1800, 1)
        fr = [big[:, 0:1000].copy(), big[:, 700:1700].copy()]
        pano, rep = PN.stitch(fr, "plane", crop=False)
        self.assertFalse(rep["cropped"])
        self.assertEqual(pano.dtype, np.float32)
        with self.assertRaises(PN.PanoramaError):
            PN.stitch([fr[0]])
        rng = np.random.default_rng(3)
        unrelated = [cv2.GaussianBlur(rng.random((400, 600, 3)).astype(np.float32), (0, 0), 2) for _ in range(2)]
        with self.assertRaises(PN.PanoramaError):
            PN.stitch(unrelated)

    def test_rectangulo_interior(self):
        m = np.zeros((300, 400), np.uint8)
        m[50:250, 30:380] = 1
        m[0:50, 100:200] = 1                                     # un saliente que no cabe en el rectángulo
        x0, y0, x1, y1 = PN.inner_rect(m)
        self.assertTrue(m[y0:y1, x0:x1].all())
        self.assertGreater((x1 - x0) * (y1 - y0), 0.9 * 200 * 350)


class Combinar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_run_hdr_y_pano(self):
        import studio_merge as SM
        big = _scene(500, 1500, 4)
        a, b = os.path.join(self.tmp, "a.png"), os.path.join(self.tmp, "b.png")
        cv2.imwrite(a, _srgb8(big[:, :900]))
        cv2.imwrite(b, _srgb8(big[:, 600:]))
        out = SM.out_path(self.tmp, a, "pano")
        self.assertTrue(out.endswith("a-Pano.tif"))
        rep = SM.run("pano", [a, b], out, {"projection": "cylindrical"})
        self.assertTrue(os.path.isfile(out))
        self.assertEqual(rep["sources"], ["a.png", "b.png"])
        self.assertTrue(SM.out_path(self.tmp, a, "pano").endswith("a-Pano-2.tif"))   # nunca pisa
        # HDR: dos exposiciones de la misma escena (sin EXIF: el orden y la relación los mide stack)
        d, l_ = os.path.join(self.tmp, "d.png"), os.path.join(self.tmp, "l.png")
        sc = big[:, :700] * 1.5
        cv2.imwrite(d, _srgb8(sc * 0.5))
        cv2.imwrite(l_, _srgb8(sc * 2.0))
        out = SM.out_path(self.tmp, d, "hdr")
        rep = SM.run("hdr", [d, l_], out, {"method": "fusion"})
        img = cv2.imread(out, cv2.IMREAD_UNCHANGED)
        self.assertEqual(img.dtype, np.uint16)
        self.assertEqual(img.shape[:2], (500, 700))
        self.assertTrue(os.path.isfile(d) and os.path.isfile(l_))                     # originales intactas
        with self.assertRaises(ValueError):
            SM.run("pano", [a], SM.out_path(self.tmp, a, "pano"))

    def test_desde_la_tira(self):
        import tests._qt_env  # noqa: F401
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        import studio
        photos = os.path.join(self.tmp, "fotos")
        os.makedirs(photos)
        big = _scene(500, 1500, 5)
        cv2.imwrite(os.path.join(photos, "a.png"), _srgb8(big[:, :900]))
        cv2.imwrite(os.path.join(photos, "b.png"), _srgb8(big[:, 600:]))
        v = studio.StudioView(os.path.join(self.tmp, "cfg"))
        v.open_folder(photos)
        app.processEvents()
        v.film.selectAll()
        self.assertEqual(len(v._targets()), 2)
        w = v.merge_photos("pano", {"projection": "cylindrical"}, ask=False)
        t0 = time.time()
        while not w.isFinished() and time.time() - t0 < 60:
            app.processEvents()
            time.sleep(0.02)
        for _ in range(20):
            app.processEvents()
        self.assertTrue(os.path.isfile(os.path.join(photos, "a-Pano.tif")))
        self.assertEqual([os.path.basename(it.path) for it in v.items], ["a.png", "a-Pano.tif", "b.png"])
        self.assertEqual(os.path.basename(v.cur.path), "a-Pano.tif")
        v.close()


if __name__ == "__main__":
    unittest.main()
