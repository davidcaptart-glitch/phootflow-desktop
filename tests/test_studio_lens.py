"""STUDIO S4: corrección de lente (lens.py): viñeteo, aberración cromática y su lugar en el revelado."""
import os
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lens as LN  # noqa: E402
import studio_engine as SE  # noqa: E402


def _scene(h=900, w=1350, seed=1):
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), np.float32) + 0.2
    for _ in range(80):
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        cv2.rectangle(img, (x, y), (x + 60, y + 40), (0.8, 0.8, 0.8), -1)
    return img


def _with_ca(img, red, blue):
    """La foto con aberración: el rojo se ve `red` pasos mayor, el azul `blue`."""
    out = img.copy()
    out[..., 0] = LN.scale_channel(img[..., 0], 1 / (1 + red * LN.CA_STEP))
    out[..., 2] = LN.scale_channel(img[..., 2], 1 / (1 + blue * LN.CA_STEP))
    return out


class Vineteo(unittest.TestCase):
    def test_un_paso_en_la_esquina(self):
        flat = np.full((200, 300, 3), 0.25, np.float32)
        out = LN.vignette(flat, 100, 50)
        self.assertAlmostEqual(float(out[100, 150, 1]) / 0.25, 1.0, places=3)        # el centro no cambia
        self.assertAlmostEqual(float(out[0, 0, 1]) / 0.25, 2.0, delta=0.04)          # +1 EV en la esquina
        self.assertAlmostEqual(float(LN.vignette(flat, -100, 50)[0, 0, 1]) / 0.25, 0.5, delta=0.01)

    def test_punto_medio(self):
        flat = np.full((200, 300, 3), 0.25, np.float32)
        wide, narrow = LN.vignette(flat, 100, 0), LN.vignette(flat, 100, 100)
        self.assertGreater(float(wide[100, 60, 1]), float(narrow[100, 60, 1]))       # 0 = curva ancha


class Aberracion(unittest.TestCase):
    def test_medir(self):
        img = _scene()
        for red, blue in ((60, -40), (-15, 15), (0, 0), (110, -100)):
            got = LN.estimate_ca(_with_ca(img, red, blue))
            self.assertLessEqual(abs(got[0] - red), 2, (red, got))
            self.assertLessEqual(abs(got[1] - blue), 2, (blue, got))

    def test_corregir_devuelve_la_foto(self):
        img = cv2.GaussianBlur(_scene(), (0, 0), 2)               # sin bordes duros: la interpolación no cuenta
        fixed = LN.chromatic(_with_ca(img, 80, -60), 80, -60)
        bad = _with_ca(img, 80, -60)
        m = (slice(40, -40), slice(40, -40))
        self.assertLess(float(np.abs(fixed[m] - img[m]).mean()), float(np.abs(bad[m] - img[m]).mean()) * 0.4)

    def test_sin_bordes(self):
        self.assertEqual(LN.estimate_ca(np.full((300, 400, 3), 0.3, np.float32)), (0, 0))


class Revelado(unittest.TestCase):
    def test_ajustes_y_render(self):
        for k in (*LN.KEYS, "lens_ca"):
            self.assertIn(k, SE.DEFAULTS)
        self.assertFalse(LN.active(SE.new_settings()))
        lin = np.full((120, 180, 3), 0.18, np.float32)
        base = SE.render(lin, SE.new_settings(), crop=False)
        out = SE.render(lin, SE.new_settings(lens_vig=80), crop=False)
        self.assertGreater(float(out[0, 0].mean()), float(base[0, 0].mean()) + 0.05)
        self.assertAlmostEqual(float(out[60, 90].mean()), float(base[60, 90].mean()), delta=0.01)

    def test_igual_a_cualquier_tamano(self):
        """Coordenadas relativas: la vista reducida se parece a la exportación."""
        img = _with_ca(_scene(), 70, -50)
        s = {"ca_red": 70, "ca_blue": -50, "lens_vig": 40}
        big = LN.lens_stage(img, s)
        small = LN.lens_stage(cv2.resize(img, (675, 450), interpolation=cv2.INTER_AREA), s)
        ref = cv2.resize(big, (675, 450), interpolation=cv2.INTER_AREA)
        self.assertLess(float(np.abs(small - ref).mean()), 0.01)


class Ventana(unittest.TestCase):
    def test_quitar_aberracion(self):
        import shutil
        import tempfile
        import time
        import tests._qt_env  # noqa: F401
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        import studio
        tmp = tempfile.mkdtemp()
        try:
            photos = os.path.join(tmp, "fotos")
            os.makedirs(photos)
            img = _with_ca(cv2.GaussianBlur(_scene(600, 900), (0, 0), 1), 90, -70)
            cv2.imwrite(os.path.join(photos, "a.png"), (np.clip(img, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)[..., ::-1])
            v = studio.StudioView(os.path.join(tmp, "cfg"))
            v.open_folder(photos)
            t0 = time.time()
            while (v.cur is None or v.cur.path not in v._proxy) and time.time() - t0 < 30:
                app.processEvents()
                time.sleep(0.01)
            v.ca_cb.setChecked(True)
            st = v.cur.settings
            self.assertTrue(st["lens_ca"])
            self.assertGreater(st["ca_red"], 40)
            self.assertLess(st["ca_blue"], -30)
            self.assertEqual(v.rows["ca_red"].value(), st["ca_red"])
            v.undo()
            self.assertEqual(v.cur.settings["ca_red"], 0)
            v.prof_cb.setChecked(True)                    # sin datos del objetivo: lo dice y no corrige nada
            self.assertTrue(v.cur.settings["lens_prof"])
            self.assertIsNone(v.cur.settings["lens_prof_data"])
            self.assertIn("objetivo", v.prof_note.text())
            t0 = time.time()
            while time.time() - t0 < 1.5:
                app.processEvents()
                time.sleep(0.02)
            v.close()
            v.deleteLater()
            QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
