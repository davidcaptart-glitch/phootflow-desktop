"""Tirar de la separación de una unión cara con cara, en la ventana real de un ensamblaje (`forms_grip_card.JoinMixin`)."""
import unittest

import tests._qt_env  # noqa: F401
import numpy as np
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest

from forms import assembly as A
from tests.test_forms_assembly_view import Base, wait


class Tirar(Base):
    def setUp(self):
        super().setUp()
        self.c1, self.c2 = self.add(self.box, self.lid)
        a = self.a
        a.set_tab("unir")
        self.click(self.c1, (30, 20, 20))
        self.click(self.c2, (30, 20, 5))
        a.v.setFocus()
        QTest.keyClicks(a.v, "3")
        self.idle()
        QTest.keyClick(a.v, Qt.Key_Return)
        self.idle()
        self.j = a.doc["joints"][0]["id"]
        a.select([], self.j)
        a.v.fit() if hasattr(a.v, "fit") else None
        self.idle()

    gap = property(lambda self: A.item(self.a.doc, "joints", self.j)["distance"])
    z = property(lambda self: A.item(self.a.doc, "copies", self.c2)["m"][11])

    def px(self, p):
        v = self.a.v
        i = v.layout3d.active
        q, r = v.grips._px(i, p), v._rect(i)
        return QPointF(float(q[0] + r[0]), float(q[1] + r[1]))

    def pull(self, d, drop=True):
        v, g = self.a.v, self.a.v.grips.items[0]
        a, b = self.px(g.at), self.px(g.at + g.dir * d)
        QTest.mouseMove(v, a.toPoint())
        QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, a.toPoint())
        self.assertIsNotNone(v.grips.held)

        def go(at):
            v.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, at, v.mapToGlobal(at), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
        for s in (.4, .8, 1.):
            go(a + (b - a) * s)
        self.assertTrue(wait(until=lambda: (go(b), v.grips.held["good"] == v.grips.held["ask"] != g.value)[1]))
        if drop:
            self.drop(b, go)
        return g, b, go

    def drop(self, b, go=None):
        v = self.a.v
        if go:
            go(b)
        QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, b.toPoint())
        wait(until=lambda: not v.grips or not v.grips.held)
        self.idle()

    def test_pull_the_gap(self):
        a, n, z = self.a, len(self.a._undo), self.z
        g, b, go = self.pull(12, drop=False)
        self.assertEqual(list(a.v.ghost["poses"]), [self.c2])      # se ve dónde quedaría, y aún no ha cambiado nada
        self.assertEqual((self.gap, self.z), (3, z))
        self.drop(b, go)
        self.assertEqual((self.gap, len(a._undo), len(a.doc["joints"])), (15, n + 1, 1))
        self.assertAlmostEqual(abs(self.z - z), 12, places=4)
        self.assertFalse(a.v.ghost)
        a.undo()
        self.idle()
        self.assertEqual((self.gap, self.z), (3, z))

    def test_escape_and_typing(self):
        n = len(self.a._undo)
        _g, b, _go = self.pull(12, drop=False)
        QTest.keyClick(self.a.v, Qt.Key_Escape)
        self.drop(b)
        self.assertEqual((self.gap, len(self.a._undo), self.a.v.ghost), (3, n, {}))
        _g, b, _go = self.pull(12, drop=False)
        QTest.keyClicks(self.a.v, "-2,5")
        QTest.keyClick(self.a.v, Qt.Key_Return)
        self.drop(b)
        self.assertEqual((self.gap, len(self.a._undo)), (-2.5, n + 1))

    def test_the_grip_follows_the_piece_that_moves(self):
        a = self.a
        for c, on in ((self.c1, False), (self.c2, True)):
            a.do("Fijar", lambda x, c=c, on=on: x.hold(c, on))
            self.idle()
        a.select([], self.j)
        g = a.v.grips.items[0]
        before = np.array(A.item(a.doc, "copies", self.c1)["m"])
        self.pull(8)
        self.assertEqual(self.gap, 11)
        moved = (np.array(A.item(a.doc, "copies", self.c1)["m"]) - before)[[3, 7, 11]]
        np.testing.assert_allclose(moved, g.dir * 8, atol=1e-4)      # la pieza va hacia donde se tira


del Base

if __name__ == "__main__":
    unittest.main()
