"""BRAND STUDIO fase 7: propuestas de color calculadas (sin tocar la marca hasta aceptarlas)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from brand_core import color as C  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import suggest as SG  # noqa: E402


class TestSuggest(unittest.TestCase):
    def test_proposals_and_accept(self):
        b = BM.new_brand("X", colors=[BM.new_color("#F2C14E", "Sol"), BM.new_color("#1D3B8A", "Azul")])
        before = BM.palette(b)
        props = SG.proposals(tempfile.gettempdir(), b, logos=False)
        self.assertEqual(BM.palette(b), before)   # proponer no cambia nada
        kinds = {p["kind"] for p in props}
        self.assertTrue({"harmony", "neutral", "accessible"} <= kinds)
        acc = next(p for p in props if p["kind"] == "accessible")
        self.assertTrue(all(C.contrast(c, "#FFFFFF") >= 4.5 for c in acc["colors"]))
        self.assertEqual(SG.accept(b, acc, "colors"), acc["colors"])
        self.assertEqual(SG.accept(b, acc, "colors"), [])   # no repite
        pal = next(p for p in props if p["kind"] == "neutral")
        SG.accept(b, pal, "palette")
        SG.accept(b, pal, "palette")
        self.assertEqual([p["name"] for p in b["palettes"]][-2:], ["Neutros de la marca", "Neutros de la marca 2"])

    def test_dominant(self):
        import numpy as np
        from PIL import Image
        a = np.zeros((60, 100, 4), np.uint8)
        a[:, :70] = (200, 30, 30, 255)
        a[:, 70:] = (20, 40, 200, 255)
        a[:10] = 0   # transparente: no cuenta
        p = os.path.join(tempfile.mkdtemp(), "logotipo ñandú.png")   # con tildes: Windows
        Image.fromarray(a, "RGBA").save(p)
        cols = SG.dominant(p, 2)
        self.assertLess(C.delta_e(cols[0][0], "#C81E1E"), 5)
        self.assertAlmostEqual(cols[0][1], 0.7, delta=0.05)


class TestView(unittest.TestCase):
    """Aceptar desde la ventana cambia la marca y se deshace con Ctrl+Z."""

    def test_accept_and_undo(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        import brand_studio.view as BV
        from brand_core import store as BS
        d = tempfile.mkdtemp()
        v = BV.BrandStudioView(d, None, QSettings(os.path.join(d, "b.ini"), QSettings.IniFormat))
        try:
            b = BS.create(d, "Sol", colors=[BM.new_color("#F2C14E", "Sol")])
            v._fill_pick(b["id"])
            v._open_selected()
            dlg = v.suggest_colors(show=False)
            self.assertEqual(BM.palette(v.b), ["#F2C14E"])          # abrir no cambia nada
            dlg.list.setCurrentRow(next(i for i, p in enumerate(dlg.props) if p["kind"] == "neutral"))
            added = dlg._accept("colors")
            self.assertTrue(added)
            self.assertEqual(len(BM.palette(v.b)), 1 + len(added))
            v.undo()
            self.assertEqual(BM.palette(v.b), ["#F2C14E"])
            dlg.close()
        finally:
            v.close()
            v.deleteLater()

    def test_as_a_new_user(self):
        """Lo que fallaba al usarlo por primera vez: el botón callado, botones sin nada elegido y el cierre."""
        from unittest import mock

        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication, QPushButton
        QApplication.instance() or QApplication([])
        import brand_studio.view as BV
        from brand_core import store as BS
        d = tempfile.mkdtemp()
        v = BV.BrandStudioView(d, None, QSettings(os.path.join(d, "b.ini"), QSettings.IniFormat))
        try:
            b = BS.create(d, "Sol")
            v._fill_pick(b["id"])
            v._open_selected()

            def btn(text, tip=""):
                return next(x for x in v.findChildren(QPushButton) if x.text().strip() == text
                            and tip in x.toolTip())
            with mock.patch("brand_studio.suggest_ui.SuggestDialog") as dlg:       # clicked manda un False que lo callaba
                btn("Propuestas…").click()
                dlg.return_value.exec.assert_called_once()
            self.assertFalse(btn("Elegir…").isEnabled())
            self.assertFalse(btn("Crear variante…").isEnabled())
            self.assertTrue(btn("Nuevo en Vector").isEnabled())
            v.b["colors"].append(BM.new_color("#F2C14E", "Sol"))
            v._changed("Añadir color")
            v._fill_colors(v.b["colors"][0]["id"])
            self.assertTrue(btn("Elegir…").isEnabled())
            p = os.path.join(d, "3ec9b67b246a.pfflow")
            with open(p, "w", encoding="utf-8") as f:
                f.write('{"name": "Carta de verano"}')
            self.assertEqual(BV._doc_name(p), "Carta de verano")
            v.b["identity"]["tagline"] = "Siempre arriba"
            v._changed("Eslogan")
            v.shutdown()                                            # lo llama el Shell al cerrar
            self.assertEqual(BS.load(d, b["id"])["identity"]["tagline"], "Siempre arriba")
        finally:
            v.close()
            v.deleteLater()


if __name__ == "__main__":
    unittest.main()
