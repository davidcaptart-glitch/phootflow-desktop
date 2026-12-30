"""El recorte de VFX: con vídeos dibujados, de los que se sabe el recorte exacto (`tools/medir_vfx.scene`)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import medir_vfx as T
from vfx import key as K

W, H = 960, 540
GREEN, BLUE = (60, 175, 45), (175, 70, 40)


class Key(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.green, cls.blue = (T.scene(3, W, H, np.random.default_rng(1), s) for s in (GREEN, BLUE))

    def test_the_screen_goes_and_the_person_stays(self):
        for img, a, *_ in (self.green, self.blue):
            fg, m = K.cut(img, {})
            self.assertLess(m[a < .001].mean(), .004)
            self.assertGreater(m[a > .999].mean(), .985)
            self.assertLess(np.abs(m - a).mean(), .008)

    def test_better_than_the_plain_one_in_the_hair(self):
        img, a, _c, hair, _s = self.green
        mine, plain = (np.abs(f(img, {})[1] - a)[hair].mean() for f in (K.cut, T.simple))
        self.assertLess(mine, plain * .75)

    def test_no_green_left_on_the_skin_or_the_edge(self):
        for (img, a, clean, _h, skin), c in ((self.green, 1), (self.blue, 0)):
            fg, m = K.cut(img, {})
            d = fg[skin].mean(0) - clean[skin].mean(0)
            self.assertLess(abs(d[c] - (d[1 - c] + d[2]) / 2), 6)
            edge = (m > .1) & (m < .9)
            q = fg[edge].mean(0)
            self.assertLess(q[c] - max(q[1 - c], q[2]), 3)

    def test_the_colour_is_found_and_taken(self):
        for (img, *_), c in ((self.green, 1), (self.blue, 0)):
            col = K._bgr(K.pick(img))
            self.assertEqual(int(np.argmax(col)), c)
            self.assertEqual(int(np.argmax(K._bgr(K.at(img, .05, .3)))), c)
        self.assertIsNone(K.pick(T.room(W, H)))

    def test_without_a_screen_nothing_is_cut(self):
        img = T.room(W, H)
        fg, m = K.cut(img, {})
        self.assertTrue((m == 1).all() and (fg == img).all())

    def test_what_is_left_over_is_covered_and_what_is_kept_stays(self):
        img, a, *_ = self.green
        corner = {"pts": [[0, 0], [.2, 0], [.2, .2], [0, .2]], "soft": 0}
        _f, m = K.cut(img, {"keep": [corner]})
        self.assertGreater(m[:80, :150].min(), .99)
        low = {"pts": [[0, .8], [1, .8], [1, 1], [0, 1]], "soft": 2}
        fg, m = K.cut(img, {"out": [low]})
        self.assertLess(max(m[-60:].max(), fg[-60:].max() / 255), .02)
        self.assertGreater(m[int(H * .7), W // 2], .97)

    def test_the_same_whatever_was_seen_before_and_no_seams(self):
        img = self.green[0]
        one = K.cut(img, {"soft": 40})
        K.cut(self.blue[0], {})
        two = K.cut(img, {"soft": 40})
        self.assertTrue((one[1] == two[1]).all() and (one[0] == two[0]).all())
        band = K.BAND
        try:
            K.BAND = H
            whole = K.cut(img, {"soft": 40})
        finally:
            K.BAND = band
        self.assertLess(np.abs(whole[1] - one[1]).max(), .004)

    def test_bad_settings_are_put_right(self):
        p = K.clean({"amount": "x", "soft": 900, "color": "verde", "out": [{"pts": [[0, 0]]}, 3], "mío": 1})
        self.assertEqual((p["amount"], p["soft"], p["color"], p["out"], p["mío"]), (35.0, 100.0, "", [], 1))

    def test_the_light_of_the_new_background(self):
        img = self.green[0]
        warm = np.full((H, W, 3), (60, 120, 220), np.uint8)
        a, b = (K.over(img, warm, {"light": x})[H // 2, W // 2].astype(int) for x in (0, 100))
        self.assertGreater(b[2] - b[0], a[2] - a[0])
        self.assertTrue((K.over(img, warm, {})[5, 5] == warm[5, 5]).all())


if __name__ == "__main__":
    unittest.main()
