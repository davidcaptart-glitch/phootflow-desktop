"""Ayuda del carril (aprobada con «¿Qué hace cada módulo?»): sale a la derecha sin tapar el carril, nunca con un botón
pulsado, con el teclado también, Esc la cierra y F1 / «Qué hace ›» abren la ficha."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QEnterEvent, QFocusEvent, QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


class RailHelpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import shell_rail as SR
        import shell_rail_help as RH
        self.RH = RH
        self.rail = SR.ModuleRail()
        for k in ("events", "studio", "edits"):
            self.rail.add_module(k, k.title(), "Antes: " + k)
        self.rail.add_coming("sculpt", "Sculpt", "Figuras")
        self.rail.resize(76, 600)
        self.rail.move(100, 100)
        self.rail.show()
        self.app.processEvents()
        self.more = []
        self.ctl = RH.install(self.rail, self.more.append)

    def tearDown(self):
        self.ctl.hide()
        self.rail.close()

    def _enter(self, b):
        self.ctl.eventFilter(b, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))

    def test_hover_shows_right_of_rail(self):
        b = self.rail.buttons["studio"]
        self.assertEqual(b.toolTip(), "")                        # la tarjeta sustituye al tooltip
        self.assertEqual(b.accessibleDescription(), "Antes: studio")
        self._enter(b)
        self.assertFalse(self.ctl.card.isVisible())              # espera medio segundo
        self.assertTrue(self.ctl._show_t.isActive())
        self.ctl._show_now()
        card = self.ctl.card
        self.assertTrue(card.isVisible())
        self.assertEqual(card.module, "studio")
        rail_right = self.rail.mapToGlobal(self.rail.rect().topRight()).x()
        self.assertGreater(card.geometry().left(), rail_right)    # nunca encima del carril
        self.assertIn("Lightroom", card.like.text())

    def test_not_while_pressed(self):
        b = self.rail.buttons["edits"]
        orig = self.RH.pressed
        self.RH.pressed = lambda: True
        try:
            self._enter(b)
            self.assertFalse(self.ctl._show_t.isActive())
            self.ctl.target = b
            self.ctl._show_now()
            self.assertFalse(self.ctl.card.isVisible())
        finally:
            self.RH.pressed = orig

    def test_keyboard_and_esc_and_f1(self):
        b = self.rail.buttons["events"]
        self.ctl.eventFilter(b, QFocusEvent(QEvent.FocusIn, Qt.TabFocusReason))
        self.assertTrue(self.ctl.card.isVisible())
        esc = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
        self.assertTrue(self.ctl.eventFilter(b, esc))
        self.assertFalse(self.ctl.card.isVisible())
        f1 = QKeyEvent(QEvent.KeyPress, Qt.Key_F1, Qt.NoModifier)
        self.assertTrue(self.ctl.eventFilter(b, f1))
        self.assertEqual(self.more, ["events"])

    def test_more_and_coming(self):
        import module_cards as MC
        c = MC.card("sculpt")
        old, c["state"] = c["state"], "soon"                     # hoy no hay ninguno por llegar: se finge
        self.addCleanup(c.__setitem__, "state", old)
        b = self.rail.coming_buttons["sculpt"]
        self.ctl.target = b
        self.ctl._show_now()
        self.assertEqual(self.ctl.card.like.text(), "Próximamente")
        self.ctl.card.more.click()
        self.assertEqual(self.more, ["sculpt"])
        self.assertFalse(self.ctl.card.isVisible())

    def test_press_hides(self):
        b = self.rail.buttons["studio"]
        self.ctl.target = b
        self.ctl._show_now()
        from PySide6.QtGui import QMouseEvent
        ev = QMouseEvent(QEvent.MouseButtonPress, QPointF(5, 5), QPointF(5, 5), Qt.LeftButton, Qt.LeftButton,
                         Qt.NoModifier)
        self.ctl.eventFilter(b, ev)
        self.assertFalse(self.ctl.card.isVisible())


if __name__ == "__main__":
    unittest.main()
