"""«Antes y después» junto a la foto (D-511): la misma pieza, en el mismo sitio, en EVENTS, STUDIO y EDITS."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import compare_dock as CD  # noqa: E402
import events_layout as EVL  # noqa: E402
import shell_frame as F  # noqa: E402
import tests.pick_session as PS  # noqa: E402
from tests.shell_frame_case import FrameCase, pump  # noqa: E402

ENVS = ("events", "studio", "edits")


class Docks(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        root = tempfile.mkdtemp()
        cls.dir = os.path.join(root, "Prueba")
        os.makedirs(cls.dir)
        im = np.full((400, 600, 3), 110, np.uint8)
        cv2.circle(im, (300, 200), 80, (40, 90, 200), -1)
        cv2.imwrite(os.path.join(cls.dir, "dibujo.jpg"), im)
        os.makedirs(os.path.join(root, "Torneo"))
        PS.open_in(cls.sh.events, os.path.join(root, "Torneo"), 12)
        for env in ("studio", "edits"):
            cls.sh.switch(env)
            v = cls.sh.view(env)
            v.open_folder(cls.dir)
            for _ in range(300):
                pump(1)
                if env == "edits" and v.cur is None and v.film.count():
                    v.film.setCurrentRow(0)
                if v.canvas.pm is not None:
                    break
                QTest.qWait(20)

    def setUp(self):
        super().setUp()
        EVL.set_mode(self.sh.events, "loupe")
        self.sh.events.grid.setCurrentRow(1)
        self.on()

    def tearDown(self):
        self.sh.menus.input.set_mode("auto", emit=True)
        self.sh.s.remove(F.HAND_KEY)
        for env in ENVS:
            self.view(env).set_compare("off")
        pump()

    def view(self, env):
        return self.sh.events if env == "events" else self.sh.view(env)

    def go(self, env):
        self.sh.switch(env)
        pump(10)
        v = self.view(env)
        v.mc.sync()
        pump(4)
        return v, v.mc.dock, v.mc.photo()

    def rect(self, w):
        return w.rect().translated(w.mapTo(self.f.root, QPoint(0, 0)))

    def test_same_place_and_nothing_under(self):
        for size, mode in (((1366, 768), "mouse"), ((1366, 768), "touch"), ((1500, 900), "pen")):
            self.sh.resize(*size)
            self.sh.menus.input.set_mode(mode, emit=True)
            pump(10)
            tops = set()
            for env in ENVS:
                v, k, c = self.go(env)
                d = v.mc
                self.assertTrue(k.isVisible(), (env, mode))
                r = self.rect(k)
                tops.add((r.top(), r.size().toTuple()))
                self.assertFalse(r.intersects(self.rect(c)), (env, mode))                # la foto no llega a su franja
                for g in (self.f.left, self.f.right, self.f.low_left, self.f.low_right, d.bar, d.sel, d.panel):
                    if g is not None and g.isVisible():
                        self.assertFalse(r.intersects(g.geometry()), (env, mode, g.accessibleName()))
                if mode == "touch":
                    self.assertTrue(all(min(b.width(), b.height()) >= 40 for b in k.b.values()))
            self.assertEqual(len(tops), 1, (mode, tops))

    def test_hold_click_and_curtains(self):
        for env in ENVS:
            v, k, c = self.go(env)
            full = k.b["full"]
            QTest.mousePress(full, Qt.LeftButton)
            self.assertEqual(c.cmp.mode, "full")
            QTest.qWait(int(CD.HOLD_S * 1000) + 60)
            QTest.mouseRelease(full, Qt.LeftButton)
            self.assertEqual(c.cmp.mode, "off", env)                                      # solo mientras se aprieta
            QTest.mouseClick(full, Qt.LeftButton)
            self.assertEqual((c.cmp.mode, full.on), ("full", True))
            QTest.mouseClick(full, Qt.LeftButton)
            self.assertEqual((c.cmp.mode, full.on), ("off", False))
            for m in ("v", "h"):
                QTest.mouseClick(k.b[m], Qt.LeftButton)
                self.assertEqual((c.cmp.mode, [x for x, b in k.b.items() if b.on]), (m, [m]))
            QTest.mousePress(full, Qt.LeftButton)                                         # con la cortina puesta, vuelve a ella
            QTest.qWait(int(CD.HOLD_S * 1000) + 60)
            QTest.mouseRelease(full, Qt.LeftButton)
            self.assertEqual(c.cmp.mode, "h")
            QTest.mouseClick(k.b["h"], Qt.LeftButton)
            self.assertEqual(c.cmp.mode, "off")

    def test_the_keys_say_the_same(self):
        for env in ENVS:
            v, k, c = self.go(env)
            w = v.grid if env == "events" else c
            w.setFocus()
            for key, mode in ((Qt.Key_Backslash, "full"), (Qt.Key_Backslash, "off"), (Qt.Key_Y, "v"), (Qt.Key_Y, "h"), (Qt.Key_Y, "off")):
                QTest.keyClick(w, key)
                c.repaint()
                self.assertEqual((c.cmp.mode, [x for x, b in k.b.items() if b.on]), (mode, [mode] if mode != "off" else []), env)

    def test_the_line_follows_the_hand(self):
        for env in ENVS:
            v, k, c = self.go(env)
            QTest.mouseClick(k.b["v"], Qt.LeftButton)
            for _ in range(200):
                if c.before is not None:
                    break
                QTest.qWait(20)
            c.repaint()
            r = c.r if env == "events" else c.img_rect
            y = int(r.center().y())
            at = QPoint(int(r.x() + r.width() * c.cmp.pos) + 18, y)                       # a 18 px de la línea, como cae un dedo
            QTest.mousePress(c, Qt.LeftButton, pos=at)
            QTest.mouseMove(c, QPoint(int(r.x() + r.width() * .25), y))
            QTest.mouseRelease(c, Qt.LeftButton, pos=QPoint(int(r.x() + r.width() * .25), y))
            self.assertAlmostEqual(c.cmp.pos, .25, delta=.02, msg=env)
            self.assertTrue(k.isVisible())
            c.cmp.pos = .5

    def test_it_gets_out_of_the_way(self):
        v, k, c = self.go("studio")
        v.mc.press("crop")
        pump(8)
        self.assertFalse(k.isVisible())
        v.mc.press("crop")
        pump(8)
        self.assertTrue(k.isVisible())
        v, k, _c = self.go("events")
        v.mc.press("crop")
        pump(8)
        self.assertFalse(k.isVisible())
        v.mc.press("photo")
        EVL.set_mode(v, "grid")
        v.mc.sync()
        self.assertFalse(k.isVisible())
        EVL.set_mode(v, "loupe")
        v, k, c = self.go("edits")
        QApplication.processEvents()
        k._aside(True)                                                                    # pintando encima
        self.assertFalse(k.isVisible())
        k._aside(False)
        self.assertTrue(k.isVisible())

    def test_nothing_of_one_module_stays_on_another(self):
        """Fallo de antes: la tira de fotos de EVENTS se quedaba encima de STUDIO y EDITS."""
        for env in ("studio", "edits", "events"):
            self.go(env)
            for other in ENVS:
                d = self.view(other).mc
                seen = [g.accessibleName() for g in (d.bar, d.panel, *d.extra) if g.isVisible()]
                self.assertEqual(bool(seen), other == env, (env, other, seen))
        self.assertTrue(self.view("events").mc.strip.isVisible())

    def test_off_takes_it_away(self):
        v, _k, c = self.go("edits")
        self.f.set_on(False)
        pump(8)
        self.assertEqual(c.cmp.top, 0)
        self.assertFalse(self.sh.findChildren(CD.Dock))
        v.set_compare("v")
        self.assertEqual(c.cmp.mode, "v")


if __name__ == "__main__":
    unittest.main()
