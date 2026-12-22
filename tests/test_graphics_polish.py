"""Graphics: repaso de la ventana (22/12/2026). Lienzo sin esquina blanca y centrado al abrir paneles, fuentes de la
marca «Sin elegir» en vez de la primera de Windows y listas vacías que dicen qué hacer."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtWidgets import QApplication, QGraphicsView  # noqa: E402

APP = QApplication.instance() or QApplication([])


class Repaso(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import graphics
        cls.tmp = tempfile.TemporaryDirectory()
        cls.v = graphics.GraphicsView(os.path.join(cls.tmp.name, "cfg"))

    @classmethod
    def tearDownClass(cls):
        cls.v.deleteLater()
        cls.tmp.cleanup()

    def test_canvas_corner_and_anchor(self):
        """La esquina entre las dos barras la pone transparente el tema (theme.QSS, para todos los módulos)."""
        import theme
        c = self.v.canvas
        self.assertIn("QAbstractScrollArea::corner", theme.QSS)
        self.assertIsNone(c.cornerWidget())
        self.assertEqual(c.resizeAnchor(), QGraphicsView.AnchorViewCenter)

    def test_brand_fonts_unset_show_nothing(self):
        v = self.v
        v.brand = {k: x for k, x in (v.brand or {}).items() if k not in ("title_font", "body_font")}
        v._brand_loading = True
        for cb in (v.brand_title, v.brand_body):
            v._brand_show_font(cb, "")
            self.assertEqual(cb.currentText(), "")
            self.assertEqual(cb.lineEdit().placeholderText(), "Sin elegir")
        v._brand_show_font(v.brand_title, "Arial")
        self.assertEqual(v.brand_title.currentText(), "Arial")
        v._brand_loading = False

    def test_empty_lists_have_a_hint(self):
        v = self.v
        for lst in (v.uploads, v.brand_cols, v.brand_pals, v.brand_logos):
            self.assertTrue(lst.hint, lst)
        lst = v.uploads
        lst.clear()
        lst.resize(240, 200)
        lst.grab()                                                   # se pinta sin fallar con el aviso


if __name__ == "__main__":
    unittest.main()
