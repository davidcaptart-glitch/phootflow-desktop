"""Flow: los motores sin ventana enganchados en la pestaña Elementos (flow_extras), con la distribución FlowMezcla."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

os.environ["APPDATA"] = tempfile.mkdtemp()   # la vista no toca los documentos de verdad

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


class TestFlowEnginesUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])
        import flow
        import flow_extras as FX
        import flow_layout as FLL
        cls.FX, cls.FLL = FX, FLL
        cls.v = flow.FlowView(tempfile.mkdtemp())
        FLL.install(cls.v)
        cls.v.resize(1440, 860)

    def setUp(self):
        import flow_model as FM
        import flow_store as FS
        self.FM = FM
        doc = FM.new_document("Revista", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=4)
        self.v.load_doc(doc, FS.doc_path(self.v.cfg_dir, doc["id"]))

    def _photo(self, w, h):
        import flow_assets as FA
        p = os.path.join(tempfile.mkdtemp(), f"foto_{w}x{h}.jpg")
        cv2.imwrite(p, np.full((h, w, 3), 120, np.uint8))
        self.v.place_asset(self.v.lib.add(FA.asset_record(p)))

    def test_sections_in_elements(self):
        titles = [t for t, _ in self.v.fl_sections]
        for t in self.FX.GROUPS:
            self.assertIn(t, titles)

    def test_toc(self):
        v, doc = self.v, self.v.doc
        self.assertIsNone(self.FX.toc_dialog(v, ask=False))       # sin secciones no hay entradas
        for k, name in ((1, "Ceremonia"), (2, "Banquete"), (3, "Fiesta")):
            doc["pages"][k]["section"] = name
        v.set_page(0)
        r = self.FX.toc_dialog(v, levels=("section",), title="Índice", ask=False)
        self.assertEqual(r["entries"], 3)
        import flow_toc as FTOC
        self.assertEqual([e["text"] for e in FTOC.entries(doc, ("section",))], ["Ceremonia", "Banquete", "Fiesta"])
        self.assertTrue(any(e.get("toc") for e in doc["pages"][0]["elements"]))
        self.assertEqual(v.fx_toc_lbl.text(), "Índice al día.")
        self.FM.move_page(doc, 3, 1)
        v.commit("Mover página")
        self.assertIn("no está al día", v.fx_toc_lbl.text())
        self.FX.update_toc(v, ask=False)
        self.assertEqual(v.fx_toc_lbl.text(), "Índice al día.")
        v.undo()
        self.assertIn("no está al día", v.fx_toc_lbl.text())

    def test_table(self):
        import flow_table as FTB
        v = self.v
        t = self.FX.table_dialog(v, rows=3, cols=2)
        tid = t["id"]
        self.assertEqual(self.FX.selected_table(v), tid)
        self.FX.set_table(v, tid, [["Hora", "Qué", "Dónde"], ["12:00", "Ceremonia", "Iglesia"]], header=True)
        self.assertEqual(FTB.to_rows(v.doc, tid)[1], ["12:00", "Ceremonia", "Iglesia"])
        self.assertEqual(len(FTB.tables(v.doc)[tid]["widths"]), 3)
        cells = [e for e in FTB.elements(v.doc, tid) if e.get("type") == "text"]
        self.assertEqual(len(cells), 6)
        # escribir en una celda del lienzo pasa a la tabla al guardar el paso
        cell = next(e for e in cells if e["cell"] == [1, 1])
        cell["text"] = "Misa"
        v.commit("Editar texto")
        self.assertEqual(FTB.to_rows(v.doc, tid)[1][1], "Misa")
        # borrar todos sus elementos olvida la tabla; deshacer la devuelve
        pg = v.doc["pages"][v.page]
        pg["elements"] = [e for e in pg["elements"] if e.get("table") != tid]
        v.commit("Borrar")
        self.assertNotIn(tid, FTB.tables(v.doc))
        v.undo()
        self.assertIn(tid, FTB.tables(v.doc))

    def test_table_from_sheet(self):
        import flow_table as FTB
        p = os.path.join(tempfile.mkdtemp(), "menu.csv")
        with open(p, "w", encoding="utf-8") as f:
            f.write("Plato,Precio\nSopa,5\nPescado,12\n")
        t = self.FX.table_dialog(self.v, path=p)
        self.assertEqual(FTB.to_rows(self.v.doc, t["id"]), [["Plato", "Precio"], ["Sopa", "5"], ["Pescado", "12"]])

    def test_suggestions(self):
        v = self.v
        v.set_page(1)
        self.assertEqual(self.FX.suggestions(v), [])
        self._photo(600, 400)
        self._photo(400, 600)
        out = self.FX.suggestions(v)
        self.assertTrue(out)
        before = len(v.hist._undo) if hasattr(v.hist, "_undo") else None
        n = self.FX.apply_suggestion(v, out[0])
        self.assertEqual(n, 2)
        self.assertTrue(v.hist.can_undo())
        if before is not None:
            self.assertGreater(len(v.hist._undo), before)
        icon = self.FX._preview(v, v.page, out[0])
        self.assertFalse(icon.isNull())


if __name__ == "__main__":
    unittest.main()
