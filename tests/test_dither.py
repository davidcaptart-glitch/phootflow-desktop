"""Motor común de tramado (dither.py): tonos, difusión por frentes = recorrido clásico, ajustes y salida PNG."""
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dither as DT  # noqa: E402


def ramp(w=400, h=160):
    return np.tile(np.linspace(0, 255, w).astype(np.uint8), (h, 1))


def naive(g, kernel, div):
    """Difusión de error de libro, píxel a píxel (referencia)."""
    h, w = g.shape
    b = g.astype(np.float64).copy()
    out = np.zeros((h, w), bool)
    for y in range(h):
        for x in range(w):
            old = b[y, x]
            on = old < 0.5
            out[y, x] = on
            e = old - (0.0 if on else 1.0)
            for dy, dx, wt in kernel:
                yy, xx = y + dy, x + dx
                if 0 <= yy < h and 0 <= xx < w:
                    b[yy, xx] += e * wt / div
    return out


class TestDither(unittest.TestCase):
    def test_frentes_igual_que_el_recorrido_clasico(self):
        g = np.random.default_rng(7).random((23, 41)).astype(np.float32)
        for m, (k, div) in DT.KERNELS.items():
            np.testing.assert_array_equal(DT._diffuse(g, k, div), naive(g, k, div), err_msg=m)

    def test_todos_los_metodos_conservan_el_tono(self):
        for m in DT.METHODS:
            r = DT.process(ramp(), {"method": m, "dpi": 254}, (40, 16))
            self.assertEqual(r.px, (400, 160))
            cols = 1 - r.image.mean(0) / 255
            self.assertAlmostEqual(r.coverage, 0.5, delta=0.02, msg=m)
            self.assertGreater(cols[:40].mean(), 0.9, m)     # lo negro se graba
            self.assertLess(cols[-40:].mean(), 0.1, m)       # lo blanco no
            self.assertAlmostEqual(cols[190:210].mean(), 0.5, delta=0.1, msg=m)
            if m != "grayscale":
                self.assertTrue(set(np.unique(r.image)) <= {0, 255}, m)
                self.assertTrue(r.binary)
        self.assertFalse(DT.process(ramp(), {"method": "grayscale"}, (40, 16)).binary)

    def test_resolucion_de_salida_y_tamano_real(self):
        r = DT.process(ramp(), {"dpi": 508}, (25.4, 10))
        self.assertEqual(r.px, (508, 200))
        self.assertAlmostEqual(DT.line_interval_mm(254), 0.1)
        prev = DT.process(ramp(), {"dpi": 1000}, (100, 100), max_px=250_000)
        self.assertTrue(prev.scaled)
        self.assertLessEqual(prev.px[0] * prev.px[1], 252_000)
        with self.assertRaises(ValueError):
            DT.process(ramp(), {"dpi": 1270}, (3000, 3000))
        with self.assertRaises(ValueError):
            DT.process(ramp(), {}, (0, 10))

    def test_transparente_invertir_reflejar(self):
        rgba = np.zeros((50, 100, 4), np.uint8)   # negro pero transparente: no se graba
        self.assertEqual(DT.process(rgba, {"method": "threshold"}, (10, 5)).coverage, 0.0)
        half = np.zeros((50, 100), np.uint8)
        half[:, 50:] = 255
        r = DT.process(half, {"method": "threshold", "dpi": 254}, (10, 5))
        self.assertEqual((r.image[:, 0].max(), r.image[:, -1].min()), (0, 255))
        r = DT.process(half, {"method": "threshold", "invert": True, "dpi": 254}, (10, 5))
        self.assertEqual((r.image[:, 0].min(), r.image[:, -1].max()), (255, 0))
        r = DT.process(half, {"method": "threshold", "mirror": True, "dpi": 254}, (10, 5))
        self.assertEqual((r.image[:, 0].min(), r.image[:, -1].max()), (255, 0))

    def test_ajustes_se_sanean_y_puntos_de_partida(self):
        s = DT.clean({"method": "nada", "dpi": 5, "contrast": 900, "white": 0, "black": 200, "futuro": 1})
        self.assertEqual((s["method"], s["dpi"], s["contrast"], s["futuro"]), ("jarvis", 50.0, 100.0, 1))
        self.assertGreater(s["white"], s["black"])
        p = DT.preset("inverted", {"dpi": 318, "mirror": True, "method": "floyd"})
        self.assertEqual((p["dpi"], p["mirror"], p["invert"], p["method"]), (318, True, True, "atkinson"))
        dark = DT.process(ramp(), {"method": "threshold", "brightness": -60}, (40, 16)).coverage
        light = DT.process(ramp(), {"method": "threshold", "brightness": 60}, (40, 16)).coverage
        self.assertGreater(dark, 0.6)
        self.assertLess(light, 0.4)

    def test_png_de_1_bit_con_sus_ppp(self):
        from PIL import Image
        d = tempfile.mkdtemp()
        try:
            r = DT.process(ramp(), {"dpi": 254}, (40, 16))
            p = DT.save_png(r, os.path.join(d, "a.png"))
            with Image.open(p) as im:
                self.assertEqual((im.mode, im.size), ("1", (400, 160)))
                self.assertAlmostEqual(im.info["dpi"][0], 254, places=0)
            g = DT.process(ramp(), {"method": "grayscale"}, (40, 16))
            with Image.open(DT.save_png(g, os.path.join(d, "g.png"))) as im:
                self.assertEqual(im.mode, "L")
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
