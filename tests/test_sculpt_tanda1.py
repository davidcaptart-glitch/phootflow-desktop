"""SCULPT, tanda 1 de las fichas 3D: la silueta, llevar a IMPRESIÓN 3D y aclarar aristas al pintar."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np  # noqa: E402
from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import views as VW  # noqa: E402
from tests.test_render3d_viewer import ball, one  # noqa: E402

OFF = pbr.SceneOffscreen()


def tearDownModule():
    OFF.close()


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Silueta(unittest.TestCase):
    def shot(self, sc, **opts):
        c = VW.ViewCamera("persp")
        c.fit((np.full(3, -60.0), np.full(3, 60.0)), 1.0)
        im = OFF.render(sc, c, QSize(160, 160), opts=opts).convertToFormat(QImage.Format_RGBA8888)
        return np.frombuffer(im.constBits(), np.uint8).reshape(160, 160, 4).astype(int)

    def test_black_on_white_whatever_it_is_made_of(self):
        sc = one(ball(50, 32), SC.material("matte", color="#D04060"))
        seen = self.shot(sc, mode="shape", grid=True, edges=True)[..., :3].sum(-1)
        self.assertLess(seen[80, 80], 60)
        self.assertGreater(seen[4, 4], 700)
        mid = ((seen > 60) & (seen < 700)).mean()                       # solo el borde, suavizado
        self.assertLess(mid, 0.05)
        glass = one(ball(50, 32), SC.material("glass"))
        np.testing.assert_allclose(self.shot(glass, mode="shape")[..., :3].sum(-1), seen, atol=30)

    def test_the_other_looks_do_not_change(self):
        self.assertEqual(list(pbr.MODES)[:4], ["shaded", "clay", "hidden", "wire"])


if __name__ == "__main__":
    unittest.main()
