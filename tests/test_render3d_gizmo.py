"""Mover, girar y escalar con el asa, imán, medida escrita, medir, aislar, rayos X y cubo de orientación.
Las de pantalla se saltan sin OpenGL; para pasarlas, QT_QPA_PLATFORM=windows."""
import copy
import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import QEvent, QPointF, QSize, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from render3d import gizmo as GZ  # noqa: E402
from render3d import overlay as OV  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d.viewer import SceneViewer  # noqa: E402
from render3d.views import ViewCamera  # noqa: E402
from tests.test_render3d_viewer import at, one, solid  # noqa: E402

app = QApplication.instance() or QApplication([])
W, H = 800, 600


def cam(view="front", half=300.0, target=(0, 0, 0)):
    c = ViewCamera(view)
    c.target, c.radius = np.array(target, float), 300.0
    c.dist = half / math.tan(math.radians(c.fov) / 2)
    return c


def two() -> tuple[dict, str, str]:
    """Un cubo de 100 en el origen y otro en x = 300."""
    sc = one()
    a = sc["nodes"][0]["id"]
    return sc, a, SC.add_object(sc, solid(100), "Otro", at(300, 0, 0))


class Asa(unittest.TestCase):
    def drag(self, sc, ids, tool, handle, c, a, b, snap=False, **k):
        """Agarra en el punto `a` del mundo y suelta en `b`."""
        q, _ = GZ.project(c, W, H, [a, b])
        d = GZ.Drag(sc, ids, tool, handle, c, W, H, *q[0], **k)
        d.to(*q[1], snap=snap)
        return d

    def test_project_undoes_the_ray(self):
        for v in ("front", "persp", "top", "iso"):
            c = cam(v)
            o, d = c.ray(200, 150, W, H)
            q, ok = GZ.project(c, W, H, np.asarray(o) + np.asarray(d) / np.linalg.norm(d) * c.dist)
            self.assertTrue(ok[0])
            np.testing.assert_allclose(q[0], [200, 150], atol=1e-6)

    def test_grabbing(self):
        for v in ("front", "persp", "top"):
            for tool in GZ.TOOLS:
                hs = GZ.handles(cam(v), W, H, [0, 0, 0], np.eye(3), tool)
                for o in hs:
                    if o["kind"] == "ring" and o["front"].sum() < 3:
                        continue
                    q = o["pts"].mean(axis=0) if o["kind"] == "quad" else o["pts"][np.flatnonzero(o["front"])[5]] if o["kind"] == "ring" else o["pts"][-1]
                    if o["kind"] != "ring":
                        self.assertEqual(GZ.hit(hs, *q), o["id"], (v, tool))
                self.assertIsNone(GZ.hit(hs, 5, 5))
        self.assertNotIn("z", [o["id"] for o in GZ.handles(cam("front"), W, H, [0, 0, 0], np.eye(3), "move")])     # apunta a la cámara

    def test_move_follows_the_cursor(self):
        for v in ("front", "persp"):
            sc, a, _b = two()
            d = self.drag(sc, [a], "move", "x", cam(v), (60, 0, 0), (95, 0, 0))
            np.testing.assert_allclose(d.amount, [35, 0, 0], atol=1e-6)
            self.assertAlmostEqual(SC.node(sc, a)["matrix"][0][3], 35, places=5)
            d.cancel()
            self.assertEqual(SC.node(sc, a)["matrix"], np.eye(4).tolist())
            d = self.drag(sc, [a], "move", "xy", cam(v), (20, 20, 0), (50, -30, 0))
            np.testing.assert_allclose(d.amount, [30, -50, 0], atol=1e-6)

    def test_magnet_to_other_objects_and_the_grid(self):
        sc, a, _b = two()
        d = self.drag(sc, [a], "move", "x", cam(), (0, 0, 0), (197, 0, 0), True, step=10)
        self.assertEqual((d.amount[0], d.guides), (200.0, [(0, 250.0)]))       # su lado derecho con el izquierdo del otro
        d = self.drag(sc, [a], "move", "x", cam(), (0, 0, 0), (123, 0, 0), True, step=10)
        self.assertEqual(SC.node(sc, a)["matrix"][0][3], 320.0)                # 200 de antes + 120
        d = self.drag(sc, [a], "move", "y", cam(), (0, 0, 0), (0, 47, 0), True, step=1)
        self.assertEqual(d.amount[1], 50.0)                                    # apoyado en el suelo

    def test_rotate(self):
        for v in ("top", "persp"):
            sc, _a, b = two()
            p = lambda g: (300 + 80 * math.sin(math.radians(g)), 0, 80 * math.cos(math.radians(g)))  # noqa: E731
            d = self.drag(sc, [b], "rotate", "y", cam(v), p(10), p(42))
            self.assertAlmostEqual(d.amount, 32, places=5)
            m = np.array(SC.node(sc, b)["matrix"])
            np.testing.assert_allclose(m[:3, 3], [300, 0, 0], atol=1e-6)       # sobre su centro
            np.testing.assert_allclose(m[:3, :3] @ [0, 0, 1], [math.sin(math.radians(32)), 0, math.cos(math.radians(32))], atol=1e-6)
            d = self.drag(sc, [b], "rotate", "y", cam(v), p(10), p(42), True)
            self.assertEqual(d.amount, 30.0)
        d = self.drag(sc, [b], "rotate", "x", cam("front"), (300, 0, 0), (330, 30, 0))      # de canto también gira
        self.assertNotEqual(d.amount, 0)

    def test_scale(self):
        sc, _a, b = two()
        d = self.drag(sc, [b], "scale", "x", cam(), (350, 0, 0), (400, 0, 0))
        np.testing.assert_allclose(d.amount, [2, 1, 1], atol=1e-6)
        lo, hi = SC.bbox(sc, {b})
        np.testing.assert_allclose([lo[0], hi[0]], [200, 400], atol=1e-4)
        self.assertEqual(d.text(), "200 % · 200 mm")

    def test_typed_is_exact(self):
        sc, a, b = two()
        c = cam("persp")
        d = self.drag(sc, [a], "move", "x", c, (0, 0, 0), (33, 0, 0))
        for bad in ("", "abc", "--3", "x2"):
            self.assertFalse(d.typed(bad))
        self.assertTrue(d.typed("-12,5"))
        self.assertEqual(SC.node(sc, a)["matrix"][0][3], -12.5)
        d = self.drag(sc, [b], "rotate", "y", c, (300, 0, 80), (330, 0, 80))
        self.assertTrue(d.typed("90"))
        np.testing.assert_allclose(np.array(SC.node(sc, b)["matrix"])[:3, 0], [0, 0, -1], atol=1e-12)
        d = self.drag(sc, [b], "scale", "all", c, (300, 0, 0), (320, 0, 0))
        for text, size in (("250", 250), ("50%", 50), ("x1,5", 150), ("1.250,5", 1250.5)):
            self.assertTrue(d.typed(text))
            lo, hi = SC.bbox(sc, {b})
            np.testing.assert_allclose(hi - lo, size, atol=1e-6)
        self.assertFalse(d.typed("0"))
        self.assertFalse(self.drag(sc, [a], "move", "all", c, (0, 0, 0), (9, 0, 0)).typed("10"))

    def test_groups_and_local_axes(self):
        sc = one()
        kid = sc["nodes"][0]
        s = math.sqrt(0.5)
        g = SC.add_node(sc, None, "Grupo", [[2 * s, 0, 2 * s, 50], [0, 2, 0, 0], [-2 * s, 0, 2 * s, 0], [0, 0, 0, 1]])
        kid["parent"] = g
        before = np.array(SC.world_matrices(sc)[kid["id"]])
        d = self.drag(sc, [g, kid["id"]], "move", "x", cam(), (50, 0, 0), (90, 0, 0))
        self.assertEqual(d.ids, [g])                                           # el hijo va con su grupo, una vez
        np.testing.assert_allclose(SC.world_matrices(sc)[kid["id"]][:3, 3] - before[:3, 3], [40, 0, 0], atol=1e-6)
        d.cancel()
        d = self.drag(sc, [kid["id"]], "move", "x", cam(), (50, 0, 0), (90, 0, 0))    # solo el hijo, en mm del mundo
        np.testing.assert_allclose(SC.world_matrices(sc)[kid["id"]][:3, 3] - before[:3, 3], [40, 0, 0], atol=1e-6)
        d.cancel()
        ax = GZ.basis(sc, [kid["id"]], True)
        np.testing.assert_allclose(ax[:, 0], [s, 0, -s], atol=1e-9)
        d = GZ.Drag(sc, [kid["id"]], "scale", "x", cam(), W, H, 0, 0, ax)
        self.assertTrue(d.typed("400"))                                        # medía 200 en ese eje
        np.testing.assert_allclose(np.linalg.norm(SC.world_matrices(sc)[kid["id"]][:3, 0]), 4, atol=1e-6)

    def test_isolate(self):
        sc = one()
        g = SC.add_node(sc, None, "Grupo")
        a = sc["nodes"][0]
        a["parent"] = g
        b = SC.add_object(sc, solid(10), "Otro")
        c = SC.add_object(sc, solid(10), "Dentro", parent=a["id"])
        self.assertEqual(GZ.isolate(sc, [a["id"]]), {b})
        self.assertEqual({n["id"] for n in SC.visible_nodes(sc, GZ.isolate(sc, [c]))}, {g, a["id"], c})

    def test_numbers(self):
        self.assertEqual([GZ.number(t) for t in ("12,5", "1.250,5", "-3", ".5", "3.5", "", "-", "1e9", "nan")],
                         [12.5, 1250.5, -3, 0.5, 3.5, None, None, None, None])
        self.assertEqual([GZ.show(v) for v in (12.5, -0.0001, 1000)], ["12,5 mm", "0 mm", "1000 mm"])

    def test_cube(self):
        for v, face in (("front", "front"), ("right", "right"), ("top", "top"), ("back", "back"), ("left", "left")):
            c = cam(v)
            c.ortho = False
            self.assertEqual(OV.cube_hit(c, W, H, W - OV.CORNER, OV.CORNER), face)
        self.assertEqual(len(OV.cube_faces(cam("persp"), W, H)), 3)
        self.assertEqual(OV.cube_faces(cam("persp"), 100, 100), [])


