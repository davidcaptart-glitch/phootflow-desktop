"""Moverse en 3D como en SolidWorks (D-403, D-404): cuentas de la cámara, ratón, rueda, teclas, y que los demás visores sigan igual."""
import unittest
from unittest import mock

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from academy import shortcuts as SH
from actions import nav3d
from actions import registry as R
from render3d import nav as NV
from render3d import scene as SC
from render3d.viewer import SceneViewer
from render3d.views import ViewCamera

app = QApplication.instance() or QApplication([])
NONE, CTRL, SHIFT, ALT = Qt.NoModifier, Qt.ControlModifier, Qt.ShiftModifier, Qt.AltModifier


def seen(cam, p):
    """Un punto, como se ve: derecha y arriba."""
    return (cam.axes() @ (np.array(p, float) - cam.target))[:2]


class Camara(unittest.TestCase):
    def cam(self, view="persp"):
        c = ViewCamera(view)
        c.fit(((-50, -50, -50), (50, 50, 50)))
        return c

    def test_se_gira_sobre_los_ejes_de_la_pantalla(self):
        c = self.cam()
        front = c.target + c.axes()[2] * 10
        c.spin(0, 20)
        self.assertGreater(seen(c, front)[0], 3)                       # lo de delante se va a la derecha
        self.assertAlmostEqual(seen(c, front)[1], 0, places=6)
        c.spin(20, 0)
        self.assertLess(seen(c, front)[1], -3)

    def test_ida_y_vuelta_y_por_debajo(self):
        c = self.cam()
        a = c.axes()
        for d, r, o in ((70, 10, 5), (80, -30, 0), (90, 0, 40), (15, 200, -3)):
            b = c.axes()
            c.spin(d, r, o)
            self.assertAlmostEqual(np.linalg.det(c.axes()), 1, places=9)
            c.spin(0, 0, -o), c.spin(0, -r), c.spin(-d, 0)
            c.spin(d, r, o)
            self.assertFalse(np.allclose(b, c.axes()))
        c = self.cam()
        for _k in range(360):
            c.spin(1, 0)                                               # la vuelta entera, pasando por los polos
        self.assertTrue(np.allclose(a, c.axes(), atol=1e-6))
        c = self.cam("front")
        c.spin(-60, 0)
        self.assertLess(c.eye()[1], c.target[1] - 10)

    def test_ladear_y_el_punto_quieto(self):
        c = self.cam()
        right = c.target + c.axes()[0] * 10
        c.spin(0, 0, 90)
        self.assertTrue(np.allclose(seen(c, right), (0, 10), atol=1e-6))
        self.assertAlmostEqual(c.roll, 90)
        for spin in (lambda: c.spin(33, 21, 5, (50, 20, 10)), lambda: c.level_spin(33, 21, (50, 20, 10))):
            was = c.axes() @ (np.array((50, 20, 10)) - c.target)
            spin()
            self.assertTrue(np.allclose(was, c.axes() @ (np.array((50, 20, 10)) - c.target)))

    def test_se_guarda_y_una_vista_lo_endereza(self):
        c = self.cam()
        self.assertNotIn("roll", c.state())
        c.spin(0, 0, 12)
        d = ViewCamera()
        d.restore(c.state())
        self.assertTrue(np.allclose(c.matrices(1.5)[1], d.matrices(1.5)[1]))
        c.set_view("top")
        self.assertEqual(c.roll, 0)

    def test_de_frente(self):
        c = self.cam()
        for n in ((1, 0, 0), (0, 1, 0), (0, -1, 0), (0.3, -0.5, 0.8)):
            c.look_from(n)
            self.assertTrue(np.allclose(c.axes()[2], np.array(n) / np.linalg.norm(n), atol=1e-6), n)


