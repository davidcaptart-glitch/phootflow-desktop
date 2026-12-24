"""Lápiz y dedo en VECTOR, EDITS y «Probar en 3D», con eventos inventados: ningún trazo se pierde y ningún modo se queda enganchado."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402

import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QInputDevice, QMouseEvent, QPointingDevice, QTabletEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

APP = tests._qt_env.app()

import app_settings as AS  # noqa: E402
import vector_model as VM  # noqa: E402
from draw.input import DeviceStore  # noqa: E402

CAP, KIND, TIP = QInputDevice.Capability, QInputDevice.DeviceType, QPointingDevice.PointerType
CAPS = CAP.Position | CAP.Pressure | CAP.XTilt | CAP.YTilt
PEN = QPointingDevice("Lápiz de prueba", 501, KIND.Stylus, TIP.Pen, CAPS, 1, 3)
RUBBER = QPointingDevice("Lápiz de prueba", 502, KIND.Stylus, TIP.Eraser, CAPS, 1, 3)
SCREEN = QTest.createTouchDevice()
PRESS, MOVE, UP = QEvent.TabletPress, QEvent.TabletMove, QEvent.TabletRelease


def pen(w, kind, x, y, p=0.6, dev=PEN, tilt=0.0, buttons=None):
    """Como lo entrega Qt: primero la tableta y, si nadie la quiere, el ratón que fabrica."""
    pos = QPointF(x, y)
    held = buttons if buttons is not None else Qt.NoButton if kind == UP else Qt.LeftButton
    b = Qt.NoButton if kind == MOVE else Qt.LeftButton
    e = QTabletEvent(kind, dev, pos, w.mapToGlobal(pos), p, tilt, -tilt, 0, 0, 0, Qt.NoModifier, b, held)
    e.setAccepted(True)
    APP.sendEvent(w, e)
    unseen = not held and kind == MOVE and not w.hasTabletTracking()        # Qt no entrega el sobrevuelo a quien no lo pide
    if unseen or not e.isAccepted():
        mouse(w, {PRESS: QEvent.MouseButtonPress, MOVE: QEvent.MouseMove, UP: QEvent.MouseButtonRelease}[kind], x, y, b, held)


def mouse(w, kind, x, y, b=Qt.LeftButton, held=Qt.LeftButton):
    pos = QPointF(x, y)
    APP.sendEvent(w, QMouseEvent(kind, pos, w.mapToGlobal(pos), b, held, Qt.NoModifier))


def line(w, a, b, dev=PEN, n=20, up=True, **kw):
    pen(w, PRESS, *a, dev=dev, **kw)
    for i in range(1, n + 1):
        t = i / n
        pen(w, MOVE, a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, 0.2 + 0.7 * t, dev, **kw)
    if up:
        pen(w, UP, *b, 0.0, dev, **kw)


class InVector(unittest.TestCase):
    def setUp(self):
        import vector
        self.cfg = tempfile.mkdtemp()
        self.v = vector.VectorView(self.cfg)
        self.v.resize(1400, 860)
        self.v.show()
        APP.processEvents()
        self.v.doc["view"].update(snap=False, grid_snap=False)
        self.c = self.v.canvas
        self.addCleanup(self.v.close)
        self.addCleanup(self.v.shutdown)
        self.c.set_tool("brush")

    def at(self, x, y):
        return self.c.to_screen(x, y)

    def nodes(self, kind="brush"):
        return [n for n, _, _ in VM.walk(self.v.doc["root"]) if n.get("type") == kind]

    def test_changing_tool_with_the_pen_down_keeps_the_stroke(self):
        for tool in ("brush", "paint", "pencil"):
            self.c.set_tool(tool)
            steps = len(self.c.history.undo_stack)
            line(self.c, self.at(100, 100), self.at(400, 180), up=False)
            self.c.set_tool("select")
            self.assertIsNone(self.c.drag)
            self.assertEqual(len(self.c.history.undo_stack), steps + 1, tool)
            self.assertIsNone(self.c.history.active)
            pen(self.c, UP, *self.at(400, 180), 0.0)
        self.assertEqual((len(self.nodes()), len(self.nodes("raster")), len(self.nodes("path"))), (1, 1, 1))

    def test_a_shape_half_done_is_kept_too(self):
        self.c.set_tool("rect")
        a, b = self.at(100, 100), self.at(300, 250)
        mouse(self.c, QEvent.MouseButtonPress, *a)
        mouse(self.c, QEvent.MouseMove, *b, Qt.NoButton)
        self.c.set_tool("select")
        self.assertIsNone(self.c.history.active)
        self.assertEqual(len(self.nodes("rect")), 1)
        self.c.history.undo()
        self.assertEqual(len(self.nodes("rect")), 0)

    def test_the_palm_does_not_touch_the_stroke(self):
        for tool, kind in (("brush", "brush"), ("paint", "raster")):
            self.c.set_tool(tool)
            line(self.c, self.at(100, 100), self.at(300, 100), up=False)
            far = self.at(700, 600)
            mouse(self.c, QEvent.MouseButtonPress, *far)
            mouse(self.c, QEvent.MouseMove, *far, Qt.NoButton)
            mouse(self.c, QEvent.MouseButtonRelease, *far, Qt.LeftButton, Qt.NoButton)
            self.assertTrue(self.c.drag["tablet"])
            pen(self.c, MOVE, *self.at(350, 100))
            pen(self.c, UP, *self.at(350, 100), 0.0)
            self.assertIsNone(self.c.drag)
            self.assertEqual(len(self.nodes(kind)), 1)
        pts = self.nodes()[0]["pts"]
        self.assertLess(max(y for _x, y, _p in pts) - min(y for _x, y, _p in pts), 5)

    def test_a_lost_release_does_not_stick(self):
        line(self.c, self.at(100, 100), self.at(300, 100), up=False)
        pen(self.c, MOVE, *self.at(500, 500), 0.0, buttons=Qt.NoButton)                        # vuelve solo sobrevolando
        self.assertIsNone(self.c.drag)
        self.assertEqual(len(self.nodes()), 1)
        line(self.c, self.at(100, 200), self.at(300, 200), up=False)
        line(self.c, self.at(100, 300), self.at(300, 300))                                    # otro trazo sin haber soltado
        self.assertEqual(len(self.nodes()), 3)
        self.c.set_tool("rect")
        mouse(self.c, QEvent.MouseButtonPress, *self.at(400, 400))
        mouse(self.c, QEvent.MouseMove, *self.at(500, 500), Qt.NoButton)
        mouse(self.c, QEvent.MouseMove, *self.at(600, 600), Qt.NoButton, Qt.NoButton)
        self.assertIsNone(self.c.drag)
        self.assertAlmostEqual(self.nodes("rect")[0]["w"], 100, delta=2)

    def test_leaving_the_module_with_the_pen_down(self):
        line(self.c, self.at(100, 100), self.at(300, 100), up=False)
        self.v.hide()
        self.assertIsNone(self.c.drag)
        self.assertEqual(len(self.nodes()), 1)

    def test_space_released_in_another_window(self):
        self.c.setFocus()
        QTest.keyPress(self.c, Qt.Key_Space)
        self.assertTrue(self.c._space)
        from PySide6.QtGui import QFocusEvent
        APP.sendEvent(self.c, QFocusEvent(QEvent.FocusOut, Qt.ActiveWindowFocusReason))
        self.assertFalse(self.c._space)
        line(self.c, self.at(100, 100), self.at(300, 100))
        self.assertEqual(len(self.nodes()), 1)

    def test_the_other_end_erases(self):
        line(self.c, self.at(100, 100), self.at(500, 100))
        line(self.c, self.at(300, 40), self.at(300, 160), RUBBER)
        self.assertEqual(self.c.tool, "brush")
        self.assertEqual(len(self.nodes()), 2)                                                # partido en dos
        line(self.c, self.at(100, 300), self.at(500, 300))
        self.assertEqual(len(self.nodes()), 3)                                                # la punta vuelve a pintar
        self.c.history.undo()
        self.c.history.undo()
        self.assertEqual(len(self.nodes()), 1)

    def test_two_fingers_leave_nothing_stuck(self):
        win = self.v.window()
        for tool in ("brush", "paint", "select"):
            self.c.set_tool(tool)
            a, b = QPoint(*map(int, self.at(200, 200))), QPoint(*map(int, self.at(500, 200)))
            t = lambda: QTest.touchEvent(self.c, SCREEN)  # noqa: E731
            t().press(0, a, self.c).commit()
            t().stationary(0).press(1, b, self.c).commit()
            for i in range(1, 6):
                t().move(0, a + QPoint(-8 * i, 0), self.c).move(1, b + QPoint(8 * i, 0), self.c).commit()
            t().release(0, a, self.c).stationary(1).commit()
            t().release(1, b, self.c).commit()
            APP.processEvents()
            self.assertIsNone(self.c.drag, tool)
            self.assertIsNone(self.c.history.active, tool)
        self.assertTrue(win.isVisible())
        n = len(self.nodes())
        self.c.set_tool("brush")
        line(self.c, self.at(100, 400), self.at(300, 400), tilt=40.0)
        self.assertEqual(len(self.nodes()), n + 1)

    def test_settings_know_the_pen_and_it_obeys(self):
        """Ajustes decía siempre «aún no has dibujado con un lápiz» y la curva y el borrador no hacían nada."""
        self.assertEqual(AS.pens(self.cfg)[1], [])
        line(self.c, self.at(100, 100), self.at(500, 100))
        self.assertEqual([p.name for p in AS.pens(self.cfg)[1]], ["Lápiz de prueba"])
        self.assertEqual(AS.apply_tablet(self.cfg, threshold=0.5, eraser="none"), 1)
        line(self.c, self.at(100, 300), self.at(500, 300))
        soft = lambda n: sum(p < 0.05 for *_x, p in n["pts"])  # noqa: E731
        self.assertGreater(soft(self.nodes()[1]), soft(self.nodes()[0]))
        line(self.c, self.at(300, 40), self.at(300, 160), RUBBER)
        self.assertEqual(len(self.nodes()), 3)                                                # sin borrador: pinta
        self.assertEqual(DeviceStore(self.cfg).profiles["Lápiz de prueba"].threshold, 0.5)    # usarlo no pisa lo guardado


class InEdits(unittest.TestCase):
    def setUp(self):
        import edits
        import edits_engine as EE
        self.EE, self.cfg = EE, tempfile.mkdtemp()
        self.v = v = edits.EditsView(self.cfg)
        v.resize(1300, 820)
        v.show()
        v.folder, v.doc = tempfile.mkdtemp(), EE.new_doc()
        v.base = np.full((600, 900, 3), 0.5, np.float32)
        from PySide6.QtGui import QPixmap
        pm = QPixmap(900, 600)
        pm.fill(Qt.gray)
        v.canvas.set(pm)
        APP.processEvents()
        v.canvas.img_rect = v.canvas._rect()
        self.done = []
        v._commit = self.done.append
        self.c = v.canvas
        self.addCleanup(v.close)
        v.set_tool("brush")

    def at(self, x, y):
        r = self.c.img_rect
        return r.x() + r.width() * x, r.y() + r.height() * y

    def strokes(self):
        return [s for lay in self.v.doc["layers"] if lay["kind"] == "paint" for s in lay["strokes"]]

    def test_changing_tool_keeps_the_stroke_and_its_kind(self):
        line(self.c, self.at(.2, .2), self.at(.6, .2), up=False)
        self.v.set_tool("eraser")
        self.assertEqual((len(self.strokes()), self.done), (1, ["Pincel"]))
        self.assertNotIn("erase", self.strokes()[0])
        pen(self.c, UP, *self.at(.6, .2), 0.0)
        self.assertEqual(len(self.strokes()), 1)
        p = [q[2] for q in self.strokes()[0]["pts"]]
        self.assertGreater(max(p) - min(p), 0.4)                                              # con su presión

    def test_a_lost_release_does_not_stick(self):
        line(self.c, self.at(.2, .2), self.at(.6, .2), up=False)
        mouse(self.c, QEvent.MouseMove, *self.at(.8, .8), Qt.NoButton, Qt.NoButton)
        self.assertEqual((len(self.strokes()), self.v.stroke_u, self.c.stroke), (1, [], []))
        line(self.c, self.at(.2, .4), self.at(.6, .4), up=False)
        line(self.c, self.at(.2, .6), self.at(.6, .6))
        self.assertEqual(len(self.strokes()), 3)

    def test_leaving_the_module_with_the_pen_down(self):
        line(self.c, self.at(.2, .2), self.at(.6, .2), up=False)
        self.v.hide()
        self.assertEqual((len(self.strokes()), self.v.stroke_u), (1, []))

    def test_the_other_end_erases_and_the_brush_comes_back(self):
        line(self.c, self.at(.2, .3), self.at(.6, .3))
        line(self.c, self.at(.4, .1), self.at(.4, .5), RUBBER)
        self.assertTrue(self.strokes()[1].get("erase"))
        self.assertEqual(self.v.tool, "brush")
        line(self.c, self.at(.2, .7), self.at(.6, .7))
        self.assertNotIn("erase", self.strokes()[2])
        self.assertEqual(self.done, ["Pincel", "Borrador", "Pincel"])
        self.assertEqual(len(AS.pens(self.cfg)[1]), 1)

    def test_space_released_in_another_window(self):
        from PySide6.QtGui import QFocusEvent
        QTest.keyPress(self.c, Qt.Key_Space)
        APP.sendEvent(self.c, QFocusEvent(QEvent.FocusOut, Qt.ActiveWindowFocusReason))
        self.assertFalse(self.c.space)
        line(self.c, self.at(.2, .3), self.at(.6, .3))
        self.assertEqual(len(self.strokes()), 1)

    def test_two_fingers(self):
        a, b = QPoint(*map(int, self.at(.3, .3))), QPoint(*map(int, self.at(.6, .3)))
        QTest.touchEvent(self.c, SCREEN).press(0, a, self.c).press(1, b, self.c).commit()
        for i in range(1, 6):
            QTest.touchEvent(self.c, SCREEN).move(0, a + QPoint(0, 9 * i), self.c).move(1, b + QPoint(0, 9 * i), self.c).commit()
        QTest.touchEvent(self.c, SCREEN).release(0, a, self.c).release(1, b, self.c).commit()
        APP.processEvents()
        self.assertEqual((self.v.stroke_u, self.c.zoom.panning), ([], False))


class In3D(unittest.TestCase):
    def test_a_lost_release_does_not_stay_on_the_pointer(self):
        from tattoo.canvas3d import TattooCanvas
        c = TattooCanvas()
        self.addCleanup(c.deleteLater)
        got = []
        c.moved.connect(lambda ch, done: got.append(done))
        c._own = {"kind": "size", "c": (50, 50), "from": 0.0, "far": 20.0, "w": 40.0, "rot": 0.0, "moved": True}
        pen(c, MOVE, 90, 90, buttons=Qt.NoButton)
        self.assertIsNone(c._own)
        self.assertEqual(got, [False, True])
        self.assertFalse(c._turn.isActive())


if __name__ == "__main__":
    unittest.main()
