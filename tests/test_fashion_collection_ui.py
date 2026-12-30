"""FASHION: página de Colecciones (fashion_collection_ui, maqueta «A, tabla») con la vista real."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import fashion  # noqa: E402
import fashion_collection as FC  # noqa: E402
import fashion_collection_ui as FCU  # noqa: E402
import fashion_doc as FD  # noqa: E402
import fashion_garments as FG  # noqa: E402
from actions import bind as AB  # noqa: E402


class Page(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.v = fashion.FashionView(self.tmp.name)
        self.v.set_doc(FD.new_project("Club"), new=True)
        cat = FG.catalog(self.tmp.name)
        self.tee = FD.add_garment(self.v.doc, cat["tee-classic"], color="#B71F2A")
        FD.add_colorway(self.tee, "Local")
        self.tee["material"]["color"] = "#FFFFFF"
        FD.add_colorway(self.tee, "Visitante")
        self.hood = FD.add_garment(self.v.doc, cat["hoodie"], color="#05070F")
        self.v.doc["active"] = self.tee["id"]
        self.v.commit("Prendas", what="all")
        self.p = FCU.page(self.v)
        self.p._info = lambda *_: None

    def tearDown(self):
        self.p.deleteLater()
        self.v.shutdown()
        self.v.deleteLater()
        self.tmp.cleanup()

    def tee_(self):
        return next(g for g in self.v.doc["garments"] if g["id"] == self.tee["id"])

    def test_flow_of_the_mockup(self):
        p = self.p
        p.refresh()
        self.assertFalse(p.b_sheet.isEnabled())                       # sin colecciones
        c = p.new_collection("Equipaciones 27")
        self.assertTrue(p.collection_op("season", "PV27"))
        self.assertTrue(p.collection_op("category", "Equipación deportiva"))
        self.assertIn("PV27 · Equipación deportiva · 0 prendas", p.lst.item(0).text())
        self.assertEqual(p.add_all_colorways(), 2)                     # la abierta: sus dos combinaciones
        self.assertTrue(p.add_item(self.hood["id"], None))
        self.assertFalse(p.add_item(self.hood["id"], None))            # ya está
        self.assertEqual(len(p.cards), 3)
        # tabla: solo lo que cambia + «Igual en todas»
        heads = [p.table.horizontalHeaderItem(j).text() for j in range(p.table.columnCount())]
        self.assertIn("Modelo", heads)
        self.assertIn("Colores", heads)
        self.assertNotIn("Lavado", heads)
        self.assertIn("Lavado", p.same.text())
        self.assertTrue(p.table.horizontalHeaderItem(heads.index("Modelo")).font().bold())
        p.set_mode("all")
        self.assertEqual(p.table.columnCount(), 1 + len(FC.COLUMNS))
        # ordenar arrastrando y quitar con ×
        ids = [it["id"] for it in FC.find(self.v.doc, c["id"])["items"]]
        p.move_to(ids[2], ids[0])
        self.assertEqual(FC.find(self.v.doc, c["id"])["items"][0]["id"], ids[2])
        p.cards[ids[1]].x.click()
        self.assertEqual(len(FC.find(self.v.doc, c["id"])["items"]), 2)
        # cada paso se deshace
        self.v.undo()
        self.assertEqual(len(FC.find(self.v.doc, c["id"])["items"]), 3)
        # doble clic: abre la prenda con esa combinación
        local = next(it for it in FC.find(self.v.doc, c["id"])["items"]
                     if it.get("colorway") == self.tee_()["colorways"][0]["id"])
        p.open_item(local["id"])
        self.assertEqual(self.v.doc["active"], self.tee["id"])
        self.assertEqual(self.tee_()["material"]["color"], "#B71F2A")
        # hoja PNG
        out = p.export_sheet(os.path.join(self.tmp.name, "hoja.png"))
        self.assertTrue(os.path.isfile(out))
        # duplicar y borrar
        self.assertTrue(p.collection_op("dup"))
        self.assertEqual(len(FC.collections(self.v.doc)), 2)
        p._ask = lambda *_: True
        self.assertTrue(p.collection_op("del"))
        self.assertEqual(len(FC.collections(self.v.doc)), 1)

    def test_action_and_refresh_after_deleting_a_garment(self):
        self.assertEqual(AB.missing("fashion"), [])
        with mock.patch.object(FCU, "show", wraps=FCU.show) as sh:
            self.assertTrue(AB.run("fashion.window.collections"))
            sh.assert_called_once()
        p = self.p
        self.assertTrue(p.isVisible())
        c = p.new_collection("C")
        p.add_item(self.hood["id"], None)
        self.v.doc["garments"] = [g for g in self.v.doc["garments"] if g["id"] != self.hood["id"]]
        p.refresh()                                                   # lo borrado sale solo
        self.assertEqual(FC.find(self.v.doc, c["id"])["items"], [])
        FCU.show(self.v, False)
        self.assertFalse(p.isVisible())

    def test_without_garments_there_is_no_blank_table(self):
        p = self.p
        p.refresh()
        self.assertTrue(p.table.isHidden() and p.thumbs.isHidden() and not p.empty.isHidden())
        c = FC.new_collection(self.v.doc, "Verano")
        p.cid = c["id"]
        p.refresh()
        self.assertTrue(p.table.isHidden() and not p.empty.isHidden() and p.b_add.isEnabled())
        FC.add_item(self.v.doc, c["id"], self.tee["id"])
        p.refresh()
        self.assertFalse(p.table.isHidden() or p.thumbs.isHidden())
        self.assertTrue(p.empty.isHidden())

    def test_layout_hook_is_used_when_it_exists(self):
        import fashion_layout as FL
        calls = []
        with mock.patch.object(FL, "show_collections", create=True, new=lambda v, on: calls.append(on)):
            self.assertTrue(FCU.show(self.v, True))
        self.assertEqual(calls, [True])


if __name__ == "__main__":
    unittest.main()
