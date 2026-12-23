"""Los botones que pone Qt salen en español, y las teclas del registro se siguen leyendo igual."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox  # noqa: E402

qa = QApplication.instance() or QApplication([])


class TestQtSpanish(unittest.TestCase):
    def test_buttons_and_keys(self):
        import app as A
        from actions import registry as R
        R.load_builtin()
        old = getattr(qa, "_qt_es", None)
        if old is not None:
            qa.removeTranslator(old)
            qa._qt_es = None
        keys = sorted({k for a in R.actions() if a.kind != "gesture" for k in a.keys})
        self.assertGreater(len(keys), 100)
        before = {k: QKeySequence(k).toString() for k in keys}
        self.assertTrue(A.spanish_buttons(qa))
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.assertEqual([box.button(QDialogButtonBox.Ok).text().replace("&", ""),
                          box.button(QDialogButtonBox.Cancel).text().replace("&", "")], ["Aceptar", "Cancelar"])
        m = QMessageBox()
        m.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        self.assertEqual([m.button(b).text().replace("&", "") for b in (QMessageBox.Yes, QMessageBox.No)], ["Sí", "No"])
        self.assertEqual({k: QKeySequence(k).toString() for k in keys}, before)


if __name__ == "__main__":
    unittest.main()
