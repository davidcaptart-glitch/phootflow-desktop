"""COMPOSE en la ventana de verdad, con su marco: apagado no existe; encendido se empieza, se toca, se cambia y se exporta. Aquí nada suena."""
import os
import tempfile
import time
import unittest
import wave
from unittest import mock

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np
from PySide6.QtCore import QEventLoop, QPoint, QRect, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QMenu

import brand_icons as BI
import music as MU
import music.live as ML
import music.model as M
import shell_frame as F
import shell_open as SO
import shell_panes as SP
import video_shell as VS
from tests.shell_frame_case import FrameCase, pump
from tests.test_music import Fake


class Switch(unittest.TestCase):
    def tearDown(self):
        VS.turn(False)
        MU.turn(False)

    def test_off_nobody_names_it_and_back(self):
        s = QSettings(os.path.join(tempfile.mkdtemp(), "a.ini"), QSettings.IniFormat)
        now = lambda: (BI.MODULES, SP.ENVS, SP.CHOICES, SO.ENVS, dict(SO.DOC_EXT), VS.rail(), VS.asleep(), list(F.environments()), VS.palette(None))
        with mock.patch.dict(os.environ):
            os.environ.pop(MU.ENV_VAR, None)
            os.environ.pop(VS.ENV_VAR, None)
            VS.start(s)
            before = now()
            self.assertFalse(any("music" in x for x in before[:4]) or "PF-MUS" in before[7] or ".pfmusic" in before[4] or VS.has("music"))
            self.assertIn("music", before[6])
            s.setValue(MU.KEY, "true")
            VS.start(s)
            self.assertTrue(all("music" in x for x in now()[:4]) and "PF-MUS" in F.environments() and VS.has("music"))
            self.assertFalse(VS.on() or VS.has("video"))                         # cada uno con su interruptor
            VS.turn(True)
            self.assertEqual([r[0] for r in VS.rail()], ["video", "motion", "music"])
            VS.turn(False)
            MU.turn(False)
            self.assertEqual(before, now())