@unittest.skipUnless((OFF := pbr.SceneOffscreen()).ok, "sin OpenGL 3.3")
class EnPantalla(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        OFF.close()

    def setUp(self):
        self.v = SceneViewer()
        self.addCleanup(self.v.deleteLater)
        self.addCleanup(self.v.release_gl)
        self.v.resize(W, H)
        self.sc, self.a, self.b = two()
        self.v.show()
        self.v.set_scene(self.sc)
        app.processEvents()
        self.out = []
        self.v.transformed.connect(self.out.append)

    def mouse(self, kind, p, mods=Qt.NoModifier):
        b = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        e = QMouseEvent(kind, QPointF(*map(float, p)), QPointF(*map(float, p)), b, Qt.LeftButton, mods)
        {QEvent.MouseButtonPress: self.v.mousePressEvent, QEvent.MouseMove: self.v.mouseMoveEvent,
         QEvent.MouseButtonRelease: self.v.mouseReleaseEvent}[kind](e)

    def key(self, k, text=""):
        self.v.keyPressEvent(QKeyEvent(QEvent.KeyPress, k, Qt.NoModifier, text))

    def arm(self):
        return next(o for o in self.v.handles(self.v.layout3d.main) if o["id"] == "x")["pts"]

    def test_drag_type_and_escape(self):
        self.v.select([self.a])
        self.v.set_tool("move")
        q = self.arm()
        self.mouse(QEvent.MouseButtonPress, q[1])
        self.mouse(QEvent.MouseMove, q[1] + (q[1] - q[0]) * 0.5, Qt.ControlModifier)
        self.assertGreater(SC.node(self.sc, self.a)["matrix"][0][3], 5)
        app.processEvents()
        self.key(Qt.Key_Escape)
        self.assertEqual((SC.node(self.sc, self.a)["matrix"][0][3], self.out), (0.0, []))
        self.mouse(QEvent.MouseButtonPress, q[1])
        self.mouse(QEvent.MouseMove, q[1] + (q[1] - q[0]) * 0.5)
        self.mouse(QEvent.MouseButtonRelease, q[1])
        for k in "12,59":
            self.key(Qt.Key_0, k)
        self.key(Qt.Key_Backspace)
        self.key(Qt.Key_Return)
        self.assertEqual([r["again"] for r in self.out], [False, True])
        self.assertEqual((self.out[1]["before"][self.a][0][3], self.out[1]["after"][self.a][0][3]), (0.0, 12.5))
        self.v.select([self.b])                                                # otro objeto: ya no hay nada que escribir
        self.key(Qt.Key_0, "5")
        self.assertEqual(self.v._text, "")

    def test_a_click_on_nothing_still_selects(self):
        self.v.set_tool("move")
        q, _ = GZ.project(self.v.layout3d.cams[self.v.layout3d.main], W, H, [300, 0, 0])
        self.mouse(QEvent.MouseButtonPress, q[0])
        self.mouse(QEvent.MouseButtonRelease, q[0])
        self.assertEqual(self.v.nodes, [self.b])

    def test_undo_drops_the_pending_typing(self):
        self.v.select([self.a])
        self.v.set_tool("scale")
        q = self.arm()
        self.mouse(QEvent.MouseButtonPress, q[1])
        self.mouse(QEvent.MouseMove, q[1] + 20)
        self.mouse(QEvent.MouseButtonRelease, q[1])
        self.assertFalse(self.v.type_amount("nada"))
        self.v.set_scene({**self.sc, "nodes": copy.deepcopy(self.sc["nodes"])}, refit=False)
        self.assertFalse(self.v.type_amount("20"))

    def test_measure_corner_to_corner(self):
        got = []
        self.v.measured.connect(got.append)
        self.v.set_tool("measure")
        c = self.v.layout3d.cams[self.v.layout3d.main]
        q, _ = GZ.project(c, W, H, [[-48.5, 49.5, 49.9], [49, 49.5, 49.9]])
        for p in q:
            self.mouse(QEvent.MouseButtonPress, p)
            self.mouse(QEvent.MouseButtonRelease, p)
        self.assertAlmostEqual(got[0]["mm"], 100, places=5)
        app.processEvents()
        self.key(Qt.Key_Escape)
        self.assertEqual((got[1], self.v.points), (None, []))

    def test_isolate_and_overlay(self):
        self.v.select([self.a])
        self.v.set_tool("rotate")
        self.v.isolate([self.a])
        self.assertTrue(self.v.isolated)
        app.processEvents()
        shot = self.v.grabFramebuffer()                                        # con lo de encima
        clean = self.v.grab_image(1.0)                                         # sin ello
        x, y = round(W - OV.CORNER), round(OV.CORNER)
        self.assertNotEqual(shot.pixelColor(x - 8, y + 4), clean.pixelColor(x - 8, y + 4))
        q, _ = GZ.project(self.v.layout3d.cams[self.v.layout3d.main], W, H, [300, 0, 0])
        self.assertIsNone(self.v.pick(*q[0]))
        self.v.isolate()
        self.assertIsNotNone(self.v.pick(*q[0]))

    def test_cube_click_turns_the_view(self):
        c = self.v.layout3d.cams[self.v.layout3d.main]
        name, q, _f = OV.cube_faces(c, W, H)[-1]
        self.mouse(QEvent.MouseButtonPress, q.mean(axis=0))
        self.mouse(QEvent.MouseButtonRelease, q.mean(axis=0))
        self.assertEqual((c.pitch, c.ortho), ({"top": 90.0}.get(name, 0.0), False))

    def test_xray_shows_what_is_inside(self):
        sc = one(solid(100), SC.material("matte", color="#FFFFFF"))
        p = solid(50)
        p["mat"] = SC.add_material(sc, SC.material("matte", color="#FF0000"))
        SC.add_object(sc, p, "Dentro")
        a, b = (OFF.render(sc, size=QSize(200, 200), opts={"xray": x, "grid": False, "edges": False}).pixelColor(100, 105) for x in (False, True))
        self.assertLess(a.red() - a.green(), 20)
        self.assertGreater(b.red() - b.green(), 20)


if __name__ == "__main__":
    unittest.main()
