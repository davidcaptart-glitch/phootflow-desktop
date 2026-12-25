"""S7: espacio de trabajo amplio en Studio y espacio de salida con su ICC.

Lo primero que se comprueba es que Events no cambia: `dcp.apply` y `engine.load_linear` por defecto dan lo mismo
que antes (bit a bit contra una copia del código de antes) y `SE.render` sin `ws` es el de siempre.
"""
import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import color_spaces as CS  # noqa: E402
import dcp  # noqa: E402
import studio_engine as SE  # noqa: E402
from tests.test_dcp import write_dcp  # noqa: E402


def _old_apply(cam, pr, neutral, strip=768):
    """`dcp.apply` tal como era antes de S7 (copia literal)."""
    import cv2
    m, g = dcp.camera_to_prophoto(pr, neutral)
    hsm = None
    if pr.hsm[0] is not None or pr.hsm[1] is not None:
        a, b = pr.hsm
        hsm = (dcp._mix(a, b, g) if a is not None and b is not None and a.shape == b.shape else (a if a is not None else b))
        hsm = hsm.astype(np.float32)
    gain = float(2.0 ** pr.exposure)
    m = m.astype(np.float32)
    to_srgb = dcp.PROPHOTO_TO_SRGB.astype(np.float32)
    out = np.empty_like(cam, dtype=np.float32)
    for y0 in range(0, cam.shape[0], strip):
        pp = cv2.transform(np.ascontiguousarray(cam[y0:y0 + strip], np.float32), m)
        np.maximum(pp, 0, out=pp)
        if hsm is not None:
            pp = dcp._apply_table(pp, hsm, pr.hsm_srgb)
        if gain != 1.0:
            pp *= gain
        if pr.look is not None:
            pp = dcp._apply_table(pp, pr.look, pr.look_srgb)
        out[y0:y0 + strip] = np.clip(cv2.transform(pp, to_srgb), 0, 1)
    return out


def _wide_green():
    """Un verde saturado que sRGB no alcanza, en sRGB lineal sin recortar (un canal negativo)."""
    pp = np.array([0.05, 0.55, 0.05], np.float32)
    return CS.convert(pp[None, None, :], "prophoto", "srgb")[0, 0]