class Compose(FrameCase):
    @classmethod
    def setUpClass(cls):
        cls.ps2 = [mock.patch.dict(os.environ, {MU.ENV_VAR: "1"}), mock.patch("music.view.Live", lambda parent=None: ML.Live(parent, extra=["--mudo"]))]
        for p in cls.ps2:
            p.start()
        super().setUpClass()
        cls.sh.switch("music")
        cls.v = cls.sh.made("music")
        cls.v.player.speaker = Fake
        cls.sh.switch("events")

    @classmethod
    def tearDownClass(cls):
        cls.v.shutdown()
        super().tearDownClass()
        for p in cls.ps2:
            p.stop()
        MU.turn(False)
        VS.turn(False)

    def room(self, style="pop"):
        f = self.on()
        f.set_environment("PF-MUS")
        self.assertTrue(self.sh.switch("music"))
        v = self.v
        v.player.stop()
        v._close_live()
        v.player.click = False
        v.open_doc(M.new_project())
        v.show_page("")
        if style:
            v.begin(style)
            v.player.stop()
        QTest.qWait(80)
        return v

    def words(self):
        return self.v.l_say.text() if hasattr(self.v, "l_say") else ""

    def test_start_has_everything_and_each_style_works(self):
        v = self.room("")
        self.assertTrue(v.start.isVisible() and not v.line.isVisible() and not v.board.isVisible())
        self.assertGreater(min(c.height() for c in v.first.cards.values()), v.height() * .35)          # nada de una pantalla medio vacía
        for k, c in v.first.cards.items():
            v.open_doc(M.new_project())
            pump()
            QTest.mouseClick(c, Qt.LeftButton)
            self.assertTrue(v.player.on, k)                                  # suena al elegirla
            v.player.stop()
            self.assertTrue(v.has() and v.line.isVisible() and v.board.isVisible() and v.doc["chords"], k)
            v.undo()
            self.assertFalse(v.has(), k)                                     # un solo paso
        v.blank()
        self.assertEqual((v.open_page, len(v.doc["tracks"])), ("play", 1))
        self.assertTrue(v.keys.isVisible())

    def test_every_task_and_every_page_button_does_something(self):
        """Se pulsa todo lo que hay: nada falla y nada se queda sin efecto."""
        v = self.room()
        d = v.mc
        self.assertEqual(set(d.icons) - {"more"}, set(v.bt) - {"more"})
        piano = next(t for t in v.doc["tracks"] if t["instrument"] == "piano")
        for key in v.page:
            for i in range(60):
                v.choose(("part", piano["parts"][0]["id"], piano["id"]))
                v.seek(0)
                v.show_page(key)
                if key == "notes":                                          # fuera de la rejilla, para que cuadrarlas haga algo
                    v.act("x", lambda d: [n.update(at=n["at"] + 40) for n in M.find_part(d, piano["parts"][0]["id"])[1]["notes"]])
                    v.notes.pick([v.notes.items[0]["id"]])
                pump(2)
                bs = [b for b in v.page[key].findChildren(QAbstractButton) if b.isVisible() and b.isEnabled()]
                if i >= len(bs):
                    break
                b, said = bs[i], []
                word = b.text()

                class Menu(QMenu):
                    def exec(self, *_a):
                        said.append([x.text() for x in self.actions()])
                before = (M.clone(v.doc), v.player.on, v.open_page, v.player.click, v.keys.octave, b.isChecked(), v.bits, v.chord_len(), v.span(), v.seg_piece.value(), v.taking is None, list(v.notes.sel))
                with mock.patch.object(v, "say", said.append), mock.patch("music.view.QFileDialog.getSaveFileName", lambda *a: said.append(a) or ("", "")), \
                        mock.patch("music.view.QMenu", Menu), mock.patch("music.view.QInputDialog.getText", lambda *a, **k: said.append(a) or ("", False)):
                    b.click()
                    pump(2)
                    after = (M.clone(v.doc), v.player.on, v.open_page, v.player.click, v.keys.octave, b.isChecked() if v.page[key].isAncestorOf(b) else None, v.bits, v.chord_len(), v.span(),
                             v.seg_piece.value(), v.taking is None, list(v.notes.sel))
                    self.assertTrue(said or before != after or b.text() != word or b.isChecked() or b.text() in (piano["name"],), (key, b.text(), type(b).__name__))
                    v.player.stop()
                    pump()
                while v.ed.history.can_undo() and v.doc != before[0]:
                    v.undo()
                piano = next(t for t in v.doc["tracks"] if t["instrument"] == "piano")
            self.assertGreater(len(bs), 0, key)
        v.show_page("")

    def test_panels_fit_with_mouse_pen_and_finger(self):
        v = self.room()
        try:
            for size in ((1500, 900), (1366, 768)):
                self.sh.resize(*size)
                for mode in ("mouse", "pen", "touch"):
                    self.sh.menus.input.set_mode(mode, emit=True)
                    QTest.qWait(200)
                    for key in v.page:
                        v.show_page(key)
                        pump(8)
                        self.assertLessEqual(v.stack.width(), v.mc.scroll.viewport().width() + 8, (size, mode, key))
                        self.assertGreater(v.notes.floor(), 60, (size, mode, key, v.mc.free, v.board.geometry(), v.notes.geometry()))
                        where = lambda w: QRect(w.mapTo(self.sh, QPoint(0, 0)), w.size())
                        self.assertFalse(where(v.mc.panel).intersects(where(v.board)), (size, mode, key))            # nada queda tapado
                    v.show_page("")
        finally:
            self.sh.menus.input.set_mode("auto", emit=True)

    def test_write_move_and_remove_notes_with_the_mouse(self):
        v = self.room("")
        v.blank()
        v.show_page("")
        pump(10)
        n = v.notes
        pid = v.doc["tracks"][0]["parts"][0]["id"]
        notes = lambda: M.find_part(v.doc, pid)[1]["notes"]
        at = lambda step, pitch: QPoint(int(n.x(step)) + 4, int(n.y(pitch) + n.row_h() / 2))
        p = n.pitch(n.floor() / 2)
        QTest.mouseDClick(n, Qt.LeftButton, Qt.NoModifier, at(M.BEAT, p))
        self.assertEqual([(x["at"], x["pitch"]) for x in notes()], [(M.BEAT, p)])
        QTest.mousePress(n, Qt.LeftButton, Qt.NoModifier, at(M.BEAT, p))
        for i in (1, 2, 3):
            QTest.mouseMove(n, at(M.BEAT, p) + QPoint(int(M.BEAT * n.scale * i / 3), int(-n.row_h() * 2 * i / 3)))
        QTest.mouseRelease(n, Qt.LeftButton, Qt.NoModifier, at(2 * M.BEAT, p + 2))
        self.assertEqual([(x["at"], x["pitch"]) for x in notes()], [(2 * M.BEAT, p + 2)])
        v.undo()
        self.assertEqual([(x["at"], x["pitch"]) for x in notes()], [(M.BEAT, p)])                      # un arrastre, un paso
        v.pick_tool("pencil")
        QTest.mousePress(n, Qt.LeftButton, Qt.NoModifier, at(3 * M.BEAT, p))
        QTest.mouseRelease(n, Qt.LeftButton, Qt.NoModifier, at(3 * M.BEAT, p))
        self.assertEqual(len(notes()), 2)
        v.pick_tool("pick")
        v.all_notes()
        v.remove()
        self.assertEqual(notes(), [])

    def test_play_with_the_letters_and_keep_it(self):
        v = self.room("")
        v.blank()
        for _ in range(100):
            QTest.qWait(50)
            if v.live_on:
                break
        self.assertTrue(v.live_on)
        v.toggle_take()
        self.assertTrue(v.taking is not None and v.player.on)
        QTest.qWait(150)
        for k in (Qt.Key_A, Qt.Key_D):
            QTest.keyPress(v, k)
            QTest.qWait(120)
            QTest.keyRelease(v, k)
        v.play_or_stop()
        QTest.qWait(50)
        ns = v.doc["tracks"][0]["parts"][0]["notes"]
        self.assertEqual(sorted(n["pitch"] for n in ns), [60, 64])
        self.assertIsNone(v.taking)
        self.assertFalse(v.player.click)                                     # el metrónomo, como estaba
        v.undo()
        self.assertEqual(v.doc["tracks"][0]["parts"][0]["notes"], [])
        v._close_live()

    def test_export_whole_and_a_piece(self):
        v = self.room()
        out = os.path.join(tempfile.mkdtemp(), "mi canción")

        def save():
            v.export_to(out)
            job, t0 = v.job, time.perf_counter()
            loop, tick = QEventLoop(), QTimer()                                  # como en el programa: `qWait` no deja trabajar al hilo
            tick.timeout.connect(lambda: loop.quit() if v.job is None or time.perf_counter() - t0 > 60 else None)
            tick.start(20)
            loop.exec()
            tick.stop()
            self.assertEqual((job.state, job.error), ("done", ""))
            with wave.open(out + ".wav") as w:
                return w.getnframes()
        v.export()
        self.assertEqual(v.open_page, "export")
        whole = save()
        self.assertGreaterEqual(whole, M.at(v.doc, M.length(v.doc)))
        v.seg_piece.set("piece")
        v.piece = [4, 8]
        v._fill()
        self.assertAlmostEqual(save(), M.at(v.doc, 4 * M.bar(v.doc)), delta=1)
        self.assertTrue(v.rows["from"].isVisible())
        self.assertEqual(len([n for n in os.listdir(os.path.dirname(out))]), 1)

    def test_mix_and_a_sound_that_goes_missing(self):
        v = self.room()
        p = os.path.join(tempfile.mkdtemp(), "voz.wav")
        with wave.open(p, "wb") as w:
            w.setparams((2, 2, 48000, 0, "NONE", ""))
            w.writeframes((np.sin(np.arange(96000) / 20) * 9000).astype("<i2").repeat(2).tobytes())
        n = len(v.doc["tracks"])
        v.bring([p])
        for _ in range(300):
            QTest.qWait(20)
            if v.reading is None:
                break
        self.assertEqual(len(v.doc["tracks"]), n + 1)
        v.go_part("mix")
        pump(5)
        self.assertTrue(v.desk.isVisible() and not v.notes.isVisible() and v.mc.part == "mix")
        v.go_part("song")
        os.rename(p, p + ".fuera")
        v._sync()
        self.assertTrue(v.notice.isVisible())
        with mock.patch.object(v, "say") as said, mock.patch("music.view.QFileDialog.getSaveFileName") as ask:
            v.save_wav()
        ask.assert_not_called()
        self.assertIn("Falta", said.call_args[0][0])

    def test_name_reopen_and_the_actions(self):
        import shell_rename as SR
        from actions import bind as AB
        from actions import registry as R
        v = self.room()
        name, change = SR.target(self.sh)
        change("La de la playa")
        self.assertEqual(v.doc["name"], "La de la playa")
        self.assertTrue(v.save_now())
        path, notes = v.path, M.clone(v.doc["tracks"])
        v.open_doc(M.new_project())
        self.assertTrue(v.open_path(path))
        self.assertEqual((v.doc["name"], v.doc["tracks"]), ("La de la playa", notes))
        from music import cover
        im = cover.image(path, 200)
        self.assertGreater(len({im.pixel(x, y) for x in range(0, im.width(), 4) for y in range(0, im.height(), 4)}), 3)
        acts = R.actions("music")
        self.assertGreater(len(acts), 40)
        for a in acts:
            self.assertTrue(AB.handler(a.id), a.id)
        AB.run("music.part.mix")
        self.assertEqual((v.part, v.mc.part), ("mix", "mix"))
        AB.run("music.part.song")

    def test_the_key_changes(self):
        v = self.room()
        v.show_page("key")
        v.set_key(9, True)
        self.assertEqual((v.doc["key"], v.mc.value("key"), v.seg_mode.value()), ("La m", "La m", "m"))
        v.undo()
        self.assertEqual(v.doc["key"], "Do")

    def test_leaving_stops_the_sound(self):
        v = self.room()
        v.play()
        self.assertTrue(v.player.on)
        self.sh.switch("events")
        pump()
        self.assertFalse(v.player.on)


if __name__ == "__main__":
    unittest.main()
