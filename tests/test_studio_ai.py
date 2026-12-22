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


if __name__ == "__main__":
    unittest.main()
