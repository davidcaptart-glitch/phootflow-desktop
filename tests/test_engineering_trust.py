"""ENGINEERING, resistencia: las fórmulas de los casos cumplen las ecuaciones de verdad, y cuándo no se da por bueno un resultado."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engineering import trust as TR  # noqa: E402
from engineering import validation as V  # noqa: E402


def slope(f, x, h=1e-4):
    return (f(x + h) - f(x - h)) / (2 * h)


class Formulas(unittest.TestCase):
    def test_tube_and_sphere_hold_together(self):
        """Equilibrio dentro, presión en el borde, y la tensión que sale de lo que se mueve: así no hace falta fiarse de la fórmula copiada."""
        for f, n in ((V.cylinder, 1), (V.sphere, 2)):
            self.assertAlmostEqual(f(50.0)["radial"], -10)
            self.assertAlmostEqual(f(100.0)["radial"], 0)
            for r in (55.0, 70.0, 95.0):
                s = f(r)
                self.assertAlmostEqual(slope(lambda x: f(x)["radial"], r) + n * (s["radial"] - s["hoop"]) / r, 0, 6)
                er, et = slope(lambda x: f(x)["move"], r), s["move"] / r
                ez = 0.0 if n == 1 else et
                k = V.E / ((1 + V.NU) * (1 - 2 * V.NU))
                self.assertAlmostEqual(k * ((1 - V.NU) * er + V.NU * (et + ez)), s["radial"], 5)
                self.assertAlmostEqual(k * ((1 - V.NU) * et + V.NU * (er + ez)), s["hoop"], 5)

    def test_hole(self):
        for t in (0, .4, math.pi / 2):                                    # el borde, libre; lejos, estirada por igual
            self.assertAlmostEqual(V.hole(5.0, t)[0], 0)
            self.assertAlmostEqual(V.hole(5.0, t)[2], 0)
        self.assertAlmostEqual(V.hole(1e6, 0)[0], 10, 6)
        for r, t in ((6.0, .3), (9.0, 1.1), (20.0, 2.0)):
            sr, st, tr = V.hole(r, t)
            self.assertAlmostEqual(slope(lambda x: V.hole(x, t)[0], r) + slope(lambda x: V.hole(r, x)[2], t) / r + (sr - st) / r, 0, 5)
            self.assertAlmostEqual(slope(lambda x: V.hole(r, x)[1], t) / r + slope(lambda x: V.hole(x, t)[2], r) + 2 * tr / r, 0, 5)

    def test_expected_values(self):
        want = {"parche": 10, "barra-tension": 10, "barra-alarga": .0047619, "viga-tension": 15, "viga-dobla": .191962, "agujero": 30, "tubo-tension": 16.66667,
                "tubo-abre": .0045397, "esfera": 7.142857, "le10": -5.38}
        self.assertEqual({c.id for c in V.CASES}, set(want))
        for c in V.CASES:
            self.assertLess(abs(c.expected() / want[c.id] - 1), 2e-5, c.id)

    def test_limits_are_the_ones_written_first(self):
        """Los topes se fijaron antes de ver un resultado. Si esto falla, alguien los ha movido."""
        self.assertEqual({c.id: c.limit for c in V.CASES}, {"parche": 1e-6, "barra-tension": .005, "barra-alarga": .005, "viga-tension": .02, "viga-dobla": .02,
                                                            "agujero": .03, "tubo-tension": .02, "tubo-abre": .01, "esfera": .03, "le10": .05})
        self.assertEqual((TR.BALANCE, TR.CHANGE, TR.SETTLING, TR.SMALL), (.001, .05, .8, .01))

    def test_the_hot_bar_waits_its_turn(self):
        self.assertEqual([(c.id, round(c.expected(), 6), c.limit) for c in V.LATER], [("barra-calor", -126, .005)])
        self.assertFalse({c.id for c in V.LATER} & {c.id for c in V.CASES})

    def test_the_page(self):
        with open(V.DOC, encoding="utf-8") as f:
            text = f.read()
        if "todavía no hay motor" in text:
            self.assertEqual(text, V.page())
        full = V.page({"barra-tension": 10.01, "le10": -6.0, "esquina": True}, "1")
        self.assertIn("| 0,1 % | 0,5 % | Sí |", full)
        self.assertIn("| **No** |", full)
        self.assertFalse(V.passes(V.CASES[0], None) or V.passes(V.CASES[0], math.nan))
        self.assertFalse(V.passes(V.CASES[-1], 5.38))                      # el signo cuenta


class Trust(unittest.TestCase):
    def m(self, **k):
        return TR.Measured(**{"loads": (0, -400, 0), "reactions": (0, 400, 0), "peaks": (90, 98, 100), "move": .2, "size": 130, "limit": 240, **k})

    def test_a_good_one(self):
        v = TR.judge(self.m())
        self.assertTrue(v.ok, v.why)
        self.assertAlmostEqual(v.margin, 2.4)
        self.assertAlmostEqual(v.change, .02)

    def test_each_reason_stops_it(self):
        for word, k in (("no cuadra", {"reactions": (0, 398, 0)}), ("ninguna fuerza", {"loads": (0, 0, 0), "reactions": (0, 0, 0)}), ("sigue cambiando", {"peaks": (60, 80, 100)}),
                        ("sigue cambiando", {"peaks": (98, 100)}), ("no se asienta en la esquina", {"singular": ("la esquina",)}), ("Se dobla demasiado", {"move": 2}),
                        ("Falta hasta dónde", {"limit": None}), ("ya no vale", {"limit": 90}), ("no ha dado", {"move": math.nan}), ("no ha dado", {"peaks": ()})):
            v = TR.judge(self.m(**k))
            self.assertFalse(v.ok, k)
            self.assertIsNone(v.margin)
            self.assertIn(word, " ".join(v.why))

    def test_a_sharp_corner_never_settles(self):
        """En una esquina viva a 90° la tensión crece como h^-0,455: ni con muchas mallas se da por buena."""
        for ratio in (2, 1.4, 1.1):
            peaks = [100 * ratio ** (.455 * i) for i in range(6)]
            for n in range(3, 7):
                self.assertFalse(TR.settles(peaks[:n])[0], (ratio, n))

    def test_two_forces_that_cancel(self):
        self.assertTrue(TR.judge(self.m(loads=(0, 0, 0), reactions=(0, 0, .001), applied=800)).ok)


if __name__ == "__main__":
    unittest.main()
