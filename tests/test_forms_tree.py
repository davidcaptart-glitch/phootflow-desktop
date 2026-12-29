"""El árbol: cada croquis dentro de lo suyo, el ojo en la fila, las copias juntas y las uniones dentro (`forms.tree`, `forms_panels`, `forms_assembly_panels`)."""
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

import forms_assembly_panels as FAP
import forms_panels as FP
from forms import doc as D
from forms import gestures as G
from forms import tree as TR
from tests.test_forms_assembly_view import Base as Ensamblaje
from tests.test_forms_view import Ventana as Pieza


class Cuentas(unittest.TestCase):
    def test_homes_follow_the_first_that_uses_it_and_its_group(self):
        part = {"features": [{"id": "s", "type": "sketch"}, {"id": "a", "type": "extrude", "sketch": "s"}, {"id": "b", "type": "extrude", "sketch": "s"},
                             {"id": "z", "type": "sketch"}]}
        self.assertEqual(TR.homes(part), {"s": "a"})
        self.assertEqual(TR.homes(part, [{"id": "g", "ops": ["s", "a"]}]), {"s": "a"})
        self.assertEqual(TR.homes(part, [{"id": "g", "ops": ["a", "b"]}]), {})      # el grupo no tiene el croquis: se queda a la vista

    def test_copies(self):
        d = {"copies": [{"id": "1", "part": "p"}, {"id": "2", "part": "q"}, {"id": "3", "part": "p"}]}
        self.assertEqual(TR.copies(d), [("p", ["1", "3"]), ("q", ["2"])])


class EnLaPieza(Pieza):
    def rows(self):
        root = self.w.ui.tree.topLevelItem(0)
        return [root.child(k) for k in range(root.childCount())]

    def test_sketch_inside_and_the_eye(self):
        w = self.w
        self.plate()
        top = next(f for f in self.v.shown.faces if "f2/end" in f["names"])
        w.change("x", lambda p: G.drill(p, top, (10, 10), 6))
        self.idle()
        t = w.ui.tree
        self.assertEqual([(it.data(0, Qt.UserRole), it.childCount()) for it in self.rows()], [("f2", 1), (w.part["features"][-1]["id"], 1)])
        self.assertEqual((self.rows()[0].child(0).data(0, Qt.UserRole), self.rows()[0].child(0).text(1)), ("f1", "60 × 40"))
        t.setCurrentItem(self.rows()[0].child(0))
        self.idle()
        self.assertEqual(w.sel, "f1")
        # el ojo apaga y enciende sin cambiar lo elegido
        hole = self.rows()[1]
        n, full = len(w.s._undo), self.vol
        r = t.visualItemRect(hole)
        at = QPoint(t.header().sectionViewportPosition(FP.EYE) + 10, r.center().y())
        QTest.mouseClick(t.viewport(), Qt.LeftButton, Qt.NoModifier, at)
        self.idle()
        QTest.qWait(50)
        self.idle()
        self.assertGreater(self.vol, full)
        self.assertEqual((w.sel, len(w.s._undo), self.rows()[1].text(1)), ("f1", n + 1, "apagada"))
        QTest.mouseClick(t.viewport(), Qt.LeftButton, Qt.NoModifier, at)
        QTest.qWait(50)
        self.idle()
        self.assertAlmostEqual(self.vol, full, places=3)
        # plegado se queda plegado, salvo que se elija el croquis
        w.select("")
        self.rows()[1].setExpanded(False)
        w.ui._fill_tree()
        self.assertEqual([it.isExpanded() for it in self.rows()], [True, False])
        w.select(D.get(w.part, self.rows()[1].data(0, Qt.UserRole))["sketch"])
        self.assertTrue(self.rows()[1].isExpanded())


class EnElEnsamblaje(Ensamblaje):
    def test_copies_together_and_joints_inside(self):
        a, t = self.a, self.a.ui.tree
        c1, c2, c3 = self.add(self.box, self.lid, self.lid)
        self.assertEqual([(t.topLevelItem(k).text(0), t.topLevelItem(k).text(1), t.topLevelItem(k).childCount()) for k in range(t.topLevelItemCount())],
                         [("Caja", "quieta", 0), ("Tapa", "2 copias", 2)])
        a.select([])
        t.topLevelItem(1).setSelected(True)
        QTest.qWait(50)
        self.idle()
        self.assertEqual(sorted(a.sel), sorted([c2, c3]))
        a.set_tab("unir")
        self.click(c1, (30, 20, 20))
        self.click(c2, (30, 20, 5))
        a.v.setFocus()
        QTest.keyClick(a.v, Qt.Key_Return)
        self.idle()
        jid = a.doc["joints"][0]["id"]
        a.set_tab("piezas")
        a.select([c1])
        up = t.topLevelItem(2)
        self.assertEqual((up.text(0), up.text(1), up.child(0).text(1), up.child(0).data(0, FAP.JOINT)), ("Uniones", "1", "0 mm", jid))
        t.clearSelection()
        t.topLevelItem(2).child(0).setSelected(True)
        QTest.qWait(50)
        self.idle()
        self.assertEqual((a.tab, a.joint, jid in a.ui.fields), ("unir", jid, True))      # su medida, debajo
        self.assertIsNotNone(a.v.grips)                        # y su asa, en el dibujo


for _c, _b in ((EnLaPieza, Pieza), (EnElEnsamblaje, Ensamblaje)):
    for _n in [n for n in dir(_b) if n.startswith("test_")]:    # las de siempre ya se pasan en su archivo
        setattr(_c, _n, None)
del Pieza, Ensamblaje, _b, _c

if __name__ == "__main__":
    unittest.main()
