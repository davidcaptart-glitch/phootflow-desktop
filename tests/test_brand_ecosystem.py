"""Fase 7 de BRAND sin IA: FASHION y SIGNAGE leen la marca (`brand_core.ecosystem`) y el panel «Marca» abre la del
documento."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import fashion_doc as FD  # noqa: E402
import fashion_design as DZ  # noqa: E402
import fashion_garments as FG  # noqa: E402
from brand_core import ecosystem as BE  # noqa: E402
from brand_core import kit as BK  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import store as BS  # noqa: E402

VERDE, TEJA, CREMA = "#1F4D3A", "#D9623B", "#F3E9DA"


def brand(cfg, name="Café Solana"):
    b = BS.create(cfg, name, colors=[BM.new_color(VERDE, "Verde"), BM.new_color(TEJA, "Teja", "secondary"),
                                     BM.new_color(CREMA, "Crema", "neutral")])
    return BS.save(cfg, b)


class FashionTest(unittest.TestCase):
    def test_colorways_from_brand(self):
        with tempfile.TemporaryDirectory() as cfg:
            b = brand(cfg)
            cat = FG.catalog(cfg)
            defn = next(iter(cat.values()))
            g = FD.new_garment(defn)
            L = DZ.new_layer("text", "front", text="SOLANA", color="#000000")
            DZ.add_layer(g, L)
            before = FD.capture_colors(g)
            self.assertEqual(BE.add_garment_colorways(g, b), 3)
            self.assertEqual(FD.capture_colors(g), before, "no aplica ninguna")
            names = [c["name"] for c in g["colorways"]]
            self.assertEqual(names, ["Marca · Verde", "Marca · Teja", "Marca · Crema"])
            self.assertEqual(BE.add_garment_colorways(g, b), 0, "sin repetir")
            green = g["colorways"][0]
            self.assertEqual(green["brand"]["id"], b["id"])
            self.assertTrue(FD.apply_colorway(g, green["id"]))
            self.assertEqual(g["material"]["color"], VERDE)
            ink = g["layers"][0]["color"]
            self.assertIn(ink, (CREMA, "#FFFFFF"), "el texto en el color que mejor se lee sobre el verde")


class SignageTest(unittest.TestCase):
    def test_sheet_takes_brand(self):
        import signage.catalog as C
        import signage.model as SM
        import signage.sheet as SH
        with tempfile.TemporaryDirectory() as cfg:
            b = brand(cfg)
            cat = C.Catalog(cfg)
            v = next(x for x in cat.all() if SH.faces_of(x))
            doc = SM.normalize(dict(SM.new_project("Furgoneta"), brand=b["id"]))
            self.assertEqual(doc["brand"], b["id"])
            var = SM.active_variant(doc)
            made = SH.create(cfg, doc, var, v)
            self.assertTrue(made)
            d = SH.load_face(cfg, doc["id"], var["id"], made[0])
            self.assertEqual(d["brand"]["id"], b["id"])
            old = SM.normalize({"name": "Antiguo"})
            self.assertEqual(old["brand"], "", "un proyecto de antes no tiene marca")


class PanelFollowsDocTest(unittest.TestCase):
    def test_panel_opens_documents_brand(self):
        import brand_panel as BPN
        import graphics as GV
        import graphics_engine as G
        from brand_core import panel as BP
        with tempfile.TemporaryDirectory() as cfg:
            a = brand(cfg, "Marca A")
            other = brand(cfg, "Marca B")
            BK.set_active(cfg, a["id"])
            v = GV.GraphicsView(cfg)
            v.load_design(G.new_design(800, 1100, name="Cartel"))
            v.d["brand"] = BP.doc_ref(other)
            v.brand_panel.refresh()
            self.assertEqual(v.brand_panel.b["id"], other["id"])


if __name__ == "__main__":
    unittest.main()
