"""«Hacer un vídeo» desde una sesión de Events o desde Library: qué sale, cómo se reparte el tiempo y que después se cambia todo."""
import json
import os
import tempfile
import time
import unittest
from fractions import Fraction as F
from unittest import mock

import tests._qt_env as QE  # noqa: E402

import video.gather as G
import video.media as MD
import video.model as M
import video.view as VV
from tests import video_media as V
from video.make_ui import MakeDialog


def session() -> str:
    """Cinco fotos dibujadas (una descartada, una favorita, una ya entregada) y un vídeo."""
    d = os.path.join(tempfile.mkdtemp(), "Viaje a la costa")
    work = os.path.join(d, "Editadas", ".phootflow")
    os.makedirs(work)
    os.makedirs(os.path.join(d, "Editadas", "Entrega", "Color"))
    names = [f"f{i}.jpg" for i in range(1, 6)]
    for n in names:
        V.photo(os.path.join(d, n))
    V.photo(os.path.join(d, "Editadas", "Entrega", "Color", "f2.jpg"), color=(20, 200, 20))
    V.video(os.path.join(d, "v.mp4"), 250)
    with open(os.path.join(work, "revision.json"), "w", encoding="utf-8") as f:
        json.dump({"_meta": {}, "f3.jpg": {"keep": False, "reviewed": True}, "f4.jpg": {"keep": True, "fav": True}}, f)
    with open(os.path.join(work, "analisis.json"), "w", encoding="utf-8") as f:
        json.dump({n: {"when": f"2026-06-0{9 - i}T10:00:00"} for i, n in enumerate(names)}, f)
    return d


class Gather(unittest.TestCase):
    def test_what_a_session_offers(self):
        d = session()
        before = sorted(os.listdir(os.path.join(d, "Editadas", ".phootflow")))
        got = G.from_session(d)
        self.assertEqual([x["name"] for x in got], ["f5.jpg", "f4.jpg", "f2.jpg", "f1.jpg", "v.mp4"])     # por la toma; la descartada no
        self.assertEqual([x["name"] for x in got if x["fav"]], ["f4.jpg"])
        self.assertIn(os.path.join("Entrega", "Color"), got[2]["path"])                                   # la editada manda
        self.assertEqual(got[-1]["kind"], "video")
        self.assertEqual(sorted(os.listdir(os.path.join(d, "Editadas", ".phootflow"))), before)            # solo se lee

    def test_time_shared_out(self):
        p, v = ("photo", F(0)), lambda s: ("video", F(s))        # noqa: E731
        for kinds, secs in (([p] * 7, 30), ([p, v(100), p], 15), ([p, v(1), p, v(3)], 15), ([p] * 11 + [v(2)], 60)):
            for rate in (F(25), F(30000, 1001)):
                d = G.share(kinds, F(secs), rate)
                self.assertLess(abs(sum(d) - secs), 2 / rate, (kinds, secs))
                self.assertTrue(all((x * rate).denominator == 1 for x in d))
                self.assertTrue(all(x <= k[1] for x, k in zip(d, kinds) if k[0] == "video"))
        d = G.share([p, v(100), p], F(12), F(25))
        self.assertEqual(d, [3, 6, 3])
        self.assertEqual(sum(G.share([v(2), v(1)], F(30), F(25))), 3)                    # no hay más: dura lo que hay
        self.assertGreaterEqual(min(G.share([p] * 60, F(15), F(25))), F(19, 25))         # ninguna pasa sin verse

    def test_the_result_is_a_normal_montage(self):
        d = session()
        recs = [MD.probe(os.path.join(d, n)) for n in ("f1.jpg", "v.mp4", "f2.jpg")]
        doc = G.make(recs, 12, "Viaje", "9:16")
        clips = M.main_track(doc)["clips"]
        self.assertEqual([c["dur"] for c in clips], [3, 6, 3])
        self.assertEqual((clips[1]["in"], doc["format"], doc["name"], doc["fps"]), (2, "9:16", "Viaje", "25"))     # del vídeo, el centro
        self.assertEqual(M.duration(G.make(recs, None)), 4 + 10 + 4)
        self.assertEqual(M.to_json(M.normalize(json.loads(json.dumps(M.to_json(doc))))), M.to_json(doc))


class Window(unittest.TestCase):
    def setUp(self):
        self.app = QE.app()
        self.v = VV.VideoView(tempfile.mkdtemp())
        self.v.resize(1400, 820)
        self.v.show()
        self.addCleanup(self.v.close)

    def pump(self, until, s=20):
        end = time.time() + s
        while time.time() < end and not until():
            self.app.processEvents()
            time.sleep(.005)
        self.assertTrue(until())

    def test_marked_in_order(self):
        items = G.from_session(session())
        d = MakeDialog(items, VV.TONE, "mouse", None, "1:1")
        self.addCleanup(d.reject)
        self.assertEqual(d.order, [1])                                  # empieza con las favoritas
        d.toggle(4)
        d.toggle(0)
        d.toggle(1)
        self.assertEqual(d.chosen(), [items[4]["path"], items[0]["path"]])
        self.pump(lambda: len(d.pics) == len(items))
        d.mark([])
        self.assertFalse(d.go.isEnabled())
        d.b_shape["9:16"].click()
        d.b_sec[60].click()
        self.assertEqual((d.shape, d.seconds, d.b_shape["1:1"].isChecked()), ("9:16", 60, False))

    def test_from_a_session_to_a_montage(self):
        v, d = self.v, session()

        def choose(dlg):
            dlg.mark([0, 1, 2])
            dlg.b_sec[15].click()
            return 1
        with mock.patch.object(MakeDialog, "exec", choose):
            v.make_from_session(d)
        self.pump(lambda: v.bringing is None and M.frames(v.doc) > 0)
        self.assertEqual((v.doc["name"], M.duration(v.doc)), ("Viaje a la costa", 15))
        self.assertFalse(v.ed.history.dirty())                          # ya guardado
        v.tl.choose(M.main_track(v.doc)["clips"][0]["id"])
        v.press("remove")
        self.assertEqual(M.duration(v.doc), 10)

    def test_reading_can_be_left(self):
        d = session()
        self.v.bring([os.path.join(d, "f1.jpg")] * 40)
        self.assertIn("de 40", self.v.l_notice.text())
        self.v.b_notice.click()
        self.pump(lambda: self.v.bringing is None)
        self.assertEqual(M.frames(self.v.doc), 0)

    def test_empty_folder_is_said(self):
        self.assertFalse(self.v.b_play.isEnabled())                      # aún no hay nada que ver
        self.v.make_from_session(tempfile.mkdtemp())
        self.assertIn("no hay fotos ni vídeos", self.v.l_notice.text())


if __name__ == "__main__":
    unittest.main()