class Events(unittest.TestCase):
    """Lo que usa Events por defecto, igual que antes."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _profile(self, hsm=False):
        fm = [[0.7, 0.2, 0.1], [0.25, 0.7, 0.05], [0.0, 0.1, 0.9]]
        cm = [[1.2, -0.2, 0.0], [-0.3, 1.3, 0.0], [0.0, -0.1, 1.1]]
        table = None
        if hsm:
            dims = (6, 4, 1)
            vals = []
            for h in range(dims[0]):
                for s_ in range(dims[1]):
                    vals += [8.0 * np.sin(h), 1.0 + 0.1 * s_, 0.95]
            table = (dims, np.array(vals, np.float32))
        p = os.path.join(self.tmp, f"p{int(hsm)}.dcp")
        write_dcp(p, "Prueba Cam", "Perfil", fm, cm, hsm=table)
        return dcp.read(p)

    def test_dcp_apply_por_defecto_igual(self):
        rng = np.random.default_rng(4)
        cam = (rng.random((300, 210, 3)) * 1.4).astype(np.float32)
        for hsm in (False, True):
            pr = self._profile(hsm)
            neutral = np.array([0.55, 1.0, 0.7])
            self.assertTrue(np.array_equal(dcp.apply(cam, pr, neutral), _old_apply(cam, pr, neutral)))
            self.assertTrue(np.array_equal(dcp.apply(cam, pr, neutral, clip=True), _old_apply(cam, pr, neutral)))

    def test_dcp_sin_recortar(self):
        rng = np.random.default_rng(5)
        cam = (rng.random((120, 90, 3)) * 0.8).astype(np.float32)
        cam[:20] = [0.02, 0.9, 0.05]  # muy saturado: fuera de sRGB
        pr = self._profile()
        neutral = np.array([0.55, 1.0, 0.7])
        wide = dcp.apply(cam, pr, neutral, clip=False)
        self.assertLess(float(wide.min()), -0.01)        # conserva lo que sRGB no alcanza
        clipped = dcp.apply(cam, pr, neutral)
        inside = (wide.min(-1) >= 0) & (wide.max(-1) <= 1)
        self.assertTrue(inside.any())
        self.assertLess(float(np.abs(wide[inside] - clipped[inside]).max()), 1e-6)  # dentro de sRGB, lo mismo

    def test_load_linear_sin_raw_igual(self):
        import cv2

        import engine as E
        img = (np.random.default_rng(1).random((40, 60, 3)) * 255).astype(np.uint8)
        p = os.path.join(self.tmp, "a.png")
        cv2.imwrite(p, img)
        a = E.load_linear(p, half=False)
        b = E.load_linear(p, half=False, clip=False)
        self.assertTrue(np.array_equal(a, b))

    def test_render_por_defecto(self):
        rng = np.random.default_rng(2)
        lin = (rng.random((80, 100, 3)) ** 2.2).astype(np.float32)
        for kw in ({}, {"saturation": 30, "hsl_red_s": 40, "contrast": 20}):
            a = SE.render(lin, SE.new_settings(**kw), seed=1)
            b = SE.render(lin, SE.new_settings(ws="srgb", **kw), seed=1, out_space="srgb")
            self.assertTrue(np.array_equal(a, b))


class Amplio(unittest.TestCase):
    def test_icc_igual_que_littlecms(self):
        from PIL import Image, ImageCms
        px = np.random.default_rng(3).integers(0, 256, (32, 32, 3), dtype=np.uint8)
        srgb = ImageCms.createProfile("sRGB")
        for e in CS.OUTPUT:
            prof = ImageCms.ImageCmsProfile(io.BytesIO(CS.icc(e)))
            xf = ImageCms.buildTransform(srgb, prof, "RGB", "RGB", renderingIntent=1)
            got = np.asarray(ImageCms.applyTransform(Image.fromarray(px), xf)).astype(float) / 255
            mine = CS.encode(CS.convert(CS.decode(px / 255.0, "srgb").astype(np.float32), "srgb", e), e)
            self.assertLess(float(np.abs(got - mine).max()), 1.5 / 255, e)

    def test_gris_sigue_gris(self):
        g = np.full((1, 1, 3), 0.3, np.float32)
        for e in CS.WORKING:
            self.assertLess(float(np.ptp(CS.convert(g, "srgb", e))), 1e-5, e)
            self.assertAlmostEqual(float(CS.luma_row(e).sum()), 1.0, 4)

    def test_dentro_de_srgb_casi_igual(self):
        rng = np.random.default_rng(6)
        lin = (rng.random((90, 120, 3)) ** 2.2 * 0.8).astype(np.float32)
        for kw in ({}, {"exposure": 0.5, "shadows": 30, "clarity": 20, "saturation": 20, "temp": 15}):
            a = SE.render(lin, SE.new_settings(**kw), seed=1)
            b = SE.render(lin, SE.new_settings(ws="prophoto", **kw), seed=1)
            self.assertLess(float(np.abs(a - b).mean()), 0.01, kw)

    def test_color_fuera_de_srgb_llega_a_la_salida(self):
        lin = np.empty((24, 24, 3), np.float32)
        lin[:] = _wide_green() * 0.6
        lin[:, :8] = 0.18
        wide = SE.render(lin, SE.new_settings(ws="prophoto"), out_space="prophoto")
        back = CS.convert(CS.decode(wide, "prophoto").astype(np.float32), "prophoto", "srgb")
        self.assertLess(float(back[:, 12:].min()), -0.01)            # sigue fuera de sRGB
        narrow = SE.render(np.clip(lin, 0, 1), SE.new_settings(), out_space="prophoto")
        back2 = CS.convert(CS.decode(narrow, "prophoto").astype(np.float32), "prophoto", "srgb")
        self.assertGreater(float(back2[:, 12:].min()), -0.003)       # sRGB recorta al cargar
        self.assertLess(float(np.abs(back[:, :5] - back2[:, :5]).max()), 1e-4)  # el gris, igual (lejos del borde)

    def test_saturacion_sin_recortar(self):
        """Con espacio amplio, bajar la saturación de un color que se sale da otro color que en sRGB."""
        lin = np.empty((8, 8, 3), np.float32)
        lin[:] = _wide_green() * 0.5
        s_w = SE.render(lin, SE.new_settings(ws="prophoto", saturation=-40))
        s_n = SE.render(np.clip(lin, 0, 1), SE.new_settings(saturation=-40))
        self.assertGreater(float(np.abs(s_w - s_n).max()), 0.01)

    def test_exportar_con_icc(self):
        import cv2
        from PIL import Image
        tmp = tempfile.mkdtemp()
        try:
            src = os.path.join(tmp, "f.png")
            cv2.imwrite(src, (np.random.default_rng(1).random((50, 70, 3)) * 255).astype(np.uint8))
            s = SE.new_settings(ws="prophoto")
            for nm, sp in (("a.jpg", "p3"), ("b.tif", "prophoto"), ("c.jpg", "srgb")):
                out = SE.export(src, s, os.path.join(tmp, nm), out_space=sp)
                r = cv2.imread(out, cv2.IMREAD_UNCHANGED)
                self.assertEqual(r.shape[:2], (50, 70))
                self.assertEqual(r.dtype, np.uint16 if nm.endswith(".tif") else np.uint8)
                with Image.open(out) as im:
                    icc = im.info.get("icc_profile") or b""
                if sp != "srgb":
                    self.assertEqual(icc, CS.icc(sp))
                else:
                    self.assertTrue(icc)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_ws_fuera_de_presets(self):
        self.assertIn("ws", SE.PRESET_KEYS_EXCLUDED)


class Ventana(unittest.TestCase):
    def setUp(self):
        import tests._qt_env  # noqa: F401
        from PySide6.QtCore import QSettings

        import color_prefs as CP
        tests_env = sys.modules["tests._qt_env"]
        self.app = tests_env.app()
        self.tmp = tempfile.mkdtemp()
        self.q = QSettings(os.path.join(self.tmp, "p.ini"), QSettings.IniFormat)
        self.patch = mock.patch.object(CP, "_q", lambda: self.q)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_preferencias(self):
        import color_prefs as CP
        self.assertEqual(CP.work_space(), "srgb")
        self.assertEqual(CP.out_space(), "srgb")
        CP.set_work_space("prophoto")
        CP.set_out_space("rec2020")  # no vale para la salida
        self.assertEqual(CP.work_space(), "prophoto")
        self.assertEqual(CP.out_space(), "srgb")
        CP.set_out_space("adobe")
        self.assertEqual(CP.out_space(), "adobe")

    def test_ajustes(self):
        import app_settings_ui as ASU
        import color_prefs as CP
        scr = ASU.SettingsScreen(self.tmp)
        scr.show_section("color")
        self.assertEqual(scr.current, "color")
        i = scr.w_ws.findData("p3")
        scr.w_ws.setCurrentIndex(i)
        self.assertEqual(CP.work_space(), "p3")
        scr.w_out.setCurrentIndex(scr.w_out.findData("prophoto"))
        self.assertEqual(CP.out_space(), "prophoto")
        self.assertTrue(scr.highlight("out_space"))
        CP.set_work_space("adobe")
        scr._refresh_color()
        self.assertEqual(scr.w_ws.currentData(), "adobe")
        scr.deleteLater()

    def test_studio(self):
        import time

        import cv2

        import color_prefs as CP
        import studio
        CP.set_work_space("prophoto")
        photos = os.path.join(self.tmp, "fotos")
        os.makedirs(photos)
        cv2.imwrite(os.path.join(photos, "a.png"), np.full((60, 90, 3), 120, np.uint8))
        v = studio.StudioView(os.path.join(self.tmp, "cfg"))
        v.open_folder(photos)
        got = []
        v.rendered.connect(lambda n, im, info, draft: got.append(im))
        t0 = time.time()
        while not [g for g in got if g is not None] and time.time() - t0 < 20:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertTrue([g for g in got if g is not None])
        it = v.cur
        self.assertEqual(it.settings["ws"], "prophoto")            # foto nueva: el de Ajustes
        lin, _before, wide = v._proxy[it.path]
        self.assertIs(v._proxy_lin(it.path, it.settings), wide[1])
        self.assertIs(v._proxy_lin(it.path, SE.new_settings()), lin)
        v.set_work_space("srgb")
        self.assertEqual(it.settings["ws"], "srgb")
        v.undo()
        self.assertEqual(v.cur.settings["ws"], "prophoto")
        v.close()


class Proxy(unittest.TestCase):
    """La vista de Studio parte del mismo lineal que la exportación; en sRGB, del de siempre (HEAD)."""

    def setUp(self):
        import tests._qt_env  # noqa: F401
        self.app = sys.modules["tests._qt_env"].app()
        self.tmp = tempfile.mkdtemp()
        self.pr = Events._profile(self)
        self.neutral = np.array([0.55, 1.0, 0.7])
        rng = np.random.default_rng(7)
        cam = (rng.random((300, 450, 3)) * 0.9).astype(np.float32)
        cam[:60] = [0.02, 1.6, 0.05]      # verde saturado fuera de sRGB, con ProPhoto > 1
        cam[60:120] = [2.0, 1.8, 1.9]     # luz quemada: ProPhoto > 1 en los tres
        cam[120:150, :, 0] = 0.0          # sin rojo: canal negativo en sRGB
        self.cam = cam
        self.path = os.path.join(self.tmp, "a.png")
        open(self.path, "wb").close()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _fake_load(self, path, half, rebuild_highlights=False, clip=True):
        """`engine.load_linear` de un RAW con perfil DCP: los datos de cámara sintéticos por `dcp.apply`."""
        return dcp.apply(self.cam, self.pr, self.neutral, clip=clip)

    def _view(self):
        import studio
        v = studio.StudioView.__new__(studio.StudioView)
        from collections import OrderedDict
        v._proxy, v._native = OrderedDict(), {}
        v.proxy_ready = mock.Mock()
        return v, studio

    def test_proxy_srgb_igual_que_antes(self):
        import cv2

        import engine as E
        v, studio = self._view()
        with mock.patch.object(E, "load_linear", self._fake_load), mock.patch.object(studio, "FULL_PX", 200):
            studio.StudioView._load_proxy(v, self.path)
            lin, before, wide = v._proxy[self.path]
            self.assertIsNone(wide)                                 # el amplio solo si hace falta
            # HEAD: E.load_linear(half=True) (= el dcp.apply de antes) -> reducir -> float32
            ref = _old_apply(self.cam, self.pr, self.neutral)
            f = 200 / max(ref.shape[:2])
            ref = cv2.resize(ref, None, fx=f, fy=f, interpolation=cv2.INTER_AREA).astype(np.float32)
            self.assertTrue(np.array_equal(lin, ref))
            ref_before = SE.render(ref, SE.new_settings(), crop=False, **v._dev(self.path))
            self.assertTrue(np.array_equal(before, ref_before))
            self.assertIs(v._proxy_lin(self.path, SE.new_settings()), lin)
            # al pasar a ProPhoto se carga el amplio y el de siempre no cambia
            w = v._proxy_lin(self.path, SE.new_settings(ws="prophoto"))
            self.assertLess(float(w.min()), -0.01)
            self.assertIs(v._proxy[self.path][0], lin)
            self.assertIs(v._proxy[self.path][2][1], w)

    def test_vista_y_exportacion_mismo_lineal(self):
        import cv2

        import engine as E
        v, studio = self._view()
        with mock.patch.object(E, "load_linear", self._fake_load), mock.patch.object(studio, "FULL_PX", 200):
            studio.StudioView._load_proxy(v, self.path, wide=True)
            for ws in ("srgb", "prophoto"):
                s = SE.new_settings(ws=ws)
                exp = SE.load_for(self.path, s, half=True)          # lo que carga la exportación
                f = 200 / max(exp.shape[:2])
                exp = cv2.resize(exp, None, fx=f, fy=f, interpolation=cv2.INTER_AREA).astype(np.float32)
                self.assertTrue(np.array_equal(v._proxy_lin(self.path, s), exp), ws)

    def test_revision_de_events_carga_con_load_for(self):
        import types

        import review
        calls = []

        def spy(path, s, half, rebuild_highlights=False):
            calls.append((path, SE.is_wide(s), half))
            return np.zeros((20, 30, 3), np.float32)

        f = types.SimpleNamespace()
        ph = types.SimpleNamespace(path=self.path)
        with mock.patch.object(SE, "load_for", spy), mock.patch.object(SE, "zone", lambda lin, s, box, path: lin):
            for ws in ("srgb", "prophoto", "prophoto"):
                review.ReviewDialog._studio_tile(f, ph, SE.new_settings(ws=ws), (0, 0, 1, 1))
        self.assertEqual(calls, [(self.path, False, False), (self.path, True, False)])  # el segundo, de caché


if __name__ == "__main__":
    unittest.main()
