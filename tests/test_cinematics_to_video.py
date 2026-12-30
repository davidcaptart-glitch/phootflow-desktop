"""CINEMATICS → VIDEO: los planos se hacen una vez, van en orden y enlazados, y VIDEO avisa si cambian. Las imágenes las pone aquí un vídeo de prueba."""
import json
import os
from fractions import Fraction as F
from unittest import mock

from PySide6.QtTest import QTest

import cinematics.anim as A
import cinematics.film as X
import cinematics.model as M
import cinematics.ops as O
import cinematics.to_video as TV
import cinematics_shell as CS
import video.model as VM
import video.ops as VO
import video_shell as VS
from cinematics.store import STORE
from tests import test_cinematics_view as V
from tests import video_media as VV
from tests.shell_frame_case import FrameCase


def fake(self, job):
    """La cola, sin tarjeta gráfica: cada plano, un vídeo de lo que dura."""
    d = job.data["d"]
    doc = M.normalize(d["doc"])
    for t in d["tasks"]:
        os.makedirs(t["folder"], exist_ok=True)
        VV.video(t["card"]["path"], round(M.find(doc, t["sid"])["dur"] * M.fps_of(doc)))
        t.update(path=t["card"]["path"], done=True)
        job.data["files"].append(t["path"])
        self._note(t["path"], doc["id"])
        self.asked = getattr(self, "asked", []) + [t["sid"]]
    self._write(d)


