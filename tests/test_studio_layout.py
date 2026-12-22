"""Studio con la distribución aprobada (studio_layout): grupos, reguladores de barra, máscaras y presión."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402

import masks as M  # noqa: E402


class TestPressure(unittest.TestCase):
    def test_old_strokes_unchanged_and_pressure_covers_less(self):
        base = np.zeros((100, 100, 3), np.float32)
        m = {"name": "x", "type": "brush", "invert": False, "amount": 100, "adj": {},
             "params": {"strokes": [[0.5, 0.5, 0.1, 1]], "feather": 0}}
        a = M.build(m, base)
        self.assertGreater(a[50, 50], 0.99)
        m["params"]["strokes"] = [[0.5, 0.5, 0.1, 1, 0.4]]
        b = M.build(m, base)
        self.assertAlmostEqual(float(b[50, 50]), 0.4, places=2)
        # borrar con presión quita solo en parte
        m["params"]["strokes"] = [[0.5, 0.5, 0.1, 1], [0.5, 0.5, 0.1, -1, 0.5]]
        c = M.build(m, base)
        self.assertAlmostEqual(float(c[50, 50]), 0.5, places=2)


class TestView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.qa = A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.v = cls.sh.studio

    def test_mockup_pieces(self):
        import studio_layout as SL
        v = self.v
        self.assertEqual([b.text() for b in v.st_group_btn.values()],
                         ["Luz", "Color", "Efectos", "Detalle", "Máscaras", "IA"])
        self.assertEqual(list(v.st_tool_btn), ["hand", "crop", "brush", "erase", "dropper"])
        self.assertEqual([v.st_mask_chip.text(), v.st_cmp_chip.text(), v.st_prop_chip.text()],
                         ["Ver máscara · O", "Antes / después", "Propagar a fotos de Events…"])
        self.assertEqual(v.st_panel.width(), 340)
        self.assertIsInstance(v.rows["exposure"], SL.BarSlider)
        # nada se pierde: todas las secciones están en algún grupo
        titles = {s.title for s in v.findChildren(__import__("studio").Section)}
        for t in ("Básico", "Presencia", "Curva tonal", "Perfil, LUT y B/N", "Color selectivo", "Detalle",
                  "Efectos", "Flash, grano y película", "Mejorar con IA", "Recorte", "Geometría"):
            self.assertIn(t, titles)

    def test_new_pieces_have_a_place(self):
        """Lo que ha llegado después de la maqueta tiene sitio sin ensanchar la ventana."""
        from PySide6.QtWidgets import QMenu
        import studio_layout as SL
        v = self.v
        titles = {s.title for s in v.findChildren(__import__("studio").Section)}
        for t in ("Calibración de cámara", "Corrección de lente", "Instantáneas"):
            self.assertIn(t, titles)
        m = QMenu()
        texts = [a.text() for a in SL.fill_photo_menu(v, m)]
        for t in ("Encuesta: las elegidas a la vez  (N)", "Combinar en HDR…", "Combinar en panorama…",
                  "Guardar una instantánea…", "Prueba de color", "Prueba de color: perfil y espacio de trabajo…"):
            self.assertIn(t, texts)
        self.assertLessEqual(v.minimumSizeHint().width(), 1360)

    def test_active_tool_and_pill(self):
        import studio_layout as SL
        v = self.v
        SL.set_tool(v, "brush")
        self.assertTrue(v.st_tool_btn["brush"].isChecked())
        self.assertFalse(v.st_tool_btn["hand"].isChecked())
        self.assertFalse(v.st_pill.isHidden())
        self.assertTrue(v.st_pill_main.text().startswith("Pincel · "))
        SL.set_tool(v, None)
        self.assertTrue(v.st_pill.isHidden())

    def test_references_panel(self):
        import tempfile
        v = self.v
        import fold_panel as FP
        from PySide6.QtCore import QSettings
        if QSettings("PhootFlow", "PhootFlow").value("fold/studio.refs/open") is None:
            self.assertFalse(v.refs_fold.is_open())             # plegado por defecto (si nadie lo abrió)
        self.assertIsNotNone(v.refs_fold.strip)                 # tira «Referencias · Tab» junto al panel
        self.assertEqual(v.refs.width(), 300)
        d = tempfile.mkdtemp()
        v.open_folder(d)
        self.assertEqual(os.path.normcase(v.refs.board.project), os.path.normcase(os.path.abspath(d)))
        v.refs.set_view("board")
        self.assertEqual(v.refs.width(), 400)
        v.refs.set_view("list")

    def test_groups_and_old_page_index(self):
        import studio_layout as SL
        v = self.v
        SL.select_group(v, "masks")
        self.assertIs(v.st_stack.currentWidget(), v.st_pages["masks"])
        v.pages.setCurrentIndex(1)   # lo que hace studio.py al pasar a B/N
        self.assertEqual(v.st_group, "color")

    def test_bar_slider_text(self):
        import studio_layout as SL
        r = SL.BarSlider("x", "Exposición", -5, 5, 0.05, 0)
        r.set_value(0.2)
        self.assertEqual(r.text_value(), "+0,20")
        r.set_value(-8 * 0.05)
        self.assertTrue(r.text_value().startswith("−"))

    def test_studio_slider_restored(self):
        import studio
        self.assertNotEqual(studio.SliderRow.__name__, "BarSlider")   # Studio no deja el suyo puesto

if __name__ == "__main__":
    unittest.main()
