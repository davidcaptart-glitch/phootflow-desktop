"""Reparto en planchas (tanda 3): nada se monta ni se sale, cada copia una vez, la veta se respeta y el DXF lleva cada plancha."""
import collections
import csv
import os
import tempfile
import unittest

from forms import laser_out as LO
from forms import nest as N
from sketch2d import dxf
from sketch2d import geom as GE
from sketch2d import model as M
from sketch2d import profile as PF


def plate(w, h, hole=0.0):
    sk = M.new_sketch()
    ps = [M.add_point(sk, x, y) for x, y in ((0, 0), (w, 0), (w, h), (0, h))]
    for a, b in zip(ps, ps[1:] + ps[:1]):
        M.add_line(sk, a, b)
    if hole:
        M.add_circle(sk, M.add_point(sk, w / 4, h / 2), hole / 2)
    return sk


def row(name, w, h, count=1, t=5.0, hole=0.0, material="Acero"):
    return {"name": name, "count": count, "material": material, "t": t, "sketch": plate(w, h, hole), "size": [w, h], "weight": None, "kind": "flat", "say": "Tal cual", "r": None}


class Reparto(unittest.TestCase):
    def check(self, p, s, rows):
        W, H = s["size"]
        for q in p["sheets"]:
            its = q["items"]
            for k, a in enumerate(its):
                self.assertGreaterEqual(min(a["x"], a["y"]), s["margin"] - 1e-6)
                self.assertLessEqual(a["x"] + a["w"], W - s["margin"] + 1e-6)
                self.assertLessEqual(a["y"] + a["h"], H - s["margin"] + 1e-6)
                b = GE.bbox(N.turned(a["row"]["sketch"]) if a["turn"] else a["row"]["sketch"], False)
                self.assertAlmostEqual(b[2] - b[0], a["w"], 6)
                self.assertAlmostEqual(b[3] - b[1], a["h"], 6)
                for c in its[k + 1:]:
                    g = s["gap"] - 1e-6
                    self.assertTrue(a["x"] + a["w"] + g <= c["x"] or c["x"] + c["w"] + g <= a["x"] or a["y"] + a["h"] + g <= c["y"] or c["y"] + c["h"] + g <= a["y"])
        n = collections.Counter(it["row"]["name"] for q in p["sheets"] for it in q["items"])
        self.assertEqual(n, {r["name"]: r["count"] for r in rows})

    def test_everything_once_and_nothing_touches(self):
        rows = [row("Lado", 700, 180, 6, hole=40), row("Pie", 80, 80, 40), row("Tapa", 420, 300, 5), row("Fina", 300, 200, 3, t=2)]
        s = N.clean({"size": [1000, 2000], "gap": 6, "margin": 12})
        self.assertEqual(s["size"], [2000.0, 1000.0])                                     # el largo, primero
        p = N.plan(rows, s)
        self.assertEqual(p["bad"], [])
        self.check(p, s, rows)
        thick = [q for q in p["sheets"] if "5 mm" in q["group"]]
        total = sum(r["count"] * r["size"][0] * r["size"][1] for r in rows if r["t"] == 5) - 6 * 3.141592653589793 * 400
        self.assertEqual(len(thick), 1)
        self.assertAlmostEqual(thick[0]["used"], total / 2e6, 6)                          # sin contar el agujero
        self.assertEqual({q["group"] for q in p["sheets"]}, {LO.group(r) for r in rows})

    def test_turning_and_grain(self):
        rows = [row("Tabla", 200, 900, 4)]
        s = N.clean({"size": [2000, 1000], "gap": 0, "margin": 0})
        self.check(N.plan(rows, s), s, rows)
        s["grain"] = True
        p = N.plan(rows, s)
        self.check(p, s, rows)
        self.assertTrue(all(it["w"] == 900 and it["turn"] for q in p["sheets"] for it in q["items"]))
        rows = [row("Alta", 900, 1100)]                                                   # girada cabría; con veta, su largo no entra a lo ancho
        self.assertEqual(N.plan(rows, s)["bad"], [])
        s["size"] = [1050.0, 1000.0]
        self.assertIn("«Alta» no cabe", N.plan(rows, s)["bad"][0])

    def test_two_sheets_and_what_does_not_fit(self):
        s = N.clean({"size": [1000, 500], "gap": 5, "margin": 10})
        rows = [row("Media", 480, 470, 5)]
        p = N.plan(rows, s)
        self.check(p, s, rows)
        self.assertEqual([(q["n"], q["of"], len(q["items"])) for q in p["sheets"]], [(1, 3, 2), (2, 3, 2), (3, 3, 1)])
        self.assertIn("3 planchas: 75 % aprovechado; la última se llena hasta 480 de 1000 mm", N.say(p).replace(" ", " "))
        bad = N.plan([row("Larga", 1200, 50)], s)
        self.assertEqual(bad["sheets"], [])
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError, "no cabe"):
                LO.save([row("Larga", 1200, 50)], t, plates=bad)
            self.assertEqual(os.listdir(t), [])
        self.assertTrue(N.plan(rows, {**s, "margin": 300})["bad"])

    def test_the_files(self):
        rows = [row("Media", 480, 470, 3, hole=60), row("Chica", 100, 60, 2)]
        s = N.clean({"size": [1000, 500], "gap": 5, "margin": 10})
        p = N.plan(rows, s)
        with tempfile.TemporaryDirectory() as t:
            out = LO.save(rows, t, plates=p)
            self.assertEqual([os.path.basename(x) for x in out], ["Acero · 5 mm · plancha 1 de 2.dxf", "Acero · 5 mm · plancha 2 de 2.dxf", "lista.csv"])
            areas, loops = 0.0, 0
            for f in out[:-1]:
                sk, _r = dxf.read(f)
                x0, y0, x1, y1 = GE.bbox(sk, False)
                self.assertTrue(x0 >= 9.99 and y0 >= 9.99 and x1 <= 990.01 and y1 <= 490.01)
                q = PF.profiles(sk)
                areas += sum(PF.region_area(q, r) for r in q.regions)
                loops += len(q.loops)
            self.assertEqual(loops, 3 * 2 + 2)
            self.assertAlmostEqual(areas, 3 * (480 * 470 - 3.141592653589793 * 900) + 2 * 6000, 2)
            with open(out[-1], encoding="utf-8-sig") as f:
                got = collections.Counter()
                for r in list(csv.reader(f, delimiter=";"))[1:]:
                    got[r[0]] += int(r[1])
            self.assertEqual(got, {"Media": 3, "Chica": 2})
            N.remember(t, {**s, "grain": True})
            self.assertEqual(N.load(t), {**s, "grain": True})
        self.assertEqual(N.load("no-existe"), N.clean(None))
        self.assertEqual(N.clean({"size": ["a", 3], "gap": -4, "margin": True}), N.clean(None))


if __name__ == "__main__":
    unittest.main()