class ToVideo(V.Cinema):
    """Con los dos encendidos."""
    @classmethod
    def setUpClass(cls):
        cls.both = mock.patch.dict(os.environ, {VS.ENV_VAR: "1"})
        cls.both.start()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.both.stop()

    def setUp(self):
        super().setUp()
        self.d = self.deck()
        p = mock.patch.object(X.FilmQueue, "_work", fake)
        p.start()
        self.addCleanup(p.stop)
        self.v.films.asked = []
        for s in list(self.v.doc["shots"]):
            self.v.act("", O.set_dur, s["id"], F(1))

    def wait(self, ok):
        for _ in range(500):
            if ok():
                return
            QTest.qWait(20)
        self.fail("no acaba")

    def clips(self):
        w = self.sh.made("video")
        return [(w.doc["media"][c["media"]].get("shot"), c["dur"]) for c in VM.main_track(w.doc)["clips"]]

    def test_the_task_is_there(self):
        self.assertIn("video", self.d.bt)
        self.d.press("video")
        self.assertEqual(self.d.panel.title.text(), "A Video")
        self.assertIn("2 planos", self.v.l_video.text())
        self.assertLessEqual(self.v.page["video"].minimumSizeHint().width(), 290)

    def test_there_and_back_with_a_change(self):
        v = self.v
        a, b = (s["id"] for s in v.doc["shots"])
        v.v_quality.set("draft")
        v.show_page("video")
        v.b_video.click()
        self.wait(lambda: v.job is None)
        self.assertEqual(v.films.asked, [a, b])
        self.assertEqual((v.l_notice.text(), v._said[1]), ("✓  2 planos listos.", "Ponerlos en Video"))
        self.assertEqual(self.sh.env, "ws:cinematics")                       # no te saca de donde estás
        v._said[2]()
        w = self.sh.made("video")
        self.wait(lambda: self.clips())
        self.assertEqual((self.sh.env, self.clips()), ("video", [(a, 1), (b, 1)]))
        self.assertFalse(w._old_motions())
        w.save()
        self.assertEqual(self.clips(), [(m["shot"], 1) for m in (w.doc["media"][c["media"]] for c in VM.main_track(VM.normalize(json.loads(json.dumps(VM.to_json(w.doc)))))["clips"])])
        # el segundo cambia, y dura más
        self.sh.switch("ws:cinematics")
        v.act("", O.set_dur, b, F(2))
        v.act("", O.rename_shot, a, "Otro nombre")                         # un nombre no es un cambio
        v.save()
        self.sh.switch("video")
        self.assertEqual(w._old_motions(), [(STORE.path_of(v.cfg, v.doc["id"]), b)])
        self.assertIn("ha cambiado en Cinematics", w.l_notice.text())
        w.edit_shot(STORE.path_of(v.cfg, v.doc["id"]), [b])                # «Actualizar»
        self.assertEqual(self.sh.env, "ws:cinematics")
        self.wait(lambda: v.job is None)
        self.assertEqual(v.films.asked, [a, b, b])                         # solo el que ha cambiado
        v._said[2]()
        self.wait(lambda: self.clips() == [(a, 1), (b, 2)])
        self.assertFalse(w._old_motions())
        w.undo()
        self.assertEqual(self.clips(), [(a, 1), (b, 1)])                   # el de antes sigue en su sitio
        self.assertTrue(all(os.path.isfile(m["path"]) for m in w.doc["media"].values()))
        w.tl.choose(VM.main_track(w.doc)["clips"][0]["id"])
        w.show_page("clip")
        self.assertTrue(w.b_shot.isVisibleTo(w.frame_box))

    def test_what_counts_as_a_change(self):
        v = self.v
        a, b = (s["id"] for s in v.doc["shots"])
        d = M.clone(v.doc)
        was = TV.sig(d, a), TV.sig(d, b)
        O.place_shot(d, b, 0)
        O.rename_shot(d, a, "x")
        d["name"] = "y"
        self.assertEqual((TV.sig(d, a), TV.sig(d, b)), was)                # ni el orden ni los nombres
        again = M.normalize(json.loads(json.dumps(M.to_json(v.doc))))
        self.assertEqual((TV.sig(again, a), TV.sig(again, b)), was)
        d = M.clone(v.doc)
        nid = next(n["id"] for n in v.sc["nodes"] if n["name"] == "Tapón")
        A.set_move(d, v.sc, nid, "turn", F(1), F(2))                       # solo en el segundo
        self.assertEqual(TV.sig(d, a), was[0])
        self.assertNotEqual(TV.sig(d, b), was[1])
        d = M.clone(v.doc)
        O.set_format(d, 1080, 1920)
        self.assertNotEqual(TV.sig(d, a), was[0])

    def test_a_shot_that_is_gone_stays_in_video(self):
        v = self.v
        a = v.doc["shots"][0]["id"]
        v.save()
        c = TV.card(v.cfg, v.doc, a, "draft")
        self.assertEqual(TV.state(c), "ok")
        self.assertEqual(TV.state({**c, "shot": "otro"}), "missing")
        self.assertEqual(TV.state({**c, "orig": c["orig"] + "x"}), "missing")

    def test_video_material_is_not_an_export(self):
        v = self.v
        c = TV.card(v.cfg, v.doc, v.doc["shots"][0]["id"], "draft")
        with mock.patch("export_visible.note_exports") as note:
            v.films._note(c["path"], v.doc["id"])
            note.assert_not_called()
            v.films._note(os.path.join(v.cfg, "a.mp4"), v.doc["id"])
            note.assert_called_once()


for name in [n for n in dir(V.Cinema) if n.startswith("test_")]:             # las suyas ya se prueban allí
    setattr(ToVideo, name, None)


class Off(FrameCase):
    def test_with_video_off_nobody_names_it(self):
        with mock.patch.dict(os.environ, {CS.ENV_VAR: "1"}):
            os.environ.pop(VS.ENV_VAR, None)
            CS.turn(True)
            self.addCleanup(V.off)
            from actions import registry as R
            R.load_builtin() if hasattr(R, "load_builtin") else None
            R.optional()
            self.assertTrue(R.get("cinematics.file.new"))
            self.assertIsNone(R.get("cinematics.file.to_video"))
            import tempfile

            import cinematics.view as CV
            v = CV.CinemaView(tempfile.mkdtemp())
            self.addCleanup(v.shutdown)
            self.assertNotIn("video", v.bt)


del FrameCase, VO
