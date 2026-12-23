"""scene_compose (motor del staging 2D de REAL ESTATE, F4; aún sin uso en la interfaz): tamaño por la perspectiva
del suelo, sombra de contacto, nada encima del horizonte y la foto de partida sin tocar."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scene_compose as SC  # noqa: E402


def room(h=300, w=400):
    """Sala sintética en lineal: pared clara arriba, suelo más oscuro abajo, algo de ruido."""
    rng = np.random.default_rng(1)
    img = np.empty((h, w, 3), np.float32)
    img[: h // 2] = (0.55, 0.52, 0.48)
    img[h // 2:] = (0.25, 0.2, 0.15)
    return np.clip(img + rng.normal(0, 0.005, img.shape).astype(np.float32), 0, 1)


def chair():
    rgba = np.zeros((80, 40, 4), np.uint8)
    rgba[5:75, 5:35] = (120, 60, 30, 255)
    return SC.Asset.from_rgba8(rgba, height_m=0.85)


class TestCompose(unittest.TestCase):
    def test_perspective_and_shadow(self):
        scene = room()
        before = scene.copy()
        a = chair()
        self.assertEqual(a.rgb.shape[:2], (70, 30))                   # recortado a lo opaco
        fl = SC.Floor(400, 300, {"horizon": 0.5})
        near = SC.placement(fl, a, {"x": 0.5, "y": 0.95})["box"]
        far = SC.placement(fl, a, {"x": 0.5, "y": 0.65})["box"]
        self.assertGreater(near[3] - near[1], 2 * (far[3] - far[1]))   # más cerca = más grande
        self.assertAlmostEqual(near[3] - near[1], fl.px_per_m(0.95 * 300) * 0.85, delta=0.5)
        out, rep = SC.compose(scene, [(a, {"x": 0.5, "y": 0.9}), (a, {"x": 0.3, "y": 0.3})],
                              {"horizon": 0.5, "grain": False})
        self.assertEqual((rep["placed"], rep["skipped"]), (1, [1]))   # encima del horizonte: no se coloca
        np.testing.assert_array_equal(scene, before)                  # nunca pinta sobre la de entrada
        self.assertEqual(out.shape, scene.shape)
        x0, y0, x1, y1 = SC.placement(fl, a, {"x": 0.5, "y": 0.9})["box"]
        yb = int(y1) + 2
        self.assertLess(out[yb, int((x0 + x1) / 2)].mean(), scene[yb, int((x0 + x1) / 2)].mean())   # sombra
        self.assertTrue(np.allclose(out[10, 10], scene[10, 10], atol=1e-3))   # lejos, igual

    def test_rug_and_params(self):
        rug = SC.Asset.from_rgba8(np.full((50, 100, 4), 200, np.uint8), width_m=2.0, depth_m=1.4, flat=True)
        fl = SC.Floor(400, 300)
        q = SC.footprint(fl, rug, {"x": 0.5, "y": 0.9})
        self.assertLess(q[3, 0] - q[2, 0], 0)                          # trapecio: lo lejano más estrecho
        self.assertLess(abs(q[2, 0] - q[3, 0]), abs(q[1, 0] - q[0, 0]))
        self.assertEqual(SC.params({"horizon": 5, "cam_h": "x", "otra": 1})["horizon"], 0.95)
        self.assertEqual(SC.params({"cam_h": "x"})["cam_h"], 1.4)
        with self.assertRaises(ValueError):
            SC.Asset.from_rgba8(np.zeros((4, 4, 4), np.uint8))


if __name__ == "__main__":
    unittest.main()
