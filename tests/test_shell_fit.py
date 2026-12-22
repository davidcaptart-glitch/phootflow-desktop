"""El ancho mínimo de la zona de trabajo del Shell es el del módulo que se ve (shell_fit)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication, QSizePolicy, QStackedWidget, QWidget  # noqa: E402

import shell_fit  # noqa: E402

APP = QApplication.instance() or QApplication([])


def _page(w):
    p = QWidget()
    p.setMinimumWidth(w)
    p.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
    return p


class Shell:
    def __init__(self):
        self.stack = QStackedWidget()


class FitTest(unittest.TestCase):
    def test_minimum_follows_the_visible_page(self):
        sh = Shell()
        narrow, wide = _page(300), _page(1300)
        sh.stack.addWidget(narrow)
        sh.stack.addWidget(wide)
        self.assertEqual(sh.stack.minimumSizeHint().width(), 1300)      # antes: el más ancho, aunque no se vea
        shell_fit.watch(sh)
        self.assertEqual(sh.stack.minimumSizeHint().width(), 300)
        sh.stack.setCurrentWidget(wide)
        self.assertEqual(sh.stack.minimumSizeHint().width(), 1300)
        self.assertEqual(wide.sizePolicy().verticalPolicy(), QSizePolicy.Policy.Expanding)   # la suya, intacta
        self.assertEqual(wide.minimumWidth(), 1300)
        sh.stack.setCurrentWidget(narrow)
        self.assertEqual(sh.stack.minimumSizeHint().width(), 300)
        shell_fit.watch(sh)                                              # dos veces no engancha dos veces
        self.assertEqual(sh.stack.receivers("2currentChanged(int)"), 1)

    def test_a_page_that_leaves_gets_its_policy_back(self):
        sh = Shell()
        a, b = _page(200), _page(900)
        sh.stack.addWidget(a)
        sh.stack.addWidget(b)
        shell_fit.watch(sh)
        self.assertEqual(b.sizePolicy().horizontalPolicy(), QSizePolicy.Policy.Ignored)
        other = QWidget()
        sh.stack.removeWidget(b)
        b.setParent(other)                                               # p. ej. a un panel de la vista dividida
        self.assertEqual(b.sizePolicy().horizontalPolicy(), QSizePolicy.Policy.Preferred)
        self.assertEqual(b.sizePolicy().verticalPolicy(), QSizePolicy.Policy.Expanding)
        self.assertEqual(b.minimumWidth(), 900)


if __name__ == "__main__":
    unittest.main()
