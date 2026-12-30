"""VIDEO en el programa (`video_shell`, `video_frame`): apagado no existe; encendido, su entorno, sus mandos en el marco y todo vuelve al apagarlo."""
import os
import tempfile
import unittest
from unittest import mock

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu

import brand_icons as BI
import shell_frame as F
import shell_open as SO
import shell_panes as SP
import shell_views as SV
import podcast as PC
import video_shell as VS
from tests import video_media as V
from tests.shell_frame_case import FrameCase, pump


class Switch(unittest.TestCase):
    def tearDown(self):
        VS.turn(False)
        PC.turn(False)

    def test_off_nobody_names_it_and_back(self):
        s = QSettings(os.path.join(tempfile.mkdtemp(), "a.ini"), QSettings.IniFormat)
        with mock.patch.dict(os.environ):
            os.environ.pop(VS.ENV_VAR, None)
            VS.start(s)
            before = [(BI.MODULES, SP.ENVS, SP.CHOICES, SO.ENVS)]
            self.assertFalse(VS.on() or any("video" in x for x in before[0]) or "PF-VID" in F.environments() or VS.rail())
            with self.assertRaises(SV.ViewError):
                SV.check_target("video")
            s.setValue(VS.KEY, "true")
            VS.start(s)
            self.assertTrue(all("video" in x for x in (BI.MODULES, SP.ENVS, SP.CHOICES, SO.ENVS)))
            self.assertEqual((SP.CHOICES[-1], F.home_of("video"), F.home_of("edits")), ("library", "PF-VID", "PF-PHO"))
            SV.check_target("video")
            VS.turn(False)
            PC.turn(False)                                         # PODCAST se enciende con él
            self.assertEqual(before, [(BI.MODULES, SP.ENVS, SP.CHOICES, SO.ENVS)])

    def test_the_same_switch_as_the_module(self):
        import video.view as VV
        self.assertEqual((VS.KEY, VS.ENV_VAR, BI.ACCENT["video"].lower()), (VV.KEY, VV.ENV_VAR, VV.TONE.lower()))


