"""La ventana de exportar se cierra con Esc sin tirar el programa (su lista de terminadas se llamaba `done`, como lo que Qt llama al cerrar)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import progress_panel as PP  # noqa: E402


class Cerrar(unittest.TestCase):
    def test_escape_hides_it(self):
        self.app = QApplication.instance() or QApplication([])
        w = QWidget()
        p = PP.ExportProgress(w)
        p.set_plan([("edit", "Revelar y guardar", 3)])
        p.show()
        self.assertTrue(callable(p.done))
        QTest.keyClick(p, Qt.Key_Escape)
        self.assertFalse(p.isVisible())
        p.on_item("edit", "start", "a.jpg")                  # sigue trabajando detrás
        p.on_item("edit", "done", "a.jpg")
        self.assertEqual(p.done_list.count(), 1)


if __name__ == "__main__":
    unittest.main()
