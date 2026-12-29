"""Copiar un croquis a otra cara, enlazarlo y cambiarlo de sitio, con la ventana real (`forms_sketch_place`)."""
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

import forms_sketch_place as SPL
from forms import doc as D
from forms import sketch_place as SP
from tests._qt_env import mouse_move
from tests.test_forms_view import Ventana as Base


class Sitio(Base):
    def setUp(self):
        super().setUp()
        SPL.CLIP.clear()
        self.plate()
        self.src = next(f["id"] for f in self.w.part["features"] if f["type"] == "sketch")

    def sketches(self):
        return [f["id"] for f in self.w.part["features"] if f["type"] == "sketch"]

    def rows(self):
        out, todo = {}, [self.w.ui.tree.topLevelItem(i) for i in range(self.w.ui.tree.topLevelItemCount())]
        while todo:
            it = todo.pop()
            out[it.data(0, Qt.UserRole)] = it
            todo += [it.child(i) for i in range(it.childCount())]
        return out

    def put(self):
        self.w.ui.put_btn["ok"].click()
        self.idle()

    def test_copy_paste_on_a_face_loose(self):
        self.w.select(self.src)
        self.assertTrue(self.w.copy_sketch())
        self.assertTrue(self.w.paste_sketch())
        self.idle()
        self.assertEqual((self.w.tool, self.w.putting["frame"]), ("sketch", None))
        self.assertFalse(self.w.make_put())                       # sin decir dónde, no hace nada
        self.click((30, 20, 8))
        self.idle()
        k = self.w.putting
        self.assertEqual((k["place"]["x"], k["place"]["y"]), k["mid"])
        self.assertTrue(k["face"])
        n = len(self.w.s._undo)
        self.put()
        self.assertEqual((len(self.w.s._undo), self.w.tool), (n + 1, "select"))
        new = self.sketches()[-1]
        self.assertEqual((self.w.sel, SP.twins(self.w.part, new)), (new, []))
        self.assertAlmostEqual(self.w.s.result["frames"][new]["o"][2], 8.0)
        self.w.undo()
        self.idle()
        self.assertEqual(self.sketches(), [self.src])

    def test_linked_follows_and_can_be_released(self):
        self.w.place_sketch(self.src, "copy")
        self.idle()
        self.w.ui.plane_btn["pl_xz"].click()
        self.w.put_at(x=70, y=5)
        self.w.ui.card["Copia:linked"].click()
        self.assertTrue(self.w.putting["link"])
        self.put()
        new = self.sketches()[-1]
        self.assertEqual(SP.twins(self.w.part, self.src), [new])
        self.assertIn("enlazado", self.rows()[new].text(1))
        self.w.ui.fields["place:x"].setText("12")                 # colocado: se mueve sin tocar el dibujo
        self.w.ui.fields["place:x"].setModified(True)
        self.w.ui.fields["place:x"].editingFinished.emit()
        self.idle()
        self.assertEqual(D.get(self.w.part, new)["place"]["x"], 12)
        self.assertNotIn("place", D.get(self.w.part, self.src))
        d = D.get(self.w.part, new)["sketch"]["dims"][0]["id"]
        self.w.set_value(new, f"dim:{d}", 75)                     # en la copia: cambia también el que hace la pieza
        self.idle()
        self.assertNotAlmostEqual(self.vol, 60 * 40 * 8, delta=1)
        self.w.select(new)
        self.w.ui.sk_btn["free"].click()
        self.idle()
        self.assertEqual(SP.twins(self.w.part, self.src), [])
        self.assertNotIn("enlazado", self.rows()[self.src].text(1))

    def test_drag_turn_and_type(self):
        self.w.place_sketch(self.src, "copy")
        self.idle()
        self.click((30, 20, 8))
        self.idle()
        k = self.w.putting
        lift = lambda q: self.v._lift(k["frame"], [q])[0]  # noqa: E731
        a, b = self.at(lift(k["mid"])), self.at(lift((k["mid"][0] + 20, k["mid"][1] + 12)))
        mouse_move(self.v, a)
        QTest.mousePress(self.v, Qt.LeftButton, Qt.NoModifier, a)
        mouse_move(self.v, b, Qt.LeftButton)
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, b)
        self.assertAlmostEqual(k["place"]["x"], k["mid"][0] + 20, delta=1.01)
        self.assertAlmostEqual(k["place"]["y"], k["mid"][1] + 12, delta=1.01)
        self.assertEqual(k["place"]["x"], round(k["place"]["x"]))          # con el imán, milímetros enteros
        self.w.ui.put_btn["left"].click()
        self.assertEqual(k["place"]["a"], 90.0)
        e = self.w.ui.card["Centro X"]
        e.setText("ancho/2")
        e.setModified(True)
        e.editingFinished.emit()
        self.assertEqual(k["place"]["x"], "ancho/2")
        self.w.ui.put_btn["mid"].click()
        self.assertEqual(k["place"]["x"], k["mid"][0])
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.idle()
        self.assertEqual((self.w.tool, self.sketches()), ("select", [self.src]))

    def test_move_takes_what_comes_out_of_it(self):
        self.w.place_sketch(self.src, "move")
        self.idle()
        self.assertIsNotNone(self.w.putting["frame"])             # empieza donde está
        self.click((30, 20, 8))
        self.assertEqual(self.w.putting["plane"], "XY")           # su propia cara no vale
        self.w.ui.plane_btn["pl_xz"].click()
        QTest.keyClick(self.v, Qt.Key_Return)
        self.idle()
        lo, hi = self.w.s.shown["body"]["bbox"]
        self.assertAlmostEqual(hi[1] - lo[1], 8, places=4)
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)
        self.assertEqual(self.sketches(), [self.src])

    def test_the_same_sketch_again(self):
        """Ya lo usa una operación: elegido en el árbol, sirve para otra."""
        self.w.select(self.src)
        self.idle()
        self.w.set_tool("push")
        self.assertIsNotNone(self.v.region_at(*self.at((30, 20, 0)).toTuple()))
        self.w.select("")
        self.assertIsNone(self.v.region_at(*self.at((30, 20, 0)).toTuple()))

    def test_paste_in_another_piece_goes_in_numbers(self):
        self.w.copy_sketch(self.src)
        self.w._set_doc(D.new_form("Otra"), False)
        self.idle()
        self.assertTrue(self.w.paste_sketch())
        self.assertEqual(self.w.putting["src"], "")
        self.w.ui.plane_btn["pl_xy"].click()
        self.assertNotIn("Copia:linked", self.w.ui.card)
        self.put()
        dims = D.get(self.w.part, self.sketches()[0])["sketch"]["dims"]
        self.assertTrue(all(isinstance(d["value"], (int, float)) for d in dims if d.get("driving")))
        self.assertEqual(self.w.s.failed, [])


def load_tests(loader, _tests, _pattern):
    return loader.loadTestsFromNames(["test_" + n for n in ("copy_paste_on_a_face_loose", "linked_follows_and_can_be_released", "drag_turn_and_type", "move_takes_what_comes_out_of_it",
                                                            "the_same_sketch_again", "paste_in_another_piece_goes_in_numbers")], Sitio)


if __name__ == "__main__":
    unittest.main()
