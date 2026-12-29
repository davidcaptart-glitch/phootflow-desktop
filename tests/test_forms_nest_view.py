"""«Repartidas en planchas» al guardar los DXF del láser."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication, QWidget

import forms_laser_view as FLV
import theme as T
from tests.test_forms_nest import row


class Ventana(unittest.TestCase):
    def test_the_dialog(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as t:
            v = QWidget()
            v.cfg = t
            v.setStyleSheet(T.QSS)
            rows = [row("Media", 480, 470, 5, hole=60), row("Chica", 100, 60, 12)]
            d = FLV.DxfDialog(v, rows)
            d.show()
            self.assertEqual((d.choice(), d.plates(), d.nest.isVisible()), ("piece", None, False))
            d.by["sheets"].setChecked(True)
            for _ in range(5):
                app.processEvents()
            self.assertTrue(d.nest.isVisible())
            self.assertEqual(len(d.plates()["sheets"]), 1)
            self.assertEqual(d.ok.text(), "Guardar 1 archivo…")
            d.nest.f["w"].setText("1000")
            d.nest.f["h"].setText("500")
            d.nest.f["h"].editingFinished.emit()
            self.assertEqual(len(d.plates()["sheets"]), 3)
            self.assertTrue(d.nest.b[1].isEnabled() and not d.nest.b[-1].isEnabled())
            d.nest.go(1)
            self.assertIn("plancha 2 de 3", d.nest.what.text())
            app.processEvents()
            if os.environ.get("PF_SHOT"):
                d.grab().save(os.environ["PF_SHOT"])
            d.nest.f["w"].setText("400")
            d.nest.look()
            self.assertIn("no cabe", d.nest.say.text())
            self.assertFalse(d.ok.isEnabled())
            d.nest.f["w"].setText("ocho")
            d.nest.look()
            self.assertIn("Escribe medidas", d.nest.say.text())
            self.assertFalse(d.ok.isEnabled())
            d.by["thickness"].setChecked(True)
            self.assertTrue(d.ok.isEnabled())
            d.nest.sizes[3000, 1500].click()
            self.assertEqual(d.nest.s["size"], [3000.0, 1500.0])
            d.close()
            d.deleteLater()
            v.deleteLater()


if __name__ == "__main__":
    unittest.main()
