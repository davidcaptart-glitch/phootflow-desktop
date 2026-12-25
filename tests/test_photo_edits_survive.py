"""Events: nada de lo que se cambia a mano en una foto se pierde al cerrar y volver a abrir la sesión. Con fotos sintéticas, el análisis
de verdad y la ventana de verdad (otra cada vez, como al volver a abrir el programa)."""
import json
import os
import tempfile
import time
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
import app as A
import cv2
import engine as E
import numpy as np
import review

KEYS = ("keep", "fav", "reviewed", "best", "ev", "angle", "look", "bw_style", "lut_strength", "enhance", "bokeh", "speed", "retouch")


class Survive(unittest.TestCase):
    N = 5

    @classmethod
    def setUpClass(cls):
        cls.qa = A.make_app()
        cls.saved = (A.Main.load_models, A.Main.check_update)
        A.Main.load_models = lambda self: None
        A.Main.check_update = lambda self, manual: None

    @classmethod
    def tearDownClass(cls):
        A.Main.load_models, A.Main.check_update = cls.saved

    def setUp(self):
        self.d = tempfile.mkdtemp()
        rng = np.random.default_rng(5)
        for i in range(self.N):
            a = cv2.resize(rng.uniform(30, 200 - 15 * i, (9, 12, 3)).astype(np.uint8), (900, 640), interpolation=cv2.INTER_CUBIC)
            a = np.clip(a + rng.normal(0, 6, a.shape), 0, 255).astype(np.uint8)
            cv2.imwrite(os.path.join(self.d, f"F{i}.jpg"), a)
        self.wd = os.path.join(self.d, "Editadas", ".phootflow")
        self.mains = []

    def tearDown(self):
        for m in self.mains:
            m.dirty = False
            m.close()

    def wait(self, m, t=90):
        t0 = time.time()
        while m.worker and time.time() - t0 < t:
            self.qa.processEvents()
            time.sleep(0.01)
        self.qa.processEvents()
        self.assertIsNone(m.worker)

    def open(self, values=None, cancel=False):
        """Otra ventana, la misma carpeta."""
        m = A.Main()
        self.mains.append(m)
        m.autosave = True
        m._after_resume = lambda: None          # abriría la revisión y se quedaría esperando
        m.open_session(self.d)
        for k, v in (values or {}).items():
            getattr(m, k).setChecked(v)
        if not m.worker:
            m.start_analyze(False)
        if cancel:
            m.worker.cancel = True
        self.wait(m)
        return m

    def close(self, m):
        with mock.patch.object(A.QMessageBox, "question", side_effect=AssertionError("no tenía que preguntar")):
            self.assertTrue(m.ask_save())

    def row(self, i=1):
        with open(os.path.join(self.wd, "revision.json"), encoding="utf-8") as f:
            return json.load(f)[f"F{i}.jpg"]

    def pick(self, m, i=1):
        m.grid.setCurrentRow(i)
        self.qa.processEvents()
        self.assertIs(m.cur, m.photos[i])
        return m.photos[i]

    def dialog(self, m, i=1):
        """La revisión, abierta en la foto `i`, como la abre la ventana."""
        got = []
        with mock.patch.object(review.ReviewDialog, "exec", lambda d: got.append(d)):
            m.open_review(i)
        return got[0]

    def light(self, m, i=1):
        """Cambia luz y giro en la ventana."""
        ph = self.pick(m, i)
        m.p_ev.setValue(round(ph.ev_auto + 0.7, 2))
        m.p_ang.setValue(3.2)
        return ph

    def test_light_and_tilt_in_the_window(self):
        m = self.open()
        ev, ang = self.light(m).ev, 3.2
        others = [(p.ev, p.angle) for p in m.photos]
        self.close(m)
        m = self.open()
        self.assertAlmostEqual(m.photos[1].ev, ev, places=2)
        self.assertAlmostEqual(m.photos[1].angle, ang, places=2)
        for i in (0, 2, 3, 4):
            self.assertAlmostEqual(m.photos[i].ev, others[i][0], places=3)
            self.assertAlmostEqual(m.photos[i].angle, others[i][1], places=3)
        self.assertNotIn("ev", self.row(2))                    # solo lo puesto a mano
        self.assertNotIn("angle", self.row(2))
        self.close(m)
        self.assertAlmostEqual(self.open().photos[1].ev, ev, places=2)      # y otra vez más

    def test_tilt_in_the_review(self):
        m = self.open()
        d = self.dialog(m)
        ph = d.cur()
        name = ph.name
        d._crop_angle(-4.5, "end")
        m.flush_review()
        d.deleteLater()
        self.close(m)
        self.assertEqual({p.name: p.angle for p in self.open().photos}[name], -4.5)

    def test_every_choice(self):
        m = self.open()
        ph = self.pick(m)
        ph.fix = ["cara"]
        m.p_look.setCurrentIndex(max(1, m.p_look.count() - 1))
        m.on_photo_look(m.p_look.currentText())
        m.on_photo_bw("Alto contraste")
        m.p_lut.setEnabled(True)
        m.p_lut.setValue(35)
        self.light(m)
        ph.fav = True
        ph.enhance = {"detail": True, "faces": False, "light": False, "amount": 60}
        ph.bokeh, ph.retouch, ph.speed = "Medio", E.RETOUCH_NONE, {"amount": 55, "angle": None, "trail": 50}
        ph.crops[E.CUSTOM_CROP] = (0.1, 0.1, 0.8, 0.9)
        ph.best = E.CUSTOM_CROP
        m.set_keep(False)
        want = {k: getattr(ph, k) for k in KEYS}
        crop = ph.crops[E.CUSTOM_CROP]
        self.close(m)
        got = self.open().photos[1]
        self.assertEqual({k: getattr(got, k) for k in KEYS}, want)
        self.assertEqual(got.crops[E.CUSTOM_CROP], crop)

    def test_against_the_session_rules(self):
        """Con «Mejorar con IA» puesto y el recorte automático quitado: lo que se quita o se elige a mano manda al reabrir."""
        m = self.open()
        ph = self.pick(m)
        fmt = next(k for k in ph.crops if k not in ("Original", E.CUSTOM_CROP))
        m.p_fmt.setCurrentText(fmt)
        self.assertEqual(ph.best, fmt)
        for scene in ("Deporte", "Boda"):                      # cambiar el tipo de sesión rehace los sugeridos, no lo elegido
            E.smart_crops(m.photos, scene)
            self.assertEqual(ph.best, fmt)
        ph.enhance = {"detail": True}
        m.on_photo_enhance(False)
        self.close(m)
        ps = [E.Photo(p.path, thumb=b"x", crops=dict(p.crops), fix=["cara"]) for p in m.photos]
        E.load_review(ps, self.wd)
        for p in ps:
            p.best = p.best if p is ps[1] else fmt
        A.SSU.apply_rules(ps, smart_crop=False, auto_enhance=True)
        self.assertEqual((ps[1].best, ps[1].enhance), (fmt, {}))
        self.assertEqual(ps[2].best, "Original")                # a las demás, las reglas de la sesión
        self.assertTrue(ps[2].enhance)

    def test_cancel_halfway_loses_nothing(self):
        m = self.open()
        self.light(m)
        m.set_keep(False)
        self.close(m)
        ev = self.row()["ev"]
        m = self.open(cancel=True)                              # se reabre y se cancela
        self.pick(m, 2)
        m.set_fav(True)                                         # y se toca otra foto
        self.close(m)
        got = self.open().photos
        self.assertEqual((got[1].keep, got[1].ev, got[1].angle, got[2].fav), (False, ev, 3.2, True))

    def test_photo_missing_for_a_while(self):
        """Una foto que ese día no está en la carpeta (o no se puede leer) no pierde lo decidido."""
        m = self.open()
        self.light(m)
        self.close(m)
        a, b = os.path.join(self.d, "F1.jpg"), os.path.join(self.d, "fuera")
        os.replace(a, b)
        m = self.open()
        self.pick(m, 0)
        m.set_fav(True)
        self.close(m)
        os.replace(b, a)
        self.assertEqual(self.open().photos[1].angle, 3.2)

    def test_analysed_again(self):
        m = self.open()
        ev = self.light(m).ev
        self.close(m)
        for n in os.listdir(self.wd):
            if n.startswith("analisis"):
                os.remove(os.path.join(self.wd, n))
        m = self.open()
        self.assertEqual((m.photos[1].ev, m.photos[1].angle), (ev, 3.2))
        m.start_analyze(False)
        self.wait(m)
        self.assertEqual((m.photos[1].ev, m.photos[1].angle), (ev, 3.2))

    def test_unknown_keys_and_old_files(self):
        m = self.open()
        m.save_review(force=True)
        p = os.path.join(self.wd, "revision.json")
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d["F1.jpg"]["de_otra_version"] = {"x": 1}
        d["_meta"]["otra_cosa"] = 7
        old = {k: v for k, v in d["F2.jpg"].items() if k in ("keep", "reviewed", "best")}      # como los de antes
        d["F2.jpg"] = dict(old, keep=False, reviewed=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        m = self.open()
        self.assertFalse(m.photos[2].keep)
        self.pick(m, 0)
        m.set_fav(True)
        self.close(m)
        self.assertEqual(self.row(1)["de_otra_version"], {"x": 1})
        with open(p, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["_meta"]["otra_cosa"], 7)

    def test_damaged_file_is_kept_aside(self):
        m = self.open()
        m.save_review(force=True)
        p = os.path.join(self.wd, "revision.json")
        with open(p, "w", encoding="utf-8") as f:
            f.write('{"F1.jpg": {"keep": fal')
        m = self.open()
        self.pick(m, 0)
        m.set_fav(True)
        self.close(m)
        self.assertTrue([n for n in os.listdir(self.wd) if n.startswith("revision.dañado")])


if __name__ == "__main__":
    unittest.main()
