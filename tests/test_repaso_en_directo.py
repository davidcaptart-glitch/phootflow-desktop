"""Repaso de «En directo» como usuario nuevo: que quepa en un portátil, que las teclas respondan y que nada se pierda al
interrumpirlo (sin fotos reales ni red)."""
import tests._qt_env  # noqa: F401
import unittest

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from assistant_ui import AVOID
from tests import test_live_view as TV
from tests.test_live_view import app, spin

W_SPACE, H_SPACE = 1290, 580        # lo que le queda a un espacio con la ventana a 1366 × 728


class Laptop(TV.Base):
    def test_it_does_not_make_the_window_bigger_than_a_laptop(self):
        m = self.v.minimumSizeHint()
        self.assertLessEqual(m.width(), W_SPACE - 20)
        self.assertLessEqual(m.height(), H_SPACE)

    def test_every_order_is_in_sight_and_the_strip_is_not_covered(self):
        now = self.begin()
        self.arrive()
        self.v.resize(W_SPACE, H_SPACE)
        spin(60)
        for b in (now.b_keep, now.b_out, now.b_fav, now.b_edit):
            self.assertGreaterEqual(b.height(), 44)                         # se toca con el dedo
            self.assertEqual(b.visibleRegion().boundingRect().size(), b.size(), b.text())
        for page in (now, self.v.review):
            self.assertTrue(any(w.property(AVOID) for w in page.findChildren(QWidget)))


class Keys(TV.Base):
    def test_they_answer_wherever_the_focus_is(self):
        self.begin()
        self.arrive()
        for page in ("now", "review"):
            self.v.frame.go(page)
            self.v.activateWindow()
            self.v.frame.nav.setFocus()                                     # recién pulsada la sección
            app.processEvents()
            p = self.v.frame.page(page)
            p.refresh()
            p.swapped = 0.0
            was = self.v.s.photos[p.key].fav
            QTest.keyClick(self.v.frame.nav, Qt.Key_F)
            self.assertNotEqual(self.v.s.photos[p.key].fav, was, page)


if __name__ == "__main__":
    unittest.main()
