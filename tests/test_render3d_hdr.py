"""Entornos 360°: leer .hdr, sol aparte, fuerza de partida, orientación, luz difusa y reflejos mates.
Las de OpenGL se saltan sin él; para pasarlas, QT_QPA_PLATFORM=windows."""
import os
import random
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from render3d import hdr as HD  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d.views import ViewCamera  # noqa: E402
from tests.test_render3d_scene import ball  # noqa: E402

app = QApplication.instance() or QApplication([])
OFF = pbr.SceneOffscreen()


def tearDownModule():
    OFF.close()


def enc(rgb: np.ndarray, ext=".hdr") -> bytes:
    return cv2.imencode(ext, rgb[..., ::-1].astype(np.float32))[1].tobytes()


def sky(sun=True, w=512) -> np.ndarray:
    """Cielo azul sobre suelo oscuro, con un sol pequeño a la derecha (u = 0,75) y a 45°."""
    a = np.zeros((w // 2, w, 3), np.float32)
    a[: w // 4] = 0.3, 0.5, 1.0
    a[w // 4:] = 0.2, 0.18, 0.15
    if sun:
        y, x = w // 8, w * 3 // 4
        a[y - 2: y + 2, x - 2: x + 2] = 9000, 8000, 6000
    return a


class Foto(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.doc = SD.new_doc()
        self.blobs = SD.STORE.blobs(self.dir, self.doc["id"])

    def file(self, data, name="cielo.hdr"):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def test_directions(self):
        for uv, d in (((0.5, 0.5), (0, 0, -1)), ((0.75, 0.5), (1, 0, 0)), ((0.25, 0.5), (-1, 0, 0)), ((0.3, 0), (0, 1, 0))):
            np.testing.assert_allclose(HD.direction(*uv), d, atol=1e-9)

    def test_the_sun_becomes_a_light(self):
        got = HD.set_photo(self.doc, self.blobs, self.file(enc(sky())))
        np.testing.assert_allclose(got["sun"]["dir"], [0.7071, 0.7071, 0], atol=0.02)
        li = self.doc["lights"][0]
        np.testing.assert_allclose(li["dir"], [-0.7071, -0.7071, 0], atol=0.02)
        self.assertGreater(li["intensity"], 0.5)
        om = 16 * (2 * np.pi / 512) ** 2 * np.sin(np.pi / 4)
        self.assertAlmostEqual(got["sun"]["lux"] / (om * (np.array([9000, 8000, 6000]) @ [0.2126, 0.7152, 0.0722])), 1, delta=0.05)
        self.assertLess(HD.clipped(HD.decode(enc(sky())), self.doc["env"]["clip"]).max(), 20)
        HD.rotate(self.doc, 90)
        np.testing.assert_allclose(self.doc["lights"][0]["dir"], [0, -0.7071, 0.7071], atol=0.02)
        self.assertEqual(SD.normalize(self.doc)["env"], self.doc["env"])
        HD.set_photo(self.doc, self.blobs, self.file(enc(sky(False)), "otro.hdr"))          # sin sol: se va el de antes
        self.assertEqual((self.doc["lights"], len(self.doc["textures"]), self.doc["env"]["clip"]), ([], 1, 0.0))
        HD.clear(self.doc)
        self.assertEqual((self.doc["textures"], self.doc["env"]["kind"]), ({}, "studio"))

    def test_any_photo_starts_with_similar_light(self):
        k = []
        for f in (0.01, 1, 300):
            HD.set_photo(self.doc, self.blobs, self.file(enc(sky(False) * f)))
            k.append(self.doc["env"]["strength"] * f)
        np.testing.assert_allclose(k, k[1], rtol=0.03)

    def test_big_ones_are_reduced(self):
        HD.set_photo(self.doc, self.blobs, self.file(enc(sky(True, 5000))))
        t = self.doc["textures"][self.doc["env"]["texture"]]
        self.assertEqual(HD.decode(self.blobs.tex(t["file"], t["mime"])["data"]).shape, (2048, 4096, 3))

    def test_what_is_not_a_360_photo(self):
        good = enc(sky(True, 64))
        head = good.index(b"-Y 32")
        for bad in (b"", bytes(400), b"hola", good[:head + 12], good.replace(b"-Y 32 +X 64", b"-Y 99999 +X 99999"), enc(sky()[:, :300])):
            with self.assertRaises(ValueError):
                HD.set_photo(self.doc, self.blobs, self.file(bad))
        self.assertEqual(self.doc["env"]["kind"], "studio")
        rnd = random.Random(1)
        for _ in range(25):
            b = bytearray(good)
            for _ in range(rnd.randint(1, 8)):
                b[rnd.randrange(len(b))] = rnd.randrange(256)
            try:
                a = HD.decode(bytes(b))
                self.assertTrue(np.isfinite(a).all())
            except ValueError:
                pass


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Pintado(unittest.TestCase):
    def shot(self, rgb, mat=None, strength=1.0, view="front", **env) -> np.ndarray:
        sc = SC.new_scene()
        t = SC.add_texture(sc, enc(rgb), HD.MIME)
        sc["env"] = SC.environment({"kind": "photo", "texture": t, "strength": strength, **env})
        p = ball(50, 48)
        p["mat"] = SC.add_material(sc, mat or SC.material("chrome", color="#FFFFFF", roughness=0.0))
        SC.add_object(sc, p)
        c = ViewCamera(view)
        c.ortho, c.fov, c.radius = False, 60, 100.0
        c.target, c.dist = np.zeros(3), 173.2
        img = OFF.render(sc, c, QSize(200, 200), opts={"grid": False, "edges": False}).convertToFormat(QImage.Format_RGB888)
        self.assertEqual(OFF.r.err, "")
        return np.frombuffer(img.constBits(), np.uint8).reshape(200, img.bytesPerLine())[:, :600].reshape(200, 200, 3).astype(int)

    def marks(self):
        """Rojo hacia +X, verde hacia −X, azul hacia arriba, blanco al fondo (−Z)."""
        a = np.full((128, 256, 3), 0.05, np.float32)
        a[44:84, 172:212], a[44:84, 44:84], a[:24], a[54:74, 118:138] = (1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1)
        return a

    def test_background_and_reflections_are_the_right_way_round(self):
        a = self.shot(self.marks())
        self.assertGreater(a[8, 100].min(), -1)
        ball_right, ball_left, ball_top = a[100, 100 + 38], a[100, 100 - 38], a[100 - 38, 100]
        self.assertGreater(ball_right[0], ball_right[1] + 80)               # el rojo está a la derecha y se refleja ahí
        self.assertGreater(ball_left[1], ball_left[0] + 80)
        self.assertGreater(ball_top[2], ball_top[0] + 80)
        r = self.shot(self.marks(), view="right")                           # desde +X se ve el fondo de −X: verde
        self.assertGreater(r[100, 4][1], -1)
        turned = self.shot(self.marks(), rotation=180)
        self.assertGreater(turned[100, 138][1], turned[100, 138][0] + 80)

    def test_even_light_gives_the_color_back(self):
        """Con la misma luz por todas partes, lo mate se ve de su color y el fondo de la luz: no se gana ni se pierde."""
        flat = np.full((64, 128, 3), 0.5, np.float32)
        a = self.shot(flat, SC.material(color="#BCBCBC", roughness=1.0, ior=1.0))          # refleja la mitad
        same = self.shot(np.full((64, 128, 3), 0.25, np.float32), SC.material(color="#FFFFFF", roughness=1.0, ior=1.0))
        self.assertLess(np.abs(a[100, 100] - same[100, 100]).max(), 5)
        self.assertLess(np.abs(same[100, 100] - same[3, 3]).max(), 4)
        for rough in (0.0, 0.1, 0.3, 0.6, 1.0):
            m = self.shot(flat, SC.material("chrome", color="#FFFFFF", roughness=rough))
            self.assertGreater(m[100, 100, 1], m[3, 3, 1] * (0.9 if rough < 0.7 else 0.75) - 8, rough)

    def test_rougher_is_blurrier_without_jumps(self):
        a = sky(False, 256)
        spread = []
        for rough in (0.0, 0.1, 0.2, 0.4, 0.7, 1.0):
            s = self.shot(a, SC.material("chrome", color="#FFFFFF", roughness=rough))
            spread.append(np.abs(np.diff(s[60:140, 100, 2])).max())
        self.assertEqual(spread, sorted(spread, reverse=True))
        self.assertGreater(spread[0], spread[-1] * 4)

    def test_a_damaged_photo_leaves_the_studio(self):
        sc = SC.new_scene()
        sc["env"] = SC.environment({"kind": "photo", "texture": SC.add_texture(sc, bytes(100), HD.MIME)})
        p = ball(50, 24)
        p["mat"] = SC.add_material(sc, SC.material("matte"))
        SC.add_object(sc, p)
        self.assertGreater(OFF.render(sc, size=QSize(100, 100)).pixelColor(50, 50).lightness(), 60)


if __name__ == "__main__":
    unittest.main()
