"""Lo de abajo del marco nuevo: deshacer, Historial, Últimos trabajos, Atajos y Colaboración. Cada botón pulsa el de siempre, el trabajo
se aparta y, al apagarlo, la barra vuelve a su sitio."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtWidgets import QWidget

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
        self.assertTrue(all(b.isVisible() for b in (f.b_undo, f.b_redo, f.b_hist, f.b_keys, f.b_collab)))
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
        b, ctl = f.b_keys, self.sh.shortcuts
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
        self.assertTrue(f.b_undo.isVisible())                          # Events lleva el suyo, sin rehacer
        self.assertFalse(f.b_undo.isEnabled() or f.b_redo.isEnabled())      # y aún no hay nada que deshacer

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
        self.assertEqual(f.b_keys.label(), "")                        # solo el dibujo; el nombre, para el lector y la ayuda
        self.assertEqual(f.b_keys.accessibleName(), "Atajos")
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

    def seen_px(self):
        a = self.sh.assistant
        r = AU.body_box(a.mascot, a.pose)
        return round(a.side * (r[3] - r[1]))

    def test_the_mascot_sits_on_its_group(self):
        """88 px de mascota también sobre un lienzo, 72 en pequeño; una barra pegada la sube, un panel la corre y solo encoge sin sitio."""
        a, f = self.sh.assistant, self.on("events")
        for x in f.root.findChildren(QWidget):                          # solo cuenta lo de la prueba
            if x.property(AU.AVOID):
                x.setProperty(AU.AVOID, None)
                self.addCleanup(x.setProperty, AU.AVOID, True)
        a._place()
        pump()
        g = f.low_right.geometry()
        a._place()
        at = a.geometry()
        self.assertEqual((self.seen_px(), a.small), (88, False))
        self.assertTrue(0 <= g.top() - at.bottom() - 1 < 40)               # sobre el grupo, o sobre la barra si llega hasta él
        self.assertTrue(g.left() <= at.left() and at.right() <= g.right())
        w = QWidget(f.root)
        w.setProperty(AU.AVOID, True)
        self.addCleanup(w.deleteLater)
        w.setGeometry(g.right() - 299, 80, 300, g.top() - 120)            # un panel hasta casi el grupo
        w.show()
        bar = QWidget(f.root)
        bar.setProperty(AU.AVOID, True)
        self.addCleanup(bar.deleteLater)
        bar.setGeometry(400, g.y() - 22, w.x() - 420, g.height() + 22)
        bar.show()
        a._place()
        at = a.geometry()
        self.assertFalse(at.intersects(w.geometry()) or at.intersects(bar.geometry()) or at.intersects(g))
        self.assertEqual(self.seen_px(), 88)
        self.assertLess(w.x() - at.right(), 30)
        w.setGeometry(0, 60, f.root.width(), g.top() - 60 - 62)           # solo quedan 62 px de alto
        a._place()
        self.assertFalse(a.geometry().intersects(w.geometry()))
        self.assertGreaterEqual(self.seen_px(), AU.PERCH_MIN)
        self.assertLess(self.seen_px(), 62)

    def test_the_mascot_steps_aside_while_you_work(self):
        from PySide6.QtCore import Qt
        a = self.sh.assistant
        self.on()
        a._watch.stop()                                                   # el puntero de la prueba, no el del equipo
        self.addCleanup(a._watch.start)
        a.bubble.hide()
        a._place()
        c, far = a._zone(0).center(), a._zone(0).topLeft() - QPoint(300, 300)
        thru = lambda: a.testAttribute(Qt.WA_TransparentForMouseEvents)      # noqa: E731
        a._notice(far, False, 100.0)
        a._notice(c, False, 101.0)
        a._notice(c, True, 101.1)                                        # un clic tranquilo sobre ella: es suyo
        a._notice(c, False, 101.2)
        self.assertFalse(a.away or thru())
        a._notice(far, True, 102.0)                                      # un arrastre que empieza en el lienzo y entra
        a._notice(c, True, 102.1)
        self.assertTrue(a.away and thru())
        a._notice(a._zone(AU.NEAR + 6).topLeft(), True, 102.3)             # en el borde no parpadea
        self.assertTrue(a.away)
        a._notice(far, False, 102.5)
        a._notice(far, False, 103.0)
        self.assertFalse(a.away or thru())
        a._notice(c, False, 103.5)                                       # justo después de trabajar, pasar por ella
        self.assertTrue(a.away)
        a._notice(c, False, 105.2)
        a._notice(c, False, 105.8)                                       # quieto encima: vuelve y se puede pulsar
        self.assertFalse(a.away)
        a._notice(c, False, 105.9)
        self.assertFalse(a.away)
        a._notice(far, False, 200.0, True)                               # el lápiz se mueve sin que se vean sus pulsaciones
        a._notice(far + QPoint(5, 5), False, 200.1, True)
        a._notice(c, False, 200.2, True)
        self.assertTrue(a.away)
        self.f.set_on(False)
        self.assertFalse(a.away or a._watch.isActive())

    def test_the_mascot_size_can_be_chosen(self):
        import assistant_prefs as AP
        a = self.sh.assistant
        self.on()
        self.addCleanup(self.sh.s.remove, AP.SIZE_KEY)
        got = []
        for k in ("small", "normal", "large"):
            AP.set_size(self.sh.s, k)
            AU.refresh(self.sh)
            got.append(self.seen_px())
        self.assertEqual(got, [66, 88, 114])

    def test_the_pen_leaves_its_side_free(self):
        a, f = self.sh.assistant, self.on()
        self.addCleanup(self.sh.s.remove, F.HAND_KEY)
        self.addCleanup(self.sh.menus.input.set_mode, "mouse", True)
        self.sh.menus.input.set_mode("pen", emit=True)
        pump(12)
        f.refresh()
        mid = f.root.width() // 2
        for side in ("right", "left"):
            f.open_pop("mode")
            f.hand_cards[side].click()
            pump(12)
            l, r = f.low_left.geometry(), f.low_right.geometry()
            self.assertFalse(l.intersects(r))
            self.assertTrue((l.right() < mid and r.right() < mid) if side == "right" else (l.left() > mid and r.left() > mid), side)
            f.b_keys.click()                                           # su panel sale entero, también desde el otro lado
            pump(12)
            p = self.sh.shortcuts.panel
            q = QRect(p.mapToGlobal(QPoint(0, 0)), p.size())
            self.assertTrue(p.isVisible() and QRect(f.root.mapToGlobal(QPoint(0, 0)), f.root.size()).contains(q), (side, q))
            f.b_keys.click()
            pump()
            with mock.patch.object(AU.Assistant, "_over_canvas", lambda *x: True):
                a._place()
                g = QRect(a.mapTo(f.root, QPoint(0, 0)), a.size())
                self.assertFalse(g.intersects(l) or g.intersects(r), side)
        self.sh.menus.input.set_mode("mouse", emit=True)
        pump(12)
        f.refresh()
        self.assertTrue(f.low_left.geometry().right() < mid < f.low_right.geometry().left())
        f.open_pop("mode")
        self.assertEqual(f.hand_cards, {})                             # solo se pregunta con el lápiz
        f.close_pop()

    def test_mascot_size_and_way_back(self):
        a, f = self.sh.assistant, self.on()
        self.assertEqual(self.seen_px(), 88)
        self.on(w=1366, h=768)
        pump(12)
        self.assertEqual(self.seen_px(), 72)
        f.set_on(False)
        self.assertEqual((a.big, a.home, a.bubble.maximumWidth(), a.bubble.styleSheet()), (AU.SIZE, (24, 34), 300, ""))

    def test_what_has_to_be_approved_comes_out_bottom_right(self):
        import approval as AP
        import approval_card as AC
        from PySide6.QtWidgets import QDialog
        f, got = self.on(), []
        with mock.patch.object(QDialog, "exec", lambda d: got.append(d.geometry())):
            AC.ask(self.sh, AP.from_dict({"id": "1", "title": "Compartir"}))
        home = QRect(f.root.mapToGlobal(QPoint(0, 0)), f.root.size())
        self.assertTrue(home.contains(got[0]))
        self.assertGreater(got[0].left(), home.center().x())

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
