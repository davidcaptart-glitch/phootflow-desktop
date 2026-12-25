"""Álbumes de laboratorio y presupuesto (FLW-13). Todos los datos son de prueba: PhootFlow no trae ninguno."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

APP = QApplication.instance() or QApplication([])

import flow_albums as FAL  # noqa: E402
import production as PR  # noqa: E402


def _profile():
    p = PR.normalize_profile({"id": "lab1", "name": "Laboratorio de prueba", "bleed_mm": 5, "safe_mm": 10})
    FAL.set_album(p, {"id": "a30", "name": "30×30 tapa dura", "w_mm": 300, "h_mm": 300, "min_pages": 20,
                      "max_pages": 100, "step": 2, "leaf_mm": 0.8,
                      "price": {"base": 90, "base_pages": 20, "per_step": 4}})
    FAL.set_album(p, {"id": "a20", "name": "Sin precios", "w_mm": 200, "h_mm": 200, "step": 4})
    p["album_extras"] = [{"id": "caja", "name": "Caja", "price": 25, "per": "album"},
                         {"id": "env", "name": "Preparación", "price": 10, "per": "order"},
                         {"id": "lam", "name": "Laminado", "price": None, "per": "page"}]
    p["quote"] = {"currency": "€", "tax_pct": 21, "tax_name": "IVA", "breaks": [[10, 5], [25, 10]], "shipping": 8}
    return p


class EngineTest(unittest.TestCase):
    def test_no_data_included(self):
        self.assertEqual(FAL.albums(PR.generic_profile()), [])
        self.assertEqual(FAL.extras(PR.generic_profile()), [])

    def test_quote_math(self):
        p = _profile()
        q = FAL.quote(p, "a30", 40, 1, ["caja"])
        # 90 + (20 páginas más = 10 × 4) + caja 25 = 155; + envío 8 = 163; IVA 21 % = 34,23
        self.assertTrue(q["ok"])
        self.assertEqual(q["subtotal"], 155.0)
        self.assertEqual(q["tax"], 34.23)
        self.assertEqual(q["total"], 197.23)
        self.assertIn("Total: 197,23 €", q["text"])

    def test_breaks_order_extras_and_rounding_pages(self):
        p = _profile()
        q = FAL.quote(p, "a30", 31, 10, ["caja", "env"])
        self.assertEqual(q["pages_billed"], 32)                   # de 2 en 2
        self.assertTrue(any("32" in w for w in q["warnings"]))
        unit = 90 + 6 * 4
        self.assertEqual(q["subtotal"], unit * 10 + 25 * 10 + 10)
        self.assertEqual(q["discount_pct"], 5)
        q = FAL.quote(p, "a30", 10, 30)
        self.assertEqual(q["pages_billed"], 20)                   # el mínimo
        self.assertEqual(q["discount_pct"], 10)

    def test_missing_prices_give_no_total(self):
        p = _profile()
        q = FAL.quote(p, "a20", 24, 2)
        self.assertFalse(q["ok"])
        self.assertIsNone(q["total"])
        self.assertIn("Sin total", q["text"])
        q = FAL.quote(p, "a30", 40, 1, ["lam"])
        self.assertFalse(q["ok"])
        self.assertTrue(any("Laminado" in m for m in q["missing"]))

    def test_page_issues(self):
        a = FAL.album(_profile(), "a30")
        self.assertEqual(FAL.page_issues(a, 40), [])
        self.assertEqual(len(FAL.page_issues(a, 10)), 1)
        self.assertEqual(len(FAL.page_issues(a, 101)), 2)         # más del máximo y sin múltiplo

    def test_new_document_and_issues(self):
        p = _profile()
        doc = FAL.new_album_document(p, "a30", 25)
        self.assertEqual(len(doc["pages"]), 26)
        self.assertEqual(tuple(round(v, 2) for v in PR.trim_mm(doc, 0)), (300.0, 300.0))
        self.assertTrue(doc["layout"]["spreads"])
        self.assertEqual(PR.spec(doc)["profile"], "lab1")
        self.assertEqual(PR.spec(doc)["album"], "a30")
        self.assertAlmostEqual(PR.px_to_mm(doc, doc["layout"]["bleed"]), 5.0, places=1)
        self.assertEqual(FAL.doc_issues(doc, FAL.album(p, "a30")), [])
        self.assertTrue(FAL.doc_issues(doc, FAL.album(p, "a20")))   # otra medida
        lay = PR.cover_layout(FAL.album_profile(p, "a30"), 300, 300, 26)
        self.assertAlmostEqual(lay["spine"], 13 * 0.8)
        with self.assertRaises(ValueError):
            FAL.new_album_document(PR.normalize_profile({"albums": [{"id": "x", "name": "x"}]}), "x")

    def test_profile_round_trip_on_disk(self):
        tmp = tempfile.mkdtemp()
        try:
            store = PR.Profiles(tmp)
            saved = store.save(_profile())
            back = store.load(saved["id"])
            self.assertEqual([a["name"] for a in FAL.albums(back)], ["30×30 tapa dura", "Sin precios"])
            self.assertEqual(FAL.quote_settings(back)["breaks"], [[10, 5.0], [25, 10.0]])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import flow
        cls.tmp = tempfile.mkdtemp()
        cls.v = flow.FlowView(cls.tmp)
        cls.v.profiles.save(_profile())

    @classmethod
    def tearDownClass(cls):
        cls.v.deleteLater()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_profile_dialog_keeps_albums(self):
        import flow
        import flow_albums_ui as FAU
        d = flow.ProfilesDialog(self.v)
        row = next(i for i, p in enumerate(d.items) if p["id"] == "lab1")
        d.lst.setCurrentRow(row)
        self.assertEqual(d.alb_list.count(), 2)
        self.assertEqual(d.alb_extras.rowCount(), 3)
        d.q_breaks.setText("5:2; 50:15")
        p = d._collect()
        self.assertEqual(len(FAL.albums(p)), 2)
        self.assertEqual(FAL.quote_settings(p)["breaks"], [[5, 2.0], [50, 15.0]])
        self.assertIsNone(next(e for e in FAL.extras(p) if e["name"] == "Laminado")["price"])
        self.assertEqual(FAU.parse_breaks("10:5%; nada; 3:1"), [[3, 1.0], [10, 5.0]])
        ad = FAU.AlbumDialog(FAL.album(p, "a30"))
        self.assertEqual(ad.value()["price"]["base"], 90.0)
        self.assertIsNone(FAU.AlbumDialog({"name": "x"}).value()["price"]["base"])
        d.deleteLater()

    def test_new_album_and_quote(self):
        import flow_albums_ui as FAU
        doc = FAU.new_album(self.v, accept=lambda dlg: True)
        self.assertIs(self.v.doc, doc)
        self.assertEqual(PR.spec(doc)["album"], "a30")
        d = FAU.QuoteDialog(self.v)
        self.assertIn("30×30", d.alb.currentText())
        d.qty.setValue(2)
        self.assertTrue(d.result["ok"])
        self.assertEqual(d.result["qty"], 2)
        self.assertIn("Total", d.out.toPlainText())
        d.checks[0].setChecked(True)                        # caja
        self.assertTrue(any("Caja" in l["text"] for l in d.result["lines"]))
        d.deleteLater()

    def test_actions_bound(self):
        import flow_actions
        h = flow_actions.handlers(self.v)
        self.assertIn("flow.file.new_album", h)
        self.assertIn("flow.file.quote", h)


if __name__ == "__main__":
    unittest.main()
