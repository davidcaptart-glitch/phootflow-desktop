"""fx_engine: Real-ESRGAN reduciendo cada bloque al vuelo da lo mismo que ampliar ×4 entero y reducir después."""
import math
import os
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fx_engine as FX  # noqa: E402


class Fake:
    """Amplía ×4 con una respuesta no lineal que depende del bloque entero (así una costura se notaría)."""
    def run(self, _o, feed):
        t = feed["image"][0].transpose(1, 2, 0)
        y = cv2.resize(t, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
        y = y + 0.05 * np.sin(y * 9.0) + 0.02 * float(t.mean())
        return [y.transpose(2, 0, 1)[None].astype(np.float32)]


def old_x4(rgb):
    """`_esrgan_x4` antes del cambio (salida ×4 entera)."""
    sess = FX._session()
    H, W = rgb.shape[:2]
    S = FX.TILE - 2 * FX.PAD
    P = FX.PAD
    ny, nx = math.ceil(H / S), math.ceil(W / S)
    pad = cv2.copyMakeBorder(np.clip(rgb, 0, 1).astype(np.float32), P, ny * S - H + P, P, nx * S - W + P,
                             cv2.BORDER_REFLECT_101)
    out = np.zeros((ny * S * 4, nx * S * 4, 3), np.float32)
    for i in range(ny):
        for j in range(nx):
            t = pad[i * S:i * S + FX.TILE, j * S:j * S + FX.TILE].transpose(2, 0, 1)[None]
            y = sess.run(None, {"image": np.ascontiguousarray(t)})[0][0].transpose(1, 2, 0)
            out[i * S * 4:(i + 1) * S * 4, j * S * 4:(j + 1) * S * 4] = y[P * 4:(P + S) * 4, P * 4:(P + S) * 4]
    return np.clip(out[:H * 4, :W * 4], 0, 1)


def old_upscale(rgb, factor):
    h, w = rgb.shape[:2]
    tw, th = int(round(w * factor)), int(round(h * factor))
    big = old_x4(rgb)
    big = big if (tw, th) == (big.shape[1], big.shape[0]) else cv2.resize(big, (tw, th), interpolation=cv2.INTER_AREA)
    return FX.keep_color(big, rgb)


class Bloques(unittest.TestCase):
    def setUp(self):
        FX._UP["session"] = Fake()
        self._ready = FX.upscaler_ready
        FX.upscaler_ready = lambda: True
        rng = np.random.default_rng(3)
        self.img = cv2.GaussianBlur(rng.random((157, 263, 3)).astype(np.float32), (0, 0), 2)

    def tearDown(self):
        FX._UP["session"] = None
        FX.upscaler_ready = self._ready

    def test_igual_que_antes(self):
        for f in (1, 2, 3, 4, 2.5):
            new = FX.upscale(self.img, f)
            ref = np.clip(old_upscale(self.img, f), 0, 1)
            self.assertEqual(new.shape, ref.shape, f)
            self.assertLess(float(np.abs(new - ref).max()), 1e-5, f)

    def test_escala_por_bloques(self):
        self.assertEqual(FX._tile_scale(157, 263, (526, 314)), 0.5)
        self.assertEqual(FX._tile_scale(157, 263, (789, 471)), 0.75)
        self.assertIsNone(FX._tile_scale(157, 263, (658, 392)))      # ×2,5 con lados impares: no se alinea
        self.assertIsNone(FX._tile_scale(157, 263, (500, 314)))      # escala distinta en cada eje

    def test_enfocar_igual(self):
        img = self.img[:156, :262]                                   # lados pares: va por bloques
        h, w = img.shape[:2]
        small = cv2.resize(img, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        ref = cv2.resize(old_x4(small), (w, h), interpolation=cv2.INTER_AREA)
        ref = np.clip(img + (ref - img) * 0.6, 0, 1)
        self.assertLess(float(np.abs(FX.enhance_detail(img, 0.6) - ref).max()), 1e-5)


class Color(unittest.TestCase):
    """`keep_color`: la foto ampliada conserva el color y la luz de la de partida, sin costuras entre franjas."""

    def setUp(self):
        r = np.random.default_rng(2)
        self.src = np.clip(cv2.GaussianBlur(r.random((90, 130, 3)).astype(np.float32), (0, 0), 4) * 3 - 1, 0.1, 0.9)

    def test_quita_el_tinte_y_deja_el_detalle(self):
        big = cv2.resize(self.src, (325, 225), interpolation=cv2.INTER_LINEAR)
        yy, xx = np.mgrid[:225, :325]
        fine = (((xx + yy) % 2) * 0.04 - 0.02).astype(np.float32)[..., None]
        got = FX.keep_color(big + np.float32([0.04, -0.02, 0.03]) + fine, self.src)
        self.assertLess(float(np.abs((got - fine - big).mean((0, 1))).max()), 0.002)
        self.assertGreater(float(np.std(got - cv2.GaussianBlur(got, (0, 0), 1.5))), 0.015)

    def test_franjas_iguales_y_tamanos_raros(self):
        for W, H in ((260, 180), (333, 201), (130, 90)):
            big = np.clip(cv2.resize(self.src, (W, H)) + 0.03, 0, 1)
            a, b = FX.keep_color(big.copy(), self.src, rows=7), FX.keep_color(big.copy(), self.src, rows=10 ** 6)
            self.assertLess(float(np.abs(a - b).max()), 1e-6)
        one = np.full((1, 1, 3), 0.5, np.float32)
        self.assertEqual(FX.keep_color(np.full((4, 4, 3), 0.6, np.float32), one).shape, (4, 4, 3))


if __name__ == "__main__":
    unittest.main()
