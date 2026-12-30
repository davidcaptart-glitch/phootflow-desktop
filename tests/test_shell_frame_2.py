"""El marco nuevo, segunda mitad (la primera, en test_shell_frame.py): menús, lo que hay abierto, fijar, Tab, teclado y avisos."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QEvent, QPoint, QRect, QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QWidget  # noqa: E402

import derechos as D  # noqa: E402
import shell_buttons as B  # noqa: E402
import shell_frame as F  # noqa: E402
import shell_wiring as SW  # noqa: E402
import theme as T  # noqa: E402
from tests.shell_frame_case import FrameCase, pump  # noqa: E402


class Window2(FrameCase):
    def test_environment_from_the_p_and_ctrl_k(self):
        from actions import bind as AB
        f = self.on()
        f.bar.pin.setChecked(False)
        f.toggle("p")
        f.c_env.click()
        self.assertTrue(f.bar.isVisible())
        f.env_rows["PF-3D"].click()
        self.assertEqual(f.pop_key, "p")                      # suelta: se vuelve al menú, con los módulos nuevos a la vista
        self.assertEqual(set(self.shown()), {"forms", "sculpt", "render"})
        self.assertNotIn("Entorno: Todos mis entornos", [e[1] for e in AB.palette_entries()])
        got = {e[1]: e[3] for e in AB.palette_entries()}
        got["Entorno: Style"]()
        self.assertEqual(f.environment(), "PF-FSH")
        f.set_on(False)
        self.assertNotIn("Entorno: Style", [e[1] for e in AB.palette_entries()])

    def test_nothing_to_export_at_home(self):
        import shell_welcome_host as WH
        s, f = self.sh, self.on()
        self.assertTrue(f.b_export.isVisible())
        f.go_home()
        pump()
        self.assertTrue(WH.is_shown(s))
        self.assertFalse(f.b_export.isVisible() or f.b_hist.isVisible())
        self.assertEqual(f.b_name.label(), "Abrir un trabajo")
        s.switch("vector")
        pump()
        self.assertTrue(f.b_export.isVisible())

    def test_p_menu_has_all_the_old_menus_and_the_circle_the_account(self):
        s, f = self.sh, self.on()
        f.toggle("p")
        pump()
        old = [a.text() for a in s.menus.menubar.actions() if a.isVisible()]
        self.assertEqual(list(f.menu_rows), old)
        b = s.user.button                                     # D-537: el usuario, en su círculo de arriba a la izquierda y no en este menú
        self.assertFalse(f.pop.isAncestorOf(b))
        self.assertTrue(f.left.isAncestorOf(b))
        f.menu_rows["Archivo"].click()
        m = QApplication.activePopupWidget()
        self.assertIsNotNone(m)
        self.assertIn("Salir", [a.text() for a in m.actions()])
        m.close()
        f.close_pop()
        pump()
        self.assertTrue(b.isVisible())
        b.click()
        pump()
        self.assertTrue(s.user.menu.isVisible())
        self.assertIn("picture", s.user.menu.items)           # «Cambiar foto o logo…»
        s.user.menu.close()

    def test_name_lists_open_work_and_next_steps(self):
        s, f = self.sh, self.on()
        s.switch("graphics")
        s.switch("vector")
        pump()
        f.toggle("name")
        self.assertIn("graphics", f.open_rows)
        self.assertTrue(f.open_rows["vector"].property("on"))
        self.assertEqual(list(f.next_rows), s.tabs.next_keys)
        for r in f.open_rows.values():
            self.assertGreaterEqual(r.height(), 46)
        f.open_rows["graphics"].click()
        pump()
        self.assertEqual(s.env, "graphics")
        f.toggle("name")
        f._close_tab("vector")
        pump()
        self.assertNotIn("vector", s.tabs.tabs)
        self.assertIsNotNone(s.made("vector"))                # no se cierra nada

    def test_looking_never_creates_a_module(self):
        s, f = self.sh, self.on()
        gone = next((k for k in s.LAZY_VIEWS if s.made(k) is None), None)
        if gone is None:
            self.skipTest("todos los módulos están ya creados")
        s.tabs.set_route([gone])
        f.toggle("name")
        self.assertIn(gone, f.open_rows)
        self.assertIsNone(s.made(gone))

    def test_view_mode_and_export(self):
        s, f = self.sh, self.on()
        f.toggle("view")
        self.assertTrue(f.view_cards["one"].isChecked())
        f.view_cards["split"].click()
        pump()
        self.assertEqual(s.panes.host.mode(), "split")
        self.assertTrue(f.left.isVisible())
        s.panes.set_mode("one")
        pump()
        f.toggle("view")
        self.assertTrue(f.c_windows.isEnabled())
        with mock.patch.object(s.detach, "detach") as dt:
            f.c_detach.click()
            dt.assert_called_once()
        got = []
        s.rail.export_clicked.disconnect()
        s.rail.export_clicked.connect(lambda: got.append(1))
        f.b_export.click()
        self.assertEqual(got, [1])

    def test_input_and_ai_modes(self):
        import ai_mode as AM
        s, f = self.sh, self.on()
        f.toggle("mode")
        self.assertTrue(f.ai_cards[AM.get(s.s)].isChecked())
        f.input_cards["touch"].click()
        pump()
        self.assertEqual(s.menus.input.mode, "touch")
        self.assertEqual(f.left.height(), F.dims("touch")["group"])
        f.toggle("mode")
        self.assertGreaterEqual(min(b.height() for b in f.input_cards.values()), 44)
        self.assertGreaterEqual(min(b.height() for b in f.bar.buttons() if b is not f.bar.pin), 44)
        f.input_cards["auto"].click()
        pump()
        self.assertEqual(f.left.height(), F.dims("mouse")["group"])
        f.toggle("mode")
        f.ai_cards["manual"].click()
        self.assertEqual(AM.get(s.s), "manual")
        s.menus.input.set_mode("mouse", emit=True)
        s.menus.input.set_mode("auto", emit=True)

    def undealt(self):
        """Un módulo como si aún no estuviera repartido (hoy lo están todos)."""
        import shell_frame_tasks as FT
        p = mock.patch.object(FT, "ENVS", tuple(e for e in FT.ENVS if e != "sculpt"))
        p.start()
        self.addCleanup(lambda: (self.f.set_on(False), p.stop()))
        self.sh.switch("sculpt")

    def test_only_one_thing_open_and_a_click_outside_closes_it(self):
        self.undealt()                                               # solo los grupos del marco
        f = self.on()
        f.toggle("view")
        f.toggle("mode")
        self.assertEqual(f.pop_key, "mode")
        pump()
        self.assertEqual(sum(not g.isHidden() for g in f.root.findChildren(F.Group) if g not in (f.left, f.right, f.bar, f.notice, f.low_left, f.low_right)), 1)
        QTest.mouseClick(self.sh.stack.currentWidget(), Qt.LeftButton, pos=QPoint(400, 600))
        self.assertIsNone(f.pop)
        f.toggle("p")
        QTest.keyClick(self.sh, Qt.Key_Escape)
        self.assertIsNone(f.pop)

    def test_pinned_the_first_time(self):
        f = self.on()
        self.assertTrue(f.pinned() and f.bar.isVisible())      # sin nada guardado, a la vista
        f.toggle("name")
        self.assertFalse(f.pop.geometry().intersects(f.bar.geometry()))

    def test_colour_follows_the_module(self):
        s, f = self.sh, self.on()
        for k in ("vector", "graphics"):
            s.switch(k)
            pump()
            f.refresh()
            for w in (f.b_name, f.b_view, f.b_mode):
                self.assertEqual(w.color(), B.color_of(k, "PF-CRV"))
        self.assertEqual(f.bar.buttons_["vector"].color, B.color_of("vector", "PF-CRV"))      # en la barra, cada uno el suyo
        self.assertIn("Una", f.b_view.toolTip())              # el valor, en la ayuda y para el lector de pantalla; nunca en otra línea
        self.assertIn("Ratón", f.b_mode.accessibleName())
        self.assertEqual({w.height() for w in f.words() if w.isVisible()}, {34})
        for w in f.words():
            self.assertTrue(w._icon and w.accessibleName(), w.text())          # todos con su dibujo y su nombre
        f.bar.settings.click()
        pump()
        f.refresh()
        self.assertEqual((f.b_name.color(), f.bar.settings.color), (T.TEXT_STRONG,) * 2)           # Ajustes no es de ningún módulo

    def test_pin_makes_room(self):
        s = self.sh
        s.s.setValue(F.PIN_KEY, False)
        f = self.on()
        x0 = s.stack.mapTo(s, QPoint(0, 0)).x()
        f.toggle("p")
        f.bar.pin.click()
        f.close_pop()
        pump()
        self.assertTrue(f.bar.isVisible())
        self.assertGreaterEqual(s.stack.mapTo(s, QPoint(0, 0)).x(), f.bar.geometry().right())
        f.set_on(False)
        f.set_on(True)                                        # se recuerda
        pump()
        self.assertTrue(f.bar.isVisible())
        f.bar.pin.click()
        pump()
        self.assertFalse(f.bar.isVisible())
        self.assertEqual(s.stack.mapTo(s, QPoint(0, 0)).x(), x0)

    def test_tab_hides_all_but_the_p(self):
        s, f = self.sh, self.on()
        w = s.stack.currentWidget()
        w.setFocus()
        folds = [x for x in w.fold_panels if x.is_open()]
        QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_Tab)
        pump()
        self.assertTrue(f.tucked)
        self.assertTrue(f.left.isVisible() and f.b_p.isVisible())
        self.assertFalse(f.b_name.isVisible() or f.right.isVisible() or f.low_right.isVisible())
        self.assertFalse(any(x.is_open() for x in folds))
        self.assertEqual(f.col.contentsMargins().top(), 0)
        QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_Tab)
        pump()
        self.assertTrue(f.right.isVisible() and f.low_right.isVisible())
        self.assertTrue(all(x.is_open() for x in folds))
        f.tuck(True)
        f.b_p.click()                                         # sin saber la tecla: la P los trae
        self.assertFalse(f.tucked)

    def test_tab_stays_with_text_and_with_a_canvas_that_wants_it(self):
        s, f = self.sh, self.on()
        w = s.stack.currentWidget()
        e = QLineEdit(w)
        e.show()
        s.activateWindow()
        e.setFocus()
        pump()
        self.assertIs(QApplication.focusWidget(), e)
        QTest.keyClick(e, Qt.Key_Tab)
        self.assertFalse(f.tucked)
        e.deleteLater()

        class Canvas(QWidget):
            got = 0

            def event(self, ev):
                if ev.type() in (QEvent.ShortcutOverride, QEvent.KeyPress) and ev.key() == Qt.Key_Tab:
                    self.got += ev.type() == QEvent.KeyPress
                    ev.accept()
                    return True
                return super().event(ev)
        c = Canvas(w)
        c.setFocusPolicy(Qt.StrongFocus)
        c.show()
        c.setFocus()
        QTest.keyClick(c, Qt.Key_Tab)
        self.assertFalse(f.tucked)
        self.assertEqual(c.got, 1)
        c.deleteLater()

    def test_tab_moves_the_focus_in_settings(self):
        f = self.on()
        f.bar.settings.click()
        pump()
        QTest.keyClick(self.sh, Qt.Key_Tab)
        self.assertFalse(f.tucked)

    def test_groups_with_the_keyboard(self):
        s = self.sh
        s.s.setValue(F.PIN_KEY, False)
        s.switch("edits")
        f = self.on()
        s.activateWindow()
        pump()
        f.next_group(1)
        self.assertIs(QApplication.focusWidget(), f.b_p)
        QTest.keyClick(f.b_p, Qt.Key_Right)
        self.assertIs(QApplication.focusWidget(), f.b_name)
        f.next_group(1)
        self.assertTrue(f.right.isAncestorOf(QApplication.focusWidget()))
        f.b_view.setFocus()
        QTest.keyClick(f.b_view, Qt.Key_Return)
        self.assertEqual(f.pop_key, "view")
        f.next_group(-1)
        self.assertTrue(f.pop.isAncestorOf(QApplication.focusWidget()))
        QTest.keyClick(QApplication.focusWidget(), Qt.Key_Escape)
        self.assertIs(QApplication.focusWidget(), f.b_view)   # vuelve a quien lo abrió
        s.switch("edits")
        pump()
        self.assertFalse(f._keys[1].isEnabled())              # Mayús+F6 es «Calar» en Edits

    def test_every_icon_button_says_its_name(self):
        f = self.on()
        for k in ("p", "env", "name", "view", "mode"):
            f.open_pop(k)
            pump()
            for g in f.groups():
                for b in g.buttons():
                    if not f.extras_has(b):
                        self.assertTrue(b.accessibleName() or b.text(), (k, b.objectName()))

    def test_nothing_overlaps_or_grows_the_window(self):
        """Franja: ningún grupo pisa la zona de trabajo ni a otro, también en 1366 y en táctil."""
        self.undealt()                                               # los repartidos flotan: test_studio_frame, test_events_frame y test_edits_frame
        s, f = self.sh, self.on()
        f.set_pinned(True)
        for mode in ("mouse", "touch"):
            s.menus.input.set_mode(mode, emit=True)
            for w, h in ((1920, 1080), (1366, 768), (1093, 614)):          # la última: 1366 al 125 %
                for _ in range(2):                                     # la barra fijada suelta su sitio al estrechar
                    s.resize(w, h)
                    f.refresh()
                    pump()
                if w > 1100:
                    self.assertEqual((s.width(), s.height()), (w, h))
                self.assertLessEqual(s.width(), max(w, 1196))          # 1196: lo que ya pedía la ventana de siempre
                self.assertEqual(f.bar.isVisible(), s.width() >= F.PIN_MIN)
                gs = [g.geometry() for g in (f.left, f.right, f.bar, f.low_left, f.low_right) if g.isVisible()]
                work = QRect(s.stack.mapTo(f.root, QPoint(0, 0)), s.stack.size())
                for i, a in enumerate(gs):
                    self.assertTrue(f.root.rect().contains(a), (mode, w, i))
                    self.assertFalse(a.intersects(work), (mode, w, i))
                    self.assertFalse(any(a.intersects(b) for b in gs[i + 1:]), (mode, w, i))
                for k in ("p", "env", "name", "view", "mode"):
                    f.open_pop(k)
                    pump()
                    self.assertTrue(f.root.rect().contains(f.pop.geometry()), (mode, w, k))
        s.menus.input.set_mode("auto", emit=True)

    def test_a_view_that_floats_takes_the_whole_window(self):
        s, f = self.sh, self.on()
        w = s.stack.currentWidget()
        f.set_pinned(False)
        w.marco_flota = True
        try:
            f.refresh()
            pump()
            self.assertEqual(s.stack.mapTo(f.root, QPoint(0, 0)), QPoint(0, 0))
            self.assertEqual(f.left.pos(), QPoint(16, 16))
            self.assertTrue(f.left.isVisible())
            self.assertIsNot(f.root.childAt(f.left.geometry().center()), None)
            under = f.root.childAt(QPoint(f.left.x() + 40, f.left.geometry().bottom() + 8))      # en la sombra
            self.assertNotIsInstance(under, F.Shade)           # el ratón la atraviesa
        finally:
            del w.marco_flota

    def test_notices_get_their_own_group(self):
        s, f = self.sh, self.on()
        s.tabs.set_notice(QLabel("La IA ha terminado"))
        pump()
        self.assertTrue(f.notice.isVisible())
        self.assertFalse(f.notice.geometry().intersects(f.right.geometry()))
        f.set_on(False)
        pump()
        self.assertEqual(s.tabs._notice_box.count(), 1)       # vuelve a las pestañas
        f.set_on(True)
        s.tabs.set_notice(None)
        pump()
        self.assertFalse(f.notice.isVisible())


if __name__ == "__main__":
    unittest.main()
