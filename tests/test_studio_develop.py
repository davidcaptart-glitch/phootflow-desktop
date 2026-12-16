"""Revelado de Studio afinado con LightCraft (S1): propiedades medidas con imágenes sintéticas.

Las cifras de antes y después están en docs/hoja_de_ruta/modulos_pendientes.md (S1); se miden con
`python tools/medir_studio.py`.
"""
import os
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import studio_engine as SE  # noqa: E402


def L(img):
    return 0.2126 * img[..., 0] + 0.7152 * img[..., 1] + 0.0722 * img[..., 2]


def grey(ev):
    y = (0.18 * 2 ** np.asarray(ev, np.float32))
    return np.repeat(y[..., None], 3, -1).astype(np.float32)


def tex(h, w, seed=1, amp=0.3, blur=1.2):
    n = np.random.default_rng(seed).standard_normal((h, w)).astype(np.float32)
    n = cv2.GaussianBlur(n, (0, 0), blur)
    return n / n.std() * amp


def r(x, **kw):
    kw = dict({"sharpen": 0, "nr_color": 0}, **kw)
    extra = {k: kw.pop(k) for k in ("native", "display", "ppl") if k in kw}
    return SE.render(x, SE.new_settings(**kw), **extra)


class Curva(unittest.TestCase):
    def test_monotona_con_cualquier_contraste_blancos_y_negros(self):
        ramp = grey(np.linspace(-10, 4, 900)[None, :].repeat(4, 0))
        for k in ("contrast", "whites", "blacks"):
            for v in (-100, 0, 100):
                for disp in (False, True):
                    o = L(r(ramp, display=disp, **{k: v}))[0]
                    self.assertTrue((np.diff(o) >= -1e-5).all(), (k, v, disp))

    def test_foto_revelada_no_cambia_en_neutro(self):
        x = np.random.default_rng(1).random((40, 60, 3)).astype(np.float32)
        o = r(SE._lin(x), display=True)
        self.assertLess(float(np.abs(o - x).max()), 1e-3)
        # la de un RAW sí lleva la curva base (contraste de partida)
        self.assertGreater(float(np.abs(r(SE._lin(x)) - x).max()), 0.02)

    def test_exposicion_de_un_jpeg_no_quema(self):
        x = np.random.default_rng(2).random((40, 60, 3)).astype(np.float32)
        o = r(SE._lin(x), display=True, exposure=1)
        self.assertLess(float((o >= 0.995).mean()), 0.03)
        self.assertGreater(float(L(o).mean()), float(L(x).mean()))  # pero aclara


class TonoLocal(unittest.TestCase):
    def setUp(self):
        h, w = 240, 480
        ev = np.where(np.arange(w)[None, :] < w // 2, -4.0, 2.0) * np.ones((h, 1))
        self.w = w
        self.img = grey(ev + tex(h, w))

    def test_sombras_aclaran_lo_oscuro_y_no_lo_claro(self):
        n, o = L(r(self.img)), L(r(self.img, shadows=100))
        q = self.w // 4
        self.assertGreater(o[:, q - 40:q + 40].mean(), n[:, q - 40:q + 40].mean() + 0.05)
        self.assertAlmostEqual(o[:, 3 * q].mean(), n[:, 3 * q].mean(), delta=0.01)

    def test_textura_negativa_suaviza_menos_que_la_positiva_realza(self):
        def det(o):
            return L(o)[20:-20, 300:440].std()
        n = det(r(self.img))
        up, down = det(r(self.img, texture=100)) / n, det(r(self.img, texture=-100)) / n
        self.assertGreater(up, 1.2)
        self.assertLess(down, 0.9)
        self.assertGreater(down, 0.55)  # ×0,67 (V13)

    def test_neblina(self):
        x = np.random.default_rng(3).random((60, 90, 3)).astype(np.float32) * 0.5
        hazy = x * 0.5 + 0.45
        c0 = L(r(hazy)).std()
        self.assertGreater(L(r(hazy, dehaze=80)).std(), c0 * 1.2)
        self.assertLess(L(r(hazy, dehaze=-60)).std(), c0 * 0.9)  # negativa: más velo, menos contraste


class Nitidez(unittest.TestCase):
    def test_halo_estrecho_y_detalle_realzado(self):
        w = 1200
        ev = np.where(np.arange(w)[None, :] < w // 2, -1.5, 0.5) * np.ones((60, 1))
        img = cv2.GaussianBlur(grey(ev), (0, 0), 0.8)
        z, o = L(r(img)).mean(0), L(r(img, sharpen=40)).mean(0)
        halo = np.abs(o - z)
        self.assertLess(int((halo > 0.01).sum()), 5)  # antes, 9 px a 24 MP
        self.assertLess(float(halo.max()), 0.03)
        fine = grey(tex(200, 300, 4, 0.3))
        self.assertGreater(L(r(fine, sharpen=40)).std() / L(r(fine)).std(), 1.1)

    def test_detalle_y_mascara(self):
        fine = grey(tex(120, 160, 5, 0.3))
        base = L(r(fine)).std()
        lo = L(r(fine, sharpen=100, sharpen_detail=0)).std() / base
        hi = L(r(fine, sharpen=100, sharpen_detail=100)).std() / base
        self.assertGreater(hi, lo)
        flat = grey(tex(120, 160, 6, 0.02))  # casi liso: la máscara lo deja
        a = L(r(flat, sharpen=100)).std()
        b = L(r(flat, sharpen=100, sharpen_mask=100)).std()
        self.assertLess(b, a)


class VistaYExportacion(unittest.TestCase):
    def test_la_vista_reducida_se_parece_a_la_exportacion_reducida(self):
        rng = np.random.default_rng(7)
        big = grey(tex(600, 900, 8, 0.4, blur=8))  # formas que sobreviven a reducir; el ruido es lo fino
        big = np.maximum(big + rng.standard_normal(big.shape).astype(np.float32) * 0.01, 0)
        small = cv2.resize(big, None, fx=1 / 3, fy=1 / 3, interpolation=cv2.INTER_AREA)
        size = (small.shape[1], small.shape[0])
        ref_big = cv2.resize(r(big), size, interpolation=cv2.INTER_AREA)
        ref_small = r(small, native=900)
        for kw in ({"sharpen": 60}, {"nr_luma": 50}, {"clarity": 60}):
            ef = np.abs(cv2.resize(r(big, **kw), size, interpolation=cv2.INTER_AREA) - ref_big).mean()
            ep = np.abs(r(small, native=900, **kw) - ref_small).mean()
            lo = 0.35 if "nr_luma" in kw else 0.5  # el ruido se promedia al reducir: la vista lo enseña algo menos
            self.assertTrue(lo < ep / ef < 2.0, (kw, ep / ef))


class Presets(unittest.TestCase):
    def test_lightroom_trae_detalle_y_mascara_de_nitidez(self):
        s, _, _ = SE.lightroom_to_settings('<x crs:Sharpness="50" crs:SharpenDetail="40" '
                                           'crs:SharpenEdgeMasking="30"/>')
        self.assertEqual((s["sharpen"], s["sharpen_detail"], s["sharpen_mask"]), (50, 40, 30))


if __name__ == "__main__":
    unittest.main()
