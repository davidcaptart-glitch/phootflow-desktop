"""Una canción de MUSIC en el montaje de VIDEO: se trae desde la ventana, avisa si cambia, se actualiza en un paso y se deshace; y sale entera."""
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import tempfile
import time
import unittest
from fractions import Fraction as F
from unittest import mock

import tests._qt_env as QE

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QMenu, QMessageBox

import music
import music.model as MM
import video.model as M
import video.ops as O
import video.view as VV
from library import modules as LM
from music.store import STORE as SS
from tests import video_media as V
from video.store import STORE

B = MM.BEAT


def song(bars, name="Marea alta"):
    notes = [{"id": f"n{i}", "at": i * 4 * B, "len": 4 * B, "pitch": 48 + i % 24, "vel": 90} for i in range(bars)]
    return MM.normalize(dict(MM.new_project(name, 120), tracks=[MM.new_track(instrument="organ", parts=[
        {"id": "p", "start": 0, "len": bars * 4 * B, "loop": 0, "notes": notes}])]))


class Songs(unittest.TestCase):
    def setUp(self):
        self.app = QE.app()
        self.addCleanup(music.turn, music.on())
        music.turn(True)
        self.cfg, self.dir = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.d = song(20)                                                      # 40 s: más de medio minuto
        SS.save(self.cfg, self.d)
        self.path = SS.path_of(self.cfg, self.d["id"])
        v = self.v = VV.VideoView(self.cfg)
        v.resize(1500, 860)
        v.show()
        self.addCleanup(v.close)

    def wait(self, until, s=60):
        loop, tick, t0 = QEventLoop(), QTimer(), time.perf_counter()
        tick.timeout.connect(lambda: loop.quit() if until() or time.perf_counter() - t0 > s else None)
        tick.start(15)
        loop.exec()
        tick.stop()
        self.assertTrue(until())

    def bring(self):
        self.v.bring([self.path])
        self.wait(lambda: self.v.bringing is None)
        return self.clip()

    def clip(self):
        return M.tracks(self.v.doc, "audio")[0]["clips"][0]

    def media(self):
        return self.v.doc["media"][self.clip()["media"]]

    def change(self, d):
        d["id"] = self.d["id"]
        SS.save(self.cfg, d)
        self.v.look_motions()

    def test_brought_whole_and_kept_with_the_project(self):
        c, m = self.bring(), self.media()
        self.assertGreaterEqual(c["dur"], 40)                                   # la versión gratuita no la corta (D-546)
        self.assertEqual((m["name"], c["role"], self.v.lost), ("Marea alta", "music", []))
        self.assertTrue(self.v.save())
        d = STORE.load(self.cfg, self.v.doc["id"])
        self.assertEqual(d["media"][c["media"]]["path"], os.path.join(STORE.song_dir(self.cfg, d["id"]), m["own"]))
        e = STORE.duplicate(self.cfg, d)
        got = next(iter(e["media"].values()))["path"]
        self.assertTrue(os.path.isfile(got) and e["id"] in got)
        self.assertEqual(LM.VideoAdapter.used(LM.VideoAdapter.__new__(LM.VideoAdapter), M.to_json(d)), [m["orig"]])

    def test_says_it_changed_and_updates_in_one_step(self):
        self.v.add_files([V.video(os.path.join(self.dir, "a.mp4"), 250)])       # 10 s de imagen
        c = self.bring()
        self.assertEqual(c["dur"], 10)
        old = self.media()["path"]
        self.assertNotIn("Music", self.v.l_notice.text())
        self.change(song(3, "Marea baja"))
        self.assertIn("«Marea alta» ha cambiado en Music", self.v.l_notice.text())
        self.assertEqual(self.media()["path"], old)                             # sola no cambia
        n = len(self.v.ed.history.undo_stack)
        self.v.update_songs([self.path])
        self.wait(lambda: self.v.bringing is None)
        self.assertEqual((len(self.v.ed.history.undo_stack), self.media()["name"]), (n + 1, "Marea baja"))
        self.assertTrue(6 <= self.clip()["dur"] < 10)                           # más corta: el trozo se recorta
        self.assertLessEqual(self.clip()["dur"], self.media()["duration"])
        self.assertNotIn("Music", self.v.l_notice.text())
        self.v.undo()
        self.assertEqual((self.media()["path"], self.clip()["dur"]), (old, 10))
        self.assertTrue(os.path.isfile(old))
        self.v.look_motions()
        self.v.redo()
        self.change(song(30))
        self.v.update_songs([self.path])
        self.wait(lambda: self.v.bringing is None)
        self.assertLess(self.clip()["dur"], 10)                                 # más larga: no se alarga sobre la imagen

    def test_left_for_later_and_exporting(self):
        self.bring()
        self.change(song(4))
        self.v.later.add(self.media()["orig"])
        self.v._sync()
        self.assertNotIn("Music", self.v.l_notice.text())
        self.v.later.clear()
        with mock.patch.object(self.v, "look_motions") as look, mock.patch.object(QMessageBox, "information", return_value=QMessageBox.Cancel):
            self.v.export_edit()
        look.assert_called_once()

    def test_the_clip_says_it_and_a_lost_song_still_sounds(self):
        c = self.bring()
        self.v.tl.choose(c["id"])
        self.v.show_page("sound")
        self.wait(lambda: not self.v.sounds.todo)
        self.v._sync()
        self.assertEqual((self.v.b_song.isVisible(), self.v.b_newer.isVisible()), (True, False))
        self.change(song(4))
        self.assertTrue(self.v.b_newer.isVisible())
        self.assertIn("Ha cambiado en Music", self.v.l_sound.text())
        os.remove(self.path)
        self.v.look_motions()
        self.assertEqual((self.v.b_song.isVisible(), self.v.b_newer.isVisible(), self.v.lost), (False, False, []))
        self.assertIn("ya no está en Music", self.v.l_sound.text())

    def test_menu_only_with_music_on(self):
        m = QMenu()
        self.v.menu_of("music")(m)
        self.assertEqual([a.text() for a in m.actions() if a.text()], ["Marea alta", "Un archivo del equipo…"])
        music.turn(False)
        self.assertIsNone(self.v.menu_of("music"))
        self.v.bring([self.path])
        self.wait(lambda: self.v.bringing is None)
        self.assertFalse(M.tracks(self.v.doc, "audio") and M.tracks(self.v.doc, "audio")[0]["clips"])

    def test_a_piece_that_started_beyond_the_new_end(self):
        self.bring()
        a, b = self.v.act("Partir", O.split, self.clip()["id"], F(30))
        rec = dict(self.media(), path=self.media()["path"] + "x", duration=F(8), sig="z")
        n = self.v.act("Actualizar", O.update_song, rec)
        got = {c["id"]: c for t in M.tracks(self.v.doc, "audio") for c in t["clips"]}
        self.assertEqual((n, got[a["id"]]["dur"], got[b["id"]]["in"], got[b["id"]]["dur"]), (2, 8, 0, 8))


if __name__ == "__main__":
    unittest.main()
