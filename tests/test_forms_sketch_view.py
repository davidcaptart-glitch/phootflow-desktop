"""El croquis abierto en su sitio, con la ventana real: abrir, elegir, acotar, dibujar dentro, terminar y cancelar (`forms_sketch_card`)."""
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from forms import doc as D
from forms import gestures as G
from sketch2d import model as M
from tests.test_forms_view import Ventana as Base
from tests.test_forms_view import wait


class Croquis(Base):
    def setUp(self):
        super().setUp()
        self.plate()

    @property
    def sk(self):
        return D.get(self.w.part, self.fid)["sketch"]

    @property
    def fid(self):
        return next(f["id"] for f in self.w.part["features"] if f["type"] == "sketch")

    def lines(self):
        return [e["id"] for e in self.sk["entities"] if e["type"] == "line"]

    def open(self):
        self.assertTrue(self.w.open_sketch(self.fid))
        self.idle()

    def key(self, k, mod=Qt.NoModifier):
        QTest.keyClick(self.v, k, mod)

    def test_double_click_opens_it_and_esc_closes_it(self):
        n = len(self.w.s._undo)
        QTest.mouseDClick(self.v, Qt.LeftButton, Qt.NoModifier, self.at((30, 20, 8)))
        self.idle()
        self.assertEqual(self.w.skt["fid"], self.fid)
        self.assertEqual(self.v.open.rep.dof, 0)
        self.assertTrue(self.w.ui.sk_head.isVisible())
        self.assertTrue(self.v.dimmed)
        self.key(Qt.Key_Escape)
        self.idle()
        self.assertIsNone(self.w.skt)
        self.assertIsNone(self.v.open)
        self.assertFalse(self.w.ui.sk_head.isVisible())
        self.assertFalse(self.v.dimmed)
        self.assertEqual(len(self.w.s._undo), n)                # abrir y cerrar no es un cambio

    def test_a_measure_is_one_step_and_the_piece_follows(self):
        self.open()
        n = len(self.w.s._undo)
        self.click((60, 20, 0))                                 # escribir es lo mismo que tirar de ella: cambia el ancho
        self.assertEqual(len(self.v.open.on), 1)
        self.type("75")
        self.idle()
        self.assertEqual(len(self.w.s._undo), n + 1)
        self.assertAlmostEqual(self.vol, 75 * 40 * 8, delta=1e-3)
        self.w.undo()
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)
        self.assertIsNotNone(self.w.skt)                        # deshacer no lo cierra
        self.w.redo()
        self.idle()
        self.w.cancel_sketch()
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)
        self.assertIsNone(self.w.skt)
        self.w.redo()                                           # y lo cancelado se recupera
        self.idle()
        self.assertAlmostEqual(self.vol, 75 * 40 * 8, delta=1e-3)

    def test_without_a_measure_it_is_yellow_until_it_has_one(self):
        self.open()
        top = self.lines()[2]
        d = next(d["id"] for d in self.sk["dims"] if d["of"] != [self.lines()[0]])
        self.w.sketch_pick([d])
        self.key(Qt.Key_Delete)
        self.idle()
        self.assertEqual((self.v.open.rep.dof, len(self.sk["dims"])), (1, 1))
        self.assertIn(top, self.v.open.free)
        self.w.sketch_pick([self.lines()[1]])
        self.w.set_tool("dim")                                  # D
        self.idle()
        self.assertEqual((self.v.open.rep.dof, len(self.sk["dims"])), (0, 2))
        self.assertEqual(self.v.open.on, [self.sk["dims"][-1]["id"]])

    def test_drawing_goes_inside(self):
        self.open()
        n = len(self.w.part["features"])
        self.w.set_tool("circle")
        self.assertIsNotNone(self.w.skt)
        self.click((20, 20, 0))
        QTest.mouseMove(self.v, self.at((26, 20, 0)))
        self.type("10")
        self.idle()
        self.assertEqual(len(self.w.part["features"]), n)
        self.assertEqual(sum(e["type"] == "circle" for e in self.sk["entities"]), 1)
        self.w.set_tool("select")
        self.w.finish_sketch()
        self.idle()
        self.assertEqual(self.w.s.failed, [])

    def test_constraints_say_why_not_and_other_tools_close_it(self):
        self.open()
        self.w.sketch_pick([self.lines()[0]])
        n = len(self.w.s._undo)
        self.w.sketch_constrain("vertical")
        self.assertEqual(len(self.w.s._undo), n)
        self.assertTrue(self.said[-1])
        corner = M.get(self.sk, self.lines()[1])["b"]
        self.w.sketch_round(corner)
        self.idle()
        self.assertEqual(sum(e["type"] == "arc" for e in self.sk["entities"]), 1)
        self.assertLess(self.vol, 60 * 40 * 8)
        self.assertEqual(self.w.s.failed, [])
        self.w.set_tool("fillet")
        self.assertIsNone(self.w.skt)

    def test_drawing_with_nothing_open_leaves_it_open(self):
        self.w.set_tool("rect")
        self.click((15, 10, 8))
        QTest.mouseMove(self.v, self.at((25, 18, 8)))
        self.type("20x10")
        self.idle()
        self.assertEqual((self.w.skt["fid"], self.v.open.rep.dof), (self.w.part["features"][-1]["id"], 0))
        self.w.cancel_sketch()                                  # cancelar deja el dibujo, que es de antes de abrirlo
        self.idle()
        self.assertEqual(self.types, ["sketch", "extrude", "sketch"])


for _n in [n for n in dir(Base) if n.startswith("test_")]:        # las de siempre ya se pasan en su archivo
    setattr(Croquis, _n, None)
del Base

if __name__ == "__main__":
    unittest.main()
