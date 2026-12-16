"""G2: «Comprobar marca» dentro de Graphics (diálogo sobre `brand_core.check`, corregir en un paso)."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import actions.bind as AB  # noqa: E402
import graphics_brandcheck_ui as BCU  # noqa: E402
import graphics_engine as G  # noqa: E402
from brand_core import kit as BK  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import store as BS  # noqa: E402


class BrandCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import graphics
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cfg = os.path.join(cls.tmp.name, "cfg")
        os.makedirs(cls.cfg)
        cls.v = graphics.GraphicsView(cls.cfg)

    @classmethod
    def tearDownClass(cls):
        cls.v.deleteLater()
        cls.tmp.cleanup()

    def test_no_brand(self):
        BK.set_active(self.cfg, "")
        self.assertIsNone(BCU.brand_for(self.v))

    def test_check_fix_undo(self):
        b = BS.create(self.cfg, "Café", colors=[BM.new_color("#1D3B8A", "Azul"),
                                                 BM.new_color("#F2C14E", "Oro", "secondary")])
        BM.set_fonts(b, "Georgia", "Arial")
        BS.save(self.cfg, b)
        BK.set_active(self.cfg, b["id"])
        v = self.v
        v.new_from_preset("Instagram cuadrado")
        t = G.text_el(v.d, "Hola", "title", color="#FF0000", font="Comic Sans MS")
        v.d["elements"] = [t]
        v.rebuild()
        v.commit()
        dlg = v.check_brand()
        self.assertIsNotNone(dlg)
        codes = {i["code"] for i in dlg.issues}
        self.assertTrue({"colors_only_palette", "fonts_only_brand"} <= codes)
        self.assertEqual(v.d["elements"][0]["color"], "#FF0000", "comprobar no toca nada")
        dlg._fix(selected=False)
        el = v.d["elements"][0]
        self.assertNotEqual(el["color"], "#FF0000")
        self.assertIn(el["font"], ("Georgia", "Arial"))
        self.assertFalse({"colors_only_palette", "fonts_only_brand"} & {i["code"] for i in dlg.issues})
        v.undo()
        self.assertEqual(v.d["elements"][0]["color"], "#FF0000", "un solo paso del historial")
        dlg.close()
        self.assertTrue(AB.run("graphics.brand.check"))
        v._brand_check.close()


if __name__ == "__main__":
    unittest.main()
