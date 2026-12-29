"""Tornillería, insertos y alojamientos por medida (tanda 3): lo que quita cada uno, medido en el sólido, y las piezas hechas."""
import copy
import math
import unittest

from forms import doc as D
from forms import gestures as G
from forms import hardware as HW
from forms import holes as H
from forms import store as ST
from forms import threads as TH
from tests import test_forms_assembly as TA
from tests.test_forms_combine import box

HEX = math.sqrt(3) / 2


class Tablas(unittest.TestCase):
    def test_they_make_sense(self):
        for s, (dk, k, key, t) in HW.CAPS.items():
            d = TH.find("M", s)["d"]
            through, wide, deep, _sink = TH.SCREWS[s]
            self.assertTrue(k == d == deep and d < dk < wide and key < d and t < k, s)          # y la cabeza entra en su cajeado
            self.assertTrue(HW.NUTS[s][0] > through and HW.NUTS[s][1] < d, s)
        for s, (d, wide, b) in HW.BEARINGS.items():
            self.assertTrue(d < HW.lip(s) < wide and b < wide - d, s)
        for s, (hole, _long, wall) in HW.INSERTS.items():
            self.assertTrue(hole > TH.find("M", s)["d"] and wall > 1, s)

    def test_switching(self):
        h = H.with_insert(H.plain(), "M4")
        self.assertEqual((h["diameter"], h["depth"], h["insert"]), (5.6, 8.1, "M4"))
        self.assertIn("2,1 mm", H.hints(h)[0])
        t = H.with_thread(h, "M", "M6")
        self.assertIsNone(t["insert"])
        n = H.with_head(t, "nut")
        self.assertEqual((n["thread"], n["head"]["screw"], n["head"]["d"], n["head"]["h"], n["diameter"]), (None, "M6", 10.2, 5.2, 6.6))
        b = H.with_head(n, "bearing")
        self.assertEqual((b["head"]["bearing"], b["head"]["d"], b["head"]["h"], b["diameter"]), ("608", 22.2, 7, 15))
        self.assertIsNone(H.with_thread(b, "M", "M6")["head"])
        self.assertEqual(H.with_head(b, "bore")["head"]["screw"], "M10")
        with self.assertRaisesRegex(ValueError, "más ancha"):
            H.resolve({**b, "diameter": 30}, {})


class Solidos(TA.Base):
    def volume(self, p):
        r = self.e.call("rebuild", {**D.plan(p), "topology": True})
        self.assertFalse(r.get("failed"), r.get("failed"))
        return r["body"]["volume"], r

    def test_pockets(self):
        for h, gone in ((H.with_head(H.plain(), "nut", "M6"), math.pi * 3.3 ** 2 * (30 - 5.2) + HEX * 10.2 ** 2 * 5.2),
                        (H.with_head(H.plain(), "bearing", "608"), math.pi * (7.5 ** 2 * 23 + 11.1 ** 2 * 7)),
                        (H.with_insert(H.plain(), "M3"), math.pi * 4 * 5.7)):
            p = D.new_part("Placa")
            box(p, 0, 0, 60, 40, 30)
            _v, r = self.volume(p)
            for n in ([0, 0, 1], [1, 0, 0]):
                q = copy.deepcopy(p)
                f = next(f for f in r["topology"]["faces"] if f["kind"] == "plane" and [round(c) for c in f["frame"]["n"]] == n)
                g = gone if n[2] else gone + (30 * math.pi * (h["diameter"] / 2) ** 2 if h["depth"] is None else 0)     # de lado, 60 mm en vez de 30
                fid = G.drill(q, f, self.middle(f), h["diameter"], h["depth"], h["thread"], h["head"], h["insert"])
                self.assertEqual(H.of(D.get(q, fid))["insert"], h["insert"])
                v, s = self.volume(q)
                self.assertAlmostEqual(72000 - v, g, 3)
                names = [x for f in s["topology"]["faces"] for x in f.get("names", ())]
                self.assertEqual(len(names), len(set(names)))

    @staticmethod
    def middle(f):
        o, x, n = f["frame"]["o"], f["frame"]["x"], f["frame"]["n"]
        y = [n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0]]
        c = [30, 20, 30] if abs(n[2]) > .5 else [60, 20, 15]
        w = [a - b for a, b in zip(c, o)]
        return sum(a * b for a, b in zip(w, x)), sum(a * b for a, b in zip(w, y))

    def test_the_pieces(self):
        v, r = self.volume(D.first(HW.form("screw", "M6", 20)))
        self.assertAlmostEqual(v, math.pi * (9 * 20 + 25 * 6) - HEX * 25 * 3, 3)
        self.assertEqual([round(x, 6) for x in r["body"]["bbox"][1]], [5, 5, 26])
        v, _r = self.volume(D.first(HW.form("nut", "M8")))
        self.assertAlmostEqual(v, (HEX * 169 - math.pi * 16) * 6.8, 3)
        v, _r = self.volume(D.first(HW.form("bearing", "608")))
        self.assertAlmostEqual(v, math.pi * (121 - 16) * 7, 3)
        for bad in (("screw", "M6", 0), ("screw", "M7", 20), ("bearing", "626", None)):
            with self.assertRaises(ValueError):
                HW.form(*bad)

    def test_the_same_piece_is_not_made_twice(self):
        a, b = HW.keep(self.cfg, "screw", "M4", 12.5), HW.keep(self.cfg, "screw", "M4", 12.5)
        self.assertEqual(a, b)
        c1, c2 = self.s.add_form(a), self.s.add_form(b)
        self.assertEqual((len(self.s.doc["parts"]), len(self.s.doc["copies"])), (1, 2))
        self.assertEqual(self.s.doc["parts"][0]["name"], "Tornillo M4 × 12,5 ISO 4762")
        d = ST.STORE.read(ST.STORE.path_of(self.cfg, a))                                     # si la has cambiado, se queda como la dejaste
        D.first(d)["features"][1]["distance"] = 40.0
        ST.STORE.save(self.cfg, d)
        n = HW.keep(self.cfg, "screw", "M4", 12.5)
        self.assertNotEqual(n, a)
        self.assertEqual(D.first(ST.STORE.read(ST.STORE.path_of(self.cfg, a)))["features"][1]["distance"], 40.0)


if __name__ == "__main__":
    unittest.main()