class Video(FrameCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {VS.ENV_VAR: "1"})
        cls.env.start()
        super().setUpClass()
        d = tempfile.mkdtemp()
        cls.files = [V.photo(os.path.join(d, "b.jpg")), V.video(os.path.join(d, "a.mp4"), 50), V.tone(os.path.join(d, "c.wav"), 3)]
        cls.sh.switch("video")
        cls.v = cls.sh.made("video")
        cls.v.add_files(cls.files)
        cls.sh.switch("events")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.env.stop()
        VS.turn(False)

    def deck(self):
        f = self.on()
        f.set_environment("PF-VID")
        self.assertTrue(self.sh.switch("video"))
        QTest.qWait(120)
        self.v.set_part("cut")
        self.v.show_page("")
        self.v.tl.choose(self.v.doc["tracks"][0]["clips"][0]["id"])
        self.v.player.seek(1)
        QTest.qWait(80)
        return self.v.mc

    def test_its_own_environment(self):
        d, f = self.deck(), self.f
        self.assertEqual((f.environment(), f.color("video").lower()), ("PF-VID", "#4fb0ff"))
        self.assertEqual([k for k, b in f.bar.buttons_.items() if not b.isHidden()], ["video", "motion", "podcast"])
        f.open_pop("env")
        self.assertTrue(f.env_rows["PF-VID"].isEnabled())
        self.assertNotIn("Video", f.env_rows)                            # ya no es «Próximamente»
        f.close_pop()
        with mock.patch("entorno_gratuito_ui.pick") as ask:
            f._pick_env("PF-VID")
        ask.assert_not_called()
        self.assertTrue(d.bar.isVisible())

    def test_icons_with_their_name(self):
        """D-512: cada tarea de VIDEO y de MOTION, con su dibujo y su nombre, sin cortarse, con ratón, lápiz y dedo."""
        import shell_buttons as B
        d = self.deck()
        self.assertTrue(self.sh.switch("motion"))
        QTest.qWait(120)
        self.f.refresh()
        pump(12)
        two = (("video", d), ("motion", self.sh.made("motion").mc))
        for _env, d in two:
            self.assertEqual(set(d.icons), set(d.bt))
            self.assertFalse([n for n in d.icons.values() if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            for env, d in two:
                self.sh.switch(env)
                QTest.qWait(80)
                for part, *_r in d.parts or ((None,),):
                    if part:
                        d.choose(part)
                        QTest.qWait(40)
                    self.assertFalse([k for k, x in d.bt.items() if x.isVisible() and x.width() < x.sizeHint().width()], (mode, env, part))
        self.sh.menus.input.set_mode("auto", emit=True)
        self.sh.switch("video")

    def test_tasks_panel_and_line(self):
        d, v = self.deck(), self.v
        from video.view import TASKS
        self.assertEqual(set(d.bt), {t[0] for t in TASKS if t} | {"more"})
        self.assertFalse(any(g.isVisible() for g in (v.left, v.right, v.low, v.bar, v.panel)))
        self.assertTrue(v.line.isVisible() and v.stage.isVisible())
        self.assertLessEqual(v.line.geometry().bottom(), d.bar.y())
        for k in ("clip", "color"):
            d.press(k)
            QTest.qWait(60)
            self.assertEqual((d.at, v.open_page, d.panel.isVisible()), (k, k, True))
            self.assertTrue(d.panel.isAncestorOf(v.page[k]) and v.page[k].isVisible())
            self.assertLess(v.stage.geometry().right(), d.panel.x())      # el vídeo se aparta
            self.assertLess(d.panel.geometry().bottom(), v.line.y())
        self.assertEqual((d.value("format"), d.value("clip")), ("16:9", "4,0 s"))
        d.close()
        self.assertEqual((v.open_page, d.panel.isVisible()), ("", False))
        self.assertFalse(d.bt["step"].isEnabled())                       # el primero no tiene paso
        m = QMenu()
        d.fill_more(m)
        self.assertIn("Vídeo nuevo", [a.text() for a in m.actions()])

    def test_undo_name_and_export_of_the_frame(self):
        d, v, f = self.deck(), self.v, self.f
        n = len(v.doc["tracks"][0]["clips"])
        d.press("split")
        QTest.qWait(80)
        self.assertEqual(len(v.doc["tracks"][0]["clips"]), n + 1)
        f._edit("undo")
        self.assertEqual(len(v.doc["tracks"][0]["clips"]), n)
        self.assertTrue(d.can_redo())
        f._edit("redo")
        self.assertEqual(len(v.doc["tracks"][0]["clips"]), n + 1)
        f._edit("undo")
        v.rename()                                                      # en su sitio, sin ventana
        f.renaming.setText("Boda")
        QTest.keyClick(f.renaming, Qt.Key_Return)
        self.assertEqual(f.doc("video"), "Boda")
        with mock.patch.object(v, "export") as out:
            self.sh.export_current()
        out.assert_called_once()

    def test_modes_and_split(self):
        d, v, sh = self.deck(), self.v, self.sh
        d.press("clip")
        for mode in ("touch", "pen", "mouse"):
            sh.menus.input.set_mode(mode, emit=True)
            def apart():
                r = v.line.geometry().translated(v.mapTo(d.host, v.rect().topLeft()) if d.host is not v else v.rect().topLeft())
                b, p = d.bar.geometry(), d.panel.geometry()
                return not (p.intersects(b) or r.intersects(b) or r.intersects(p))
            for _ in range(20):                                          # con el equipo cargado tarda en asentarse
                QTest.qWait(100)
                if apart():
                    break
            self.assertTrue(apart(), mode)
        sh.menus.input.set_mode("auto", emit=True)
        sh.tabs.view_buttons["split"].click()
        QTest.qWait(300)
        self.assertIs(d.host, v)
        self.assertLess(v.line.width(), 800)
        sh.tabs.view_buttons["one"].click()
        QTest.qWait(200)
        self.assertIsNot(d.host, v)

    def test_everything_goes_back(self):
        d, v = self.deck(), self.v
        self.f.set_on(False)
        pump(10)
        v.show_page("")
        was = (v.minimumSize(), v.stack.parentWidget() is v.panel, [g.isHidden() for g in (v.left, v.right, v.low, v.bar, v.line)])
        d = self.deck()
        d.press("color")
        self.f.set_on(False)
        pump(10)
        self.assertIsNone(v.mc)
        self.assertEqual((v.open_page, v.panel.isVisible()), ("color", True))
        v.show_page("")
        self.assertEqual(was, (v.minimumSize(), v.stack.parentWidget() is v.panel, [g.isHidden() for g in (v.left, v.right, v.low, v.bar, v.line)]))
        self.assertTrue(v.left.isVisible() and was[1])

    def test_a_video_of_the_session(self):
        self.deck()
        with mock.patch("app.UI.CommandPalette") as pal:
            self.sh.command_palette()
        self.assertIn("Ir a Video", [a[1] for a in pal.call_args[0][1]])
        with mock.patch.object(self.v, "make_from_session") as go:
            self.sh.events.src.setText(tempfile.gettempdir())
            self.assertTrue(VS.from_session(self.sh))
            self.sh.events.src.setText("")
        go.assert_called_once()

    def test_leaving_saves_it(self):
        self.deck()
        self.v.act("Quitar", lambda doc: doc.update(name="Otro"))
        self.assertTrue(self.v.ed.history.dirty())
        self.sh.switch("events")
        self.assertFalse(self.v.ed.history.dirty())


if __name__ == "__main__":
    unittest.main()
