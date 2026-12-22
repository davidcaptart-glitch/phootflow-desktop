"""GRAPHICS: la vista cabe en pantallas bajas (graphics_fit): su altura mínima no empuja la ventana del Shell."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget  # noqa: E402

APP = QApplication.instance() or QApplication([])

import graphics_fit as GFIT  # noqa: E402
import theme as T  # noqa: E402


class Fit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        APP.setStyleSheet(T.QSS)

    def _view(self, layout: bool):
        import graphics
        v = graphics.GraphicsView(tempfile.mkdtemp())
        if layout:
            import graphics_layout as GRL
            GRL.install(v, None)
        v.root_stack.setCurrentWidget(v.editor)
        v.flyout.show()                          # con el panel de bibliotecas abierto (el caso más alto)
        v.tools_col.show()                       # y la vista avanzada
        return v

    def test_view_min_height(self):
        for layout in (False, True):
            v = self._view(layout)
            h = v.minimumSizeHint().height()
            self.assertLessEqual(h, GFIT.MAX_MIN_HEIGHT, f"distribución={layout}: {h} px")
            v.deleteLater()

    def test_column_scrolls_and_hides(self):
        inner = QWidget()
        inner.setFixedWidth(52)
        lay = QVBoxLayout(inner)
        for i in range(30):
            lay.addWidget(QLabel(f"herramienta {i}"))
        box = GFIT.vscroll(inner)
        self.assertGreater(inner.minimumSizeHint().height(), 500)
        self.assertLess(box.minimumSizeHint().height(), 100)
        self.assertEqual(box.width(), 52)
        box.resize(52, 200)
        box.show()
        APP.processEvents()
        self.assertTrue(box.verticalScrollBar().maximum() > 0)
        box.setVisible(False)
        self.assertFalse(box.isVisibleTo(box.parentWidget() or box) and box.isVisible())


if __name__ == "__main__":
    unittest.main()
