"""SIGNAGE: mapa de estiramiento por panel (signage.stretch), contra formas de las que se sabe la respuesta."""
import os
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from signage import catalog as C  # noqa: E402
from signage import stretch as ST  # noqa: E402


def grid(fn, x0, x1, y0, y1, n=30):
    """Una chapa z = fn(x, y) mirada de frente: (pos, tri, uv)."""
    x, y = np.meshgrid(np.linspace(x0, x1, n), np.linspace(y0, y1, n))
    uv = np.stack([x.ravel(), y.ravel()], -1)
    pos = np.column_stack([uv, fn(uv[:, 0], uv[:, 1])])
    k = np.arange((n - 1) * n).reshape(n - 1, n)[:, :-1].ravel()
    return pos, np.concatenate([np.stack([k, k + 1, k + n + 1], -1), np.stack([k, k + n + 1, k + n], -1)]), uv


class Formas(unittest.TestCase):
    def test_flat_and_tilted(self):
        p = ST.panel(*grid(lambda x, y: 0 * x, 0, 800, 0, 500))
        self.assertAlmostEqual(p["design"]["max"], 0, places=9)
        self.assertAlmostEqual(p["vinyl"]["max"], 0, places=6)
        p = ST.panel(*grid(lambda x, y: x, 0, 800, 0, 500))                             # a 45°: el dibujo se alarga √2; el vinilo no
        self.assertAlmostEqual(p["design"]["p50"], 2 ** .5 - 1, places=9)
        self.assertLess(p["vinyl"]["max"], 1e-4)
        self.assertAlmostEqual(p["area_m2"] / p["sheet_m2"], 2 ** .5, places=6)
        np.testing.assert_allclose(sorted(p["flat_mm"]), [500, 800 * 2 ** .5], rtol=1e-3)

    def test_a_curve_one_way_needs_no_stretch(self):
        r = 600.0
        p = ST.panel(*grid(lambda x, y: np.sqrt(r * r - x * x), -450, 450, 0, 500, 40))
        self.assertAlmostEqual(p["design"]["max"], 1 / np.sqrt(1 - .75 ** 2) - 1, delta=.06)      # 1/cos en el borde, menos lo que quita la cuerda del último tramo
        self.assertLess(p["vinyl"]["max"], .002)
        self.assertAlmostEqual(max(p["flat_mm"]), 2 * r * np.arcsin(.75), delta=3)                # su medida real, no la de frente

    def test_a_dome_does(self):
        """Un casquete no se puede extender: el reparto tiene que quedar entre nada y lo que da el dibujo de frente."""
        r = 600.0
        p = ST.panel(*grid(lambda x, y: np.sqrt(r * r - x * x - y * y), -250, 250, -250, 250))
        self.assertGreater(p["vinyl"]["max"], .01)
        self.assertLess(p["vinyl"]["max"], p["design"]["max"])
        self.assertGreater(p["vinyl"]["squeeze"], .005)
        small = ST.panel(*grid(lambda x, y: np.sqrt(r * r - x * x - y * y), -100, 100, -100, 100))
        self.assertAlmostEqual(p["vinyl"]["max"] / small["vinyl"]["max"], 2.5 ** 2, delta=2.0)     # crece con el cuadrado del tamaño

    def test_mirrored_is_the_same(self):
        pos, tri, uv = grid(lambda x, y: np.sqrt(600.0 ** 2 - x * x), -450, 450, 0, 500)
        a = ST.panel(pos, tri, uv)
        b = ST.panel(pos * [-1, 1, 1], tri, uv * [-1, 1])
        self.assertAlmostEqual(a["vinyl"]["max"], b["vinyl"]["max"], places=5)


class Vehiculos(unittest.TestCase):
    def test_every_builtin(self):
        for v in C.Catalog(None).all():
            with self.subTest(v["id"]):
                t = time.time()
                r = ST.measure(v)
                took = time.time() - t
                self.assertGreaterEqual(len(r["panels"]), 10)
                for pid, p in r["panels"].items():
                    self.assertTrue(np.isfinite([*p["design"].values(), *p["vinyl"].values(), *p["flat_mm"]]).all(), pid)
                    self.assertGreaterEqual(p["area_m2"], p["sheet_m2"] * .999, pid)
                    self.assertLessEqual(p["vinyl"]["p50"], p["design"]["p50"] + .02, pid)
                if os.environ.get("PF_VER"):
                    print(v["id"], round(took, 1), "s", {k: (round(p["design"]["p95"], 3), round(p["vinyl"]["p95"], 3), round(p["vinyl"]["max"], 3)) for k, p in r["panels"].items()})
                self.assertEqual(len(r["limits"]), 3)

    def test_the_map_and_what_is_under_a_logo(self):
        v = C.Catalog(None).get("van_medium_generic")
        r = ST.measure(v, flat=False)
        self.assertIsNone(ST.picture(r, "left", "vinyl"))
        img, box = ST.picture(r, "left")
        self.assertAlmostEqual(img.shape[1] / img.shape[0], (box[2] - box[0]) / (box[3] - box[1]), delta=.02)
        self.assertTrue(img[..., 3].any() and not img[..., 3].all())
        p = r["panels"]["fender_front_l"]
        c = p["uv"][p["design_t"].argmax()].mean(0)
        got = ST.under(r, "left", (c[0] - 5, c[1] - 5, c[0] + 5, c[1] + 5))
        self.assertAlmostEqual(got["max"], p["design"]["max"], delta=1e-9)
        self.assertIsNone(ST.under(r, "left", (90000, 0, 90010, 10)))
        self.assertEqual(len(ST.legend()), len(ST.COLORS))

    def test_it_can_be_stopped(self):
        with self.assertRaises(InterruptedError):
            ST.measure(C.Catalog(None).get("van_medium_generic"), stop=lambda: True)


if __name__ == "__main__":
    unittest.main()
