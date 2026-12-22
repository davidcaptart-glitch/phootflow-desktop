"""GRAPHICS: columnas con desplazamiento (graphics_fit) para que la vista quepa en pantallas bajas."""
import os
import sys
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
