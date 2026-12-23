"""La tinta bajo la piel: el color, la escena de partida intacta y, con OpenGL (QT_QPA_PLATFORM=windows), que los poros siguen encima."""
import copy
import os
import sys
import unittest

import tests._qt_env  # noqa: F401
import cv2
import numpy as np
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = QApplication.instance() or QApplication([])

from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import shots as SH  # noqa: E402
from render3d import still  # noqa: E402
from render3d.views import ViewCamera  # noqa: E402
from tattoo import ink as I  # noqa: E402
from tattoo.surface import from_scene  # noqa: E402
from tests import tattoo_shapes as T  # noqa: E402

OFF = pbr.SceneOffscreen()
FRONT = ((0, 0, 500), (0, 0, -1))


def arm(tone="3"):
    sc = SC.new_scene()
    mid = I.add_skin(sc, I.skin(I.TONES[tone]))
    SC.add_object(sc, SC.prim(*T.forearm(), mat=mid), "Antebrazo")
    s = from_scene(sc)
    return sc, s, s.lay(s.hit(*FRONT), 40, 40)


def solid(rgb, a=255, n=400):
    im = np.zeros((n, n, 4), np.uint8)
    im[...] = (*rgb, a)
    return im


class Colour(unittest.TestCase):
    def tone(self, t):
        return I.lin(I._rgb(I.TONES[t]))[None].astype(float)

    def test_sin_tinta_es_la_piel(self):
        for t in I.TONES:
            np.testing.assert_allclose(I.under(self.tone(t), np.ones((1, 3)), np.zeros((1, 1))), self.tone(t))

    def test_el_negro_no_es_negro_del_todo_y_tira_a_azul(self):
        c = I.under(self.tone("1"), np.zeros((1, 3)), np.ones((1, 1)))[0]
        self.assertTrue((c > 0.005).all() and (c < 0.05).all())
        self.assertGreater(c[2] / c[0], self.tone("1")[0, 2] / self.tone("1")[0, 0])

    def test_los_colores_se_apagan_en_piel_oscura_y_nunca_brillan_mas_que_la_piel_sin_melanina(self):
        full = np.ones((1, 1))
        for rgb in ((1, 1, 1), (1, 0, 0), (1, 0.8, 0)):
            v = [I.under(self.tone(t), np.array([rgb], float), full)[0].max() for t in "123456"]
            self.assertEqual(v, sorted(v, reverse=True))
            self.assertLess(v[-1], 0.35 * v[0])
        self.assertGreater(I.under(self.tone("1"), np.zeros((1, 3)), full).max(), 0)

    def test_mas_tinta_mas_oscuro(self):
        k = np.linspace(0, 1, 6)[:, None]
        c = I.under(np.repeat(self.tone("3"), 6, axis=0), np.zeros((6, 3)), k)
        self.assertTrue((np.diff(c, axis=0) < 0).all())


class Scene(unittest.TestCase):
    def test_no_toca_la_escena_de_partida_ni_pierde_piel(self):
        sc, s, p = arm()
        before = copy.deepcopy(sc)
        out = I.tattooed(sc, s, [(p, solid((0, 0, 0)), 1.0)], 6)
        self.assertEqual(before["nodes"], sc["nodes"])
        self.assertEqual(before["materials"], sc["materials"])
        self.assertEqual(set(before["textures"]), set(sc["textures"]))
        a, b = sc["meshes"][sc["nodes"][0]["mesh"]]["prims"], out["meshes"][out["nodes"][0]["mesh"]]["prims"]
        self.assertEqual((len(a), len(b)), (1, 2))
        self.assertEqual(len(a[0]["tri"]), len(b[0]["tri"]) + len(b[1]["tri"]))

    def test_sin_capas_o_transparentes_se_queda_igual(self):
        sc, s, p = arm()
        out = I.tattooed(sc, s, [(p, solid((0, 0, 0)), 0.0)], 6)
        self.assertEqual(len(out["meshes"][out["nodes"][0]["mesh"]]["prims"]), 1)

    def test_la_textura_lleva_la_tinta_a_su_tamano(self):
        sc, s, p = arm()
        out = I.tattooed(sc, s, [(p, solid((0, 0, 0)), 1.0)], 6)
        pr = out["meshes"][out["nodes"][0]["mesh"]]["prims"][1]
        m = out["materials"][pr["mat"]]
        im = cv2.imdecode(np.frombuffer(out["textures"][m["maps"]["base"]]["data"], np.uint8), 1)
        h, w = im.shape[:2]
        uv = pr["uv"][pr["tri"]] * [w, h]
        e, g = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
        q = pr["pos"][pr["tri"]]
        real = np.linalg.norm(np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]), axis=1).sum() / 2
        flat = np.abs(e[:, 0] * g[:, 1] - e[:, 1] * g[:, 0]).sum() / 2
        self.assertAlmostEqual(flat / real / 36, 1, delta=0.05)                              # 6 px por mm
        c = uv.mean(axis=1).astype(int)
        dark = im[c[:, 1], c[:, 0]].max(axis=1) < 90
        area = np.linalg.norm(np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]), axis=1) / 2
        self.assertAlmostEqual(area[dark].sum(), 1600, delta=80)


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Picture(unittest.TestCase):
    def shot(self, sc, half, size=(420, 420), at=(0, 0, 40)):
        sc["lights"] = [SC.light("directional", dir=[0.8, -0.3, -0.5], intensity=0.8)]
        sc["env"] = SC.environment({"kind": "studio", "strength": 0.4, "bg": "#20242C"})
        c = ViewCamera()
        c.fit((np.array(at) - half, np.array(at) + half), 1)
        c.yaw, c.pitch = 0, 0
        im = still.render(OFF, sc, SH.new(sc, size=list(size), view=c.state()), 4).convertToFormat(QImage.Format_RGB888)
        a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3]
        return a.reshape(im.height(), im.width(), 3).astype(np.float32)

    def test_la_union_no_se_ve(self):
        """Con un dibujo transparente, la piel sale igual que sin tatuaje."""
        sc, s, p = arm()
        a = self.shot(copy.deepcopy(sc), 60)
        b = self.shot(I.tattooed(sc, s, [(p, solid((0, 0, 0), 0), 1.0)], 8), 60)
        self.assertLess(np.abs(cv2.blur(a, (5, 5)) - cv2.blur(b, (5, 5))).max(), 4)

    def test_los_poros_siguen_encima_de_la_tinta(self):
        """El relieve fino mueve la luz igual con tinta que sin ella: el brillo va por encima."""
        sc, s, p = arm()

        def fine(img):
            y = I.lin(img / 255).mean(axis=2)[100:320, 100:320]
            return float((y - cv2.GaussianBlur(y, (0, 0), 6)).std()), float(y.mean())

        skin, bright = fine(self.shot(copy.deepcopy(sc), 8))
        ink, dark = fine(self.shot(I.tattooed(sc, s, [(p, solid((0, 0, 0)), 1.0)], 10), 8))
        self.assertLess(dark, 0.35 * bright)
        self.assertGreater(ink / dark, 0.6 * skin / bright)


if __name__ == "__main__":
    unittest.main()