class Reglas(unittest.TestCase):
    def test_que_hace_cada_boton(self):
        for b in (Qt.MiddleButton, Qt.RightButton):
            self.assertEqual([NV.how(b, m) for m in (NONE, CTRL, SHIFT, ALT)], ["turn", "pan", "zoom", "roll"])
        self.assertEqual(NV.how(Qt.LeftButton, NONE), "")
        self.assertEqual([NV.how(Qt.LeftButton, NONE, t) for t in ("orbit", "pan", "zoom")], ["turn", "pan", "zoom"])
        self.assertEqual(NV.how(Qt.LeftButton, NONE, "", True), "turn")

    def test_las_teclas_son_las_de_solidworks_y_no_chocan(self):
        R.load_builtin()
        want = {"nav.fit": "F", "nav.zoom_out": "Z", "nav.zoom_in": "Shift+Z", "views.front": "Ctrl+1", "views.back": "Ctrl+2", "views.left": "Ctrl+3", "views.side": "Ctrl+4",
                "views.top": "Ctrl+5", "views.bottom": "Ctrl+6", "views.iso": "Ctrl+7", "views.normal": "Ctrl+8", "views.menu": "Space", "nav.left": "Left",
                "nav.up90": "Shift+Up", "nav.pan_down": "Ctrl+Down", "nav.roll_left": "Alt+Left"}
        for env in ("forms", "sculpt", "render"):
            for aid, key in want.items():
                a = R.get(f"{env}.{aid}")
                self.assertIn(R.normalize_key(key), [R.normalize_key(k) for k in a.keys], a.id)
                self.assertTrue(SH.editable(a), a.id)
        self.assertEqual([c for c in R.conflicts() if any(e in str(c) for e in ("forms.", "sculpt.", "render."))], [])


class Raton(unittest.TestCase):
    cad = True

    def setUp(self):
        self.v = v = type("Visor", (SceneViewer,), {"cad": self.cad})()
        v.resize(600, 400)
        sc = SC.new_scene()
        q = np.array([[-50, 0, 50], [50, 0, 50], [50, 0, -50], [-50, 0, -50]], float)
        SC.add_object(sc, SC.prim(q, np.array([[0, 1, 2], [0, 2, 3]])), "Suelo", oid="a")
        v.set_scene(sc)
        v._fit = False
        v._fit_views()
        self.addCleanup(v.deleteLater)
        self.cam = v.layout3d.cams[v.layout3d.main]
        m = mock.patch.object(NV, "reversed_wheel", lambda: self.back)
        self.back = False
        m.start()
        self.addCleanup(m.stop)

    def ev(self, kind, x, y, b, mods=NONE):
        t = {"press": QEvent.MouseButtonPress, "move": QEvent.MouseMove, "up": QEvent.MouseButtonRelease, "dbl": QEvent.MouseButtonDblClick}[kind]
        e = QMouseEvent(t, QPointF(x, y), QPointF(x, y), Qt.NoButton if kind == "move" else b, b if kind != "up" else Qt.NoButton, mods)
        {"press": self.v.mousePressEvent, "move": self.v.mouseMoveEvent, "up": self.v.mouseReleaseEvent, "dbl": self.v.mouseDoubleClickEvent}[kind](e)

    def pull(self, b, mods=NONE, to=(240, 150)):
        was = self.cam.state()
        self.ev("press", 200, 120, b, mods), self.ev("move", *to, b, mods), self.ev("up", *to, b, mods)
        now = self.cam.state()
        return {k for k in {*was, *now} if k in ("view", "ortho") and was[k] != now[k] or k not in ("view", "ortho") and not np.allclose(was.get(k, 0), now.get(k, 0))}

    def wheel(self, n, mods=NONE):
        was = self.cam.dist
        self.v.wheelEvent(QWheelEvent(QPointF(300, 200), QPointF(300, 200), QPoint(), QPoint(0, 120 * n), Qt.NoButton, mods, Qt.NoScrollPhase, False))
        return self.cam.dist / was

    def test_botones(self):
        for b in (Qt.MiddleButton, Qt.RightButton):
            self.assertIn("yaw", self.pull(b))
            self.assertEqual(self.pull(b, CTRL), {"target"})
            self.assertEqual(self.pull(b, SHIFT), {"dist"})
            self.assertEqual(self.pull(b, ALT), {"roll"})
        self.assertEqual(self.pull(Qt.LeftButton), set())
        was = self.cam.dist
        self.pull(Qt.MiddleButton, SHIFT, (200, 70))
        self.assertLess(self.cam.dist, was)                            # hacia arriba acerca

    def test_el_izquierdo_con_su_orden(self):
        self.v.set_nav("orbit")
        self.assertIn("yaw", self.pull(Qt.LeftButton))
        self.v.set_nav("pan")
        self.assertEqual(self.pull(Qt.LeftButton), {"target"})
        self.v.set_tool("move"), self.v.set_tool("select")
        self.assertEqual(self.pull(Qt.LeftButton), set())

    def test_rueda(self):
        self.assertLess(self.wheel(-1), 1)                             # hacia ti acerca
        self.assertGreater(self.wheel(1), 1)
        self.assertLess(self.wheel(-1, SHIFT), self.wheel(-1))
        self.back = True
        self.assertLess(self.wheel(1), 1)

    def test_girar_alrededor_de_lo_tocado_y_encajar(self):
        q = seen(self.cam, (50, 0, 50)) / self.cam.mm_per_px(400)
        for k in ("press", "up"):
            self.ev(k, 300 + q[0] * .97, 200 - q[1] * .97, Qt.MiddleButton)
        self.assertIsNotNone(self.v.around_point)
        p = self.v.around_point.copy()
        was = seen(self.cam, p)
        self.pull(Qt.MiddleButton)
        self.assertTrue(np.allclose(was, seen(self.cam, p), atol=1e-6))
        self.pull(Qt.MiddleButton, CTRL)
        self.ev("dbl", 300, 200, Qt.MiddleButton)
        self.assertIsNone(self.v.around_point)
        self.assertTrue(np.allclose(self.cam.target, 0, atol=1e-6))

    def test_ordenes(self):
        v = self.v
        for aid, fn in NV.MOVES.items():
            was = self.cam.state()
            fn(v)
            self.assertNotEqual(was, self.cam.state(), aid)
        self.assertEqual(set(NV.MOVES) | {"views.menu"}, set(nav3d.CANVAS) | {"nav.zoom_in", "nav.zoom_out"})
        v.select([], [("a", 0, 0)])
        self.assertTrue(NV.look_straight(v))
        self.assertAlmostEqual(abs(self.cam.pitch), 90)

    def test_la_camara_de_una_foto_no_se_inclina(self):
        with mock.patch.object(self.v, "upright", lambda: True):
            self.pull(Qt.MiddleButton)
        self.assertEqual(self.cam.roll, 0)

    def test_volar(self):
        d = self.cam.dist
        NV.fly(self.v, (0, 0, 1), (0, 0, 0), .1)                       # empujar hacia ti acerca
        self.assertLess(self.cam.dist, d)
        was = seen(self.cam, (0, 0, 0))[0]
        NV.fly(self.v, (1, 0, 0), (0, 0, 0), .1)
        self.assertGreater(seen(self.cam, (0, 0, 0))[0], was)


