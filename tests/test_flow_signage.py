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


if __name__ == "__main__":
    unittest.main()
