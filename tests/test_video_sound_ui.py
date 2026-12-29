"""La página Sonido de VIDEO con la pantalla de verdad: grabar (micrófono simulado), pistas, volumen dibujado, limpiar y nivel final."""
import os
import tempfile
import time
import unittest
import wave
from fractions import Fraction as F
from unittest import mock

import numpy as np

import tests._qt_env as QE  # noqa: E402

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest

import video.model as M
import video.ops as O
import video.sound as S
import video.view as VV
import video.voice as VO
from tests import video_media as V
from tests.test_sound_core import FakeMic
from video.store import STORE


class Sound(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QE.app()
        d = tempfile.mkdtemp()
        cls.clip = V.video(os.path.join(d, "a.mp4"), 150)
        cls.song = V.tone(os.path.join(d, "c.wav"), 5)
        cls.low = V.tone(os.path.join(d, "d.wav"), 4, 300, .05)

    def setUp(self):
        self.cfg, self.mic, self.allowed = tempfile.mkdtemp(), FakeMic(), True
        for n, fn in (("make_mic", lambda dev: self.mic), ("devices", lambda: [("a", "Uno"), ("b", "Dos")]), ("ask", lambda _p, then: then(self.allowed))):
            p = mock.patch.object(VO.Voice, n, staticmethod(fn))
            p.start()
            self.addCleanup(p.stop)
        v = self.v = VV.VideoView(self.cfg)
        v.resize(1500, 860)
        v.show()
        v.add_files([self.clip])                                      # 0–6
        self.addCleanup(v.close)
        self.vo = v.sound.voice
        self.vo.count = 0
        self.pump()

    def pump(self, until=lambda: False, s=0.05):
        end = time.time() + s
        while time.time() < end and not until():
            self.app.processEvents()
            time.sleep(.005)

    def said(self):
        return self.v.l_notice.text() if self.v.notice.isVisible() else ""

    def voices(self):
        return [c for t in M.tracks(self.v.doc, "audio") for c in t["clips"] if c["role"] == "voice"]

    def talk(self, s=1.0, clip=""):
        """Graba `s` segundos, dando el sonido como lo daría un micrófono."""
        self.vo.record(clip)
        t0, n = time.time(), 0
        while time.time() - t0 < s:
            k = int((time.time() - t0) * 48000) - n
            if k > 0 and self.mic.give:
                self.mic.give(np.full((k, 1), 8000, np.int16))
                n += k
            self.pump(s=.02)
        self.vo.stop()

    # --- grabar
    def test_the_microphone_is_closed_until_you_press_and_open_is_always_told(self):
        v = self.v
        v.press("record")
        self.assertEqual((v.part, self.mic.opens, v.sound.dev.count()), ("sound", 0, 2))
        v.sound.b_test.click()
        self.assertEqual((self.mic.opens, self.said()), (1, "●  Micrófono abierto"))
        self.mic.give(np.full((480, 1), 16384, np.int16))
        self.pump(s=.08)
        self.assertGreater(v.sound.mic_vu.top, .3)
        v.b_notice.click()                                             # «Cerrar», arriba
        self.assertEqual((self.mic.closes, self.vo.state, self.said()), (1, "closed", ""))
        self.assertFalse(os.path.isdir(STORE.voice_dir(self.cfg, v.doc["id"])))
        v.sound.b_test.click()
        v.show_page("mix")                                             # al irse del panel, tampoco se queda abierto
        self.assertEqual((self.mic.closes, self.said()), (2, ""))

    def test_a_take_lands_where_the_cursor_was(self):
        v = self.v
        v.player.seek(F(2))
        self.talk(1.0)
        c, = self.voices()
        m = v.doc["media"][c["media"]]
        self.assertAlmostEqual(float(c["start"]), 2, delta=.05)
        self.assertEqual((os.path.dirname(m["path"]), m["own"]), (STORE.voice_dir(self.cfg, v.doc["id"]), "voz-001.wav"))
        self.assertEqual((self.vo.state, self.mic.closes, v.player.playing, v.player.quiet), ("closed", 1, False, False))
        with wave.open(m["path"]) as w:
            self.assertAlmostEqual(w.getnframes() / 48000, 1, delta=.25)
        with open(m["path"], "rb") as f:
            first = f.read()
        self.talk(.6, c["id"])                                         # otra toma: entra elegida, la primera sigue igual
        c, = self.voices()
        self.assertEqual([x["media"] == c["media"] for x in c["takes"]], [False, True])
        v.show_page("record")
        self.assertEqual(v.sound.takes_lay.count(), 2)
        v.act("x", O.use_take, c["id"], m["id"])
        self.assertEqual(self.voices()[0]["media"], m["id"])
        with open(m["path"], "rb") as f:
            self.assertEqual(f.read(), first)
        v.undo(), v.undo(), v.undo()
        self.assertEqual(self.voices(), [])
        self.assertTrue(os.path.isfile(m["path"]))                     # deshacer no borra lo grabado

    def test_countdown_and_letting_it_go(self):
        self.vo.count = 3
        self.v.press("record")
        self.v.sound.b_rec.click()
        self.assertEqual((self.vo.state, self.vo.left, self.v.sound.b_rec.word()), ("counting", 3, "Parar"))
        self.assertIn("empieza en 3", self.said())
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.assertEqual((self.vo.state, self.mic.closes, self.voices()), ("closed", 1, []))

    def test_leaving_the_module_while_recording_lets_go_and_keeps_it(self):
        self.vo.record()
        self.mic.give(np.full((48000, 1), 8000, np.int16))
        self.assertTrue(self.v.save_now())
        self.assertEqual((self.vo.state, self.mic.closes, len(self.voices())), ("closed", 1, 1))
        self.assertTrue(self.v.path)

    def test_no_permission_no_sound_and_a_cut(self):
        self.allowed = False
        self.vo.record()
        self.assertEqual((self.mic.opens, self.vo.state), (0, "closed"))
        self.assertIn("permiso", self.said())
        self.allowed = True
        self.vo.record()
        self.vo.stop()
        self.assertIn("No ha llegado nada", self.said())
        self.vo.record()
        self.mic.give(np.full((48000, 1), 8000, np.int16))
        self.mic.failed("Se ha cortado el micrófono.")
        self.pump()
        self.assertEqual((self.vo.state, len(self.voices()), self.said()), ("closed", 1, "Se ha cortado el micrófono."))

    # --- pistas y volumen dibujado
    def test_heads_mute_solo_and_mixer(self):
        v = self.v
        v.add_files([self.song])
        v.picks["sound"].click()
        self.assertTrue(v.tl.big and v.bt["mix"].isVisible() and not v.bt["clip"].isVisible())
        t = M.tracks(v.doc, "audio")[0]
        h = v.tl.heads[t["id"]]
        h.mute.click()
        self.assertTrue(M.tracks(v.doc, "audio")[0]["mute"])
        v.undo()
        self.assertFalse(M.tracks(v.doc, "audio")[0]["mute"])
        QTest.mouseClick(h, Qt.LeftButton, Qt.NoModifier, QPoint(60, 12))
        s = v.sound.strips[t["id"]]
        self.assertEqual((v.open_page, s.property("on")), ("mix", True))
        s.pan.bar.setValue(-50)
        self.assertEqual(M.tracks(v.doc, "audio")[0]["pan"], -.5)
        with mock.patch("video.sound_ui.QInputDialog.getText", return_value=("Fondo", True)):
            v.sound.rename(t["id"])
        self.assertEqual(s.name.text(), "Fondo")
        v.picks["cut"].click()
        self.assertEqual((v.tl.big, v.tl.heads, v.open_page), (False, {}, ""))

    def test_drawing_the_volume_with_the_mouse(self):
        v = self.v
        v.add_files([self.song])
        c = M.tracks(v.doc, "audio")[0]["clips"][0]
        v.set_part("sound")
        tl = v.tl
        tl.choose(c["id"])
        self.pump()

        def spot(t, vol):
            r = tl._row_box(M.find(v.doc, c["id"])[2])
            return QPointF(tl.x(F(t)), tl._vy(r, vol)).toPoint()
        QTest.mouseDClick(tl, Qt.LeftButton, Qt.NoModifier, spot(1, 1))
        QTest.mouseDClick(tl, Qt.LeftButton, Qt.NoModifier, spot(3, .5))
        pts = M.find(v.doc, c["id"])[2]["points"]
        self.assertEqual(len(pts), 2)
        self.assertAlmostEqual(pts[1][1], .5, delta=.05)
        QTest.mousePress(tl, Qt.LeftButton, Qt.NoModifier, spot(3, pts[1][1]))
        for x in (3.3, 3.6, 4):
            QTest.mouseMove(tl, spot(x, 1.5))
        QTest.mouseRelease(tl, Qt.LeftButton, Qt.NoModifier, spot(4, 1.5))
        p = M.find(v.doc, c["id"])[2]["points"][1]
        self.assertAlmostEqual(float(p[0]), 4, delta=.1)
        self.assertAlmostEqual(p[1], 1.5, delta=.05)
        QTest.mouseClick(tl, Qt.RightButton, Qt.NoModifier, spot(4, 1.5))
        self.assertEqual(len(M.find(v.doc, c["id"])[2]["points"]), 1)
        self.assertEqual(M.find(v.doc, c["id"])[2]["start"], 0)        # el sonido no se ha movido

    # --- limpiar y nivel
    def test_clean_before_after_and_back(self):
        v = self.v
        v.add_files([self.song])
        v.press("clean")
        v.sound.b_fix.click()
        c = v.picked()[1]
        self.assertEqual(c["clean"]["noise"], 70)
        self.pump(lambda: not v.sounds.busy(), 20)
        q = S.clean_path(self.cfg, self.song, c["clean"])
        self.assertTrue(os.path.isfile(q))
        self.pump()
        self.assertIn("Limpio", v.sound.l_clean.text())
        v.sound.b_before.click()
        self.assertTrue(v.player.mix.raw)
        v.show_page("")                                                # al cerrar, se oye otra vez lo que sale
        self.assertFalse(v.player.mix.raw)
        v.press("clean")
        v.sound.b_none.click()
        self.assertNotIn("clean", v.picked()[1])

    def test_same_loudness_between_pieces(self):
        v = self.v
        v.add_files([self.song])
        v.add_files([self.low])
        self.pump(lambda: not v.sounds.busy(), 20)
        v.press("clean")
        v.sound.b_alike.click()
        self.pump(lambda: any(c.get("even") for t in M.tracks(v.doc, "audio") for c in t["clips"]), 20)
        a, b = (M.find(v.doc, i)[2]["even"] for i in v.sound.group()[0])
        self.assertAlmostEqual(20 * np.log10(b / a), 20, delta=1)      # 0,5 y 0,05: 20 dB
        self.assertFalse(v.sound.b_unlike.isHidden())
        v.sound.b_unlike.click()
        self.assertNotIn("even", v.picked()[1])

    def test_final_level_is_measured_and_heard(self):
        v = self.v
        v.add_files([self.low])
        v.press("level")
        v.sound.targets["voice"].click()
        self.assertEqual(v.doc["final"], {"target": "voice"})
        self.pump(lambda: v.player.gain is not None, 20)
        self.assertGreater(v.player.gain, 3)
        self.assertIn("−16", v.sound.l_out.text())
        v.sound.targets[""].click()
        self.assertIsNone(v.player.gain)
        self.assertNotIn("final", v.doc)


if __name__ == "__main__":
    unittest.main()
