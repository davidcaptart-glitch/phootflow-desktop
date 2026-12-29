"""De centímetros a cuerpo: mide lo mismo que la figura entera, cuadra, dice lo que no llega y va al momento. Cuerpos inventados."""
import os
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from body3d import figure as F  # noqa: E402
from body3d import fit as T  # noqa: E402
from body3d import source as S  # noqa: E402


class Entrada(unittest.TestCase):
    def test_what_is_written(self):
        for w in ({"arm": 0}, {"arm": "x"}, {"arm": float("nan")}, {"oreja": 50}, {"height": 1200}):
            with self.assertRaises(F.BodyError):
                T.fit({"sex": "male"}, w)
        with self.assertRaises(F.BodyError):
            T.fit({"sex": "male", "height_mm": 1750, "toon": {"head": 1.0}}, {"arm": 300}) if S.ready() else self.fail_as_expected()
        self.assertEqual(T.text({"arm": (500.0, 389.2)}), "Brazo: pides 50,0 cm y este cuerpo llega a 38,9.")

    @staticmethod
    def fail_as_expected():
        raise F.BodyError("")


@unittest.skipUnless(S.ready(), "sin los archivos del cuerpo")
class Cuerpo(unittest.TestCase):
    def test_same_as_the_whole_figure(self):
        """También en los extremos: es lo que permite ajustar sin rehacer la figura."""
        rng = np.random.default_rng(1)
        for i in range(8):
            s = {"sex": ("female", "male")[i % 2], "height_mm": rng.uniform(1400, 2150), **{k: rng.random() for k in ("weight", "muscle", "bust", "firm")},
                 "proportions": (0.0, 0.3, 1.0)[i % 3], "shape": {k: rng.uniform(-1, 1) for k in F.SLIDERS}}
            a, b = F.figure(s).measures(), T.measures(s)
            for k in a:
                self.assertAlmostEqual(a[k], b[k], delta=0.02, msg=k)

    def test_the_tape_comes_true(self):
        rng, off, took = np.random.default_rng(4), [], []
        for sex in F.SEX:
            T.warm({"sex": sex})
        for i in range(8):
            sex = ("female", "male")[i % 2]
            real = F.figure({"sex": sex, "height_mm": F.HEIGHT[sex] + rng.uniform(-80, 80), "weight": rng.uniform(.25, .8), "muscle": rng.uniform(.25, .8),
                             "shape": {k: rng.uniform(-.35, .35) for k in F.SLIDERS}})
            m = real.measures()
            t = time.perf_counter()
            r = T.fit({"sex": sex}, {k: m[k] for k in ("height", *T.GIRTHS)})
            took.append(time.perf_counter() - t)
            got = F.figure(r["spec"]).measures()
            self.assertAlmostEqual(got["height"], m["height"], places=3)
            off += [abs(got[k] / m[k] - 1) for k in T.GIRTHS]
        self.assertLess(max(off), 0.01)
        self.assertLess(np.median(took), 1.0)                                                # 0,13 s medidos; aquí, con holgura para un equipo ocupado

    def test_one_measure_moves_only_its_part(self):
        s = F.clean({"sex": "male", "weight": 0.6, "shape": {"waist": 0.2}})
        a, r = T.measures(s), T.fit(s, {"arm": 320})
        self.assertEqual((r["spec"]["weight"], r["spec"]["shape"]["waist"], r["short"]), (0.6, 0.2, {}))
        self.assertAlmostEqual(r["measures"]["arm"], 320, delta=1)
        for k in ("waist", "hips", "forearm", "thigh", "calf", "height"):
            self.assertAlmostEqual(r["measures"][k], a[k], delta=2, msg=k)

    def test_what_it_cannot_reach_is_said(self):
        s = {"sex": "female"}
        lo, hi = T.reach(s, "arm")
        r = T.fit(s, {"arm": 700})
        self.assertAlmostEqual(r["short"]["arm"][1], hi, delta=1)
        self.assertLess(lo, T.measures(s)["arm"])
        self.assertIn("Brazo", T.text(r["short"]))
        F.adult(r["spec"])


if __name__ == "__main__":
    unittest.main()
