"""Herramientas de STUDIO con parámetros (studio_ai_core): medir, cambiar, varias fotos y comprobar, sin ventana.
Con fotos dibujadas (tests/studio_scenes.py): ninguna es real."""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

import engine as E  # noqa: E402
import studio_ai_core as A  # noqa: E402
import studio_engine as SE  # noqa: E402
import tests.studio_scenes as S  # noqa: E402


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.cfg = os.path.join(cls.dir, "cfg")
        cls.photos = os.path.join(cls.dir, "fotos")
        os.makedirs(cls.photos)
        cls.ctx = {}
        for n, lin, noise in (("bien", S.room(), 0), ("oscura", S.dark(), 1.5), ("torcida", S.crooked(), 0),
                              ("dominante", S.tinted(), 0), ("mar", S.sea(2.4), 0)):
            cls.ctx[n] = A.Ctx(S.save(cls.photos, n + ".jpg", lin, noise))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def m(self, name, **kw):
        return A.measure(SE.new_settings(**kw), self.ctx[name])


class MeasureTest(Base):
    def test_light(self):
        ok, dark = self.m("bien")["tone"], self.m("oscura")["tone"]
        self.assertGreater(ok["median"], 50)
        self.assertLess(dark["median"], 30)
        self.assertGreater(dark["zones"]["shadows"], 60)
        self.assertAlmostEqual(sum(ok["zones"].values()), 100, delta=0.5)
        self.assertLess(ok["grid"][2][1], ok["grid"][0][1])                    # el suelo, más oscuro que la pared
        burnt = self.m("bien", exposure=4)["tone"]
        self.assertGreater(burnt["clipped_highlights"], 5)
        self.assertEqual(ok["clipped_highlights"], 0)
        self.assertGreater(self.m("oscura", exposure=-4.0, blacks=-100)["tone"]["clipped_shadows"], 5)

    def test_cast_and_the_balance_that_removes_it(self):
        self.assertEqual(self.m("bien")["color"]["cast"], "none")
        c = self.m("dominante")["color"]
        self.assertEqual((c["cast"], c["confidence"]), ("warm", "high"))
        fixed = self.m("dominante", temp=c["neutral_temp"], tint=c["neutral_tint"])["color"]
        self.assertEqual(fixed["cast"], "none")
        self.assertLess(fixed["strength"], 1.5)
        self.assertEqual(self.m("bien", tint=-60)["color"]["cast"], "green")
        self.assertEqual(self.m("bien", tint=60)["color"]["cast"], "magenta")
        sea = self.m("mar")["color"]
        self.assertEqual((sea["cast"], sea["confidence"]), ("cool", "low"))    # es el cielo, no la luz
        self.assertIn("cielo", sea["note"])

    def test_tilt(self):
        self.assertAlmostEqual(self.m("bien")["tilt"]["degrees"], 0, delta=0.2)
        t = self.m("torcida")["tilt"]
        self.assertEqual(t["found"], "verticals")
        self.assertAlmostEqual(t["angle"], -3.5, delta=0.3)
        again = self.m("torcida", angle=t["angle"])["tilt"]
        self.assertAlmostEqual(again["degrees"], 0, delta=0.3)
        self.assertAlmostEqual(again["angle"], t["angle"], delta=0.3)          # el total, no lo que falta
        sea = self.m("mar")["tilt"]
        self.assertEqual(sea["found"], "horizon")
        self.assertAlmostEqual(sea["angle"], -2.4, delta=0.3)

    def test_noise_sharpness_and_size(self):
        self.assertGreater(self.m("oscura")["noise"], 5 * self.m("bien")["noise"])
        self.assertLess(self.m("bien", nr_luma=100, sharpen=0, texture=-100)["sharpness"],
                        self.m("bien", sharpen=150)["sharpness"])
        z = self.m("bien", crop=[0, 0, 0.5, 1.0], crop_ratio="Libre")["size"]
        self.assertEqual((z["width"], z["height"], z["output_width"], z["output_height"]), (1500, 1000, 750, 1000))

    def test_skin_from_a_painted_patch(self):
        """Sin caras de nadie: un parche del color de la piel donde el detector (simulado) dice que hay una cara."""
        lin = S.room()
        lin[300:560, 560:760] = (0.42, 0.24, 0.16)
        c = A.Ctx(S.save(self.photos, "piel.jpg", lin))
        k = 1024 / 1500
        row = np.array([[560, 300, 200, 260, 620, 400, 700, 400, 660, 440, 630, 490, 690, 490, 0.95]], np.float32) * k
        row[0, 14] = 0.95
        with mock.patch.object(E, "faces_raw_shared", return_value=row):
            f = A.measure(SE.new_settings(), c)["faces"]
            green = A.measure(SE.new_settings(tint=-100), c)["faces"]
        self.assertEqual(f["count"], 1)
        self.assertEqual(f["faces"][0]["skin"], "ok")
        self.assertEqual(green["faces"][0]["skin"], "green")
        self.assertAlmostEqual(f["faces"][0]["box"][0], 560 / 1500, delta=0.01)
        os.remove(c.path)

    def test_results_are_json_without_paths(self):
        s = SE.new_settings(lut="C:/secreto/mi.cube", exposure=0.5)
        for out in (self.m("bien"), A.read(s, self.ctx["bien"])):
            t = json.dumps(out, ensure_ascii=False)
            self.assertNotIn("secreto", t)
            self.assertNotIn(self.dir.replace("\\", "/")[-12:], t.replace("\\\\", "/"))

    def test_unreadable_photo_says_so_without_the_path(self):
        p = os.path.join(self.dir, "rota.jpg")
        with open(p, "wb") as f:
            f.write(b"no es una foto")
        with self.assertRaises(A.ToolError) as e:
            A.measure(SE.new_settings(), A.Ctx(p))
        self.assertIn("rota.jpg", str(e.exception))
        self.assertNotIn(self.dir, str(e.exception))


