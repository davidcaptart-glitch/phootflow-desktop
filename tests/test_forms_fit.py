"""FORMS: holgura entre piezas que encajan. Se dibujan a medida; el ajuste separa las paredes y deja el apoyo."""
import math
import unittest

from forms import doc as D
from forms import gestures as G
from tests import forms_parts as P
from tests.test_forms_combine import box, mix, rod
from tests.test_forms_ops import Base

PI, T2 = math.pi, math.tan(math.radians(2))


def frustum(a, b, k, h):
    """Lo que ocupa un tramo de a × b que mengua `k` por lado en `h` mm."""
    c, e = a - 2 * k, b - 2 * k
    return h / 6 * (a * b + c * e + (a + c) * (b + e))


class Ajuste(Base):
    def vols(self, d):
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], [b["valid"] for b in r["bodies"]]), ([], [True] * len(r["bodies"])))
        self.assertTrue(all(f["names"] and f["ref"] for f in r["topology"]["faces"]))
        return [b["volume"] for b in r["bodies"]], r

    def socket(self, through=False):
        """Una caja de 60 × 40 × 20 con un hueco de 20 × 10 y un taco que entra justo."""
        d = D.new_part("Encaje")
        a = box(d, 0, 0, 60, 40, 20)
        cut = box(d, 20, 15, 20, 10, 30 if through else 15, -5 if through else 5, "new")
        mix(d, "subtract", a, cut)
        return d, a, box(d, 20, 15, 20, 10, 25, 5)

    def test_the_one_that_goes_in(self):
        d, a, b = self.socket()
        f = G.fit(d, b, a, 0.2)
        v, r = self.vols(d)
        self.assertAlmostEqual(v[0], 48000 - 3000, places=5)
        self.assertAlmostEqual(v[1], 19.6 * 9.6 * 25, places=5)               # las cuatro paredes; el fondo sigue apoyando
        self.assertEqual(sum(f"{f}/wall" in x["names"] for x in r["topology"]["faces"]), 4)
        D.get(d, f)["lead"] = 5
        v, r = self.vols(d)
        self.assertAlmostEqual(v[1], 19.6 * 9.6 * 20 + frustum(19.6, 9.6, 5 * T2, 5), places=4)
        entry = [x for x in r["topology"]["faces"] if f"{f}/entry" in x["names"]]
        self.assertEqual((len(entry), {x["center"][2] < 10 for x in entry}), (4, {True}))      # por abajo, que es por donde entra

    def test_the_one_that_takes_it(self):
        d, a, b = self.socket()
        G.fit(d, a, b, 0.15, 3)
        v, _ = self.vols(d)
        self.assertAlmostEqual(v[0], 48000 - 20.3 * 10.3 * 12 - frustum(20.3 + 6 * T2, 10.3 + 6 * T2, 3 * T2, 3), places=4)
        self.assertAlmostEqual(v[1], 5000, places=5)

    def test_a_round_peg(self):
        d = D.new_part("Eje")
        a = box(d, 0, 0, 40, 40, 20)
        mix(d, "subtract", a, rod(d, "XY", 6, 40, (20, 20), 8))
        b = rod(d, "XY", 6, 30, (20, 20), 8)
        f = G.fit(d, b, a, "g", 2)
        D.set_param(d, "g", 0.1)
        for g in (0.1, 0.3):
            D.set_param(d, "g", g)
            r, k = 6 - g, 2 * T2
            v, _ = self.vols(d)
            self.assertAlmostEqual(v[1], PI * (r * r * 28 + 2 / 3 * (r * r + (r - k) ** 2 + r * (r - k))), places=4)
        D.get(d, f)["gap"] = 7
        self.bad(d, "No cabe una holgura")

    def test_right_through_it_enters_from_its_side(self):
        d, a, b = self.socket(through=True)                                  # el taco asoma por arriba: entra hacia abajo
        f = G.fit(d, b, a, 0.2, 5)
        _, r = self.vols(d)
        self.assertTrue(all(x["center"][2] < 11 for x in r["topology"]["faces"] if f"{f}/entry" in x["names"]))
        D.get(d, f)["dir"] = "Z"
        _, r = self.vols(d)
        self.assertTrue(all(x["center"][2] > 20 for x in r["topology"]["faces"] if f"{f}/entry" in x["names"]))
        D.get(d, f)["dir"] = "X"
        self.bad(d, "no puede entrar")

    def test_tongue_and_groove(self):
        """Una lengüeta en su ranura: baja hasta el fondo; de lado también cabría, pero entonces no apoyaría."""
        d = D.new_part("Lengüeta")
        a = box(d, 0, 0, 60, 40, 20)
        mix(d, "subtract", a, box(d, 25, -5, 10, 50, 20, 10))
        b = box(d, 25, 0, 10, 40, 20, 10)
        G.fit(d, b, a, 0.2)
        v, _ = self.vols(d)
        self.assertAlmostEqual(v[1], 9.6 * 40 * 20, places=5)

    def test_why_not(self):
        d = D.new_part("Lejos")
        a, b = box(d, 0, 0, 10, 10, 10), box(d, 30, 0, 10, 10, 10)
        G.fit(d, b, a)
        self.bad(d, "no se tocan")
        d = D.new_part("Dentro")
        a, b = box(d, 0, 0, 10, 10, 10), box(d, 5, 0, 10, 10, 10)
        f = G.fit(d, b, a)
        self.bad(d, "se meten una en otra")
        D.get(d, f)["gap"] = 0
        self.bad(d, "Pon una holgura")
        D.get(d, f)["gap"] = -1
        self.bad(d, "negativas")
        d = D.new_part("Pegadas")
        a, b = box(d, 0, 0, 10, 10, 10), box(d, 10, 0, 10, 10, 10)
        G.fit(d, b, a)
        self.bad(d, "elige hacia dónde entra")
        with self.assertRaises(G.GestureError):
            G.fit(d, a, a)


if __name__ == "__main__":
    unittest.main()
