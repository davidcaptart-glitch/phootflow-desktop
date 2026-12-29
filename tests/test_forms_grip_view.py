"""Tirar de una operación en la ventana real: el asa, la prueba mientras se tira, el límite, escribir la medida y un solo paso de deshacer (`forms_grip_card`)."""
import math
import unittest

import tests._qt_env  # noqa: F401
import numpy as np
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest

from forms import doc as D
from forms import gestures as G
from tests.test_forms_view import Ventana as Base
from tests.test_forms_view import wait


class Tirar(Base):
    def setUp(self):
        super().setUp()
        self.plate()

    def add(self, fn, sel=True):
        self.assertTrue(self.w.change("x", fn))
        self.idle()
        self.assertEqual(self.w.s.failed, [])
        self.w.select(self.w.part["features"][-1]["id"] if sel is True else sel)
        return self.w.feature()

    def face(self, name):
        return next(f for f in self.v.shown.faces if name in f["names"])

    def edge(self, m):
        return [e for e in self.v.shown.edges if np.allclose(e["mid"], m, atol=.1)]

    def move(self, at, mod=Qt.NoModifier):
        QTest.mouseMove(self.v, QPointF(at).toPoint())
        self.v.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(at), self.v.mapToGlobal(QPointF(at)), Qt.NoButton, Qt.LeftButton, mod))

    def pull(self, k, d, drop=True):
        """Tira del asa `k` hasta el punto `d` de la pieza."""
        g = self.v.grips.items[k]
        a, b = self.at(g.at), self.at(d)
        QTest.mouseMove(self.v, a)
        QTest.mousePress(self.v, Qt.LeftButton, Qt.NoModifier, a)
        self.assertIsNotNone(self.v.grips.held)
        for s in (0.4, 0.8, 1.0):
            self.move(QPointF(a) + QPointF(b - a) * s)
        if drop:
            self.drop(b)
        return g

    def drop(self, b):
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, b)
        wait(until=lambda: not self.v.grips or not self.v.grips.held)
        self.idle()

    def test_pull_the_height_from_a_face(self):
        w = self.w
        n, k = len(w.s._undo), len(w.part["features"])
        self.assertIsNone(self.v.grips)
        self.click((40, 25, 8))                                 # la cara de arriba: el asa es la de su extrusión
        self.assertEqual([g.key for g in self.v.grips.items], ["distance"])
        g = self.pull(0, (30, 20, 13), drop=False)
        self.assertEqual(self.v.grips.held["ask"], 13)
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)
        self.assertTrue(wait(until=lambda: (self.move(self.at((30, 20, 13))), self.v.grips.held["good"] == 13)[1], most=3000), self.v.grips.held)     # probado, y se ve
        self.assertTrue(any(q["id"] == "ghost-typed" for q in self.v.sc["nodes"]))
        self.move(self.at((30, 20, 13)))                        # Qt repite por su cuenta el último sitio que le dio QTest
        self.drop(self.at((30, 20, 13)))
        self.assertAlmostEqual(self.vol, 60 * 40 * 13, delta=1e-2)
        self.assertEqual((len(w.s._undo), len(w.part["features"]), w.part["params"]["grueso"]["value"]), (n + 1, k, 13))
        self.assertFalse(any(q["id"] == "ghost-typed" for q in self.v.sc["nodes"]))
        w.undo()
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)
        self.assertEqual(g.name, "Cambiar la altura")

    def test_escape_leaves_it_and_typing_is_exact(self):
        self.w.select("f2")
        n = len(self.w.s._undo)
        self.pull(0, (30, 20, 13), drop=False)
        QTest.keyClick(self.v, Qt.Key_Escape)
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, self.at((30, 20, 13)))
        self.idle()
        self.assertEqual((len(self.w.s._undo), self.v.grips.held), (n, None))
        self.pull(0, (30, 20, 13), drop=False)
        QTest.keyClicks(self.v, "10,25")
        QTest.keyClick(self.v, Qt.Key_Return)
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, self.at((30, 20, 13)))
        wait(until=lambda: not self.v.grips.held)
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * 10.25, delta=1e-2)
        self.assertEqual(len(self.w.s._undo), n + 1)

    def test_a_fillet_stops_where_it_fits_and_says_why(self):
        f = self.add(lambda p: G.round_edges(p, self.edge((30, 0, 8)), 2))
        n = len(self.w.s._undo)
        g = self.v.grips.items[0]
        self.pull(0, g.at + g.dir * 30)
        r = f and self.w.feature()["radius"]
        self.assertTrue(6 <= r <= 8, r)                         # la pieza tiene 8 de alto
        self.assertIn("No cabe", " ".join(self.said))
        self.assertEqual((len(self.w.s._undo), self.w.s.failed), (n + 1, []))

    def test_hole_size_and_place_and_copies(self):
        self.add(lambda p: G.drill(p, self.face("f2/end"), (10, 10), 6))
        self.assertEqual([g.kind for g in self.v.grips.items], ["line", "spot"])
        self.pull(0, (15, 10, 8))
        self.assertEqual(self.w.feature()["diameter"], 10)
        self.pull(1, (20, 14, 8))
        sk = D.get(self.w.part, self.w.feature()["sketch"])["sketch"]
        self.assertTrue(any(np.allclose(e["p"], (20, 14)) for e in sk["entities"]))
        self.assertAlmostEqual(self.vol, 60 * 40 * 8 - math.pi * 25 * 8, delta=1e-2)
        hole = self.w.sel
        self.add(lambda p: D.add(p, "linear", of=[hole], dir="X", step=12, count=2))
        g = self.v.grips.items[0]
        self.pull(0, g.at + (13, 0, 0))
        self.assertEqual(self.w.feature()["count"], 3)

    def test_it_only_shows_with_the_arrow_and_one_operation(self):
        self.w.select("f2")
        self.assertIsNotNone(self.v.grips)
        self.w.set_tool("fillet")
        self.assertIsNone(self.v.grips)
        self.w.set_tool("select")
        self.w.select("f2")
        self.w.open_sketch("f1")
        self.idle()
        self.assertIsNone(self.v.grips)
        self.w.finish_sketch()
        self.idle()
        self.w.select_many(["f1", "f2"])
        self.assertIsNone(self.v.grips)


for _n in [n for n in dir(Base) if n.startswith("test_")]:        # las de siempre ya se pasan en su archivo
    setattr(Tirar, _n, None)
del Base

if __name__ == "__main__":
    unittest.main()
