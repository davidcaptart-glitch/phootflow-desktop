"""El reflejo en el suelo (`render3d.reflection`), con escenas dibujadas."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
from render3d import pbr, scene as SC, shots as SH, still as ST  # noqa: E402

OFF = pbr.SceneOffscreen()
W, H = 240, 180


def scene(glow="#00FF40", lift=0.0) -> dict:
    """Un cartel que brilla, de pie en el suelo (y = 0): 40 mm de ancho y 40 de alto."""
    sc = SC.new_scene()
    sc["env"] = SC.environment({"strength": 0.0, "bg": "#000000"})
    p = np.array([[-20, 0, 0], [20, 0, 0], [20, 40, 0], [-20, 40, 0]], float) + [0, lift, 0]
    m = SC.add_material(sc, SC.material(color="#000000", emissive=glow, emissive_strength=1.0, double_sided=True, roughness=1.0))
    SC.add_object(sc, SC.prim(p, np.array([[0, 1, 2], [0, 2, 3]]), mat=m), "Cartel")
    return sc


def shot(sc, **kw) -> dict:
    s = SH.new(sc, size=[W, H], focal=85)
    s["view"].update(pitch=12.0, dist=s["view"]["dist"] * 2.2, target=[0.0, 0.0, 0.0])
    return SH.clean({**s, "auto": False, **kw})


def img(sc, s, n=16) -> np.ndarray:
    im = ST.render(OFF, sc, s, n).convertToFormat(QImage.Format_RGBA8888)
    return ST._pixels(im, 4).astype(int)


class Datos(unittest.TestCase):
    def test_nothing_is_written_until_used(self):
        self.assertFalse({"mirror", "mirror_blur"} & set(SH.clean({"mirror": 0, "mirror_blur": 50})))
        s = SH.clean({"mirror": 400})
        self.assertEqual((s["mirror"], s["mirror_blur"]), (100, SH.MIRROR_BLUR))
        self.assertEqual(SH.clean({"mirror": 30, "mirror_blur": 0})["mirror_blur"], 0)


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Imagen(unittest.TestCase):
    def test_without_it_the_image_is_the_same(self):
        sc = scene()
        np.testing.assert_array_equal(img(sc, shot(sc)), img(sc, shot(sc, mirror=0)))

    def test_what_stands_on_the_floor_is_seen_upside_down(self):
        sc = scene()
        a, b = img(sc, shot(sc)), img(sc, shot(sc, mirror=60, mirror_blur=0))
        c = W // 2
        self.assertLess(a[H // 2 + 12, c, 1], 5)
        self.assertGreater(b[H // 2 + 12, c, 1], 40)                      # debajo, su reflejo
        self.assertGreater(b[H // 2 + 12, c, 1], 3 * b[H // 2 + 12, c, 0])
        np.testing.assert_allclose(b[H // 2 - 12, c], a[H // 2 - 12, c], atol=2)      # el cartel no cambia
        self.assertLess(b[H // 2 + 12, 5, 1], 5)

    def test_more_is_brighter(self):
        sc = scene()
        v = [img(sc, shot(sc, mirror=k, mirror_blur=0))[H // 2 + 12, W // 2, 1] for k in (15, 45, 100)]
        self.assertTrue(v[0] < v[1] < v[2], v)

    def test_blur_grows_with_the_height(self):
        """Difuminado: junto al suelo el borde sigue firme y arriba se deshace."""
        sc = scene()
        b = img(sc, shot(sc, mirror=100, mirror_blur=100), 64)

        def edge(row):                                                    # cuántos píxeles tarda en apagarse
            line = b[row, :, 1]
            top = line.max()
            return int(((line > top * .1) & (line < top * .9)).sum())
        rows = np.flatnonzero(b[H // 2 + 3:, W // 2, 1] > 30) + H // 2 + 3
        self.assertGreater(edge(rows[int(len(rows) * .7)]), edge(rows[1]) + 2)

    def test_from_below_the_floor_there_is_none(self):
        sc = scene()
        s = shot(sc)
        s["view"]["pitch"] = -20.0
        np.testing.assert_array_equal(img(sc, s), img(sc, SH.clean({**s, "mirror": 80})))

    def test_over_transparent_it_keeps_its_alpha(self):
        sc = scene()
        b = img(sc, shot(sc, mirror=60, mirror_blur=0, transparent=True))
        self.assertTrue(20 < b[H // 2 + 12, W // 2, 3] < 250)
        self.assertEqual(b[2, 2, 3], 0)


if __name__ == "__main__":
    unittest.main()
