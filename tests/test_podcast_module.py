"""PODCAST como módulo propio: las charlas de antes se abren, «Llevar a Montar» respeta lo que se pone allí, y la vuelta desde VIDEO."""
import os
import tempfile
import unittest
from fractions import Fraction as F
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

import podcast as PC
import video.model as M
import video.podcast as P
import video_shell as VS

app = QApplication.instance() or QApplication([])


def talk(cfg: str) -> dict:
    """Una charla ya puesta a la vez, sin leer ningún archivo."""
    d = M.new_project()
    d["name"] = "Charla inventada"
    for k, kind in (("a", "video"), ("b", "video"), ("m", "audio")):
        p = os.path.join(cfg, k + (".mp4" if kind == "video" else ".wav"))
        open(p, "wb").close()
        d["media"][k] = {"id": k, "kind": kind, "path": p, "name": k, "duration": F(20), "w": 640, "h": 360, "sound": True}
    s = {"offset": 0.0, "drift": 0.0, "ok": True}
    d["podcast"] = {"ref": "a", "cams": [dict(s, media="a", person="p1"), dict(s, media="b", person="p2")], "mics": [dict(s, media="m", person="p1")],
                    "people": [{"id": "p1", "name": "Ana"}, {"id": "p2", "name": "Leo"}], "talk": [], "quiet": [], "sound": "",
                    "shots": [{"a": 0, "b": 200, "cam": "a", "state": P.PROPOSED}, {"a": 200, "b": 500, "cam": "b", "state": P.PROPOSED}]}
    return M.normalize(M.to_json(d))


