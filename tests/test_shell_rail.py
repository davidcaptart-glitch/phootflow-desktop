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
    def test_svg_valido_para_los_siete(self):
        self.assertEqual(len(BI.MODULES), 7)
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


if __name__ == "__main__":
    unittest.main()
