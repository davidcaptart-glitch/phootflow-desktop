"""FORMS: dibujar en una cara, empujar, tirar y escribir la medida; y en las cuatro vistas (§9.1)."""
import copy
import math
import os
import unittest

import tests._qt_env  # noqa: F401
import numpy as np
from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from forms import doc as D
from forms import engine as E
from forms import gestures as G
from forms import session as SS
from tests import forms_parts as P

APP = QApplication.instance() or QApplication([])
MESH = {"deflection": 0.05, "angle": 10.0}


def wait(ms=30, until=None, most=8000):
    loop = QEventLoop()
    if until is None:
        QTimer.singleShot(ms, loop.quit)
        loop.exec()
        return True
    t = 0
    while not until() and t < most:
        wait(20)
        t += 20
    return until()


@unittest.skipUnless(P.HAS, P.WHY)
class Gestos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        self.s = SS.Session(self.e, D.new_form("Placa", P.plate()[0]), MESH)
        self.s.rebuild()

    def face(self, *names):
        return P.face(self.s.shown, *names)

    def do(self, fn):
        r = self.s.change("x", fn)
        self.assertEqual(r["failed"], [], r["failed"])
        self.assertTrue(r["body"]["valid"])
        return r["body"]["volume"]

    def test_pulling_the_cap_changes_the_distance(self):
        n = len(self.s.part["features"])
        v = self.do(lambda d: G.push(d, self.face("f2/end"), 3.25))
        self.assertAlmostEqual(v, 60 * 40 * 11.25, delta=1e-6)
        self.assertEqual((len(self.s.part["features"]), self.s.part["params"]["grueso"]), (n, {"value": 11.25}))
        with self.assertRaisesRegex(G.GestureError, "Como mucho 11.25 mm"):
            G.push(copy.deepcopy(self.s.part), self.face("f2/end"), -12)
        D.get(self.s.part, "f2")["distance"] = "grueso / 2"            # una cuenta: se le suma, y sigue siendo una cuenta
        self.s.rebuild()
        self.assertAlmostEqual(self.do(lambda d: G.push(d, self.face("f2/end"), -1)), 60 * 40 * 4.625, delta=1e-6)

    def test_pushing_a_side_is_an_operation_that_follows(self):
        side = lambda: self.face("f2/side/e6")  # noqa: E731
        v = self.do(lambda d: G.push(d, side(), 5))
        self.assertAlmostEqual(v, 65 * 40 * 8, delta=1e-6)
        f = self.s.part["features"][-1]
        self.assertEqual((f["type"], f["distance"]), ("push", 5.0))
        v = self.do(lambda d: G.push(d, side(), 2.5))                 # otra vez: suma al mismo empujón
        self.assertEqual((len(self.s.part["features"]), self.s.part["features"][-1]["distance"]), (3, 7.5))
        self.assertAlmostEqual(self.do(lambda d: D.set_param(d, "ancho", 80)), 87.5 * 40 * 8, delta=1e-6)
        self.do(lambda d: G.push(d, side(), -7.5))                    # de vuelta a cero: se quita
        self.assertEqual(len(self.s.part["features"]), 2)
        self.assertAlmostEqual(self.do(lambda d: G.push(d, side(), -10)), 70 * 40 * 8, delta=1e-6)

    def test_draw_on_a_face_and_push_it(self):
        top = self.face("f2/end")
        self.do(lambda d: G.pull(d, G.draw_rect(d, top, (10, 10), (30, 25)), -3))
        v = self.s.result["body"]["volume"]
        self.assertAlmostEqual(v, 60 * 40 * 8 - 20 * 15 * 3, delta=1e-6)
        v = self.do(lambda d: G.push(d, self.face("f4/end"), -2))     # el fondo del corte: más hondo
        self.assertEqual(D.get(self.s.part, "f4")["distance"], -5)
        self.assertAlmostEqual(v, 60 * 40 * 8 - 20 * 15 * 5, delta=1e-6)
        v = self.do(lambda d: G.pull(d, G.draw_circle(d, self.face("f2/end"), (45, 20), 6), 4))
        self.assertAlmostEqual(v, 60 * 40 * 8 - 1500 + math.pi * 36 * 4, delta=1e-6)
        cyl = next(f for f in self.s.shown["topology"]["faces"] if f["kind"] == "cylinder")
        with self.assertRaisesRegex(G.GestureError, "curva"):
            G.push(copy.deepcopy(self.s.part), cyl, 1)
        rim = P.edge(self.s.shown, (39, 20, 12), "circle")
        self.do(lambda d: G.round_edges(d, [rim], 1))
        self.assertEqual([f["type"] for f in self.s.part["features"]][-2:], ["extrude", "fillet"])
        for _ in range(4):
            self.s.undo()
        self.assertAlmostEqual(self.s.shown["body"]["volume"], 60 * 40 * 8, delta=1e-6)

    def test_the_preview_is_the_real_thing(self):
        """El prisma que se enseña al arrastrar tiene el volumen de lo que se añadirá."""
        from forms import export as X
        self.do(lambda d: G.pull(d, G.draw_circle(d, self.face("f2/end"), (30, 20), 6), -8.0001))   # con agujero
        sh = G.Shown(self.s.shown)
        i = next(k for k, f in enumerate(sh.faces) if f["names"] == ["f2/end"])
        pos, tri = sh.prism(i)
        m = G.stretch(sh.faces[i]["frame"], 2.5)
        c = X.check(*X.weld(pos @ m[:3, :3].T + m[:3, 3], tri))
        self.assertTrue(c["closed"])
        self.assertLess(abs(c["volume"] / (sh.faces[i]["area"] * 2.5) - 1), 1e-3)


@unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin OpenGL")
class Ventana(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        from forms.proof_view import ProofWindow
        self.w = ProofWindow(self.e, D.new_form("Placa", P.plate()[0]))
        self.w.resize(1100, 720)
        self.w.show()
        self.w.run(self.w.s.rebuild, True)
        self.assertTrue(wait(until=lambda: not self.w.busy))
        wait(80)
        self.v = self.w.v
        if not self.v.r.ok:
            self.skipTest("sin OpenGL 3.3")

    def tearDown(self):
        self.v.release_gl()
        self.w.close()
        self.w.deleteLater()

    def at(self, pane, part_point) -> QPoint:
        """Dónde cae un punto de la pieza en una de las vistas."""
        from render3d import gizmo as GZ
        x, y, w, h = self.v.layout3d.rects(self.v.width(), self.v.height())[pane]
        q, _ = GZ.project(self.v.layout3d.cams[pane], w, h, G.ZUP[:3, :3] @ np.array(part_point, float))
        return QPoint(round(x + q[0, 0]), round(y + q[0, 1]))

    def test_drag_and_type_in_the_four_views(self):
        self.assertEqual(len(self.v.layout3d.rects(100, 100)), 4)
        main = self.v.layout3d.main
        a, b = self.at(main, (30, 20, 8)), self.at(main, (30, 20, 13))
        QTest.mousePress(self.v, Qt.LeftButton, Qt.NoModifier, a)
        self.assertIsNotNone(self.v._push)
        QTest.mouseMove(self.v, (a + b) / 2)
        QTest.mouseMove(self.v, b)
        self.assertAlmostEqual(self.v._push.d, 5, delta=0.01)         # imán a 1 mm
        self.assertEqual(len(self.v.faces), 1)                        # la cara elegida es la misma en las cuatro
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, b)
        self.assertTrue(wait(until=lambda: not self.w.busy))
        self.assertAlmostEqual(self.w.s.shown["body"]["volume"], 60 * 40 * 13, delta=1e-6)
        wait(60)
        # un clic y la medida escrita, en otra cara
        front = self.at(0, (30, 0, 5))
        QTest.mouseClick(self.v, Qt.LeftButton, Qt.NoModifier, front)
        self.assertIsNotNone(self.v._push)
        QTest.keyClicks(self.v, "-2,125")
        QTest.keyClick(self.v, Qt.Key_Return)
        self.assertTrue(wait(until=lambda: not self.w.busy))
        self.assertAlmostEqual(self.w.s.shown["body"]["volume"], 60 * 37.875 * 13, delta=1e-6)
        self.assertEqual(self.w.s.part["features"][-1]["type"], "push")
        wait(60)
        QTest.mouseClick(self.v, Qt.LeftButton, Qt.NoModifier, self.at(0, (30, 0, 5)))
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.assertIsNone(self.v._push)

    def test_moving_it_to_another_window_loses_nothing(self):
        from PySide6.QtWidgets import QMainWindow
        before = self.v.grab_image(1.0)
        other = QMainWindow()
        other.resize(self.w.size())
        size = self.v.size()
        other.setCentralWidget(self.v)
        self.addCleanup(other.deleteLater)
        self.v.setFixedSize(size)
        other.show()
        wait(200)
        self.assertTrue(self.v.r.ok)
        after = self.v.grab_image(1.0)
        imgs = [i.convertToFormat(i.Format.Format_RGB32) for i in (before, after)]
        a, b = (np.array(i.constBits(), np.uint8).astype(int) for i in imgs)
        self.assertEqual(a.shape, b.shape)
        self.assertLess(np.abs(a - b).mean(), 0.5)
        self.assertGreater(a.std(), 5)                                # no es una imagen vacía
        self.assertEqual(self.v.shown.result["body"]["volume"], self.w.s.shown["body"]["volume"])
        QTest.mousePress(self.v, Qt.LeftButton, Qt.NoModifier, self.at(self.v.layout3d.main, (30, 20, 8)))
        self.assertIsNotNone(self.v._push)
        self.v.cancel_push()
        self.w.centralWidget().layout().addWidget(self.v)


if __name__ == "__main__":
    unittest.main()
