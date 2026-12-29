"""Tirar del largo de una línea de una pieza soldada, en la ventana real (`forms.grips.of_line`)."""
import math
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest

from forms import weld as W
from tests.test_forms_weld_view import Ventana as Base
from tests.test_forms_weld_view import wait


class Tirar(Base):
    def drag(self, p):
        at = QPointF(self.px(p))
        self.v.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, at, self.v.mapToGlobal(at), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))

    def pull(self, to):
        g = self.v.grips.items[0]
        QTest.mouseMove(self.v, self.px(g.at))
        QTest.mousePress(self.v, Qt.LeftButton, Qt.NoModifier, self.px(g.at))
        self.assertIsNotNone(self.v.grips.held)
        for s in (.4, .8, 1.):
            self.drag(tuple(a + (b - a) * s for a, b in zip(g.at, to)))

    def drop(self, to):
        self.drag(to)
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, self.px(to))
        wait(until=lambda: not self.v.grips or not self.v.grips.held)
        self.calm()

    def long(self, i):
        w = self.w.part["weld"]
        p, ln = W.xyz(w, self.k.vals()), next(x for x in w["lines"] if x["id"] == i)
        return math.dist(p[ln["a"]], p[ln["b"]])

    def test_pull_the_length(self):
        self.frame()
        self.w.set_tool("select")
        self.w.ui.fit()
        self.calm()
        self.click((600, 0, 0))
        line = next(iter(self.k.sel))
        self.assertEqual([g.name for g in self.v.grips.items], ["Cambiar el largo"])
        g, n, k = self.v.grips.items[0], len(self.w.s._undo), len(self.w.part["weld"]["lines"])
        to = tuple(g.at + g.dir * 200)
        self.pull(to)
        self.assertTrue(wait(until=lambda: (self.drag(to), self.v.grips.held["good"] > 1300)[1]))
        self.assertGreater(math.dist(*self.v.skel.lines[line][:2]), 1300)      # la línea va con el ratón
        self.assertAlmostEqual(math.dist(*self.k.lines[line][:2]), 1200, places=3)      # y la pieza aún no ha cambiado
        self.drop(to)
        got = self.long(line)
        self.assertAlmostEqual(got, 1400, delta=25)             # lo que da el ratón a este zoom
        self.assertEqual((len(self.w.s._undo), len(self.w.part["weld"]["lines"])), (n + 1, k))
        self.assertAlmostEqual(self.rules("length")[0]["value"], got, places=3)
        self.assertEqual(self.long(self.w.part["weld"]["lines"][2]["id"]), got)      # la de enfrente va con ella
        self.pull(to)
        QTest.keyClicks(self.v, "1500")
        QTest.keyClick(self.v, Qt.Key_Return)
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, self.px(to))
        wait(until=lambda: not self.v.grips.held)
        self.calm()
        self.assertAlmostEqual(self.long(line), 1500, places=3)
        self.w.undo()
        self.calm()
        self.w.undo()
        self.calm()
        self.assertAlmostEqual(self.long(line), 1200, places=3)

    def test_with_its_profile_the_solid_follows(self):
        self.table()
        self.w.set_tool("select")
        self.w.ui.fit()
        self.calm()
        m = self.w.part["weld"]["members"][0]
        self.k.sel = {m["line"]}
        self.k.show()
        g, was, kg = self.v.grips.items[0], self.long(m["line"]), self.w.s.shown["body"]["volume"]
        to = tuple(g.at + g.dir * 150)
        self.pull(to)
        self.assertTrue(wait(until=lambda: (self.drag(to), self.v.grips.held["good"] > was + 50)[1]), self.v.grips.held)
        self.assertTrue(any(n["id"] == "ghost-typed" for n in self.v.sc["nodes"]))
        self.drop(to)
        self.assertGreater(self.long(m["line"]), was + 50)
        self.assertGreater(self.w.s.shown["body"]["volume"], kg)
        self.assertEqual(self.w.s.failed, [])


for _n in [n for n in dir(Base) if n.startswith("test_")]:        # las de siempre ya se pasan en su archivo
    setattr(Tirar, _n, None)
del Base

if __name__ == "__main__":
    unittest.main()
