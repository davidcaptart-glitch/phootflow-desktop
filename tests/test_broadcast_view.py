"""BROADCAST, la pantalla dentro de VIDEO: apagada de fábrica; no abre nada hasta que se pide; plató, mesa, grabar y llevar a Montar. Todo simulado."""
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

import tests._qt_env as QE

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton, QStackedWidget

import broadcast as BC
import broadcast.plato as P
import broadcast.sources as SR
import video.model as M
import video_shell as VS


class Screen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QE.app()
        cls.env = mock.patch.dict(os.environ, {SR.SIM: "3", BC.ENV_VAR: "1"})
        cls.env.start()
        cls.cfg = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        shutil.rmtree(cls.cfg, ignore_errors=True)

    def view(self):
        from broadcast.in_video import CastView
        v = CastView(tempfile.mkdtemp(dir=self.cfg))
        self.addCleanup(v.shutdown)
        v.resize(1366, 768)
        v.show()
        self.pump(.1)
        return v

    def pump(self, s):
        end = time.monotonic() + s
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(.004)

    def wait(self, f, s=30):
        end = time.monotonic() + s
        while not f() and time.monotonic() < end:
            self.pump(.02)
        self.assertTrue(f())

    def test_the_switch_decides_the_view(self):
        for on, name in (("1", "CastView"), ("0", "VideoView")):
            with mock.patch.dict(os.environ, {BC.ENV_VAR: on}):
                stack = QStackedWidget()
                v = VS.build(tempfile.mkdtemp(dir=self.cfg), stack)
                self.assertEqual(type(v).__name__, name)
                self.assertEqual("cast" in v.picks, on == "1")
                v.shutdown()

    def test_nothing_opens_until_asked_and_everything_works(self):
        v = self.view()
        c = v.cast
        v.set_part("cast")
        self.assertEqual((c.where, c.desk.on, v.line.isVisible(), c.isVisible()), ("begin", False, False, True))
        c.many_screens()
        self.assertEqual((c.where, c.desk.on, len(c.p["cams"]), len(c.p["mics"])), ("set", False, 3, 2))
        for x, who in zip(c.p["cams"], ("", "Ana", "Leo")):
            x["person"] = who
        for x, who in zip(c.p["mics"], ("Ana", "Leo")):
            x["person"] = who
        c.p.update(size="720", simple=False, mode="hand", titles=[{"id": "t1", "a": "Ana", "b": "Fotógrafa"}], folder=os.path.join(self.cfg, "salida"))
        c.change()
        c.b_on.click()
        self.wait(lambda: c.desk.state.get("cams") and all(x["ok"] for x in c.desk.state["cams"].values()))
        c.b_on.click()
        self.assertEqual(c.where, "desk")
        key = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_Space, Qt.NoModifier)
        key.ignore()
        c.event(key)
        self.assertTrue(key.isAccepted())                                  # Espacio cambia de cámara, no pone en marcha el montaje
        ids = [s["id"] for s in c.p["scenes"]]
        self.wait(lambda: c.desk.state.get("scene") == ids[0])
        QTest.keyClick(c, Qt.Key_2)
        self.assertEqual(c.next, ids[1])                                   # en la avanzada se prepara…
        self.pump(.3)
        self.assertEqual(c.desk.state["scene"], ids[0])
        QTest.keyClick(c, Qt.Key_Space)                                    # …y sale al pedirlo
        self.wait(lambda: c.desk.state["scene"] == ids[1])
        c.b_rec.click()
        self.wait(lambda: c.desk.state.get("seconds", 0) > 1)
        QTest.keyClick(c, Qt.Key_R)
        self.pump(.3)
        self.assertEqual(c.desk.state["state"], "recording")               # una tecla sin querer no termina
        v.set_part("cut")
        self.assertTrue(c.desk.recording and v.notice.isVisible() and "Grabando" in v.l_notice.text())
        with mock.patch("broadcast.view.QMessageBox.question", return_value=None):
            self.assertFalse(v.may_close())
        v.set_part("cast")
        c.b_rec.click()
        self.wait(lambda: c.where == "done" and c.job is None and not c.desk.recording)
        self.assertEqual(c.rec["state"], "done")
        next(b for b in c.done_sheet.findChildren(QPushButton) if b.text() == "Llevar a Montar").click()
        self.assertEqual(v.part, "cut")
        self.assertFalse(c.desk.on)                                        # al salir se apagan las cámaras
        self.assertGreater(M.frames(v.doc), 25)
        self.assertTrue(v.path and os.path.exists(v.path))
        self.assertTrue(v.line.isVisible())

    def test_my_set_comes_back(self):
        v = self.view()
        v.set_part("cast")
        v.cast.new_set()
        v.cast.p["name"] = "Los jueves"
        v.cast.change()
        v.shutdown()
        from broadcast.view import Cast
        c = Cast(v.cfg)
        self.addCleanup(c.shutdown)
        self.assertEqual((c.p["name"], c.where, c.desk.on), ("Los jueves", "set", False))

    def test_one_screen(self):
        v = self.view()
        v.set_part("cast")
        v.cast.one_screen()
        p = v.cast.p
        self.assertEqual((v.cast.where, p["one"], len(p["cams"]), p["each"], v.cast.desk.on), ("desk", True, 1, False, False))
        v.cast.many_screens()
        self.assertFalse(v.cast.p["one"])
        v.cast.one_screen()
        self.assertEqual((v.cast.p["id"], len(P.all_of(v.cfg))), (p["id"], 2))

    def test_no_dead_buttons(self):
        v = self.view()
        v.set_part("cast")
        v.cast.new_set()
        for where in ("set", "desk", "done"):
            v.cast.go(where)
            for b in v.cast.pages[where].findChildren(QPushButton):
                self.assertTrue(b.receivers("2clicked(bool)") or b.isCheckable(), b.text())


if __name__ == "__main__":
    unittest.main()
