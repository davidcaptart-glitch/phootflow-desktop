"""Carril de módulos del Shell (shell_rail) y logos de los módulos (brand_icons)."""
import os
import sys
import unittest
import xml.etree.ElementTree as ET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import brand_icons as BI


class TestBrandIcons(unittest.TestCase):
    def test_svg_valido_para_los_ocho(self):
        self.assertEqual(len(BI.MODULES), 9)
        for m in BI.MODULES:
            root = ET.fromstring(BI.svg(m, 24))
            self.assertTrue(root.tag.endswith("svg"))
            self.assertIn(BI.GRADIENT[m][0], BI.svg(m))
            self.assertNotIn(BI.GRADIENT[m][0], BI.svg(m, muted=True))

    def test_modulo_desconocido(self):
        with self.assertRaises(KeyError):
            BI.svg("nada")


class TestRail(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_botones_y_senales(self):
        from PySide6.QtWidgets import QButtonGroup
        from shell_rail import ModuleRail, WIDTH
        import engine as E
        r = ModuleRail(E.asset("mark.png"))
        self.assertEqual(r.width(), WIDTH)
        self.assertFalse(r.mark.pixmap().isNull())
        g = QButtonGroup()
        for k in BI.MODULES:
            g.addButton(r.add_module(k, k.title(), "tip"))
        self.assertEqual(list(r.buttons), list(BI.MODULES))
        self.assertFalse(r.buttons["vector"].icon().isNull())
        r.buttons["studio"].click()
        self.assertTrue(r.buttons["studio"].isChecked() and not r.buttons["events"].isChecked())
        got = []
        r.academy.connect(lambda: got.append("a"))
        r.library.connect(lambda: got.append("l"))
        r.b_library.click()
        self.assertEqual(got.pop(), "l")
        lay = r.v
        self.assertLess(lay.indexOf(r.b_library), lay.indexOf(r.b_academy))   # Library encima de Academy
        r.export_clicked.connect(lambda: got.append("e"))
        r.b_academy.click()
        r.b_export.click()
        self.assertEqual(got, ["a", "e"])
        pm = BI.pixmap("flow", 24, opacity=.5)
        self.assertEqual(pm.deviceIndependentSize().width(), 24)


    def test_un_modulo_3d_proximamente(self):
        from shell_rail import ComingCard, ModuleRail
        self.assertEqual(BI.COMING, ("sculpt",))
        self.assertFalse(set(BI.COMING) & set(BI.MODULES))           # nunca cuentan como disponibles
        for k in BI.COMING:
            self.assertIn(BI.GRADIENT[k][0], BI.svg(k))
            ET.fromstring(BI.svg(k, 24))
        r = ModuleRail()
        for k in BI.MODULES:
            r.add_module(k, k.title(), "tip")
        for k in BI.COMING:
            r.add_coming(k, k.title(), "tip")
        self.assertEqual(list(r.buttons), list(BI.MODULES))           # el Shell solo cambia a estos
        b = r.coming_buttons["sculpt"]
        self.assertFalse(b.isCheckable())
        self.assertTrue(b.property("coming"))
        got = []
        r.coming.connect(got.append)
        b.click()
        self.assertEqual(got, ["sculpt"])
        c = ComingCard("sculpt")
        texts = " ".join(w.text() for w in c.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel))
        self.assertIn("SCULPT", texts)
        self.assertIn("PRÓXIMAMENTE", texts)
        c.close()
        r.close()

    def test_shell_no_entra_en_los_proximos(self):
        import app as A
        import shell_wiring as SW
        A.make_app()
        A.Shell.remember_start = False
        sh = A.Shell()
        try:
            self.assertEqual(set(sh.rail.coming_buttons), set(BI.COMING))
            self.assertFalse(set(BI.COMING) & set(sh.env_btn))          # ni Ctrl+Tab ni el grupo de módulos
            env = sh.env
            sh.rail.coming_buttons["sculpt"].click()
            self.assertEqual(sh.env, env)                               # no entra
            self.assertEqual(sh._coming_card.key, "sculpt")
            sh._coming_card.close()
            SW._coming_modules(sh)                                      # una sola vez
            self.assertEqual(len(sh.rail.coming_buttons), 1)
        finally:
            sh.close()
            sh.deleteLater()