class ReadTest(Base):
    def test_read(self):
        s = SE.new_settings(exposure=0.5, hsl_red_h=10, curve_pts=[[0, 0], [0.25, 0.2], [1, 1]], bloom=20)
        before = copy.deepcopy(s)
        r = A.read(s, self.ctx["bien"])
        self.assertEqual(r["sliders"], {"exposure": 0.5, "hsl_red_h": 10})
        self.assertEqual(r["curves"], {"curve_pts": "0:0, 25:20, 100:100"})
        self.assertEqual(r["other"], ["bloom"])
        self.assertEqual(s, before)

    def test_first_opening_like_the_window(self):
        self.assertGreater(A.initial(self.ctx["oscura"])["exposure"], 1.5)
        ph = E.Photo(path=self.ctx["bien"].path, name="bien")
        ph.thumb, ph.ev = b"x", 0.7
        self.assertEqual(A.initial(self.ctx["bien"], ph)["exposure"], 0.7)


class ChangeTest(Base):
    """Cada función devuelve otros ajustes y no toca los que recibe; lo malo da error antes de nada."""
    def setUp(self):
        self.s = SE.new_settings(rating=4, exposure=0.5)
        self.keep = copy.deepcopy(self.s)

    def tearDown(self):
        self.assertEqual(self.s, self.keep)

    def bad(self, fn, *a, says="", **kw):
        with self.assertRaises(A.ToolError) as e:
            fn(self.s, self.ctx["bien"], *a, **kw)
        for w in says.split("|"):
            self.assertIn(w, str(e.exception))

    def diff(self, new):
        return {k: v for k, v in new.items() if v != self.s.get(k)}

    def test_sliders(self):
        c = self.ctx["bien"]
        ch = A.set_sliders(self.s, c, "Luz", A.LIGHT, exposure=1.02, shadows=30)
        self.assertEqual(self.diff(ch.settings), {"exposure": 1.0, "shadows": 30.0})      # al paso del deslizador
        self.assertEqual(ch.label, "Luz: Exposición +1, Sombras +30")
        ch = A.set_sliders(self.s, c, "Luz", A.LIGHT, relative=True, exposure=4.8, contrast=-10)
        self.assertEqual(self.diff(ch.settings), {"exposure": 5.0, "contrast": -10.0})    # suma y se queda en el tope
        self.bad(A.set_sliders, "Luz", A.LIGHT, exposure=9, says="Exposición|-5 a 5")
        self.bad(A.set_sliders, "Luz", A.LIGHT, exposure=float("nan"), says="número")
        self.bad(A.set_sliders, "Luz", A.LIGHT, exposure=True, says="número")
        self.bad(A.set_sliders, "Luz", A.LIGHT, says="Falta qué cambiar|exposure")
        self.bad(A.set_sliders, "Luz", A.LIGHT, temp=5, says="temp|blacks")

    def test_all_sliders_have_a_tool(self):
        """Todo deslizador del panel de Studio, menos los de la lente, se puede mover con una llamada."""
        keys = set(A.LIGHT + A.COLOR + A.PRESENCE + A.TONE_CURVE + A.GRADE + A.CALIBRATION + A.DETAIL + A.EFFECTS
                   + A.GEOMETRY)
        self.assertEqual({c[0] for t, cs in SE.PANELS if t != "Corrección de lente" for c in cs}, keys)

    def test_hsl_and_curves(self):
        c = self.ctx["bien"]
        self.assertEqual(self.diff(A.set_hsl(self.s, c, "blue", saturation=-40).settings), {"hsl_blue_s": -40.0})
        self.bad(A.set_hsl, "azul", hue=5, says="azul|blue")
        ch = A.set_curve(self.s, c, "0:0, 25:20, 75:82, 100:100")
        self.assertEqual(ch.settings["curve_pts"], [[0, 0], [.25, .2], [.75, .82], [1, 1]])
        self.assertEqual(ch.info["points"], "0:0, 25:20, 75:82, 100:100")
        self.assertTrue(SE.is_identity(A.set_curve(ch.settings, c, "").settings["curve_pts"]))
        self.assertEqual(A.set_curve(self.s, c, "0:5,100:95", "red").settings["curve_r"], [[0, .05], [1, .95]])
        for pts, w in (("hola", "entrada:salida"), ("0:0, 120:100", "0 a 100"), ("10:10", "2 a 16"),
                       ("0:0, 50:40, 50:60", "misma entrada")):
            self.bad(A.set_curve, pts, says=w)
        self.bad(A.set_curve, "0:0,100:100", "cyan", says="cyan|green")

    def test_crop(self):
        c = self.ctx["bien"]                                                               # 1500 × 1000
        self.assertEqual(A.set_crop(self.s, c, "1:1").settings["crop"], [0.1667, 0.0, 0.8333, 1.0])
        i = A.set_crop(self.s, c, "4:5", "vertical", center_x=1.0).info
        self.assertEqual((i["output_width"], i["output_height"]), (800, 1000))
        self.assertEqual(i["crop"][2], 1.0)
        i = A.set_crop(self.s, c, "16:9", zoom=2).info
        self.assertAlmostEqual(i["output_width"] / i["output_height"], 16 / 9, delta=0.01)
        self.assertEqual(A.set_crop(self.s, c, "Libre", box="0.1,0.2,0.6,0.9").settings["crop"], [.1, .2, .6, .9])
        self.assertEqual(A.reset_crop(A.set_crop(self.s, c, "1:1").settings, c).settings["crop"], A.FULL)
        self.bad(A.set_crop, "2:1", says="2:1|16:9")
        self.bad(A.set_crop, "Libre", says="box")
        self.bad(A.set_crop, "Libre", box="0,0,2,1", says="cuatro números")
        self.bad(A.set_crop, "Libre", box="0.6,0,0.1,1", says="derecha")
        self.bad(A.set_crop, "1:1", zoom=0, says="zoom")

    def test_geometry(self):
        got = A.auto_geometry(self.s, self.ctx["torcida"], "straighten")
        self.assertAlmostEqual(got.settings["angle"], -3.5, delta=0.3)
        self.assertEqual(A.auto_geometry(self.s, self.ctx["mar"], "straighten").settings, self.s)
        self.assertAlmostEqual(A.auto_geometry(self.s, self.ctx["mar"], "horizon").settings["angle"], -2.4, delta=.3)
        none = A.auto_geometry(self.s, self.ctx["mar"], "vertical")
        self.assertEqual(none.settings, self.s)
        self.assertTrue(none.info["why"])
        s = SE.new_settings(persp_v=20, angle=1)
        off = A.auto_geometry(s, self.ctx["bien"], "off").settings
        self.assertEqual((off["persp_v"], off["angle"]), (0, 1))
        self.bad(A.auto_geometry, "torcer", says="straighten")

    def test_bw_presets_and_luts(self):
        c = self.ctx["bien"]
        new = A.set_bw(dict(self.s, splash=True), c, True, "Noir").settings
        self.assertEqual((new["bw"], new["bw_style"], new["splash"]), (True, "Noir", False))
        self.bad(A.set_bw, True, "Gótico", says="Gótico|Noir")
        a = A.apply_preset(self.s, c, "Moody", self.cfg)
        self.assertEqual(a.info["preset"], "LightCraft · Moody")
        self.assertEqual((a.settings["contrast"], a.settings["exposure"], a.settings["rating"]), (20, 0.5, 4))
        self.bad(A.apply_preset, "Cian y magenta", self.cfg, says="varios|Noche · Color")
        self.bad(A.apply_preset, "nada de nada", self.cfg, says="no hay ninguno")
        SE.save_preset(self.cfg, "Mío", {"contrast": 12, "masks": [{"type": "sky", "adj": {}, "name": "Cielo"}]}, full=False)
        self.assertEqual(len(A.apply_preset(self.s, c, "Mío", self.cfg).settings["masks"]), 1)
        name = next(iter(A.luts(self.cfg)))
        lut = A.set_lut(self.s, c, self.cfg, name, 60)
        self.assertEqual((lut.settings["lut_strength"], lut.info["lut"]), (60.0, name))
        self.assertEqual(A.read(lut.settings, c, A.luts(self.cfg))["lut"], name)
        self.assertEqual(A.set_lut(lut.settings, c, self.cfg, "none").settings["lut"], "")
        self.bad(A.set_lut, self.cfg, "", 50, says="ningún LUT")
        self.bad(A.set_lut, self.cfg, "C:/x.cube", says="no hay ninguno")

    def test_masks(self):
        c = self.ctx["mar"]
        ch = A.add_mask(self.s, c, "sky", exposure=-0.5, saturation=20)
        self.assertGreater(ch.info["area"], 35)
        self.assertLess(ch.info["area"], 60)
        sky = lambda s: float(E._luma(c.render(s, flat=True))[:200].mean())  # noqa: E731
        self.assertLess(sky(ch.settings), sky(self.s) - 0.05)
        two = A.set_mask(ch.settings, c, 0, amount=50, relative=True, exposure=-0.5)
        self.assertEqual((two.settings["masks"][0]["amount"], two.settings["masks"][0]["adj"]["exposure"]), (50.0, -1.0))
        self.assertEqual(ch.settings["masks"][0]["adj"]["exposure"], -0.5)
        self.assertFalse(A.set_mask(two.settings, c, 0, on=False).settings["masks"][0]["enabled"])
        self.assertEqual(A.remove_mask(two.settings, c, 0).settings["masks"], [])
        used = dict(two.settings, grain=20, grain_mask=0)
        with self.assertRaises(A.ToolError):
            A.remove_mask(used, c, 0)
        self.bad(A.set_mask, 3, amount=5, says="ninguna")
        self.bad(A.add_mask, "sky", says="Falta qué cambiar")
        self.bad(A.add_mask, "perro", exposure=1, says="perro|subject")

    def test_person_mask_never_downloads(self):
        import masks as M
        with mock.patch.object(M, "ensure_model", side_effect=AssertionError("descarga")), \
                mock.patch.dict(M._CFG, {"model_dir": os.path.join(self.dir, "vacia")}):
            self.bad(A.add_mask, "subject", exposure=0.5, says="modelo")
        with mock.patch.object(A, "_mask_ready"), mock.patch.object(M, "build_one", return_value=np.zeros((4, 4))):
            self.bad(A.add_mask, "subject", exposure=0.5, says="No se encuentra «Persona»")

    def test_reset_keeps_the_rating(self):
        new = A.reset(self.s)
        self.assertEqual((new["rating"], new["exposure"]), (4, 0))


if __name__ == "__main__":
    unittest.main()
