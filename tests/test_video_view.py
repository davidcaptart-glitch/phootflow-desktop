"""VIDEO, la pantalla: apagada de fábrica; cortar, ordenar y tirar de los bordes con el ratón; cada botón hace lo suyo; ver y exportar."""
import os
import tempfile
import time
import unittest
from fractions import Fraction as F
from unittest import mock

import tests._qt_env as QE  # noqa: E402

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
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

    def test_what_is_used_most_fits_and_the_position_is_folded(self):
        v = self.v
        v.tl.choose(self.clips()[1]["id"])
        v.show_page("clip")
        self.pump()
        self.assertEqual(v.rows["fin"].y(), v.rows["fout"].y())        # la entrada y la salida, en la misma línea
        self.assertTrue(v.rows["zoom"].isVisible())
        self.assertFalse(v.rows["fx"].isVisible())
        v.b_frame.click()
        self.assertTrue(v.rows["fx"].isVisible())

    def test_no_color_is_written_by_hand(self):
        """Los colores salen de `theme` y del módulo: los temas de día y de noche los cambian en un solo sitio. Lo que es del vídeo de la persona, no."""
        import re
        from pathlib import Path
        root = Path(VV.__file__).parent.parent
        own = {("video/model.py", "#FFFFFF"), ("video/paint.py", "#C8C8C8"), ("motion/ops.py", "#FFFFFF"), ("motion/paint.py", "#FFFFFF"),
               ("motion/view.py", "#FFFFFF"), ("motion/view.py", "#0B1A30")}
        for f in [*(root / "video").glob("*.py"), *(root / "motion").glob("*.py")]:
            name = f"{f.parent.name}/{f.name}"
            for c in re.findall(r"#[0-9A-Fa-f]{6}\b", f.read_text(encoding="utf-8")):
                self.assertIn((name, c), own)

    def test_a_finger_catches_from_further(self):
        """Con el dedo, el borde y el punto de la entrada suave se cogen de más lejos, y no se estorban: arriba el punto, debajo el borde."""
        from PySide6.QtCore import QPointF
        import video.timeline as TL
        tl, c = self.v.tl, self.clips()[1]
        tl.choose(c["id"])
        r = tl._row_box(c)
        near, dot = QPointF(r.right() - 14, r.bottom() - 8), QPointF(r.left() + 16 + 12, r.top() + 9)
        self.assertEqual([tl.hit(q)[1] for q in (near, dot)], ["body", "body"])
        with mock.patch.object(TL, "reach", return_value=1.8):
            self.assertEqual([tl.hit(q)[1] for q in (near, dot)], ["end", "in"])
            self.assertEqual(tl.hit(r.center())[1], "body")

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

    def test_fades_pulled_with_the_mouse(self):
        v, c = self.v, self.clips()[0]["id"]
        v.tl.choose(c)
        a, b = v.tl.dots(self.clips()[0], self.box(0))
        self.drag(a.toPoint(), (a + QPointF(v.tl.scale, 0)).toPoint())
        self.assertAlmostEqual(float(self.clips()[0]["fade_in"]), 1, delta=.05)
        self.drag(b.toPoint(), (b - QPointF(v.tl.scale / 2, 0)).toPoint())
        self.assertAlmostEqual(float(self.clips()[0]["fade_out"]), .5, delta=.05)
        self.assertEqual(self.clips()[0]["dur"], 4)
        v.undo()
        v.undo()
        self.assertEqual(self.clips()[0]["fade_in"], 0)

    def box(self, i):
        tr, y, h = next(r for r in self.v.tl.rows() if r[0] is M.main_track(self.v.doc))
        return self.v.tl.box(tr["clips"][i], y, h)

    def test_wave_and_talking(self):
        v = self.v
        v.add_files([self.song])
        self.pump(lambda: self.song in v.sounds.peaks, 5)
        w = v.sounds.peaks[os.path.abspath(self.song)]
        self.assertAlmostEqual(len(w), 300, delta=2)
        v.grab()
        v.tl.choose(self.clips()[0]["id"])
        v.press("sound")
        self.assertTrue(v.voice.isVisible())
        v.voice.click()
        self.assertTrue(self.clips()[0]["voice"])

    # --- las tareas
    def test_split_join_and_remove(self):
        v = self.v
        v.player.seek(F(2))
        v.press("split")
        self.assertEqual([c["dur"] for c in self.clips()][:2], [2, 2])
        v.tl.choose(self.clips()[0]["id"])
        v.press("clip")
        self.assertTrue(v.b_join.isVisible())
        v.b_join.click()
        self.assertEqual(len(self.clips()), 3)
        v.tl.choose(self.clips()[1]["id"])
        v.press("remove")
        self.assertEqual(M.duration(v.doc), 8)
        self.assertEqual(v.tl.sel, "")
        self.assertTrue(os.path.isfile(self.pic))

    def test_buttons_only_when_they_do_something(self):
        v = self.v
        v.tl.choose("")
        self.assertEqual({k for k, b in v.bt.items() if b.isEnabled()}, {"add", "music", "text", "format", "record", "mix", "level"})     # el cursor, en el 0: no hay qué partir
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

    def test_two_lines_offered_when_tight(self):
        v = self.v
        v.player.seek(F(1))
        c = v.act("t", O.add_title, "Tres días junto al mar", F(0), F(3))
        v.tl.choose(c["id"])
        v.press("text")
        self.assertFalse(v.b_two.isVisible())                    # en horizontal cabe de sobra
        v.act("f", O.set_format, "9:16")
        self.assertEqual(v.bt["format"].value(), "9:16")
        self.assertTrue(v.b_two.isVisible())
        v.b_two.click()
        self.assertEqual(v.picked()[1]["text"], "Tres días\njunto al mar")
        self.assertEqual(v.text.toPlainText(), "Tres días\njunto al mar")
        self.assertFalse(v.b_two.isVisible())
        self.assertFalse(v.rows["tx"].isVisible())
        v.b_pos.click()
        self.assertTrue(v.rows["tx"].isVisible())

    def test_free_version_is_told_before_saving(self):
        import free_export as FE
        import free_export_ui as FEU
        said = []
        with mock.patch.object(FE, "policy", lambda env: FE.Policy(env, True, 2048)), mock.patch.object(FEU, "_told", set()), \
                mock.patch.object(FEU, "ask_fn", lambda title, text, buttons: said.append(text) or -1), \
                mock.patch.object(VV.QFileDialog, "getSaveFileName") as ask:
            self.v.export()
        self.assertIn("Versión gratuita de Video", said[0])
        ask.assert_not_called()                                  # dijo que no: ni pregunta dónde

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

    # --- tocar en la propia imagen
    def pull(self, a: QPointF, b: QPointF, mod=Qt.NoModifier, drop=True):
        s = self.v.stage
        QTest.mousePress(s, Qt.LeftButton, mod, a.toPoint())
        for k in (.4, .8, 1):
            e = QMouseEvent(QMouseEvent.MouseMove, a + (b - a) * k, s.mapToGlobal(a + (b - a) * k), Qt.NoButton, Qt.LeftButton, mod)
            s.mouseMoveEvent(e)
        if drop:
            QTest.mouseRelease(s, Qt.LeftButton, mod, b.toPoint())

    def title(self):
        self.v.player.seek(F(1))
        c = self.v.act("t", O.add_title, "Hola", F(0), F(3))
        return lambda: M.find(self.v.doc, c["id"])[2]["style"], c["id"]

    def test_title_dragged_on_the_picture(self):
        style, cid = self.title()
        s = self.v.stage
        c0 = s.title_box(M.find(self.v.doc, cid)[2]).center()
        r = s.picture()
        self.pull(c0, c0 - QPointF(0, r.height() * .3), Qt.ControlModifier)
        self.assertEqual(self.v.tl.sel, cid)
        self.assertAlmostEqual(style()["y"], .52, delta=.02)
        self.assertAlmostEqual(style()["x"], .5, delta=.01)
        self.v.undo()
        self.assertEqual(style()["y"], .82)
        self.pull(c0, QPointF(c0.x() + 5, r.center().y() + 5))          # cerca del centro se pega
        self.assertAlmostEqual(style()["y"], .5, delta=.005)
        self.assertAlmostEqual(style()["x"], .5, delta=.005)

    def test_title_resized_by_a_corner(self):
        style, cid = self.title()
        self.v.tl.choose(cid)
        b = self.v.stage.title_box(M.find(self.v.doc, cid)[2])
        self.pull(b.bottomRight(), b.center() + (b.bottomRight() - b.center()) * 1.5)
        self.assertAlmostEqual(style()["size"], 13.5, delta=.4)
        self.pull(b.center(), b.center() + QPointF(60, 0), drop=False)
        self.v._esc()
        self.assertEqual(style()["x"], .5)

    def test_vertical_frame_moved_by_hand(self):
        v = self.v
        v.act("f", O.set_format, "9:16")
        v.player.seek(F(1))
        c = lambda: self.clips()[0]["frame"].get("9:16") or {}      # noqa: E731
        mid = v.stage.picture().center()
        whole = v.stage._whole(self.clips()[0]["id"])
        self.pull(mid, mid + QPointF(40, 0))
        now = v.stage._whole(self.clips()[0]["id"])
        self.assertAlmostEqual(now.x() - whole.x(), 40, delta=1.5)     # la imagen va con la mano
        self.assertLess(c()["x"], .5)
        self.pull(mid, mid + QPointF(5000, 0))
        self.assertEqual(c()["x"], 0)                                   # nunca deja hueco
        self.pull(v.stage.picture().bottomRight() - QPointF(9, 9), v.stage.picture().bottomRight() + QPointF(60, 107))
        self.assertGreater(c()["zoom"], 1.2)
        self.assertNotIn("16:9", self.clips()[0]["frame"])              # el horizontal no cambia
        for _ in range(3):
            v.undo()
        self.assertEqual(c(), {})

    def test_wheel_zoom_is_one_step_and_double_click_opens(self):
        v = self.v
        v.player.seek(F(1))
        v.tl.choose(self.clips()[0]["id"])
        p = v.stage.picture().center()
        for _ in range(3):
            v.stage.wheelEvent(QWheelEvent(p, p, QPoint(), QPoint(0, 120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
        self.assertAlmostEqual(self.clips()[0]["frame"]["16:9"]["zoom"], 1.331, delta=.01)
        v.undo()
        self.assertEqual(self.clips()[0]["frame"], {})
        QTest.mouseDClick(v.stage, Qt.LeftButton, Qt.NoModifier, p.toPoint())
        self.assertEqual(v.open_page, "clip")

    def test_play_keys(self):
        v = self.v
        v.activateWindow()
        v.setFocus()
        v.player.seek(F(1))
        QTest.keyClick(v, Qt.Key_Right)
        self.assertEqual(v.player.t, 1 + M.frame_dur(v.doc))
        v.b_back.click()
        self.assertEqual(v.player.t, 1)
        QTest.keyClick(v, Qt.Key_Space)
        self.assertTrue(v.player.playing)
        v.b_play.click()
        self.assertFalse(v.player.playing)
        v.tl.choose(self.clips()[0]["id"])
        v.show_page("color")
        bar, t = v.rows["light"].bar, v.player.t
        bar.setFocus()
        QTest.keyClick(bar, Qt.Key_Right)
        self.assertEqual((bar.value(), v.player.t), (1, t))             # las flechas son del mando enfocado

    def test_full_screen(self):
        v = self.v
        v.b_full.click()
        self.assertIsNotNone(v.full)
        self.pump(s=.3)
        QTest.keyClick(v.full, Qt.Key_Space)
        self.assertTrue(v.player.playing)
        QTest.keyClick(v.full, Qt.Key_Escape)
        self.assertIsNone(v.full)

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
                shown = [g for g in (v.left, v.right, v.low, v.line, v.bar, v.panel) if g.isVisible()]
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
        note.assert_called_once_with([out], derived_from=self.v.path, module="video")


if __name__ == "__main__":
    unittest.main()
