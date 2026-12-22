"""Cartelería y rotulación en FLOW: los grupos a la vista al crear (production.SIGN_GROUPS) sin duplicar el
catálogo, la medida orientativa que se ajusta y la de norma que no."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import production as PR  # noqa: E402


class GroupsTest(unittest.TestCase):
    def test_groups_point_to_catalog_without_duplicates(self):
        names = [it[0] for items in PR.CATEGORIES.values() for it in items]
        self.assertEqual(len(names), len(set(names)))
        for grp, items in PR.SIGN_GROUPS.items():
            for n in items:
                self.assertIn(n, names, n)
        for n in PR.ORIENTATIVE:
            self.assertIn(n, names)
        for name in ("Póster A3", "Póster 50×70", "Póster 70×100", "Póster A0"):
            self.assertNotIn(name, PR.ORIENTATIVE)

    def test_sign_products(self):
        rows = {r["name"]: r for r in PR.sign_products("Rotulación y gran formato")}
        self.assertEqual(rows["Valla 8×3 m"]["scale"], 10.0)
        self.assertTrue(rows["Lona PVC 300×100"]["orientative"])
        posters = {r["name"]: r for r in PR.sign_products("Cartelería")}
        self.assertEqual((posters["Póster A2"]["w_mm"], posters["Póster A2"]["h_mm"]), (420.0, 594.0))
        self.assertEqual(posters["Póster A2"]["scale"], 1.0)
        self.assertEqual(posters["Mupi 118,5×175"]["category"], "Gran formato")

    def test_custom_size_keeps_nominal(self):
        d = PR.new_print_document("Mupi 118,5×175", w_mm=1200, h_mm=1760)
        sp = PR.spec(d)
        self.assertEqual(sp["nominal_mm"], [1185, 1750])
        self.assertIn("soporte", sp["orientative"])
        d2 = PR.new_print_document("Mupi 118,5×175")
        self.assertNotIn("nominal_mm", PR.spec(d2))
        self.assertGreater(d["w"], d2["w"])


class FlowDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_group_dialog_creates_custom_size(self):
        import flow
        cfg = tempfile.mkdtemp()
        v = flow.FlowView(cfg)
        from PySide6.QtWidgets import QComboBox, QDoubleSpinBox

        def accept(dlg):
            combos = dlg.findChildren(QComboBox)
            self.assertEqual(combos[0].currentText(), "Rotulación y gran formato")
            combos[1].setCurrentText("Lona PVC 300×100")
            w, h = dlg.findChildren(QDoubleSpinBox)[:2]
            self.assertTrue(w.isEnabled())
            w.setValue(4000)
            h.setValue(1000)
            return True
        v.new_print_document("Rotulación y gran formato", accept=accept)
        sp = PR.spec(v.doc)
        self.assertEqual(sp["product"], "Lona PVC 300×100")
        self.assertEqual(sp["nominal_mm"], [3000, 1000])

        def accept_iso(dlg):
            combos = dlg.findChildren(QComboBox)
            combos[1].setCurrentText("Póster A2")
            self.assertFalse(dlg.findChildren(QDoubleSpinBox)[0].isEnabled())
            return True
        v.new_print_document("Cartelería", accept=accept_iso)
        self.assertEqual(PR.spec(v.doc)["product"], "Póster A2")
        self.assertNotIn("nominal_mm", PR.spec(v.doc))


class PanelPlanTest(unittest.TestCase):
    ST = {"roll_mm": 1600, "overlap_mm": 30, "excess_mm": 0, "overlap_print": "both", "direction": "auto"}

    def test_no_roll_no_split(self):
        plan = PR.panel_plan(8000, 3000, {})
        self.assertFalse(plan["ok"])
        self.assertIn("taller", plan["reason"])

    def test_equal_panels_cover_everything(self):
        plan = PR.panel_plan(8000, 3000, self.ST, bleed_mm=10)
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["direction"], "h")          # 3020 de alto: 2 paños; 8020 de ancho: 6
        pn = plan["panels"]
        self.assertEqual(plan["count"], 2)
        for a in pn:
            self.assertLessEqual(a["h"], 1600 + 1e-6)
            self.assertAlmostEqual(a["w"], 8020)
        self.assertAlmostEqual(pn[0]["y"], -10)
        self.assertAlmostEqual(pn[-1]["y"] + pn[-1]["h"], 3010)
        self.assertAlmostEqual(pn[0]["y"] + pn[0]["h"] - pn[1]["y"], 30)   # solape
        self.assertEqual({round(a["h"], 6) for a in pn}, {round(pn[0]["h"], 6)})

    def test_direction_and_excess(self):
        st = dict(self.ST, direction="v", excess_mm=20)
        plan = PR.panel_plan(5000, 1000, st)
        n = plan["count"]
        self.assertEqual(n, 4)            # útil 1560: (5000 - 30) / 1530 → 4
        for a in plan["panels"]:
            self.assertLessEqual(a["w"], 1600 + 1e-6)
            self.assertAlmostEqual(a["h"], 1040)

    def test_overlap_on_one(self):
        plan = PR.panel_plan(3000, 1000, dict(self.ST, direction="v", overlap_print="one"))
        pn = plan["panels"]
        self.assertIsNotNone(pn[0]["blank"])
        self.assertIsNone(pn[-1]["blank"])
        a, b = pn[0]["blank"]
        self.assertAlmostEqual(b - a, 30)
        self.assertAlmostEqual(b, pn[0]["x"] + pn[0]["w"])

    def test_overlap_does_not_fit(self):
        plan = PR.panel_plan(3000, 1000, dict(self.ST, roll_mm=100, overlap_mm=60, excess_mm=30))
        self.assertFalse(plan["ok"])

    def test_settings_profile_then_doc(self):
        prof = PR.normalize_profile({"panels": {"roll_mm": 1370, "overlap_mm": 20}})
        d = PR.new_print_document("Valla 8×3 m")
        self.assertEqual(PR.panel_settings(prof, d)["roll_mm"], 1370)
        PR.spec(d)["panels"] = {"overlap_print": "one"}
        st = PR.panel_settings(prof, d)
        self.assertEqual((st["roll_mm"], st["overlap_print"]), (1370, "one"))
        self.assertIsNone(PR.generic_profile()["panels"]["roll_mm"])


class PanelPdfTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_pdf_one_page_per_panel_vector(self):
        import graphics_engine as G
        d = PR.new_print_document("Valla 8×3 m")
        d["pages"][0]["elements"].append(G.shape_el(d, "rect", x=10, y=10, w=d["w"] * 0.9, h=300, fill="#c03030"))
        prof = PR.generic_profile()
        st = {"roll_mm": 1600, "overlap_mm": 30, "overlap_print": "one", "direction": "v"}
        path = os.path.join(tempfile.mkdtemp(), "p.pdf")
        r = PR.export_panels_pdf(d, 0, path, G.ImageCache(), prof, st)
        self.assertTrue(r["ok"], r.get("errors"))
        self.assertEqual(r["pages"], r["plan"]["count"])
        self.assertGreater(r["plan"]["count"], 1)
        with open(path, "rb") as f:
            data = f.read()
        self.assertNotIn(b"/Subtype /Image", data)     # el rectángulo sigue en vector
        self.assertTrue(all(r["trim_pt"]))
        self.assertTrue(r["ok"], r["errors"])

    def test_flow_export_dialog(self):
        import flow
        import flow_panels_ui as FPU
        from PySide6.QtWidgets import QDoubleSpinBox, QFormLayout, QWidget
        v = flow.FlowView(tempfile.mkdtemp())
        v.new_print_document("Rotulación y gran formato",
                             accept=lambda dlg: (dlg.findChildren(type(dlg.findChildren(QDoubleSpinBox)[0]))
                                                 and True))
        self.assertEqual(PR.spec(v.doc)["product"], "Lona PVC 300×100")

        def accept(dlg):
            roll, ov = dlg.findChildren(QDoubleSpinBox)[:2]
            roll.setValue(800)
            ov.setValue(25)
            self.assertIn("2 paños", dlg.findChildren(flow.QLabel)[-1].text())
            return True
        path = os.path.join(tempfile.mkdtemp(), "lona.pdf")
        reps = FPU.export(v, [0], PR.generic_profile(), path, accept=accept)
        self.assertEqual(reps[0]["plan"]["count"], 2)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(PR.spec(v.doc)["panels"]["overlap_mm"], 25)
        v.undo()
        self.assertNotIn("panels", PR.spec(v.doc))
        # el perfil del taller guarda sus ajustes
        holder = QWidget()
        holder.form = QFormLayout(holder)
        FPU.add_profile_rows(holder)
        FPU.load_profile(holder, {"panels": {"roll_mm": 1370, "overlap_print": "one"}})
        p = {}
        FPU.store_profile(holder, p)
        self.assertEqual((p["panels"]["roll_mm"], p["panels"]["overlap_print"]), (1370, "one"))

    def test_no_roll_writes_nothing(self):
        d = PR.new_print_document("Valla 8×3 m")
        path = os.path.join(tempfile.mkdtemp(), "p.pdf")
        r = PR.export_panels_pdf(d, 0, path, None, PR.generic_profile())
        self.assertFalse(r["ok"])
        self.assertFalse(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
