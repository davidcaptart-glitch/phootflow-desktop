"""FORMS: partir con encajes para volver a unir. Dentro del agujero, la clavija tiene su holgura; entre los dos trozos no se tocan más que en el corte."""
import math
import unittest

from forms import doc as D
from forms import gestures as G
from forms import pegs as PG
from tests import forms_parts as P
from tests.test_forms_combine import box, mix, rod
from tests.test_forms_ops import Base

PI = math.pi


def square(w, h, x=0.0, y=0.0):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


class Sitios(unittest.TestCase):
    def test_room(self):
        r = [square(40, 20), square(10, 10, 15, 5)[::-1]]
        self.assertAlmostEqual(PG.room(r, (5, 10)), 5)
        self.assertAlmostEqual(PG.room(r, (20, 10)), -5)                        # en el hueco
        self.assertLess(PG.room(r, (50, 10)), 0)
        p, d = PG.field([square(40, 20)])[0]
        self.assertAlmostEqual(d, 10, places=2)
        p, d = PG.field([square(30, 30)])[0]
        self.assertLess(math.dist(p, (15, 15)), 0.01)

    def test_two_far_apart(self):
        s = PG.field([square(60, 20)])
        a, b = PG.places(s, 2, 5, 20)
        self.assertGreater(math.dist(a, b), 35)
        self.assertIsNone(PG.places(s, 1, 11, 0))
        self.assertIsNone(PG.places(s, 2, 5, 80))

    def test_what_cannot_be(self):
        for bad, word in (({"diameter": 0}, "mayor que cero"), ({"gap": -1}, "negativa"), ({"count": 2.5}, "de 1 a 8"), ({"count": 20}, "de 1 a 8"), ({"kind": "star"}, "No se entiende")):
            with self.assertRaises(ValueError) as c:
                PG.resolve(bad, {})
            self.assertIn(word, str(c.exception))
        self.assertIsNone(PG.resolve(None, {}))


