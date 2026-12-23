"""«Peso y centro» en la ventana: pieza, soldada y ensamblaje, con el motor y OpenGL (si no, se salta)."""
import os
import unittest

from PySide6.QtCore import QPoint
from PySide6.QtGui import QPainter
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QWidget

import forms_materials_ui as MU
from forms import doc as D
from forms import mass as MA
from tests import test_forms_assembly_view as TA
from tests import test_forms_weld_view as TW
from tests.test_forms_combine import box
from tests.test_forms_weld import table


def choose(test, lib_id):
    """La ventana de materiales contesta con ese."""
    real = MU.MaterialsDialog

    class Quick(real):
        def exec(s):
            s.pick(s.lib.get(lib_id))
            s.accept()
            return QDialog.Accepted
    MU.MaterialsDialog = Quick
    test.addCleanup(setattr, MU, "MaterialsDialog", real)


def shoot(w, name):
    if os.environ.get("PF_CAPTURAS"):
        TW.wait(500)
        pm, p = w.grab(), QPainter()                           # sin mirar a la pantalla: puede estar apagada
        p.begin(pm)
        for v in (x for x in w.findChildren(QOpenGLWidget) if x.isVisible()):
            p.drawImage(v.mapTo(w, QPoint()), v.grabFramebuffer())      # lo que se pinta encima de la escena no sale en `grab`
            for c in (c for c in v.children() if isinstance(c, QWidget) and c.isVisible()):
                p.drawPixmap(c.mapTo(w, QPoint()), c.grab())
        p.end()
        pm.save(os.path.join(os.environ["PF_CAPTURAS"], name + ".png"))


class Pieza(TW.Ventana):
    def read(self):
        return " | ".join(x.text() for x in self.w.ui.right.findChildren(QLabel) if x.isVisibleTo(self.w))

    def push(self, text):
        next(b for b in self.w.ui.right.findChildren(QPushButton) if b.text() == text and b.isVisibleTo(self.w)).click()
        self.calm()

    def test_a_plain_part(self):
        d = D.new_form("Taco")
        box(D.first(d), 10, 20, 100, 50, 20)
        self.w._set_doc(d, False)
        self.w.started = True
        self.calm()
        self.w.set_tool("mass")
        self.calm()
        self.assertIn("Sin peso", self.read())                            # nunca se supone
        self.assertIsNone(self.v.balance)
        choose(self, "pf.s235")
        self.push("Poner material…")
        self.assertEqual(self.w.ui.mass_big.text(), "0,785 kg")
        self.assertEqual([round(x, 6) for x in self.v.balance["at"]], [60, 45, 10])
        self.assertTrue(self.w.ui.tree.isHidden())
        shoot(self.w, "pe_pieza")
        self.w.ui.mass_copy.click()
        self.assertIn("Peso\t0,785 kg", QApplication.clipboard().text())
        self.push("Escribir el peso a mano…")
        f = self.w.ui.mass_hand
        f["kg"].setText("nada")
        self.push("Guardar el peso")
        self.assertIsNone(MA.hand(self.w.part))
        self.w.ui.mass_hand["kg"].setText("0,9")
        self.w.ui.mass_hand["source"].setText("Báscula")
        self.push("Guardar el peso")
        self.assertEqual((MA.hand(self.w.part), self.w.part["weight"]["source"], self.w.ui.mass_big.text()), ((0.9, None), "Báscula", "0,9 kg"))
        self.assertIsNone(self.v.balance)                                 # sin centro no se pinta ninguno
        self.w.undo()
        self.calm()
        self.assertEqual(self.w.ui.mass_big.text(), "0,785 kg")
        self.w.set_tool("select")
        self.calm()
        self.assertEqual((self.v.balance, self.w.ui.tree.isHidden()), (None, False))

    def test_a_welded_part(self):
        doc, w, m = table()
        self.w._set_doc(doc, False)
        self.calm()
        self.w.set_tool("mass")
        self.calm()
        whole = self.w.s.shown["bodies"]
        kg = sum(b["volume"] for b in whole) * 7850e-9
        self.assertAlmostEqual(self.k.cut["kg"], kg, 6)                   # la lista pesa lo mismo que el sólido acabado
        self.assertTrue(self.k.table.isHidden())
        one = next(b for b in whole if b["id"] == m["long"])
        faces = [(self.v.shown.oid, 0, i) for i, f in enumerate(self.v.shown.faces) if f["body"] == one["id"]]
        self.v.select([], faces)
        self.v.chosen.emit()
        self.calm()
        self.w.ui.mass_seg[True].click()
        self.calm()
        self.assertAlmostEqual(MU_kg(self.w.ui.mass_big.text()), one["volume"] * 7850e-9, 1)
        self.assertIn("Solo lo elegido: 1 trozo", self.read())
        shoot(self.w, "pe_elegido")


def MU_kg(t):
    return float(t.replace(" kg", "").replace(",", "."))


class Conjunto(TA.Base):
    def test_partial_material_and_by_hand(self):
        c = self.add(self.box, self.lid, self.lid)
        self.a.set_tool("mass")
        self.idle()
        ui = self.a.ui
        self.assertEqual((self.a.tab, ui.mass_big.text(), ui.t_total.text()), ("materiales", "Sin peso", "Sin peso: faltan los materiales"))
        choose(self, "pf.s235")
        ui._cell(0, 2)                                                    # «Falta · Poner…» en la fila de la caja
        self.idle()
        p = self.a.doc["parts"][0]
        self.assertEqual((p["material"], p["own_material"], ui.mass_big.text()), ("Acero S235", True, "0,377 kg"))
        self.assertIn("Parcial", self.texts())
        self.assertIn("Faltan por sumar 2 piezas de 3", self.texts())
        self.assertEqual(ui.t_total.text(), "Total parcial · 0,377 kg")
        self.assertTrue(self.v_mark()["soft"])
        shoot(self.w, "pe_conjunto_parcial")
        self.press("Escribir el peso")
        self.assertEqual({x["part"] for x in self.a.doc["copies"] if x["id"] in self.a.sel}, {self.a.doc["parts"][1]["id"]})
        ui.mass_hand["kg"].setText("0,5")
        ui.mass_hand["source"].setText("Etiqueta")
        self.press("Guardar el peso")
        self.assertEqual((ui.mass_big.text(), ui.t_total.text()), ("1,38 kg", "Total · 1,38 kg"))
        self.assertIn("no se sabe dónde tiene el centro", self.texts())
        self.assertEqual([round(x, 3) for x in self.v_mark()["at"]], [30, 20, 10])      # solo el de la caja
        self.assertEqual([ui.rows.item(1, k).text() for k in range(6)], ["Tapa", "2", "—", "A mano", "0,5 kg", "1 kg"])
        shoot(self.w, "pe_conjunto")
        self.a.select([c[1]])
        ui.mass_seg[True].click()
        self.idle()
        self.assertEqual(ui.mass_big.text(), "0,5 kg")
        self.a.undo()
        self.idle()
        self.assertIsNone(MA.hand(self.a.doc["parts"][1]))
        self.a.set_tool("list")
        self.idle()
        self.assertEqual((ui.rows.columnCount(), ui.rows.item(0, 5).text(), self.a.v.balance), (7, "0,377 kg", None))
        self.a.show_materials(True)
        self.idle()

    def v_mark(self):
        return self.a.v.balance


for base, new in ((TW.Ventana, Pieza), (TA.Base, Conjunto)):
    for k in [k for k in dir(base) if k.startswith("test_")]:
        setattr(new, k, None)
del base, new


if __name__ == "__main__":
    unittest.main()
