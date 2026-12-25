"""FORMS: muelles, espirales y trenzas. El volumen del alambre: su sección por lo que mide el recorrido."""
import math
import unittest

from forms import doc as D
from forms import gestures as G
from forms import helix as H
from forms import tube as TU
from tests import forms_parts as P
from tests.test_forms_combine import rod
from tests.test_forms_loft import rect
from tests.test_forms_ops import Base

PI = math.pi


class Medidas(unittest.TestCase):
    def test_two_of_three(self):
        long = 4 * math.hypot(20 * PI, 6)
        for h in ({"turns": 4, "pitch": 6}, {"turns": 4, "height": 24}, {"pitch": 6, "height": 24}, {"turns": 4, "pitch": 6, "height": 24}):
            self.assertAlmostEqual(TU.length(H.leg({"radius": 10, **h}, {})), long, places=6)
        # la espiral plana de Arquímedes, por su fórmula
        a = 20 / (2 * PI * 5)
        F = lambda w: a / 2 * (w * math.sqrt(1 + w * w) + math.asinh(w))  # noqa: E731
        self.assertAlmostEqual(TU.length(H.leg({"radius": 5, "end_radius": 25, "height": 0, "turns": 5}, {})), F(25 / a) - F(5 / a), places=5)

    def test_what_cannot_be(self):
        for h, why in (({"turns": 4}, "Falta el radio"), ({"radius": 5}, "Faltan las vueltas"), ({"radius": 5, "turns": 2, "pitch": 3, "height": 9}, "deja en blanco una"),
                       ({"radius": 5, "turns": 2}, "mismo sitio"), ({"radius": 5, "turns": 500, "pitch": 3}, "demasiadas vueltas"), ({"radius": -5, "turns": 2, "pitch": 3}, "mayor que cero")):
            with self.assertRaises(ValueError) as c:
                H.leg(h, {})
            self.assertIn(why, str(c.exception))
        with self.assertRaises(ValueError):
            H.braid(4, 2)


class Muelles(Base):
    def one(self, d, vol, rel=1e-4):
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertTrue(all(b["valid"] for b in r["bodies"]) and all(f["names"] and f["ref"] for f in r["topology"]["faces"]))
        self.assertAlmostEqual(r["bodies"][-1]["volume"] / vol, 1, delta=rel)
        return r

    def test_spring(self):
        d = D.new_part("Muelle")
        s = D.add(d, "tube", op="new", diameter=2, helix={"radius": 10, "pitch": 5, "turns": 12})
        self.one(d, PI * 12 * math.hypot(20 * PI, 5))                                   # sale en varios trozos, unidos
        D.get(d, s)["helix"] = {"radius": 10, "pitch": 5, "turns": 3, "left": True}
        self.one(d, PI * 3 * math.hypot(20 * PI, 5))
        side = lambda r: next(f["center"][1] for f in r["topology"]["faces"] if f"{s}/end" in f["names"])  # noqa: E731
        D.get(d, s)["helix"]["turns"] = 2.25
        a = side(P.call(self.e, d))
        D.get(d, s)["helix"]["left"] = False
        self.assertAlmostEqual(a, -10, places=4)
        self.assertAlmostEqual(side(P.call(self.e, d)), 10, places=4)
        D.get(d, s)["helix"]["pitch"] = 1.5
        self.bad(d, "se cruza consigo mismo")

    def test_square_wire_stays_upright(self):
        d = D.new_part("Muelle")
        a = rect(d, 3, 1.5, 0)
        D.add(d, "sweep", op="new", profile={"sketch": a}, helix={"radius": 10, "pitch": 5, "turns": 3})
        r = self.one(d, 4.5 * 3 * math.hypot(20 * PI, 5))
        self.assertAlmostEqual(max(max(abs(c) for c in e["mid"][:2]) for e in r["topology"]["edges"]), 11.5, delta=0.3)       # el lado de 3 mm, siempre hacia el eje

    def test_spiral_and_cone(self):
        d = D.new_part("Espiral")
        s = D.add(d, "tube", op="new", diameter=2, helix={"radius": 5, "end_radius": 25, "height": 0, "turns": 5})
        self.one(d, PI * TU.length(H.leg(D.get(d, s)["helix"], {})))
        D.get(d, s)["helix"] = {"radius": 5, "end_radius": 15, "height": 20, "turns": 5, "center": [30, 0]}
        r = self.one(d, PI * TU.length(H.leg(D.get(d, s)["helix"], {})))
        self.assertAlmostEqual(next(f["center"][0] for f in r["topology"]["faces"] if f"{s}/start" in f["names"]), 35, places=4)

    def test_groove_on_a_face(self):
        d = D.new_part("Tornillo sin fin")
        a = rod(d, "XY", 10, 40)
        s = D.add(d, "tube", op="cut", diameter=3, plane="XY", offset=5, helix={"radius": 10, "pitch": 6, "turns": 5}, body=a)
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], r["bodies"][0]["valid"]), ([], True))
        self.assertTrue(0.7 < (PI * 4000 - r["bodies"][0]["volume"]) / (PI * 1.5 ** 2 / 2 * 5 * math.hypot(20 * PI, 6)) < 1)
        self.assertTrue(s)

    def test_braid(self):
        d = D.new_part("Trenza")
        ids = G.braid(d, 3, 2, 2)
        r = self.one(d, PI * TU.length(H.leg(D.get(d, ids[2])["helix"], {})), rel=5e-4)
        self.assertEqual(len(r["bodies"]), 3)
        D.add(d, "combine", op="intersect", target=ids[0], tools=[ids[1]])
        self.bad(d, "No se tocan")


if __name__ == "__main__":
    unittest.main()
