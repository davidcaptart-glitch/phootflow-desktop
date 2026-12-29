"""La ventana de atajos de FORMS y RENDER: cabe en la pantalla, se busca y se cierra."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QPushButton, QWidget  # noqa: E402

APP = QApplication.instance() or QApplication([])
import forms_actions as FA  # noqa: E402
import render_actions as RA  # noqa: E402


class Atajos(unittest.TestCase):
    def test_cabe_se_busca_y_se_cierra(self):
        w = QWidget()
        w.resize(1366, 640)
        w.show()
        self.addCleanup(w.close)
        for fn in (FA.show_help, RA.show_help):
            fn(w)
            APP.processEvents()
            d = next(c for c in w.children() if type(c).__name__ == "KeysWindow")
            self.assertLess(d.height(), 640)
            self.assertGreater(len(d.rows), 20)
            d.find.setText("ctrl+z")
            seen = [n.text() for _h, _k, n in d.rows if not n.isHidden()]
            self.assertIn("Deshacer", seen)
            self.assertLess(len(seen), 5)
            d.find.setText("nada se llama así")
            self.assertFalse(d.none.isHidden())
            next(b for b in d.findChildren(QPushButton) if b.text() == "Cerrar").click()
            APP.processEvents()
            self.assertFalse([c for c in w.children() if type(c).__name__ == "KeysWindow"])


if __name__ == "__main__":
    unittest.main()
