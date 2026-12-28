"""Lo de abajo del marco nuevo: deshacer, Historial, Últimos trabajos, Atajos y Colaboración. Cada botón pulsa el de siempre, el trabajo
se aparta y, al apagarlo, la barra vuelve a su sitio."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QPoint, QRect  # noqa: E402

import assistant_ui as AU  # noqa: E402
import shell_frame as F  # noqa: E402
from tests.shell_frame_case import FrameCase, pump  # noqa: E402


class Low(FrameCase):
    def on(self, env="vector", w=1500, h=900):
        f = super().on()
        self.sh.switch(env)
        self.sh.resize(w, h)
        f.refresh()
        pump(12)
        return f

    def tearDown(self):
        h = self.sh.history_host
        h.show_strip(False)
        h.show_collab(False)
        self.sh.menus.input.set_mode("mouse", emit=True)
        self.sh.menus.input.set_mode("auto", emit=True)
        pump()

    def work(self):
        return QRect(self.sh.stack.mapTo(self.f.root, QPoint(0, 0)), self.sh.stack.size())

    def in_root(self, w):
        return QRect(w.mapTo(self.f.root, QPoint(0, 0)), w.size())

    def test_the_old_bar_gives_way_and_comes_back(self):
        h = self.sh.history_host
        self.assertTrue(h.bar.isVisible())
        f = self.on()
        self.assertFalse(h.bar.isVisible())
        self.assertTrue(all(b.isVisible() for b in (f.b_undo, f.b_redo, f.b_hist, f.b_works, f.b_keys, f.b_collab)))
        f.b_collab.click()
        pump()
        f.set_on(False)
        pump()
        self.assertTrue(h.bar.isVisible())
        self.assertIsNone(h.frame)
        self.assertIsNone(self.sh.shortcuts.stand_in)
        self.assertTrue(h._dock.isAncestorOf(h.collab_panel))          # Colaboración, otra vez en su columna
        self.assertTrue(h.collab_panel.property("docked"))

    def test_history_lifts_the_work(self):
        f = self.on()
        before = self.work()
        f.b_hist.click()
        pump(12)
        strip = self.in_root(self.sh.history_host.strip)
        self.assertTrue(f.b_hist.is_on())
        self.assertLess(self.work().bottom(), strip.top())
        self.assertLess(strip.bottom(), f.low_left.y())
        f.b_hist.click()
        pump(12)
        self.assertEqual(self.work(), before)

    def test_collaboration_narrows_the_work(self):
        f = self.on(w=1920, h=1080)
        before = self.work()
        f.b_collab.click()
        pump(12)
        panel = self.in_root(self.sh.history_host.collab_panel)
        self.assertLess(self.work().right(), panel.left())
        f.b_hist.click()
        pump(12)
        strip = self.in_root(self.sh.history_host.strip)
        panel = self.in_root(self.sh.history_host.collab_panel)
        self.assertFalse(strip.intersects(panel))
        self.assertLess(panel.bottom(), f.low_right.y())
        self.assertGreater(panel.bottom(), strip.top())                # baja hasta los grupos, al lado de la tira
        f.b_hist.click()
        f.b_collab.click()
        pump(12)
        self.assertEqual(self.work(), before)

    def test_lists_come_out_of_their_group(self):
        f = self.on()
        for b, ctl in ((f.b_works, self.sh.recent_works), (f.b_keys, self.sh.shortcuts)):
            b.click()
            pump()
            self.assertTrue(ctl.panel.isVisible() and b.is_on())
            self.assertLess(ctl.panel.geometry().bottom(), f.low_right.mapToGlobal(QPoint(0, 0)).y())
            ctl.panel.hide()
            pump()
            f.refresh()
            self.assertFalse(b.is_on())

    def test_undo_and_redo_are_those_of_the_module(self):
        from actions import bind as AB
        f = self.on()
        with mock.patch.object(AB, "run") as run:
            f.b_undo.click()
            f.b_redo.click()
        self.assertEqual([c.args[0] for c in run.call_args_list], ["vector.edit.undo", "vector.edit.redo"])
        self.sh.switch("events")
        f.refresh()
        pump()
        self.assertFalse(f.b_undo.isVisible())                         # Events no tiene deshacer: no se ofrece

    def test_news_are_counted(self):
        f = self.on()
        c = self.sh.history_host.bar.collab
        old = dict(c.state)
        try:
            c.apply({"badge": "3", "dot": False, "off": False, "tip": "3 cosas nuevas"})
            f.refresh()
            self.assertEqual((f.b_collab.badge, f.b_collab.toolTip()), ("3", "3 cosas nuevas"))
            self.assertIn("3", f.b_collab.accessibleName())
        finally:
            c.apply(old)

    def test_small_window_and_fingers(self):
        f = self.on(w=1366, h=768)
        self.assertEqual(f.b_works.label(), "")                        # solo el dibujo; el nombre, para el lector y la ayuda
        self.assertEqual(f.b_works.accessibleName(), "Últimos trabajos")
        self.sh.menus.input.set_mode("touch", emit=True)
        for env in ("studio", "vector"):
            self.sh.switch(env)
            self.sh.resize(1366, 690)                                  # lo que deja la barra de Windows en 768
            f.refresh()
            pump(12)
            f.b_hist.click()
            pump(12)
            self.assertEqual((self.sh.width(), self.sh.height()), (1366, 690), env)
            self.assertLess(self.work().bottom(), self.in_root(self.sh.history_host.strip).top(), env)
            self.assertGreaterEqual(f.b_hist.height(), 44)
            f.b_hist.click()
            pump()

    def test_tab_hides_them_too(self):
        f = self.on()
        f.b_hist.click()
        f.b_collab.click()
        pump(12)
        h = self.sh.history_host
        f.tuck(True)
        pump(12)
        self.assertFalse(any(w.isVisible() for w in (f.low_left, f.low_right, h.strip, h.collab_panel)))
        f.tuck(False)
        pump(12)
        self.assertTrue(all(w.isVisible() for w in (f.low_left, f.low_right, h.strip, h.collab_panel)))

    def test_the_mascot_covers_nothing(self):
        a = self.sh.assistant
        f = self.on()
        with mock.patch.object(AU.Assistant, "_over_canvas", lambda *x: True):
            for _ in range(2):
                a._place()
                g = QRect(a.mapTo(f.root, QPoint(0, 0)), a.size())
                self.assertFalse(g.intersects(f.low_right.geometry()) or g.intersects(f.low_left.geometry()))
                f.b_hist.click()
                pump(12)
        self.assertIsNotNone(F)

    def test_the_old_bar_is_not_cut_with_fingers(self):
        """Con el marco apagado: en Táctil, «Inicio», «Últimos trabajos» y «Atajos» salían cortados."""
        bar = self.sh.history_host.bar
        low = bar.height()
        for mode in ("touch", "pen"):
            self.sh.menus.input.set_mode(mode, emit=True)
            pump(12)
            for b in (bar.home, bar.btn, bar.works, bar.shortcuts, bar.collab.btn):
                r = QRect(b.mapTo(bar, QPoint(0, 0)), b.size())
                self.assertTrue(bar.rect().contains(r), (mode, b.text(), r))
        self.sh.menus.input.set_mode("mouse", emit=True)
        pump()
        self.assertEqual(bar.height(), low)


if __name__ == "__main__":
    unittest.main()
