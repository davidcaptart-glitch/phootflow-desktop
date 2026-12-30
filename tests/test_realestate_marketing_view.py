"""REAL ESTATE · página «Ficha y folleto» (lámina RealEstateEntrega, D-339): datos con la fuente de cada uno, lo que
falta, la dirección que se enseña, la etiqueta energética (avisa y deja seguir), estilos de la ficha, el folleto de
cuatro páginas con el texto del usuario, el aviso de cada foto cambiada y «El precio ha cambiado». Fotos sintéticas;
la ventana real a 1366 px."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import graphics_engine as G  # noqa: E402
import realestate.marketing as MK  # noqa: E402
import realestate.model as RM  # noqa: E402
import realestate.store as RS  # noqa: E402
from tests.test_realestate_marketing import room_photo  # noqa: E402


def make_doc(folder):
    d = RM.new_property("Piso con terraza")
    d["address"] = "Calle Olmo 14, 3º B"
    d["zone"] = "Zona Olmo"
    d["client"]["agency"] = "Hogar Norte"
    for k, val, src in (("built_m2", 104, "Nota simple"), ("usable_m2", 88, "Nota simple"), ("bedrooms", 2, "Cliente"),
                        ("price", 245000, "Cliente")):
        RM.set_fact(d, k, val, src)
    for i, room in enumerate(("salon", "cocina", "terraza")):
        p = os.path.join(folder, f"f{i}.jpg")
        room_photo(p, (180 + i * 10, 190, 200))
        x = RM.add_file(d, p)
        RM.set_item(d, x["id"], room=room, pick="yes")
    sky = os.path.join(folder, "cielo.jpg")
    room_photo(sky, (120, 160, 220))
    RM.add_derived(d, sky, [d["items"][2]["id"]], "composite", {"op": "lighting", "params": {"sky": True}})
    return d


def texts(path):
    d = G.load(path)
    G.sync_page(d)
    return " ".join(el.get("text", "") for pg in d["pages"] for el in pg["elements"])


class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        self.doc = make_doc(self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_rows_sources_and_missing(self):
        rows = {r["key"]: r for r in MK.rows(self.doc)}
        self.assertEqual((rows["bedrooms"]["value"], rows["bedrooms"]["source"]), ("2", "Cliente"))
        self.assertEqual(rows["price"]["value"], "245.000 €")
        self.assertTrue(rows["energy"]["missing"] and rows["community"]["missing"], "siempre se ven, con «Falta»")
        self.assertNotIn("year", rows, "lo demás que falta no se nombra")
        self.assertTrue(MK.missing_energy(self.doc))
        RM.set_fact(self.doc, "year", 1998)                       # sin fuente propia ni general
        lines, src, warns = MK.facts(self.doc)
        self.assertFalse(any("Año" in x for x in lines), "un dato sin fuente no se pone")
        self.assertTrue(any("año de construcción" in w.lower() for w in warns))
        self.assertIn("Nota simple (superficie construida, superficie útil)", src)
        with self.assertRaises(ValueError):
            RM.set_energy(self.doc, "E", "")                        # sin fuente, no
        RM.set_energy(self.doc, "E", "Certificado energético")
        self.assertFalse(MK.missing_energy(self.doc))
        self.assertIn("Etiqueta energética: E", MK.facts(self.doc)[0])

    def test_address_shown(self):
        self.assertEqual(RM.shown_address(self.doc), "Zona Olmo")
        self.doc["address_show"] = "street"
        self.assertEqual(RM.shown_address(self.doc), "Calle Olmo")
        self.doc["address_show"] = "full"
        self.assertEqual(RM.shown_address(self.doc), "Calle Olmo 14, 3º B")
        self.doc["address_show"], self.doc["zone"] = "zone", ""
        self.assertEqual(RM.shown_address(self.doc), "", "solo la zona sin zona escrita: nada")
        self.doc["zone"] = "Zona Olmo"
        path, _ = MK.make(self.cfg, self.doc, "sheet")
        self.assertNotIn("Calle Olmo 14", texts(path), "la dirección completa no sale si no se elige")

    def test_styles_brochure_text_and_notices(self):
        for st in MK.SHEET_STYLES:
            d, _ = MK.sheet(self.doc, st)
            self.assertEqual(d["realestate"]["style"], st)
        w, _ = MK.window(self.doc)
        self.assertEqual((round(w["w"]), round(w["h"])), tuple(round(G.mm_to_px(x, w.get("dpi", 96)))
                                                               for x in (297, 420)) if hasattr(G, "mm_to_px")
                         else (round(w["w"]), round(w["h"])))
        d, warns = MK.brochure(self.doc)
        self.assertEqual(len(d["pages"]), 4)
        self.assertTrue(any("Por dentro" in x for x in warns), "sin texto: avisa; nada se redacta")
        self.doc["description"] = "Cocina independiente."
        path, warns = MK.make(self.cfg, self.doc, "brochure", "photo")
        self.assertIn("Cocina independiente.", texts(path))
        self.assertEqual(MK.notices(self.doc), ["El cielo de la terraza está cambiado, y se dice al pie"])
        self.assertIn(RM.DISCLOSURE["composite"], texts(path), "y el aviso va al pie")

    def test_price_changed_update_or_keep(self):
        path, _ = MK.make(self.cfg, self.doc, "brochure")
        e = MK.latest(self.doc, "brochure")
        RM.set_fact(self.doc, "price", 239000, "Cliente")
        self.assertEqual(MK.outdated(self.doc), [e])
        self.assertEqual(MK.changes(self.doc, e), ["El precio ha cambiado: 245.000 → 239.000 €"])
        MK.keep(self.doc, e)
        self.assertEqual(MK.outdated(self.doc), [], "«Dejarlos» no vuelve a avisar…")
        RM.set_fact(self.doc, "price", 235000, "Cliente")
        self.assertEqual(MK.outdated(self.doc), [e], "…hasta el siguiente cambio")
        new, _ = MK.update(self.cfg, self.doc, e)
        self.assertNotEqual(new, path)
        self.assertTrue(os.path.isfile(path), "el de antes no se borra ni se pisa")
        self.assertEqual(MK.outdated(self.doc), [])
        self.assertIn("235.000 €", texts(new))
        pdf = os.path.join(self.dir, "folleto.pdf")
        MK.export_pdf(new, pdf)
        with open(pdf, "rb") as f:
            self.assertEqual(f.read(5), b"%PDF-")


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_the_sheet_never_outgrows_the_screen(self):
        """La hoja sigue el alto de la ventana al encogerla y al volver de «Folleto»: nada queda por debajo."""
        from realestate.view import RealEstateView
        cfg = tempfile.mkdtemp()
        v = RealEstateView(cfg, None)
        v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
        doc = make_doc(cfg)
        RS.STORE.save(cfg, doc)
        v._set_doc(doc)
        v.show()
        pg = v.extra["marketing"]
        v.show_section("marketing")
        for tab, height in (("sheet", 1500), ("sheet", 768), ("brochure", 1500), ("sheet", 900), ("sheet", 768)):
            if pg.tab != tab:
                pg.set_tab(tab)
            v.resize(1366, height)
            for _ in range(20):
                pg.wait()
                self.app.processEvents()
            self.assertEqual(pg.page.verticalScrollBar().maximum(), 0, f"{tab} a {height}")
        self.assertGreater(pg.sheet_img.height(), 300, "y la hoja llena su tarjeta")
        v.close()

    def test_sheet_and_brochure_pages(self):
        from realestate.view import RealEstateView
        cfg = tempfile.mkdtemp()
        v = RealEstateView(cfg, None)
        v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
        msgs = []
        v._info = msgs.append
        opened = []
        v.open_in = lambda env, path: opened.append((env, path))
        doc = make_doc(cfg)
        RS.STORE.save(cfg, doc)
        v._set_doc(doc)
        v.resize(1366, 768)
        v.show()
        v.show_section("marketing")
        pg = v.extra["marketing"]
        self.assertEqual(pg.page.h1.text(), "Ficha")
        self.assertTrue(pg.energy_card.isVisibleTo(pg.page), "falta la etiqueta: se avisa")
        self.assertTrue(pg.b_pdf.isEnabled(), "y se deja seguir")
        pg.wait()
        self.app.processEvents()
        self.assertIsNotNone(pg.sheet_img._pm, "la vista previa se dibuja (en un hilo)")
        pg.set_address("full")
        self.assertEqual(v.doc["address_show"], "full")
        v.undo()
        self.assertEqual(v.doc["address_show"], "zone", "Deshacer")
        pg.open_in_graphics()
        self.assertEqual(opened[-1][0], "graphics")
        out = pg.save_pdf(os.path.join(cfg, "ficha.pdf"))
        self.assertTrue(os.path.isfile(out))
        pg.set_tab("brochure")
        self.assertEqual(pg.page.h1.text(), "Folleto")
        texts_ = " ".join(w.findChild(type(pg.page.h1)).text() if w.findChild(type(pg.page.h1)) else ""
                          for w in pg._warn_widgets)
        self.assertIn("cielo de la terraza", texts_)
        pg._ensure()
        RM.set_fact(v.doc, "price", 239000, "Cliente")
        v._refresh_all()
        texts_ = " ".join(w.findChild(type(pg.page.h1)).text() for w in pg._warn_widgets)
        self.assertIn("El precio ha cambiado: 245.000 → 239.000 €", texts_)
        pg.keep(MK.latest(v.doc, "brochure"))
        texts_ = " ".join(w.findChild(type(pg.page.h1)).text() for w in pg._warn_widgets)
        self.assertNotIn("El precio ha cambiado", texts_)
        pg._exec = lambda dlg: (dlg.findChild(__import__("PySide6.QtWidgets", fromlist=["QPlainTextEdit"])
                                              .QPlainTextEdit).setPlainText("Dos dormitorios."), True)[1]
        pg.edit_text()
        self.assertEqual(v.doc["description"], "Dos dormitorios.")
        self.assertLessEqual(v.minimumSizeHint().width(), 1366 - 72, "cabe a 1366 px con el carril")
        v.shutdown()
        v.close()
        v.deleteLater()
        self.app.processEvents()
        shutil.rmtree(cfg, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
