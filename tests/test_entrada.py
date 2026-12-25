"""La entrada de siete pasos (`entrada`, `entrada_descargas`): cuándo sale, lo recomendado sin pisar lo elegido, el
resumen y las descargas (nada baja hasta pulsar; parar, seguir y lo pendiente al volver)."""
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import entrada as EN  # noqa: E402
import entrada_descargas as ED  # noqa: E402
from storage import config as SC  # noqa: E402
from storage import setup as SU  # noqa: E402


class FakeSettings(dict):
    def value(self, k, d=None, type=None):  # noqa: A002
        return self.get(k, d)

    def setValue(self, k, v):
        self[k] = v

    def contains(self, k):
        return k in self


class EntradaTest(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.s = FakeSettings()

    def decide(self, mode="local"):
        c = SC.load(self.cfg)
        SU.set_mode(c, mode)
        SC.save(self.cfg, c)

    def test_new_person_sees_everything_until_step_one(self):
        self.assertEqual(EN.at_open(self.s, self.cfg), "new")
        self.assertTrue(EN.warn_at_close(self.cfg))
        self.decide()
        self.assertFalse(EN.warn_at_close(self.cfg))
        self.assertEqual(EN.at_open(self.s, self.cfg), "new")       # decidido, pero sin terminar: vuelve entera
        EN.finish(self.s, self.cfg)
        self.assertIsNone(EN.at_open(self.s, self.cfg))

    def test_returning_person_only_step_one(self):
        self.s["first_run/done"] = "1"                               # la bienvenida de tres pasos
        self.s["welcome_style"] = "search"
        self.assertEqual(EN.at_open(self.s, self.cfg), "returning")
        self.decide("hybrid")
        self.assertIsNone(EN.at_open(self.s, self.cfg))              # el resto, como lo tenía
        EN.apply_recommended(self.s)
        self.assertEqual(self.s["welcome_style"], "search")          # no se pisa lo elegido

    def test_recommended_and_faces_on(self):
        put = EN.apply_recommended(self.s)
        self.assertIn(EN.FACES_KEY, put)
        self.assertIs(self.s[EN.FACES_KEY], True)                     # D-348
        self.assertEqual(self.s["ai/mode"], "hybrid")
        self.assertEqual(EN.apply_recommended(self.s), [])

    def test_finish_without_insights_answer_is_all_off(self):
        import insights_consent as IC
        EN.finish(self.s, self.cfg)
        self.assertFalse(IC.needs_asking(self.cfg))
        self.assertFalse(any(IC.perms(self.cfg).values()))
        import first_run as FR
        self.assertEqual(FR.steps(self.s, self.cfg), [])             # la de tres pasos ya no sale

    def test_summary_reads_the_real_settings(self):
        self.decide("local")
        EN.apply_recommended(self.s)
        self.s["user_name"] = "Ana"
        rows = dict((q, v) for _k, q, v in EN.summary(self.s, self.cfg))
        self.assertTrue(rows["Dónde trabajas"].startswith("Solo en este equipo"))
        self.assertIn("solo en este equipo", rows["Copias de seguridad"])
        self.assertIn("Ana", rows["Lo que entregas"])
        self.assertIn("Caras encendidas", rows["Privacidad"])
        self.assertEqual(len(EN.summary(self.s, self.cfg)), 7)


class DescargasTest(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.calls = []
        self.gate = threading.Event()
        self.gate.set()

    def fake(self, mid, cfg, progress=None):
        """Escribe el modelo como lo haría su módulo."""
        self.gate.wait(5)
        if mid == "boom":
            raise OSError("sin red")
        self.calls.append(mid)
        m = ED._model(mid)
        for f in m.files:
            p = os.path.join(cfg, "modelos", f)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(b"x" * 200_000)
        if progress:
            progress(1, 1)
        return ""

    def wait(self, d):
        for _ in range(200):
            if not d.running():
                return
            time.sleep(0.02)

    def test_nothing_until_pressed_then_done(self):
        d = ED.Downloads(self.cfg, self.fake)
        self.assertEqual(self.calls, [])
        self.assertEqual(ED.size_mb(self.cfg, "remove"), 208)
        self.assertIsNone(d.start(["remove"]))
        self.wait(d)
        self.assertEqual(self.calls, ["lama"])
        self.assertEqual(d.state("remove")[0], "done")
        self.assertEqual(ED.missing(self.cfg, "remove"), [])
        self.assertEqual(d.pending_saved(), [])

    def test_faces_missing_until_basic(self):
        self.assertEqual(ED.faces_missing(self.cfg), 39)
        d = ED.Downloads(self.cfg, self.fake)
        d.start(["basic"])
        self.wait(d)
        self.assertEqual(ED.faces_missing(self.cfg), 0)

    def test_cut_keeps_pending_and_resumes(self):
        def broken(mid, cfg, progress=None):
            raise OSError("sin red")
        d = ED.Downloads(self.cfg, broken)
        d.start(["cutout"])
        self.wait(d)
        self.assertEqual(d.state("cutout")[0], "error")
        self.assertIn("Se cortó", d.state("cutout")[2])
        self.assertEqual(d.pending_saved(), ["cutout"])              # al volver a abrir, sigue
        d2 = ED.Downloads(self.cfg, self.fake)
        self.assertEqual(d2.resume(), ["cutout"])
        self.wait(d2)
        self.assertEqual(d2.state("cutout")[0], "done")

    def test_stop_waiting_one(self):
        self.gate.clear()
        d = ED.Downloads(self.cfg, self.fake)
        d.start(["remove", "cutout"])
        d.stop("cutout")
        self.gate.set()
        self.wait(d)
        self.assertEqual(self.calls, ["lama"])
        self.assertEqual(d.state("cutout")[0], "stopped")

    def test_no_room_says_so_and_does_not_start(self):
        from unittest import mock
        with mock.patch.object(SU, "free_space", return_value=90 * ED.MB):
            d = ED.Downloads(self.cfg, self.fake)
            why = d.start(["remove"])
        self.assertIn("Hacen falta 208 MB y quedan 90 MB", why)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
