"""La rejilla de fotos grandes de los espacios (`workspaces.photo_grid`): llena el sitio, vale con miles y no pide lo que no se ve."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication, QListWidgetItem

import workspaces.photo_grid as PG

app = QApplication.instance() or QApplication([])


class Counted(QListWidgetItem):
    asked = 0

    def data(self, role):
        if role == Qt.DecorationRole:
            Counted.asked += 1
        return super().data(role)


class TestGrid(unittest.TestCase):
    def grid(self, n: int, w: int = 1200, h: int = 700, **k) -> PG.PhotoGrid:
        g = PG.PhotoGrid(170, 460, **k)
        for i in range(n):
            g.addItem(Counted(f"DSC{i:04}.jpg\n★"))
        g.resize(w, h)
        g.show()
        app.processEvents()
        self.addCleanup(g.deleteLater)
        return g

    def test_pocas_grandes_y_a_la_vista(self):
        g = self.grid(5)
        self.assertGreater(g.gridSize().width(), 250)
        self.assertFalse(g.verticalScrollBar().maximum())                    # caben todas

    def test_muchas_varias_por_fila(self):
        g = self.grid(300)
        self.assertGreaterEqual(1200 // g.gridSize().width(), 4)
        self.assertTrue(g.verticalScrollBar().maximum())

    def test_sitio_bajo_una_fila_entera(self):
        g = self.grid(18, 560, 200)
        self.assertLessEqual(g.gridSize().height(), 200)

    def test_solo_pide_las_que_se_ven(self):
        Counted.asked = 0
        g = self.grid(2000)
        g.grab()
        self.assertLess(Counted.asked, 400)

    def test_mirar_y_pedir(self):
        look = PG.Look("Antes", "Después")
        pm = QPixmap(900, 600)
        pm.fill(QColor("red"))
        look.one(pm, "DSC0001.jpg")
        self.assertTrue(look.cols[1].isHidden())
        self.assertEqual(look.names[0].text(), "DSC0001.jpg")
        look.both(pm, pm)
        self.assertFalse(look.cols[1].isHidden())
        self.assertEqual(look.names[0].text(), "Antes")
        done = []
        ask = PG.Ask("portrait")
        ask.say("Aún no hay fotos", "", "Importar", "down", lambda: done.append(1))
        ask.button.click()
        self.assertEqual(done, [1])
        ask.say("Nada que proponer")
        self.assertTrue(ask.button.isHidden())


if __name__ == "__main__":
    unittest.main()
