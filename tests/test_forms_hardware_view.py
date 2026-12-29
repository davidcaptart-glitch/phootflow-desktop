"""Tornillería en la ventana: el inserto, la tuerca y el rodamiento en la tarjeta del agujero, y las piezas hechas en el ensamblaje."""
import unittest

import tests._qt_env  # noqa: F401
from forms import assembly as A
from tests import test_forms_assembly_view as AV


class Montaje(AV.Base):
    def test_pick_and_add(self):
        a = self.a
        a.add_form(self.box)
        self.idle()
        a.set_tool("add")
        ad = a.ui.adder
        ad.b_hard.click()
        self.assertTrue(ad.hard.isVisible() and not ad.list.isVisible() and ad.b_hard.isChecked() and not ad.b_forms.isChecked())
        ad.hard.long.setText("nada")
        self.assertFalse(ad.ok.isEnabled())
        ad.hard.long.setText("16")
        self.assertIn("Ø 7 × 4 mm", ad.hard.what.text())
        ad.ok.click()
        self.idle()
        self.assertTrue(ad.isHidden())
        self.assertEqual(a.doc["parts"][1]["name"], "Tornillo M4 × 16 ISO 4762")
        a.set_tool("add")
        self.assertTrue(ad.list.isVisible() and ad.hard.isHidden() and ad.b_forms.isChecked())      # vuelve por tus piezas
        self.assertIn("Tornillo M4 × 16 ISO 4762", [r["name"] for r in ad.rows])
        ad.b_hard.click()
        ad.hard.kind.setCurrentIndex(ad.hard.kind.findData("bearing"))
        self.assertFalse(ad.hard.long.isVisible())
        self.assertIn("22 por fuera", ad.hard.what.text())
        ad.ok.click()
        self.idle()
        self.assertEqual([p["name"] for p in a.doc["parts"]][2], "Rodamiento 608")
        self.assertEqual(a.sel, [a.doc["copies"][2]["id"]])
        a.undo()
        self.idle()
        self.assertEqual(len(a.doc["copies"]), 2)
        self.assertEqual(A.item(a.doc, "copies", a.doc["copies"][1]["id"]).get("fixed"), None)


if __name__ == "__main__":
    unittest.main()
