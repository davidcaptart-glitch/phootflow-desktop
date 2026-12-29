"""Las plantillas que trae PhootFlow, dentro de GRAPHICS: letras, catálogo, usos, ficha «Nuevo desde…» y fotos de ejemplo."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtGui import QFontDatabase, QFontInfo  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import graphics_engine as G  # noqa: E402
import graphics_fonts as GF  # noqa: E402
import graphics_mytemplates as GT  # noqa: E402
import graphics_versions as GV  # noqa: E402


class TestFonts(unittest.TestCase):
    def test_every_font_is_there_and_answers_by_its_name(self):
        self.assertEqual({f + ".ttf" for f in GF.FILES.values()}, {f for f in os.listdir(GF.HERE) if f.endswith(".ttf")})
        for f in GF.FILES:                                                                   # la pide quien pinta, sin abrir GRAPHICS
            self.assertEqual(QFontInfo(G.text_font({"font": f, "size": 20})).family(), f)
            self.assertTrue(QFontDatabase.hasFamily(f))
        import flow_media
        self.assertEqual(flow_media.missing({"pages": [{"elements": [{"type": "text", "font": "Archivo Black"}, {"type": "text", "font": "Fraunces"}]}]}), [])


class TestCatalogInGraphics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import graphics
        cls.cfg = tempfile.mkdtemp()
        cls.v = graphics.GraphicsView(cls.cfg)
        cls.all = {t["id"]: t for t in GT.catalog()}

    @classmethod
    def tearDownClass(cls):
        cls.v.shutdown()

    def test_all_of_them_with_thumb_use_and_no_locks(self):
        self.assertGreaterEqual(len(self.all), 98)
        for t in self.all.values():
            self.assertTrue(os.path.isfile(GT.thumb_file(self.cfg, t)), t["id"])
            self.assertTrue(t["use_name"] and t["trade"], t["id"])
            self.assertFalse([f for f in t["fields"] if f.get("locked")], t["id"])
            for p in ((t.get("examples") or {}).get("photos") or {}).values():
                self.assertTrue(os.path.isfile(p), p)

    def test_library_filters_by_use_and_a_used_one_stays_in_its_trade(self):
        import graphics_mytemplates_ui as GTU
        dlg = GTU.UseDialog(self.v, self.all["celebracion-bodas-oro"])
        dlg.create()
        self.assertEqual(sum(n for _f, n in GT.folders(self.cfg)), 0)                         # usarla no la hace tuya
        got = {t["id"]: t for t in GT.search(self.cfg, trade="Celebraciones", mine=False)}
        self.assertEqual(got["celebracion-bodas-oro"]["uses"], 1)
        lib = GTU.LibraryDialog(self.v)
        n = lib.grid.count()
        self.assertEqual(n, len(self.all))
        lib.use_box.setCurrentIndex(1)
        lib.fill()
        self.assertTrue(0 < lib.grid.count() < n)
        self.assertEqual(len(GT.uses(list(self.all.values()))), 110)

    def test_card_has_every_text_by_name_and_each_photo(self):
        import graphics_mytemplates_ui as GTU
        t = self.all["documento-cv-columna"]
        dlg = GTU.UseDialog(self.v, t)
        self.assertEqual(len(dlg.info) + 2, sum(e["type"] == "text" for e in t["design"]["elements"]))
        ed = next(ed for i, (ed, was) in dlg.texts.items() if was.startswith("Español"))
        ed.setText("Español\nGallego")
        self.assertEqual(list(dlg.collect()["texts"].values()), ["Español\nGallego"])         # solo lo cambiado, con sus líneas
        t = self.all["celebracion-fotomaton-tira"]
        dlg = GTU.UseDialog(self.v, t)
        self.assertEqual(len(dlg.photos), 3)
        first = list(dlg.photos)[0]
        dlg.photos[first] = ""
        dlg.create()
        im = {e["id"]: e for e in self.v.d["elements"] if e["type"] == "image"}
        self.assertFalse(im[first].get("path"))                                              # quitada: queda el hueco
        for i, e in im.items():
            if i != first:                                                                   # la de ejemplo, copiada a lo tuyo
                self.assertTrue(e["path"].startswith(self.v.ddir), e["path"])

    def test_long_word_shrinks_in_every_size(self):
        d = GT.fill(self.all["deporte-partido-derbi"], {"title": "Extraordinariamente"})
        for vid in [GV.MAIN] + [v["id"] for v in d["versions"]]:
            w = GV.view(d, vid)
            e = next(e for e in w["elements"] if e.get("text") == "Extraordinariamente" and e["role"] == "title")
            r = G.text_outline(e).boundingRect()
            self.assertLessEqual(e["x"] + r.right(), w["w"])
            self.assertGreaterEqual(e["y"] + r.top(), 0)

    def test_only_the_catalog_fits_to_the_width(self):
        """Un diseño que ya estaba guardado no cambia de tamaño al tocarlo, aunque una palabra se salga un poco."""
        for t in self.all.values():
            self.assertTrue(all(e.get("fit_w") for e in t["design"]["elements"] if e["type"] == "text"), t["id"])
        e = {"type": "text", "text": "Extraordinariamente", "font": "Arial", "size": 60.0, "size_max": 60.0, "w": 200.0, "fit_h": 400.0, "x": 0, "y": 0}
        self.assertEqual(G.fit_text(dict(e))["size"], 60.0)
        self.assertLess(G.fit_text({**e, "fit_w": True})["size"], 60.0)

    def test_qr_changes_with_its_link(self):
        t = self.all["celebracion-qr-camara"]
        i = GT.field(t, "qr")["ids"][0]
        a, b = GV._by_id(t["design"])[i], GV._by_id(GT.fill(t, {"qr": "https://otra.example/fotos"}))[i]
        self.assertEqual(b["qr"], "https://otra.example/fotos")
        self.assertNotEqual(a["paths"][-1]["d"], b["paths"][-1]["d"])
        self.assertEqual(a["paths"][-1]["fill"], b["paths"][-1]["fill"])

    def test_invoice_says_it_is_a_model(self):
        t = self.all["documento-factura-limpia"]
        self.assertIn("modelo para rellenar", t["name"])
        self.assertIn("Hacienda", t["notice"])


if __name__ == "__main__":
    unittest.main()
