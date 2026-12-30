"""BROADCAST, el módulo: apagado de fábrica; no abre nada hasta que se pide; plató, mesa, grabar y llevar a Montar. Todo simulado."""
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
from PySide6.QtWidgets import QPushButton

import broadcast as BC
import broadcast.plato as P
import broadcast.sources as SR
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
        from broadcast.module import BroadcastView
        v = BroadcastView(tempfile.mkdtemp(dir=self.cfg))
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

    def test_a_space_of_video_and_only_with_its_switch(self):
        from broadcast.space import BroadcastSpace
        from workspaces import registry as R
        self.addCleanup(BC.turn, False)
        base = {"PF-VID": {"nombre": "Video", "modulos": ("video", "motion"), "espacios": ()}}
        BC.turn(False)
        self.assertTrue(R.get("broadcast") is None and "ws:broadcast" in VS.asleep())
        self.assertEqual(VS.environments(base)["PF-VID"]["espacios"], ())
        BC.turn(True)
        self.assertIs(R.get("broadcast").view_class(), BroadcastSpace)
        self.assertEqual(VS.environments(base)["PF-VID"], {"nombre": "Video", "modulos": ("video", "motion"), "espacios": ("broadcast",)})
        self.assertTrue(VS.has("ws:broadcast") and "broadcast" not in VS.live() and not VS.has("video"))
        s = BroadcastSpace(tempfile.mkdtemp(dir=self.cfg))
        self.assertEqual((s.film.cast.desk.on, s.doc, s.may_close()), (False, None, True))
        s.shutdown()

    def test_nothing_opens_until_asked_and_everything_works(self):
        v = self.view()
        c = v.cast
        self.assertEqual((v.part, c.where, c.desk.on, c.b_rec.text()), ("one", "desk", False, "Encender la cámara"))       # ya elegidas, y apagadas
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
        v.set_part("one")
        v.hide()
        self.assertTrue(c.desk.recording and v.part == "many" and v.title().startswith("●"))       # salir no corta lo que se graba
        v.show()
        c.go("desk")
        with mock.patch("broadcast.view.QMessageBox.question", return_value=None):
            self.assertFalse(v.may_close())
        c.b_rec.click()
        self.wait(lambda: c.where == "done" and c.job is None and not c.desk.recording)
        self.assertEqual(c.rec["state"], "done")
        got = []
        c.to_editor.disconnect()
        c.to_editor.connect(got.append)
        next(b for b in c.done_sheet.findChildren(QPushButton) if b.text() == "Llevar a Montar").click()
        self.assertEqual(got[0]["folder"], c.rec["folder"])
        v.hide()
        self.assertFalse(c.desk.on)                                        # al salir se apagan las cámaras

    def test_let_ana_speak(self):
        v = self.view()
        c = v.cast
        c.new_set()
        for x, who in zip(c.p["mics"], ("Ana", "Leo")):
            x["person"] = who
        c.change()
        on = mock.patch.object(type(c.desk), "on", property(lambda _s: True))
        on.start()
        self.addCleanup(on.stop)
        c.desk.send = lambda **k: None
        def say(ana, leo):
            c.desk.state = {"voices": {"Ana": ana, "Leo": leo}}
            c._trial_step()
        c.desk.state = {"voices": {"Ana": -70, "Leo": -70}}
        c.start_trial()
        self.assertIn("Que hable Ana", c.l_trial.text())
        for a, l in ((-70, -72), *[(-20, -34)] * 20, *[(-30, -28)] * 20):
            say(a, l)
        self.assertEqual([m["level"] for m in c.p["mics"]], [-20, -28])
        self.assertIsNone(c.trial)
        c.start_trial()
        for a, l in ([(-34, -20)] * 20 + [(-20, -34)] * 20):                 # los micrófonos, cambiados
            say(a, l)
        self.assertIn("cambiados", c.said["text"])

    def test_my_set_comes_back(self):
        v = self.view()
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
        v.cast.one_screen()
        p = v.cast.p
        self.assertEqual((v.cast.where, p["one"], len(p["cams"]), p["each"], v.cast.desk.on), ("desk", True, 1, False, False))
        v.cast.many_screens()
        self.assertFalse(v.cast.p["one"])
        v.cast.one_screen()
        self.assertEqual((v.cast.p["id"], len(P.all_of(v.cfg))), (p["id"], 2))

    def test_no_dead_buttons(self):
        v = self.view()
        v.cast.new_set()
        for where in ("set", "desk", "done"):
            v.cast.go(where)
            for b in v.cast.pages[where].findChildren(QPushButton):
                self.assertTrue(b.receivers("2clicked(bool)") or b.isCheckable(), b.text())


if __name__ == "__main__":
    unittest.main()
