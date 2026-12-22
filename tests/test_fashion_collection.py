"""FASHION fase 5: colecciones (fashion_collection), sin ventanas."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication  # noqa: E402

import fashion_collection as FC  # noqa: E402
import fashion_design as DZ  # noqa: E402
import fashion_doc as FD  # noqa: E402
import fashion_garments as FG  # noqa: E402
import fashion_mesh as FM  # noqa: E402

app = QApplication.instance() or QApplication([])
CAT = FG.catalog()


def _project():
    doc = FD.new_project("Club")
    tee = FD.add_garment(doc, CAT["tee-classic"], color="#B71F2A")
    DZ.add_layer(tee, DZ.new_layer("shape", "front", x=0.0, y=420.0, w=160.0, h=160.0, color="#1D3FBF"))
    FD.add_colorway(tee, "Local")
    tee["material"]["color"] = "#FFFFFF"
    FD.add_colorway(tee, "Visitante")
    hood = FD.add_garment(doc, CAT["hoodie"], color="#05070F")
    return doc, tee, hood


class Model(unittest.TestCase):
    def test_operations(self):
        doc, tee, hood = _project()
        c = FC.new_collection(doc, "  Equipaciones 27 ", "Temporada 26/27", "Equipación deportiva")
        self.assertEqual((c["name"], c["season"]), ("Equipaciones 27", "Temporada 26/27"))
        both = FC.add_all_colorways(doc, c["id"], tee["id"])
        self.assertEqual(len(both), 2)
        self.assertIsNone(FC.add_item(doc, c["id"], tee["id"], tee["colorways"][0]["id"]))    # ya está
        self.assertIsNone(FC.add_item(doc, c["id"], tee["id"], "no-existe"))
        h = FC.add_item(doc, c["id"], hood["id"])
        self.assertTrue(FC.move_item(doc, c["id"], h["id"], 0))
        self.assertEqual(c["items"][0]["id"], h["id"])
        self.assertFalse(FC.move_item(doc, c["id"], h["id"], 0))
        self.assertTrue(FC.update(doc, c["id"], category="Streetwear", name=""))
        self.assertEqual((c["name"], c["category"]), ("Equipaciones 27", "Streetwear"))
        self.assertTrue(FC.remove_item(doc, c["id"], h["id"]))
        self.assertEqual(len(c["items"]), 2)
        # el formato no cambia: sigue en doc["collections"] y pasa por normalize
        again = FD.normalize(json.loads(json.dumps(doc)))
        self.assertEqual(again["collections"][0]["items"], c["items"])
        self.assertTrue(FC.remove_collection(doc, c["id"]))
        self.assertEqual(doc["collections"], [])

    def test_clean_after_deleting(self):
        doc, tee, hood = _project()
        c = FC.new_collection(doc, "C")
        FC.add_all_colorways(doc, c["id"], tee["id"])
        FC.add_item(doc, c["id"], hood["id"])
        tee["colorways"] = tee["colorways"][1:]
        doc["garments"].remove(hood)
        self.assertEqual(FC.clean(doc), 2)
        self.assertEqual([it.get("colorway") for it in c["items"]], [None, tee["colorways"][0]["id"]])

    def test_item_garment_does_not_touch_the_project(self):
        doc, tee, _ = _project()
        c = FC.new_collection(doc, "C")
        it = FC.add_item(doc, c["id"], tee["id"], tee["colorways"][0]["id"])
        g = FC.item_garment(doc, it)
        self.assertEqual(g["material"]["color"], "#B71F2A")
        self.assertEqual(tee["material"]["color"], "#FFFFFF")

    def test_compare_rows(self):
        doc, tee, hood = _project()
        c = FC.new_collection(doc, "C")
        FC.add_all_colorways(doc, c["id"], tee["id"])
        rows, differs = FC.compare_rows(doc, c, CAT)
        self.assertEqual([r["colorway"] for r in rows], ["Local", "Visitante"])
        self.assertIn("colors", differs)
        self.assertNotIn("model", differs)
        self.assertEqual(rows[0]["colors"][0], "#B71F2A")
        FC.add_item(doc, c["id"], hood["id"])
        rows, differs = FC.compare_rows(doc, c, CAT)
        self.assertIn("model", differs)
        self.assertEqual(rows[2]["colorway"], "Colores de ahora")

    def test_contact_sheet(self):
        from PySide6.QtGui import QColor, QImage
        doc, tee, _ = _project()
        c = FC.new_collection(doc, "Equipaciones", "PV27", "Equipación deportiva")
        FC.add_all_colorways(doc, c["id"], tee["id"])
        rows, _ = FC.compare_rows(doc, c, CAT)
        thumbs = []
        for it, col in zip(c["items"], ("#B71F2A", "#2E86AB")):
            im = QImage(100, 120, QImage.Format_RGB32)
            im.fill(QColor(col))
            thumbs.append((it["id"], im))
        sheet = FC.contact_sheet(doc, c, thumbs, rows, cols=4, cell=(100, 120))
        self.assertEqual(sheet.width(), 24 + 2 * (100 + 24))
        self.assertEqual(sheet.pixelColor(24 + 50, 70 + 60).name().upper(), "#B71F2A")
        self.assertEqual(sheet.pixelColor(24 + 124 + 50, 70 + 60).name().upper(), "#2E86AB")


class Thumbs(unittest.TestCase):
    def test_render_each_item(self):
        import fashion_gl as GL
        off = GL.OffscreenRenderer()
        if not off.ok:
            self.skipTest("sin OpenGL 3.3: " + str(off.err))
        try:
            doc, tee, _ = _project()
            c = FC.new_collection(doc, "C")
            FC.add_all_colorways(doc, c["id"], tee["id"])
            th = FC.render_thumbs(off, doc, c, CAT, lambda g, d: FM.build(d, g["size"], spacing=16), (160, 200))
            self.assertEqual([i for i, _ in th], [it["id"] for it in c["items"]])
            a, b = (im.pixelColor(80, 140) for _, im in th)
            self.assertGreater(a.red(), a.blue() + 40)          # la local, roja
            self.assertGreater(b.blue() + b.green(), 2 * 200)    # la visitante, blanca
        finally:
            off.close()


if __name__ == "__main__":
    unittest.main()
