"""render3d: cámara, picking, cargadores y pintor de superficies duras; y que FASHION usa lo mismo."""
import math
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from render3d import camera as RC  # noqa: E402
from render3d import loaders as RL  # noqa: E402
from render3d import pick as RP  # noqa: E402

app = QApplication.instance() or QApplication([])


def cube(size=1000.0, color="#C02020") -> dict:
    """Cubo por piezas (una por cara), con las normales hacia fuera."""
    h, pieces = size / 2, {}
    for name, n, a, b in (("front", (0, 0, 1), (1, 0, 0), (0, 1, 0)), ("back", (0, 0, -1), (-1, 0, 0), (0, 1, 0)),
                          ("left", (1, 0, 0), (0, 0, -1), (0, 1, 0)), ("right", (-1, 0, 0), (0, 0, 1), (0, 1, 0)),
                          ("top", (0, 1, 0), (1, 0, 0), (0, 0, -1)), ("bottom", (0, -1, 0), (1, 0, 0), (0, 0, 1))):
        n, a, b = (np.array(v, float) for v in (n, a, b))
        pos = np.array([(n + s * a + t * b) * h for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
        pieces[name] = {"pos": pos, "nrm": np.tile(n, (4, 1)), "tri": np.array([[0, 1, 2], [0, 2, 3]]),
                        "uv": np.array([[-h, -h], [h, -h], [h, h], [-h, h]]), "face": None, "shading": "paint",
                        "color": color}
    return {"pieces": pieces, "bbox": (np.full(3, -h), np.full(3, h)), "floor_y": -h}


class Camara(unittest.TestCase):
    def test_center_and_axes(self):
        cam = RC.Camera()
        cam.pitch = 0
        cam.fit(cube()["bbox"])
        proj, view = cam.matrices(1.5)
        c = proj @ view @ np.array([0, 0, 0, 1.0])
        np.testing.assert_allclose(c[:2] / c[3], 0, atol=1e-9)
        right = proj @ view @ np.array([100, 0, 0, 1.0])
        self.assertGreater(right[0], 0)                 # con yaw 0 se mira desde +Z: +X a la derecha
        cam.yaw = 90
        np.testing.assert_allclose(cam.eye(), [cam.dist, 0, 0], atol=1e-6)

    def test_ray_goes_through_the_pixel(self):
        cam = RC.Camera()
        cam.yaw, cam.pitch = 33, 12
        cam.fit(cube()["bbox"])
        o, d = cam.ray(210, 70, 400, 300)
        proj, view = cam.matrices(400 / 300)
        q = proj @ view @ np.append(o + d * 0.4, 1.0)
        self.assertAlmostEqual((q[0] / q[3] + 1) * 200, 210, places=5)
        self.assertAlmostEqual((1 - q[1] / q[3]) * 150, 70, places=5)

    def test_fov_keeps_framing(self):
        cam = RC.Camera()
        cam.fit(cube()["bbox"])
        a = math.tan(math.radians(cam.fov) / 2) * cam.dist
        cam.set_fov(55)
        self.assertAlmostEqual(math.tan(math.radians(cam.fov) / 2) * cam.dist, a, places=6)

    def test_fashion_shares_it(self):
        import fashion_gl as GL
        self.assertIs(GL.Camera, RC.Camera)
        self.assertIs(GL.look_at, RC.look_at)


class Picking(unittest.TestCase):
    def test_first_hit_uv_and_skip(self):
        m = cube()
        pid, uv, dist = RP.pick(m, (100, -50, 3000), (0, 0, -7))
        self.assertEqual(pid, "front")
        np.testing.assert_allclose(uv, (100, -50), atol=1e-6)
        self.assertAlmostEqual(dist, 2500)
        self.assertEqual(RP.pick(m, (100, -50, 3000), (0, 0, -1), skip={"front"})[0], "back")
        self.assertIsNone(RP.pick(m, (900, 0, 3000), (0, 0, -1)))
        self.assertIsNone(RP.pick(m, (0, 0, 0), (0, 0, 0)))


class Cargadores(unittest.TestCase):
    def test_glb_round_trip_and_damage(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "a.glb")
            RL.write_glb(p, {"panel:x": {"pos": np.eye(3) * 2, "tri": [[0, 1, 2]]}})
            d = RL.load(p)
            np.testing.assert_allclose(d["nodes"]["panel:x"]["pos"], np.eye(3) * 2)
            self.assertEqual(d["skipped"], [])
            for bad in (b"", b"glTF" + b"\0" * 40, b"nada de esto es un glb, de verdad"):
                with open(p, "wb") as f:
                    f.write(bad)
                with self.assertRaises(ValueError):
                    RL.load(p)

    def test_obj_groups_and_negative_indices(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "a.obj")
            with open(p, "w", encoding="utf-8") as f:
                f.write("v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\ng quad\nf 1/1 2/2 3/3 4/4\ng tri\nf -4 -3 -2\n")
            d = RL.load(p)["nodes"]
            self.assertEqual(len(d["quad"]["tri"]), 2)
            np.testing.assert_allclose(d["tri"]["pos"], [[0, 0, 0], [1, 0, 0], [1, 1, 0]])
        with self.assertRaises(ValueError):
            RL.load("x.stl")

    def test_vertex_normals(self):
        n = RL.vertex_normals(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.0]]), np.array([[0, 1, 2]]))
        np.testing.assert_allclose(n, [[0, 0, 1]] * 3)


class Superficies(unittest.TestCase):
    """Necesita OpenGL 3.3 (con `offscreen` puede no haberlo: QT_QPA_PLATFORM=windows)."""

    @classmethod
    def setUpClass(cls):
        from render3d import surface
        cls.off = surface.SurfaceOffscreen()
        if not cls.off.ok:
            raise unittest.SkipTest("sin OpenGL 3.3: " + str(cls.off.err))

    @classmethod
    def tearDownClass(cls):
        cls.off.close()

    def shot(self, **kw):
        img = self.off.render(cube(), size=QSize(200, 150), view={"yaw": 0, "pitch": 0, "fov": 30}, **kw)
        c = img.pixelColor(100, 75)
        return c.red(), c.green(), c.blue()

    def test_color_look_hidden_selected(self):
        r, g, b = self.shot()
        self.assertGreater(r, g + 40)
        r, g, b = self.shot(looks={"front": {"color": "#2040D0"}})
        self.assertGreater(b, r + 40)
        self.assertNotEqual(self.shot(selected=["front"]), self.shot())
        everything = list(cube()["pieces"])
        self.assertNotEqual(self.shot(hidden=everything), self.shot())


if __name__ == "__main__":
    unittest.main()
