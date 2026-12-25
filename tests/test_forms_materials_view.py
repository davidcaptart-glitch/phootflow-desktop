"""La ventana de materiales de FORMS y ponerlos en la pieza, la soldada y el ensamblaje (con el motor y OpenGL; si no, se salta)."""
import unittest

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

import forms_materials_ui as MU
from forms import doc as D
from forms import weld as W
from render3d import materials as MT
from tests import test_forms_weld_view as TW
from tests.test_forms_weld import table


class Materiales(TW.Ventana):
    """Hereda solo la ventana: las pruebas de la soldada son suyas."""

    def answer(self, lib_id, whole=None, seen=None):
        """La ventana de materiales, contestada."""
        real = MU.MaterialsDialog

        class Quick(real):
            def exec(s):
                s.pick(s.lib.get(lib_id))
                if whole is not None:
                    s.put_to(whole)
                (seen if seen is not None else []).append((s.ok.text(), hasattr(s, "to")))
                s.accept()
                return QDialog.Accepted
        MU.MaterialsDialog = Quick
        self.addCleanup(setattr, MU, "MaterialsDialog", real)

    def bodies(self):
        return D.first(self.w.s.doc)

    def test_the_window(self):
        d = MU.MaterialsDialog(self.w, self.cfg, "Acero S235")
        self.addCleanup(d.close)
        self.assertEqual((d.m["id"], d.group), ("pf.s235", "Metal"))
        d.find.setText("roble")
        self.assertEqual((d.cards and list(d.cards), d.groups["Madera"][1].text()), ({}, "1"))
        d.show_group("")
        self.assertEqual(list(d.cards), ["pf.oak"])
        d.cards["pf.oak"].star.click()
        d.have.click()
        self.assertEqual(MT.Library(self.cfg).marks(), {"fav": ["pf.oak"], "shop": ["pf.oak"]})
        d.find.clear()
        d.pick(d.lib.get("pf.pineboard"))
        self.assertFalse(d.b_write.isHidden())                            # sin densidad: se puede escribir
        own = MU.OwnDialog(d, d.lib, d.m)
        own.density.setText("mucha")
        own.accept()
        self.assertFalse(own.bad.isHidden())
        own.density.setText("520")
        own.accept()
        self.assertEqual(MT.Library(self.cfg).get(own.made)["density"]["value"], 520)
        d.show()                                                          # cerrada, la flecha se la queda un atajo de la ventana de detrás
        QTest.qWait(50)
        d.find.setFocus()
        d.show_group("Madera")
        first = d.m["id"]
        QTest.keyClick(d.find, Qt.Key_Down)
        self.assertNotEqual(d.m["id"], first)

    def test_a_welded_part(self):
        doc, w, m = table()
        self.w._set_doc(doc, False)
        self.calm()
        seen = []
        self.answer("pf.alu", seen=seen)
        n = len(self.w.s._undo)
        self.w.set_tool("material")
        self.calm()
        part = self.bodies()
        self.assertEqual((seen, len(self.w.s._undo) - n, self.w.tool), ([("Poner a toda la pieza", False)], 1, "select"))
        self.assertEqual({x["material"] for k in ("members", "plates") for x in part["weld"][k]}, {"Aluminio"})
        light = self.k.cut["kg"]
        one = next(b["id"] for b in self.w.s.shown["bodies"])
        self.w.chosen_bodies = lambda: [one]
        self.answer("pf.pineboard", seen=seen)
        self.w.pick_material()
        self.calm()
        self.assertEqual((seen[-1], self.k.cut["partial"], self.w.material_names([one])), (("Poner a lo elegido", True), True, ["Tablero de pino"]))
        self.assertLess(self.k.cut["kg"], light)
        self.assertIn("parcial", self.k.weighs())
        self.w.show_materials(True)
        self.assertEqual(set(self.w._skins()), {b["id"] for b in self.w.s.shown["bodies"]})
        self.w.undo()
        self.calm()
        self.assertAlmostEqual(self.k.cut["kg"], light)

    def test_the_bar_fits(self):
        ui = self.w.ui
        for width in (1700, 1330, 1000, 820):
            self.w.resize(width, 700)
            TW.wait(80)
            for b in (*ui.view_btn.values(), ui.st_seg, ui.st_btn, ui.th_btn, ui.mat_btn, ui.magnet):
                if b.isVisible():
                    self.assertGreaterEqual(b.width(), b.sizeHint().width(), (width, b.objectName()))
            self.assertTrue(ui.mat_btn.isVisible() and ui.magnet.isVisible())


for k in [k for k in dir(TW.Ventana) if k.startswith("test_")]:
    setattr(Materiales, k, None)
del k


if __name__ == "__main__":
    unittest.main()
