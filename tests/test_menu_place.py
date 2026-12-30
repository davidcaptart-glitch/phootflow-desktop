"""El menú de un botón escondido se abre junto a «Más» y dentro de la ventana, no en la esquina encima de la P."""
import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QPushButton, QWidget  # noqa: E402

import menu_place as MP  # noqa: E402


class Sitio(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.w = QWidget()
        self.w.resize(1000, 700)
        self.b, self.more = QPushButton("Prueba", self.w), QPushButton("Más", self.w)
        self.b.move(300, 100)
        self.m = QMenu(self.w)
        for i in range(12):
            self.m.addAction(f"Una opción larga {i}")
        self.w.mc = SimpleNamespace(bt={"more": self.more})
        self.addCleanup(self.w.close)

    def place(self, x, y, side=""):
        self.more.setGeometry(x, y, 70, 60)
        self.w.mc.pen_side = lambda: side
        self.w.show()
        self.b.hide()
        p = self.w.mapFromGlobal(MP.at(self.w, self.b, self.m))
        z = self.m.sizeHint()
        self.assertTrue(p.x() >= 0 and p.y() >= 0 and p.x() + z.width() <= 1000 and p.y() + z.height() <= 700, p)
        return p, z

    def test_a_button_in_sight_keeps_its_place(self):
        self.w.show()
        self.assertEqual(MP.at(self.w, self.b, self.m), self.b.mapToGlobal(self.b.rect().bottomLeft()))
        self.assertEqual(MP.at(self.w, self.b, self.m, QPoint(5, 6)), QPoint(5, 6))

    def test_hidden_goes_above_more(self):
        p, z = self.place(500, 620)
        self.assertEqual((p.x(), p.y()), (500, 620 - z.height() - MP.GAP))
        p, z = self.place(925, 620)                                  # en el borde: entero
        self.assertLess(p.x(), 925)

    def test_hidden_with_the_bar_at_a_side(self):
        self.assertEqual(self.place(10, 400, "left")[0].x(), 88)
        p, z = self.place(920, 400, "right")
        self.assertEqual(p.x(), 920 - z.width() - MP.GAP)

    def test_without_more_goes_to_the_middle(self):
        self.w.mc = None
        self.w.show()
        self.b.hide()
        p = self.w.mapFromGlobal(MP.at(self.w, self.b, self.m))
        self.assertAlmostEqual(p.x() + self.m.sizeHint().width() / 2, 500, delta=3)


if __name__ == "__main__":
    unittest.main()