class Encajes(Base):
    def cut(self, d, plane="YZ", offset=30, **pegs):
        s = G.split(d, plane, offset, pegs={"count": None, **pegs})
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], [b["valid"] for b in r["bodies"]]), ([], [True, True]))
        self.assertTrue(all(f["names"] and f["ref"] for f in r["topology"]["faces"]))
        return s, r, r["pegs"][s]

    def tip(self, r, t):
        """Lo que quita el chaflán de la punta de una clavija redonda."""
        return PI * t * t * (r - t / 3)

    def test_proposed_for_a_bar(self):
        d = D.new_part("Barra")
        a = box(d, 0, 0, 60, 40, 20)
        s, r, p = self.cut(d)
        self.assertEqual((p["kind"], p["count"], p["thin"]), ("round", 2, False))
        self.assertTrue(4 <= p["diameter"] <= 12 and p["wall"] >= PG.WALL)
        k, h = p["diameter"] / 2, p["depth"]
        back, front = (b["volume"] for b in r["bodies"])
        self.assertAlmostEqual(front, 24000 - 2 * PI * (k + 0.2) ** 2 * (h + 0.2), places=3)
        self.assertAlmostEqual(back, 24000 + 2 * (PI * k * k * h - self.tip(k, min(1, k / 4, h / 4))), places=3)
        # montados: solo se tocan en el corte
        c = D.add(d, "combine", op="intersect", target=a, tools=[s])
        self.bad(d, "solo toca la pieza por fuera")
        D.get(d, c)["op"] = "union"
        self.assertEqual(P.call(self.e, d)["failed"], [])

    def test_one_with_a_flat_side(self):
        d = D.new_part("Vástago")
        rod(d, "XY", 6, 60)
        s, r, p = self.cut(d, "XY", 30)
        self.assertEqual((p["kind"], p["count"]), ("flat", 1))
        self.assertTrue(all(abs(c) < 0.02 for c in p["at"][0]))                 # en el centro
        self.assertEqual(sum(f"{s}/peg1/side/flat" in f["names"] for f in r["topology"]["faces"]), 1)
        k, q = p["diameter"] / 2 + 0.2, PG.FLAT * p["diameter"] / 2 + 0.2
        w = math.acos(q / k)
        self.assertAlmostEqual(r["bodies"][1]["volume"], PI * 36 * 30 - (PI * k * k - k * k * (w - math.sin(w) * math.cos(w))) * (p["depth"] + 0.2), places=3)

    def test_asked_for(self):
        d = D.new_part("Barra")
        box(d, 0, 0, 60, 40, 20)
        s, r, p = self.cut(d, kind="round", count=3, diameter=5, depth=8, gap=0.1, on="front")
        self.assertEqual((p["count"], p["diameter"], p["depth"]), (3, 5, 8))
        self.assertAlmostEqual(r["bodies"][0]["volume"], 24000 - 3 * PI * 2.6 ** 2 * 8.1, places=3)      # ahora el agujero está en el de detrás
        D.get(d, s)["pegs"] = {"at": [[10, 10], [30, 10]], "diameter": 6, "depth": 5}
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], r["pegs"][s]["at"]), ([], [[10, 10], [30, 10]]))
        hole = P.face(r, f"{s}/hole2/end")
        self.assertAlmostEqual(hole["center"][0], 35.2, places=5)
        self.assertAlmostEqual(hole["center"][1], 30, places=5)

    def test_little_wall_and_no_room(self):
        d = D.new_part("Barra")
        box(d, 0, 0, 60, 40, 20)
        s, r, p = self.cut(d, count=1, diameter=18.5, depth=8)
        self.assertTrue(p["thin"])
        self.assertAlmostEqual(p["wall"], 0.55, places=3)
        self.assertIn("es poco", " ".join(r["notes"]))
        for pegs, why in (({"diameter": 25}, "de Ø 25 mm"), ({"diameter": 6, "depth": 29.9}, "No cabe"), ({"count": 8, "diameter": 12}, "pon menos"), ({"at": [[1, 1]], "diameter": 6}, "No cabe")):
            D.get(d, s)["pegs"] = pegs
            self.bad(d, why)
        d = D.new_part("Chapa")
        box(d, 0, 0, 60, 40, 2)
        G.split(d, "YZ", 30, pegs={"count": None})
        self.bad(d, "parte por otro sitio")

    def test_it_stays_inside_a_curved_piece(self):
        """Un tronco que se afila: la clavija se acorta o adelgaza hasta dejar pared, y con un hueco no lo invade."""
        d = D.new_part("Tubo")
        a = rod(d, "XY", 15, 60)
        mix(d, "subtract", a, rod(d, "XY", 8, 80, start=-10))
        s, r, p = self.cut(d, "XY", 30)
        self.assertEqual(p["count"], 2)
        self.assertGreaterEqual(p["wall"], PG.WALL - 1e-6)
        d = D.new_part("Corto")
        box(d, 0, 0, 34, 40, 40)
        s, r, p = self.cut(d)                                                   # solo quedan 4 mm delante
        self.assertLessEqual(p["depth"], 3)
        self.assertGreaterEqual(p["wall"], 0.6)

    def test_dovetail(self):
        d = D.new_part("Listón")
        a = box(d, 0, 0, 80, 40, 20)
        s, r, p = self.cut(d, offset=40, kind="dovetail")
        self.assertEqual((p["kind"], p["count"], p["dir"], p["thin"]), ("dovetail", 1, 90, False))      # desliza por lo más corto: de arriba abajo
        k, h, tan, cos = p["diameter"], p["depth"], math.tan(math.radians(15)), math.cos(math.radians(15))
        back, front = (b["volume"] for b in r["bodies"])
        self.assertAlmostEqual(back, 32000 + 20 * h * (k + h * tan), places=3)
        self.assertAlmostEqual(front, 32000 - 20 * (h + .2) * (k + .4 / cos + (h + .2) * tan), places=3)
        self.assertTrue(any(f"{s}/peg1/side/left" in f["names"] for f in r["topology"]["faces"]))
        D.add(d, "combine", op="intersect", target=a, tools=[s])
        self.bad(d, "solo toca la pieza por fuera")

    def test_dovetails_asked_for(self):
        d = D.new_part("Tablero")
        box(d, 0, 0, 100, 60, 12)
        s, r, p = self.cut(d, offset=50, kind="dovetail", count=3, diameter=8, depth=6, gap=0, on="front")
        tan = math.tan(math.radians(15))
        self.assertAlmostEqual(r["bodies"][1]["volume"], 36000 + 3 * 12 * 6 * (8 + 6 * tan), places=3)
        self.assertAlmostEqual(sum(b["volume"] for b in r["bodies"]), 72000, places=3)                  # sin holgura, la pieza de antes
        D.get(d, s)["pegs"] = {"kind": "dovetail", "diameter": 19, "count": 3, "depth": 6}
        self.bad(d, "No cabe una cola de milano")
        D.get(d, s)["pegs"] = {"kind": "dovetail", "angle": 80}
        self.bad(d, "entre 3° y 45°")
        # en una varilla sale por los lados redondos
        d = D.new_part("Varilla")
        rod(d, "XY", 15, 60)
        s, r, p = self.cut(d, "XY", 30, kind="dovetail", gap=0)
        self.assertAlmostEqual(sum(b["volume"] for b in r["bodies"]), PI * 225 * 60, places=2)


if __name__ == "__main__":
    unittest.main()
