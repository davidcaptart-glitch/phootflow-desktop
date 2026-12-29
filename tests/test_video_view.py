"""VIDEO, la pantalla: apagada de fábrica; cortar, ordenar y tirar de los bordes con el ratón; cada botón hace lo suyo; ver y exportar."""
import os
import tempfile
import time
import unittest
from fractions import Fraction as F
from unittest import mock

import tests._qt_env as QE  # noqa: E402

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest

import video.model as M
import video.ops as O
import video.view as VV
from tests import video_media as V
from video.store import STORE


class Off(unittest.TestCase):
    def test_off_until_asked(self):
        s = QSettings(os.path.join(tempfile.mkdtemp(), "a.ini"), QSettings.IniFormat)
        with mock.patch.dict(os.environ):
            os.environ.pop(VV.ENV_VAR, None)
            self.assertFalse(VV.wanted(s))
            s.setValue(VV.KEY, "true")
            self.assertTrue(VV.wanted(s))
            os.environ[VV.ENV_VAR] = "0"
            self.assertFalse(VV.wanted(s))


class Screen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QE.app()
        d = cls.dir = tempfile.mkdtemp()
        cls.clip = V.video(os.path.join(d, "a.mp4"), 100)
        cls.pic = V.photo(os.path.join(d, "b.jpg"))
        cls.song = V.tone(os.path.join(d, "c.wav"), 3)

    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        v = self.v = VV.VideoView(self.cfg)
        v.resize(1500, 860)
        v.show()
        v.add_files([self.clip, self.pic, self.clip])       # 0–4, 4–8, 8–12
        self.addCleanup(v.close)
        self.pump()

    def pump(self, until=lambda: False, s=0.05):
        end = time.time() + s
        while time.time() < end and not until():
            self.app.processEvents()
            time.sleep(.005)

    def clips(self):
        return M.main_track(self.v.doc)["clips"]

    def at(self, t, dy=30) -> QPoint:
        tl = self.v.tl
        y = next(y for tr, y, _h in tl.rows() if tr is M.main_track(self.v.doc))
        return QPoint(round(tl.x(t)), int(y) + dy)

    def drag(self, a: QPoint, b: QPoint, drop=True):
        tl = self.v.tl
        QTest.mousePress(tl, Qt.LeftButton, Qt.NoModifier, a)
        for k in (.3, .7, 1):
            QTest.mouseMove(tl, QPoint(round(a.x() + (b.x() - a.x()) * k), a.y()))
        if drop:
            QTest.mouseRelease(tl, Qt.LeftButton, Qt.NoModifier, b)

    # --- la línea de tiempo
    def test_click_picks_and_moves_the_cursor(self):
        QTest.mouseClick(self.v.tl, Qt.LeftButton, Qt.NoModifier, self.at(5))
        self.assertEqual(self.v.tl.sel, self.clips()[1]["id"])
        self.assertAlmostEqual(float(self.v.player.t), 5, delta=.05)

    def test_drag_reorders_in_one_step(self):
        ids = [c["id"] for c in self.clips()]
        self.drag(self.at(1), self.at(7.8))
        self.assertEqual([c["id"] for c in self.clips()], [ids[1], ids[0], ids[2]])
        self.v.undo()
        self.assertEqual([c["id"] for c in self.clips()], ids)

    def test_pulling_an_edge_trims_and_closes_the_gap(self):
        self.drag(self.at(4) - QPoint(5, 0), self.at(3) - QPoint(5, 0))
        a, b, _c = self.clips()
        self.assertAlmostEqual(float(a["dur"]), 3, delta=.05)
        self.assertEqual(b["start"], M.end(a))
        self.v.undo()
        self.assertEqual(self.clips()[0]["dur"], 4)
        self.v.redo()
        self.assertAlmostEqual(float(self.clips()[0]["dur"]), 3, delta=.05)

    def test_esc_leaves_a_drag_as_it_was(self):
        self.drag(self.at(4) - QPoint(5, 0), self.at(2), drop=False)
        self.assertLess(self.clips()[0]["dur"], 4)
        self.v._esc()
        QTest.mouseRelease(self.v.tl, Qt.LeftButton, Qt.NoModifier, self.at(2))
        self.assertEqual(self.clips()[0]["dur"], 4)
        self.assertEqual(M.duration(self.v.doc), 12)

    def test_ctrl_wheel_zooms_around_the_pointer(self):
        tl = self.v.tl
        p, before = QPointF(tl.x(6), 50), tl.scale
        e = QWheelEvent(p, tl.mapToGlobal(p), QPoint(), QPoint(0, 240), Qt.NoButton, Qt.ControlModifier, Qt.NoScrollPhase, False)
        tl.wheelEvent(e)
        self.assertGreater(tl.scale, before)
        self.assertAlmostEqual(tl.x(6), p.x(), delta=1)

    # --- las tareas
    def test_split_join_and_remove(self):
        v = self.v
        v.player.seek(F(2))
        v.press("split")
        self.assertEqual([c["dur"] for c in self.clips()][:2], [2, 2])
        v.tl.choose(self.clips()[0]["id"])
        self.assertTrue(v.bt["join"].isEnabled())
        v.press("join")
        self.assertEqual(len(self.clips()), 3)
        v.tl.choose(self.clips()[1]["id"])
        v.press("remove")
        self.assertEqual(M.duration(v.doc), 8)
        self.assertEqual(v.tl.sel, "")
        self.assertTrue(os.path.isfile(self.pic))

    def test_buttons_only_when_they_do_something(self):
        v = self.v
        v.tl.choose("")
        self.assertEqual({k for k, b in v.bt.items() if b.isEnabled()}, {"add", "music", "text"})     # el cursor, en el 0: no hay qué partir
        v.tl.choose(self.clips()[0]["id"])
        self.assertFalse(v.bt["step"].isEnabled())                                                     # el primero no tiene anterior
        v.tl.choose(self.clips()[1]["id"])
        self.assertTrue(v.bt["step"].isEnabled())
        self.assertFalse(v.bt["sound"].isEnabled())                                                    # una foto no suena

    def test_a_slider_is_one_step(self):
        v = self.v
        c = self.clips()[0]["id"]
        v.tl.choose(c)
        v.press("color")
        bar = v.rows["light"].bar
        bar.setSliderDown(True)
        for x in (5, 20, 40):
            bar.setValue(x)
        bar.setSliderDown(False)
        self.assertEqual(self.clips()[0]["color"]["light"], 40)
        v.undo()
        self.assertEqual(self.clips()[0]["color"]["light"], 0)
        self.assertEqual(len(self.clips()), 3)
        self.assertEqual(bar.value(), 0)

    def test_title_written_from_the_panel(self):
        v = self.v
        v.player.seek(F(1))
        v.press("text")
        v.text.setPlainText("Hola")
        v.text.setPlainText("Hola, mar")
        t = M.tracks(v.doc, "title")[0]["clips"][0]
        self.assertEqual((t["text"], t["start"]), ("Hola, mar", 1))
        v.undo()
        self.assertEqual(v.picked()[1]["text"], "Escribe aquí")

    def test_step_and_shape(self):
        v = self.v
        v.tl.choose(self.clips()[1]["id"])
        v.press("step")
        v.steps["dissolve"].click()
        self.assertLess(M.duration(v.doc), 12)
        self.assertEqual(v.bt["step"].value(), "Suave")
        v.act("Formato", O.set_format, "9:16")
        r = v.picture()
        self.assertAlmostEqual(r.width() / r.height(), 9 / 16, delta=.01)

    # --- traer, ver, guardar y sacar
    def test_music_and_a_bad_file(self):
        bad = os.path.join(self.cfg, "roto.mp4")
        with open(bad, "wb") as f:
            f.write(b"nada")
        self.assertEqual(self.v.add_files([bad, self.song]), 1)
        s = M.tracks(self.v.doc, "audio")[0]["clips"][0]
        self.assertAlmostEqual(float(s["dur"]), 3, delta=.05)
        self.assertIn("roto.mp4", self.v.l_notice.text())

    def test_picture_and_play(self):
        v = self.v
        self.pump(lambda: v.im is not None, 5)
        self.assertIsNotNone(v.im)
        v.player.play()
        self.pump(lambda: v.player.t > F(1, 5), 3)
        v.player.stop()
        self.assertGreater(v.player.t, F(1, 5))
        v.player.seek(F(119, 10))
        v.player.play()
        self.pump(lambda: not v.player.playing, 3)
        self.assertFalse(v.player.playing)                       # al final se para solo

    def test_nothing_covers_the_picture(self):
        v = self.v
        for w, h in ((980, 620), (1366, 768), (1920, 1080)):
            v.resize(w, h)
            for page in ("", "clip"):
                v.tl.choose(self.clips()[0]["id"])
                v.show_page(page)
                r = v.picture()
                self.assertGreater(r.height(), 150)
                shown = [g for g in (v.left, v.right, v.low, v.play, v.line, v.bar, v.panel) if g.isVisible()]
                for g in shown:
                    self.assertFalse(r.intersects(g.geometry()), (w, page, g.accessibleName()))
                    self.assertTrue(v.rect().contains(g.geometry()), (w, page, g.accessibleName()))
                for i, a in enumerate(shown):
                    for b in shown[i + 1:]:
                        self.assertFalse(a.geometry().intersects(b.geometry()), (w, page, a.accessibleName(), b.accessibleName()))

    def test_saved_on_close_and_missing_said(self):
        v, pid = self.v, self.v.doc["id"]
        extra = V.photo(os.path.join(self.cfg, "x.jpg"))
        v.add_files([extra])
        v.close()
        os.remove(extra)
        doc = STORE.load(self.cfg, pid)
        self.assertEqual(len(M.main_track(doc)["clips"]), 4)
        w = VV.VideoView(self.cfg, doc)
        self.addCleanup(w.close)
        self.assertIn("x.jpg", w.l_notice.text())

    def test_export_from_the_button(self):
        v = self.v
        v.act("Quitar", O.remove, [c["id"] for c in self.clips()[1:]])
        out = os.path.join(self.cfg, "sale.mp4")
        with mock.patch.object(VV.QFileDialog, "getSaveFileName", return_value=(out, "")), \
                mock.patch("export_visible.note_exports") as note:
            v.b_export.click()
            self.assertFalse(v.b_export.isEnabled())
            self.pump(lambda: v.job is None, 60)
        self.assertTrue(os.path.getsize(out))
        self.assertIn("Guardado: sale.mp4", v.l_notice.text())
        note.assert_called_once_with([out], module="video")


if __name__ == "__main__":
    unittest.main()