class LosDemas(Raton):
    """TATTOO, SIGNAGE, JOYERÍA, IMPRESIÓN 3D…: lo de siempre."""
    cad = False

    def test_botones(self):
        self.assertEqual(self.pull(Qt.LeftButton), {"yaw", "pitch"})
        self.assertEqual(self.pull(Qt.MiddleButton), {"yaw", "pitch"})
        self.assertEqual(self.pull(Qt.MiddleButton, SHIFT), {"target"})
        self.assertEqual(self.pull(Qt.MiddleButton, CTRL), {"yaw", "pitch"})

    def test_rueda(self):
        self.assertAlmostEqual(self.wheel(1), .88)

    test_el_izquierdo_con_su_orden = test_girar_alrededor_de_lo_tocado_y_encajar = test_la_camara_de_una_foto_no_se_inclina = test_volar = test_ordenes = None

    def test_quien_se_mueve_asi(self):
        from forms_canvas import FormsViewer
        from print3d.stage import Stage as Print
        from render3d.studio_viewer import StudioViewer
        from sculpt_ai_ui import Turn
        from sculpt_canvas import SculptViewer
        from signage.stage3d import CarView
        from tattoo.canvas3d import TattooCanvas
        self.assertTrue(all(c.cad for c in (FormsViewer, SculptViewer, StudioViewer)))
        self.assertFalse(any(c.cad for c in (Turn, Print, CarView, TattooCanvas)))


if __name__ == "__main__":
    unittest.main()