class Store(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()

    def mix(self, doc, store):
        folder = store.voice_dir(self.cfg, doc["id"])
        os.makedirs(folder, exist_ok=True)
        p = os.path.join(folder, "mezcla-1.wav")
        with open(p, "wb") as f:
            f.write(b"sonido")
        doc["media"]["x"] = {"id": "x", "kind": "audio", "path": p, "own": "mezcla-1.wav", "name": "Sonido", "duration": F(20), "sound": True}
        doc["podcast"]["sound"] = "x"
        return p

    def test_a_talk_made_inside_video_opens_and_video_keeps_its_own(self):
        import podcast.montar as PM
        import podcast.store as PS
        from video.store import STORE as VIDEO
        d = talk(self.cfg)
        was = self.mix(d, VIDEO)
        P.build(d)
        d["tracks"].append(dict(M.new_track("title")))
        p = VIDEO.save(self.cfg, d)
        VIDEO.save(self.cfg, M.new_project())                       # uno normal, sin charla: no sale
        with open(p, "rb") as f:
            before = f.read()
        self.assertEqual([r["id"] for r in PS.STORE.list_projects(self.cfg)], [d["id"]])
        got = PS.STORE.load(self.cfg, d["id"])
        self.assertEqual((M.frames(got), len(got["podcast"]["shots"]), PM.montage(self.cfg, got)), (0, 2, d["id"]))
        own = got["media"]["x"]["path"]
        self.assertTrue(os.path.isfile(own) and os.path.normcase(own) != os.path.normcase(was))
        with open(p, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(len(PS.STORE.list_projects(self.cfg)), 1)
        os.remove(was)                                              # cada uno tiene la suya
        self.assertTrue(os.path.isfile(own))

    def test_to_montar_and_again_keeps_what_was_added_there(self):
        import podcast.montar as PM
        from video.store import STORE as VIDEO
        d = talk(self.cfg)
        import podcast.store as PS
        self.mix(d, PS.STORE)
        self.assertEqual(PM.state(self.cfg, d), "")
        path = PM.take(self.cfg, d)
        v = VIDEO.read(path)
        self.assertEqual((M.frames(v), v["podcast_from"], v["name"]), (500, d["id"], d["name"]))
        self.assertTrue(os.path.isfile(VIDEO.load(self.cfg, v["id"])["media"]["x"]["path"]))
        self.assertEqual((PM.state(self.cfg, d), M.frames(d)), ("ok", 0))
        v = VIDEO.load(self.cfg, v["id"])
        v["media"]["s"] = dict(v["media"]["m"], id="s", name="Música")
        t = M.new_track("audio")
        t["clips"] = [{"id": "z", "media": "s", "in": F(0), "dur": F(3), "start": F(0), "volume": 1.0, "fade_in": F(0), "fade_out": F(0)}]
        v["tracks"].append(t)
        VIDEO.save(self.cfg, v)
        d["podcast"]["shots"][0]["cam"] = "b"
        self.assertEqual(PM.state(self.cfg, d), "old")
        again = PM.there(self.cfg, d)
        self.assertFalse(PM.touched(again))                         # solo se ha puesto música: no hace falta preguntar
        self.assertEqual(PM.take(self.cfg, d, again), path)
        v = VIDEO.read(path)
        self.assertTrue(any(c["id"] == "z" for t in v["tracks"] for c in t["clips"]))
        self.assertEqual({c["media"] for c in M.main_track(v)["clips"]}, {"b"})
        self.assertEqual(PM.state(self.cfg, d), "ok")


class Hook(unittest.TestCase):
    def setUp(self):
        self.s = QSettings(os.path.join(tempfile.mkdtemp(), "a.ini"), QSettings.IniFormat)
        self.addCleanup(lambda: (VS.turn(False), PC.turn(False)))
        for k in (PC.ENV_VAR, VS.ENV_VAR):
            p = mock.patch.dict(os.environ)
            p.start()
            self.addCleanup(p.stop)
            os.environ.pop(k, None)

    def test_off_from_the_factory_and_on_with_video(self):
        self.assertFalse(PC.wanted(self.s))
        self.s.setValue(VS.KEY, True)
        self.assertTrue(PC.wanted(self.s))
        self.s.setValue(PC.KEY, False)
        self.assertFalse(PC.wanted(self.s))

    def test_where_it_shows_is_one_piece_of_data(self):
        from library import link as LK
        from workspaces import gate, registry as R
        PC.turn(True)
        self.assertTrue(VS.has("ws:podcast"))
        self.assertNotIn("podcast", VS.live())                      # ya no es un módulo
        self.assertEqual((LK.DOC_EXT_ENV[".pfpodcast"], gate.workspace_for_file("a.pfpodcast").id), ("ws:podcast", "podcast"))
        self.assertEqual(PC.environments({"PF-VID": {"nombre": "Video", "modulos": ("video",), "espacios": ()}})["PF-VID"], {"nombre": "Video", "modulos": ("video",), "espacios": ("podcast",)})
        import history_ui as HU
        self.assertIn("ws:podcast", HU.TRACKED)                     # con su historial
        PC.turn(False)
        self.assertNotIn("ws:podcast", HU.TRACKED)
        self.assertNotIn(".pfpodcast", LK.DOC_EXT_ENV)
        self.assertIsNone(R.get("ws:podcast"))
        self.assertIn("ws:podcast", VS.asleep())


class View(unittest.TestCase):
    def setUp(self):
        from podcast.view import PodcastView
        self.cfg = tempfile.mkdtemp()
        self.v = PodcastView(self.cfg, talk(self.cfg))
        self.addCleanup(self.v.shutdown)

    def test_its_tasks_are_its_own_and_videos_no_longer_has_them(self):
        from video.view import VideoView
        self.assertEqual([t[0] for t in self.v.TASKS if t], ["pcams", "pmics", "ptalk", "pquiet", "pshots", "pedit"])
        self.assertTrue(all(b.isEnabled() for b in self.v.bt.values()))
        self.assertEqual([k for k, _w, _t in VideoView.PARTS], ["cut", "sound"])
        self.assertFalse({"pcams", "pedit"} & {t[0] for t in VideoView.TASKS if t})

    def test_to_montar_from_the_button_and_what_is_exported(self):
        import podcast.montar as PM
        self.assertTrue(self.v.to_montar())
        self.assertEqual((self.v.taken(), self.v.bt["pedit"].value()), ("ok", "al día"))
        self.assertEqual((M.frames(self.v.doc), M.frames(self.v.out())), (0, 500))
        self.v.act("Nombre", lambda d: d.update(name="Otro"))
        self.v.undo()
        self.v.undo()                                               # deshacer no pierde su montaje
        self.assertEqual(self.v.taken(), "ok")
        v = PM.there(self.cfg, self.v.doc)
        M.main_track(v)["clips"][0]["dur"] /= 2                     # retocado allí
        from video.store import STORE as VIDEO
        VIDEO.save(self.cfg, v)
        self.v.act("Plano", lambda d: d["podcast"]["shots"][1].update(cam="a"))
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No) as q:
            self.assertFalse(self.v.to_montar())
        self.assertEqual(q.call_count, 1)

    def test_the_space_opens_saves_and_renames_its_works(self):
        from podcast.space import PodcastSpace
        from podcast.store import STORE
        PC.turn(True)
        self.addCleanup(PC.turn, False)
        STORE.save(self.cfg, self.v.doc)
        sp = PodcastSpace(self.cfg)
        self.addCleanup(sp.shutdown)
        self.assertIsNone(sp.doc)                                   # vacío: sin nombre arriba
        self.assertTrue(sp.open_path(STORE.path_of(self.cfg, self.v.doc["id"])))
        self.assertEqual(sp.doc["id"], self.v.doc["id"])
        sp.set_name("Otra charla")
        sp.save_now()
        self.assertEqual(STORE.load(self.cfg, self.v.doc["id"])["name"], "Otra charla")
        sp.new_doc()
        self.assertIsNone(sp.doc)

    def test_from_video_a_new_talk_with_those_files(self):
        with mock.patch.object(self.v.pod, "setup") as s:
            self.assertTrue(self.v.come("", ["a.mp4"]))
            app.processEvents()
        s.assert_called_once_with(["a.mp4"])
        self.assertTrue(self.v.fresh)


if __name__ == "__main__":
    import aislar
    r = unittest.main(exit=False).result
    aislar._finish()
    os._exit(not r.wasSuccessful())