class TestRailScroll(unittest.TestCase):
    """Ventanas bajas: los módulos se desplazan; Library, Academy, Ajustes y Exportar siguen fijos."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def make(self, n, h):
        from PySide6.QtWidgets import QButtonGroup
        from shell_rail import ModuleRail
        import engine as E
        r = ModuleRail(E.asset("mark.png"))
        self.g = QButtonGroup()
        keys = [*BI.MODULES, "sculpt"]
        for k in keys[:n]:
            self.g.addButton(r.add_module(k, k.title(), "tip"))
        r.resize(r.width(), h)
        r.show()
        self.app.processEvents()
        return r

    def fixed_visible(self, r):
        for b in (r.b_library, r.b_academy, r.b_settings, r.b_export):
            self.assertTrue(b.isVisible())
            self.assertGreaterEqual(b.height(), 58)
            self.assertLessEqual(b.geometry().bottom(), r.height())

    def test_todo_cabe_sin_flechas(self):
        r = self.make(7, 900)
        self.assertTrue(r.scroll.more["top"].isHidden() and r.scroll.more["bottom"].isHidden())
        self.fixed_visible(r)
        self.assertTrue(all(b.height() == 58 for b in r.buttons.values()))
        r.close()

    def test_diez_caben_a_900(self):
        r = self.make(10, 900)
        for _ in range(3):
            self.app.processEvents()
        self.assertTrue(r.scroll.more["top"].isHidden() and r.scroll.more["bottom"].isHidden())
        self.assertTrue(all(b.height() == 58 for b in r.buttons.values()))
        self.fixed_visible(r)
        r.close()

    def test_nueve_y_uno_pronto_caben_a_900(self):
        """El de «PRONTO» ocupa lo mismo que los demás (llegó a ser más alto y la flecha tapaba su rótulo)."""
        r = self.make(9, 900)
        b = r.add_coming("sculpt", "Sculpt", "tip")
        for _ in range(3):
            self.app.processEvents()
        self.assertEqual(b.height(), 58)
        self.assertTrue(r.scroll.more["bottom"].isHidden())
        r.close()

    def test_diez_en_520(self):
        r = self.make(10, 520)
        self.fixed_visible(r)
        self.assertTrue(all(b.height() == 58 for b in r.buttons.values()))   # nunca se aplastan
        self.assertFalse(r.scroll.more["bottom"].isHidden())                 # hay más abajo
        self.assertTrue(r.scroll.more["top"].isHidden())
        last = r.buttons["sculpt"]
        last.click()                                                         # como Ctrl+K: se marca y se ve
        self.app.processEvents()
        top = last.mapTo(r.scroll.viewport(), last.rect().topLeft()).y()
        self.assertGreaterEqual(top, 0)
        self.assertLessEqual(top + last.height(), r.scroll.viewport().height())
        self.assertFalse(r.scroll.more["top"].isHidden())
        r.scroll.more["top"].click()
        self.app.processEvents()
        self.assertLess(r.scroll.verticalScrollBar().value(), r.scroll.verticalScrollBar().maximum())
        r.close()

    def test_al_encoger_sigue_a_la_vista(self):
        r = self.make(10, 900)
        r.buttons["render"].click()
        r.resize(r.width(), 520)
        for _ in range(3):
            self.app.processEvents()
        b = r.buttons["render"]
        top = b.mapTo(r.scroll.viewport(), b.rect().topLeft()).y()
        self.assertGreaterEqual(top, 0)
        self.assertLessEqual(top + b.height(), r.scroll.viewport().height())
        r.close()

    def test_no_sube_el_alto_minimo(self):
        r = self.make(10, 900)
        self.assertLessEqual(r.minimumSizeHint().height(), 440)
        r.close()

if __name__ == "__main__":
    unittest.main()
