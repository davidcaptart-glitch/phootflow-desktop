"""Piel protegida y nitidez por zonas de los presets con personas (people_look, D-402). Imágenes sintéticas."""
import math
import unittest
from unittest import mock

import cv2
import numpy as np

import people_look as PL


def lab_rgb(L, a, b):
    return cv2.cvtColor(np.array([[[L, a, b]]], np.float32), cv2.COLOR_Lab2RGB)[0, 0]


def scene(skin=(62, 16, 20), h=300, w=240):
    """Una «cara» redonda de un color de piel sobre un fondo azul, y sus zonas."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    face = (np.hypot((xx - w / 2) / 60, (yy - h / 2) / 80) < 1).astype(np.float32)
    eye = (np.hypot((xx - w / 2 + 22) / 14, (yy - h / 2 + 20) / 9) < 1).astype(np.float32)
    y = np.zeros((h, w, 3), np.float32) + lab_rgb(45, 0, -25)
    y = y * (1 - face[..., None]) + lab_rgb(*skin) * face[..., None]
    y[(eye > 0) & (xx.astype(int) % 6 < 3)] *= 0.45           # pestañas
    z = {"skin": cv2.GaussianBlur(face, (0, 0), 1), "feat": eye, "hair": np.zeros((h, w), np.float32), "faces": [face], "found": True}
    return np.clip(y, 0, 1).astype(np.float32), z


def color(y, m):
    l = PL._lab(y)[m]
    a, b = float(np.median(l[:, 1])), float(np.median(l[:, 2]))
    return math.degrees(math.atan2(b, a)), math.hypot(a, b)


def masks(z):
    f = z["faces"][0] > 0.5
    return f & (z["feat"] < 0.1), z["skin"] < 0.01             # sin el borde difuminado de la cara


class Skin(unittest.TestCase):
    def test_style_moves_background_not_skin(self):
        y, z = scene()
        lab = PL._lab(y)
        lab[..., 1:] = lab[..., 1:] * 1.7 + (10, -6)           # un estilo que lleva la piel a magenta
        after = PL._rgb(lab)
        out = PL.protect(y, after, z, 0.9)
        skin, bg = masks(z)
        h0, c0 = color(y, skin)
        h1, c1 = color(out, skin)
        self.assertGreater(abs(color(after, skin)[0] - h0), 12)
        self.assertLess(abs(h1 - h0), 4)
        self.assertLess(abs(c1 - c0), 4)
        self.assertLess(np.abs(out[bg] - after[bg]).max(), 0.03)

    def test_each_skin_keeps_its_own_tone(self):
        got = []
        for s in ((80, 10, 16), (55, 16, 22), (28, 9, 11)):
            y, z = scene(s)
            out = PL.apply(y, np.clip(y * 1.05, 0, 1), z, dict(keep=0.9))
            h, c = color(out, masks(z)[0])
            self.assertLess(abs(c - math.hypot(s[1], s[2])), 3)
            got.append(c)
        self.assertGreater(max(got) - min(got), 8)

    def test_shift_goes_to_the_edge_of_natural(self):
        self.assertEqual(PL.natural_shift(15, 19), (0.0, 0.0))
        for a, b in ((24, 2), (4, 24)):                        # magenta, verdosa
            da, db = PL.natural_shift(a, b)
            h = math.degrees(math.atan2(b + db, a + da))
            self.assertTrue(PL.SKIN_HUE[0] <= h <= PL.SKIN_HUE[1], h)
        da, db = PL.natural_shift(18, 17, 8)
        self.assertAlmostEqual(math.degrees(math.atan2(17 + db, 18 + da)) - math.degrees(math.atan2(17, 18)), 8, 1)
        self.assertEqual(PL.natural_shift(10, 19, 8), (0.0, 0.0))   # ya es dorada

    def test_base_shift_only_when_needed(self):
        y, z = scene()
        self.assertIsNone(PL.base_shift(y, z))
        y, z = scene((60, 26, 2))
        s = PL.base_shift(y, z)
        out = PL.protect(y, y, z, 1.0, shift=s)
        self.assertGreater(color(out, masks(z)[0])[0], 25)

    def test_lift_only_faces(self):
        y, z = scene()
        out = PL.lift(y, z, 8)
        d = PL._lab(out)[..., 0] - PL._lab(y)[..., 0]
        self.assertGreater(d[150, 120], 4)
        self.assertLess(abs(d[5, 5]), 0.5)


class Sharp(unittest.TestCase):
    def test_eyes_gain_skin_and_background_do_not(self):
        y, z = scene()
        y = cv2.GaussianBlur(y, (0, 0), 1.0)
        out = PL.crisp(y, z, feat=1.0, hair=0.7, skin=0.0)
        e = z["feat"] > 0.5
        self.assertGreater(out[e].std(), y[e].std() * 1.05)
        self.assertTrue(np.array_equal(out[:40], y[:40]))
        l0, l1 = (cv2.cvtColor(v, cv2.COLOR_RGB2GRAY) for v in (y, out))
        k = np.ones((5, 5), np.uint8)
        self.assertLess((l1 - cv2.dilate(l0, k)).max(), 0.1)    # sin halos

    def test_grain_is_not_sharpened(self):
        rng = np.random.default_rng(1)
        y = np.clip(0.5 + rng.normal(0, 0.004, (120, 120, 1)).astype(np.float32).repeat(3, 2), 0, 1)
        z = {"skin": np.ones((120, 120), np.float32), "feat": np.ones((120, 120), np.float32), "hair": np.zeros((120, 120), np.float32),
             "faces": [], "found": True}
        self.assertLess(np.abs(PL.crisp(y, z) - y).mean(), 0.001)

    def test_calm_keeps_skin_texture(self):
        y, z = scene()
        rng = np.random.default_rng(2)
        y = np.clip(y + rng.normal(0, 0.01, y.shape[:2])[..., None], 0, 1).astype(np.float32)
        g = cv2.GaussianBlur(y, (0, 0), 3)
        rough = np.clip(g + (y - g) * 2.5, 0, 1).astype(np.float32)
        skin, bg = masks(z)
        hp = lambda v: (v - cv2.GaussianBlur(v, (0, 0), 3))[cv2.erode(skin.astype(np.uint8), np.ones((15, 15))) > 0].std()  # noqa: E731
        self.assertLess(hp(PL.calm(y, rough, z, 1.0, 3)), hp(rough) * 0.6)

    def test_without_people_nothing_changes(self):
        y, z = scene()
        z = dict(z, found=False, faces=[])
        out = PL.apply(y, y * 0.9, z, dict(keep=1, feat=1, hair=1, face=5, smooth=1))
        self.assertTrue(np.array_equal(out, y * 0.9))

    def test_finish_in_strips_is_seamless(self):
        y, z = scene()
        y = cv2.resize(cv2.GaussianBlur(y, (0, 0), 0.7), (1800, 2250), interpolation=cv2.INTER_CUBIC).clip(0, 1)
        y[:, np.arange(1800) % 6 < 3] *= 0.7                    # detalle fino, del tamaño que se enfoca
        with mock.patch.object(PL, "zones", lambda img, key="": z):
            out = PL.finish(y, y, False)
        zone = {k: (PL._to(v, y.shape[:2]) if k in ("skin", "feat", "hair") else v) for k, v in z.items()}
        whole = PL.apply(y, y, zone, dict(PL.RASGOS, keep=0, smooth=0), 0.95)
        self.assertLess(np.abs(out - whole).max(), 0.01)
        self.assertGreater(np.abs(out - y).max(), 0.02)

    def test_finish_protects_only_with_a_style(self):
        y, z = scene()
        red = np.clip(y * (1.25, 0.9, 0.9), 0, 1).astype(np.float32)
        skin = masks(z)[0]
        with mock.patch.object(PL, "zones", lambda img, key="": z):
            kept, free = PL.finish(y, red, True), PL.finish(y, red, False)
        self.assertLess(abs(color(kept, skin)[0] - color(y, skin)[0]), 5)
        self.assertGreater(abs(color(free, skin)[0] - color(y, skin)[0]), 8)

    def test_cut(self):
        _, z = scene()
        c = PL.cut(z, (0.25, 0.25, 0.75, 0.75))
        self.assertEqual(c["skin"].shape, (150, 120))
        self.assertEqual(c["faces"][0].shape, (150, 120))


if __name__ == "__main__":
    unittest.main()
