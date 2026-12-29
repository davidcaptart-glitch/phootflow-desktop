"""Cierre de DTF: lo que no cabía a 1366 × 768 y la miniatura de lo que Qt no lee de una vez."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_dtf as T  # noqa: E402

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QGraphicsItem, QGraphicsView, QHBoxLayout,  # noqa: E402
                               QLabel)  # noqa: E402


class Cierre(T.ViewCase):
    def test_un_dibujo_sale_en_la_tira_con_su_miniatura(self):
        v = self.v
        v.sync_render = True
        svg = os.path.join(self.dir, "escudo.svg")
        with open(svg, "w", encoding="utf-8") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="80mm" height="40mm" viewBox="0 0 80 40">'
                    '<rect width="80" height="40" fill="#C81E1E"/></svg>')
        v.new_job()
        v.add_paths([svg])
        img = v.d_list.item(0).icon().pixmap(120, 120).toImage()
        c = img.pixelColor(img.width() // 2, img.height() // 2)
        self.assertGreater(c.red(), 150)
        self.assertLess(c.green(), 80)

    def test_la_miniatura_que_llega_tarde_se_pone_sola(self):
        v = self.v
        v.sync_render = True
        v.new_job()
        d = v.add_paths([T.logo(os.path.join(self.dir, "a.png"))])[0]
        real, self.DV._thumb = self.DV._thumb, lambda *a, **k: None         # como una imagen enorme
        try:
            v._pics.clear()
            v.sheets.thumbs.clear()
            v.sheets._request = lambda _d: None                               # aún se está preparando
            v._refresh_designs()
            self.assertIn(d["id"], v._waiting)
            del v.sheets._request
            v.sheets._request(d)
            self.assertEqual(v._waiting, set())
        finally:
            self.DV._thumb = real

    def test_los_botones_de_la_plancha_con_algo_elegido(self):
        """Duplicar, girar, candado, alinear y quitar, pulsados con el ratón; cada uno se deshace."""
        v = self.v
        v.sync_render = True
        v.new_job()
        v.add_paths([T.logo(os.path.join(self.dir, "a.png"))])
        v.frame.go("gang_sheet")
        v.resize(1600, 900)
        v.show()
        v.sheets.auto(False)
        view = v.sheets.findChild(QGraphicsView)

        def items():
            return copy.deepcopy(v.doc["sheets"][0]["items"])

        def pick():
            QApplication.processEvents()
            next(i for i in view.scene().items() if i.flags() & QGraphicsItem.ItemIsSelectable).setSelected(True)
            QApplication.processEvents()
        buttons = {b.text().strip(): b for b in v.sheets.findChildren(QAbstractButton)}
        before = items()
        for name, check in (("Duplicar", lambda a: len(a) == 2), ("Girar 90°", lambda a: a[0]["rot"] == 90),
                            ("Candado", lambda a: a[0]["locked"]), ("Quitar", lambda a: a == [])):
            pick()
            self.assertTrue(buttons[name].isEnabled(), name)
            QTest.mouseClick(buttons[name], Qt.LeftButton)
            self.assertTrue(check(items()), name)
            v.undo()
            self.assertEqual(items(), before, name)
        pick()
        menu = buttons["Alinear"].menu()
        moved = 0
        for a in [a for a in menu.actions() if a.text() and a.isEnabled()]:
            pick()
            a.trigger()
            if items() != before:
                moved += 1
                v.undo()
                self.assertEqual(items(), before, a.text())
        self.assertGreater(moved, 0)
        v.hide()

    def test_las_tarjetas_se_apilan_si_no_caben(self):
        import workspaces.view_kit as VK
        p = VK.Page("Trabajo")
        a, b = p.row("Datos", "Historial")
        for c in (a, b):
            c.add(QLabel("x"))
        p.resize(700, 500)
        p.show()

        def look():
            for _ in range(5):
                QApplication.processEvents()
            return p._rows[0].direction(), p.horizontalScrollBar().maximum()
        try:
            self.assertEqual(look(), (QHBoxLayout.LeftToRight, 0))
            wide = QLabel("lo que llega después")
            wide.setMinimumWidth(480)
            a.add(wide)                                                       # crece con la página ya a la vista
            b.setMinimumWidth(200)
            self.assertEqual(look(), (QHBoxLayout.TopToBottom, 0))
            p.resize(1200, 500)
            self.assertEqual(look(), (QHBoxLayout.LeftToRight, 0))
        finally:
            p.hide()
            p.deleteLater()


if __name__ == "__main__":
    unittest.main()
