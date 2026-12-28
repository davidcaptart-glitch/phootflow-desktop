"""El ancho mínimo de la zona de trabajo del Shell es el del módulo que se ve (shell_fit)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QMainWindow, QSizePolicy, QStackedWidget,  # noqa: E402
                               QWidget)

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

    def test_a_page_added_later_does_not_widen_the_window(self):
        """STUDIO se prepara por detrás, con EVENTS a la vista: la ventana pasaba de 1440 a 1843 px y no volvía."""
        win = QMainWindow()
        sh = Shell()
        win.setCentralWidget(sh.stack)
        sh.stack.addWidget(_page(300))
        shell_fit.watch(sh)
        win.resize(600, 400)
        win.show()
        late = QWidget()                                                 # entra vacía y se llena después, por trozos
        sh.stack.addWidget(late)
        QApplication.processEvents()
        self.assertEqual(win.width(), 600)
        QHBoxLayout(late).addWidget(_page(1300))
        QApplication.processEvents()
        self.assertEqual(win.width(), 600)
        full = _page(1200)                                               # entra ya hecha
        sh.stack.addWidget(full)
        self.assertEqual(sh.stack.minimumSizeHint().width(), 300)
        QApplication.processEvents()
        self.assertEqual(win.width(), 600)
        sh.stack.setCurrentWidget(full)                                  # al verla, sí manda su mínimo
        self.assertEqual(sh.stack.minimumSizeHint().width(), 1200)
        win.close()

    def test_without_the_widget_added_signal(self):
        """PySide6 6.8 no avisa al entrar una página: vale el aviso de «hay que recolocar»."""
        win = QMainWindow()
        sh = Shell()
        win.setCentralWidget(sh.stack)
        sh.stack.addWidget(_page(300))
        shell_fit.watch(sh)
        if hasattr(sh.stack, "widgetAdded"):
            sh.stack.widgetAdded.disconnect()
        win.resize(600, 400)
        win.show()
        sh.stack.addWidget(_page(1300))
        QApplication.processEvents()
        self.assertEqual(win.width(), 600)
        win.close()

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
