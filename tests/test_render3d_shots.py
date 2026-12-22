"""Tomas: objetivo, proporción, profundidad de campo y el marco del visor. Las de pantalla, con QT_QPA_PLATFORM=windows."""
import math
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from render3d import gizmo as GZ  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import shots as SH  # noqa: E402
from render3d.viewer import SceneViewer  # noqa: E402
from tests.test_render3d_viewer import one, solid  # noqa: E402

app = QApplication.instance() or QApplication([])
BOX = np.array([[x, y, z] for x in (-50, 50) for y in (-50, 50) for z in (-50, 50)], float)


def at(s, pts=BOX):
    """Los puntos en fracción del encuadre de la toma."""
    w, h = s["size"]
    return GZ.project(SH.camera(s), w, h, pts)[0] / [w, h]


class Tomas(unittest.TestCase):
    def test_lens_angles(self):
        self.assertAlmostEqual(SH.fov(50, (3000, 2000)), 26.99, places=2)        # los de una cámara de fotograma completo
        self.assertAlmostEqual(SH.fov(50, (2000, 3000)), 39.60, places=2)
        self.assertAlmostEqual(SH.fov(24, (3000, 2000)), 53.13, places=2)

    def test_new_shot_frames_the_object(self):
        for size in ((3000, 3750), (1920, 1080), (1080, 1920)):
            q = at(SH.new(one(), size=size))
            self.assertTrue((q > 0).all() and (q < 1).all())
            self.assertGreater(np.ptp(q, axis=0).max(), 0.75)

    def test_changing_the_lens_keeps_the_size(self):
        s = SH.new(one(), focal=50)
        w = SH.camera(s)
        half = w.half
        SH.set_focal(s, 200)
        self.assertAlmostEqual(SH.camera(s).half, half)
        self.assertAlmostEqual(SH.camera(s).dist, w.dist * 4, places=3)
        SH.set_focal(s, 100, keep=False)
        self.assertAlmostEqual(SH.camera(s).half, half * 2)

    def test_changing_the_ratio_cuts_nothing(self):
        s = SH.new(one(), size=(3000, 3000))
        for r in ("9:16", "16:9", "4:5"):
            SH.set_size(s, *SH.ratio_size(r))
            q = at(s)
            self.assertTrue((q > 0).all() and (q < 1).all(), r)
        self.assertEqual(SH.ratio_size("4:5"), [3000, 3750])
        self.assertEqual(SH.ratio_size("16:9", 1920), [1920, 1080])

    def test_trying_ratios_comes_back(self):
        """Primero el ancho y luego el alto, o probar formatos: al volver al de partida, el mismo encuadre."""
        s = SH.new(one(), size=(3000, 3750))
        d = SH.camera(s).dist
        SH.set_size(s, 800, 3750)
        self.assertGreater(SH.camera(s).dist, d * 2)
        SH.set_size(s, 800, 1000)
        self.assertAlmostEqual(SH.camera(s).dist, d, delta=d * 1e-6)
        SH.set_size(s, 1000, 400)
        c = SH.camera(s)
        c.dist *= 2                                                          # la mueve el fotógrafo: ese es el encuadre nuevo
        s["view"] = c.state()
        SH.set_size(s, 1000, 500)
        SH.set_size(s, 1000, 400)
        self.assertAlmostEqual(SH.camera(s).half, c.half, delta=c.half * 1e-6)

    def test_depth_of_field(self):
        s = SH.new(one(), focal=85)
        self.assertIsNone(SH.depth_of_field(s))
        c = SH.camera(s)
        c.dist = 2000
        s["view"], s["fstop"] = c.state(), 2.8
        near, far = SH.depth_of_field(s)
        self.assertAlmostEqual(near, 1955.6, delta=1)                             # 85 mm, f/2,8, a 2 m
        self.assertAlmostEqual(far, 2045.5, delta=1)
        s["fstop"] = 5.6
        self.assertGreater(SH.depth_of_field(s)[1], far)
        s["focal"], s["fstop"] = 24, 16
        self.assertEqual(SH.depth_of_field(s)[1], math.inf)
        s["focus"] = (c.eye() - c.axes()[2] * 500).tolist()
        self.assertAlmostEqual(SH.lens(s)[1], 500, places=6)

    def test_clean_and_saved(self):
        s = SH.clean({"focal": "x", "fstop": -3, "focus": [1, 2], "size": [1, 1e9], "propio": 7})
        self.assertEqual((s["focal"], s["fstop"], s["focus"], s["size"], s["propio"]), (85.0, 0.0, None, [16, 8192], 7))
        with tempfile.TemporaryDirectory() as cfg:
            doc = SD.new_doc()
            a, b = SH.add(doc, SH.new(one())), SH.add(doc, SH.new(one(), focal=35))
            self.assertEqual([x["name"] for x in doc["shots"]], ["Toma", "Toma 2"])
            SD.STORE.save(cfg, doc)
            back = SD.STORE.open(cfg, doc["id"])[0]
            self.assertEqual(back["shots"], doc["shots"])
            self.assertEqual((SH.get(back, b)["focal"], SH.get(back, a)["focal"]), (35.0, 85.0))


@unittest.skipUnless((OFF := pbr.SceneOffscreen()).ok, "sin OpenGL 3.3")
class Marco(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        OFF.close()

    def test_the_frame_shows_exactly_the_shot(self):
        v = SceneViewer()
        self.addCleanup(v.deleteLater)
        self.addCleanup(v.release_gl)
        v.resize(900, 500)
        v.show()
        v.set_scene(one(solid(100)))
        app.processEvents()
        s = SH.new(v.sc, size=(1000, 1250))
        v.set_shot(s)
        for size in ((900, 500), (400, 700)):
            v.resize(*size)
            app.processEvents()
            v.grabFramebuffer()
            x, y, w, h = SH.frame_rect(v.width(), v.height(), s["size"])
            q, _ = GZ.project(v.layout3d.cams[v.layout3d.main], v.width(), v.height(), BOX)
            np.testing.assert_allclose((q - [x, y]) / [w, h], at(s), atol=1e-6)
        back = SH.clean({**s, "view": v.shot_view()})
        np.testing.assert_allclose(at(back), at(s), atol=1e-9)
        v.fit()
        q = at({**s, "view": v.shot_view()})
        self.assertTrue((q > 0).all() and (q < 1).all())
        half = v.layout3d.cams[v.layout3d.main].half
        v.set_shot(None)
        self.assertAlmostEqual(v.layout3d.cams[v.layout3d.main].half, half)


if __name__ == "__main__":
    unittest.main()
