"""FORMS: engranajes que encajan. La pareja se hace girar en 2D: en ninguna postura se solapan, y el juego que queda es el pedido."""
import math
import unittest

import numpy as np

from forms import doc as D
from forms import gears as G
from tests import forms_parts as P
from tests.test_forms_ops import Base, block

PI = math.pi


def poly(s, extra=0.0):
    """El contorno de un engranaje en su sitio, en cuerdas; `extra` = lo que ha girado."""
    pts = []
    for e in s["outline"]:
        p = e["p"]
        if e["kind"] != "arc":
            pts += p[:-1]
            continue
        a, b, c = p
        q = np.linalg.solve(2 * np.array([np.subtract(b, a), np.subtract(c, a)]), [np.dot(b, b) - np.dot(a, a), np.dot(c, c) - np.dot(a, a)])
        t = [math.atan2(k[1] - q[1], k[0] - q[0]) for k in p]
        d = (t[2] - t[0]) % (2 * PI)
        if (t[1] - t[0]) % (2 * PI) > d:
            d -= 2 * PI
        r = math.dist(q, a)
        pts += [(q[0] + r * math.cos(t[0] + d * k / 12), q[1] + r * math.sin(t[0] + d * k / 12)) for k in range(12)]
    o, x, _ = s["pose"]
    w = math.atan2(x[1], x[0]) + extra
    c, k = math.cos(w), math.sin(w)
    return np.array(pts) @ np.array([[c, k], [-k, c]]) + o[:2]


def deep(A, B):
    """Lo más hondo que se mete en B un punto de A (negativo = lo que falta para tocarse)."""
    A = A[((A > B.min(0) - 1) & (A < B.max(0) + 1)).all(1)]
    a, d, best = B, np.roll(B, -1, 0) - B, -9.0
    for q in A:
        up = (a[:, 1] > q[1]) != (a[:, 1] + d[:, 1] > q[1])
        x = a[:, 0] + d[:, 0] * (q[1] - a[:, 1]) / np.where(up, d[:, 1], 1)
        t = np.clip(((q - a) * d).sum(1) / (d * d).sum(1), 0, 1)
        near = float(np.linalg.norm(a + d * t[:, None] - q, axis=1).min())
        best = max(best, near if (up & (q[0] < x)).sum() % 2 else -near)
    return best


def both(A, B):
    return max(deep(A, B), deep(B, A))


def area(s):
    p = poly(s)
    q = np.roll(p, -1, 0)
    return abs(float((p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]).sum())) / 2


def one(z, **k):
    return G.resolve({"module": 2, "teeth": z, "width": 5, "center": [3, 4], "turn": 13, **k}, {})


class Cuentas(unittest.TestCase):
    def test_the_usual_sizes(self):
        s = one(20)
        t = s["tooth"]
        self.assertEqual([round(t[k], 9) for k in ("r", "tip", "root")], [20, 22, 17.5])
        self.assertAlmostEqual(G.partner(t, 40, 0)[1], 60)                      # m · (z1 + z2) / 2
        end, start = G.half_tooth(t)["foot"][-1], t["form"]                     # el pie acaba donde empieza la evolvente
        f = math.sqrt((start / t["rb"]) ** 2 - 1)
        w = t["th"] - (f - math.atan(f))
        self.assertLess(math.dist(end, (start * math.cos(w), -start * math.sin(w))), 1e-9)
        self.assertEqual(one(17)["tooth"]["x"], 0)
        self.assertGreater(one(12)["tooth"]["x"], 0.25)

    def test_they_turn_without_overlapping(self):
        for z1, z2, way in ((20, 40, 30), (8, 30, 77), (12, 12, 200), (17, 23, 45), (10, 100, 10), (30, 12, -60)):
            a = one(z1)
            b = G.resolve({"teeth": z2, "width": 5, "dir": way}, {}, a)
            got = []
            for k in range(5):
                e = 2 * PI / z1 * k / 5
                got.append(both(poly(a, e), poly(b, -e * z1 / z2)))
            self.assertLess(max(got), 1e-3, (z1, z2))
            self.assertGreater(min(got), -6e-3, (z1, z2))                       # sin holgura, siempre hay un diente tocando
            self.assertGreaterEqual(b["contact"], 1)

    def test_the_gap_is_the_one_asked(self):
        a = one(20, gap=0.2)
        b = G.resolve({"teeth": 31, "width": 5, "dir": 10}, {}, a)
        A, r = poly(a), b["tooth"]["r"]
        self.assertLess(both(A, poly(b)), -0.08)
        total = 0
        for way in (1, -1):
            lo, hi = 0.0, 0.5 / r
            for _ in range(12):
                q = (lo + hi) / 2
                lo, hi = (lo, q) if both(A, poly(b, way * q)) > 1e-4 else (q, hi)
            total += lo * r
        self.assertAlmostEqual(total, 0.2, delta=0.01)

    def test_a_small_one_keeps_the_distance_if_it_can(self):
        a = one(10)
        self.assertAlmostEqual(G.resolve({"teeth": 40, "width": 5}, {}, a)["centers"], 50)
        self.assertGreater(G.resolve({"teeth": 12, "width": 5}, {}, a)["centers"], 22)

    def test_a_rack(self):
        for z, n in ((20, 6), (20, 7), (12, 5), (17, 6)):
            a = one(z)
            r = G.resolve({"gear": "rack", "teeth": n, "width": 5, "dir": 33}, {}, a)
            along = np.array(r["pose"][1][:2])
            for k in range(4):
                e = 2 * PI / z * k / 4
                d = both(poly(a, e), poly(r) + along * e * a["tooth"]["r"])
                self.assertTrue(-6e-3 < d < 2e-3, (z, n, k, d))          # las cuerdas del flanco
        r = G.resolve({"gear": "rack", "module": 2, "teeth": 5, "width": 5, "back": 4}, {})
        y = poly(r)[:, 1]
        self.assertAlmostEqual(y.max() - y.min(), 4 + 4.5)

    def test_what_cannot_be(self):
        def why(*words, mate=None, **k):
            with self.assertRaises(ValueError) as c:
                G.resolve({"module": 2, "teeth": 20, "width": 5, **k}, {}, mate)
            for w in words:
                self.assertIn(w, str(c.exception))
        why("entero", teeth=20.5)
        why("entre 6 y 400", teeth=4)
        why("sin material", teeth=10, shift=0)
        why("se come los dientes", "35 mm", bore=36)
        why("de 10 a 30", angle=45)
        why("menos de un módulo", gap=3)
        why("a ratos no se tocan", teeth=6, mate=one(6))
        why("no hace pareja", mate=G.resolve({"gear": "rack", "module": 2, "teeth": 5, "width": 5}, {}))


    def test_worm_and_bevel_numbers(self):
        w = G.resolve({"gear": "worm", "module": 2, "size": 20, "starts": 2, "width": 40}, {})
        c = G.resolve({"gear": "wheel", "teeth": 30, "width": 10}, {}, w)
        self.assertEqual((c["centers"], c["ratio"]), (40, 15))
        self.assertAlmostEqual(w["slope"], math.degrees(math.atan(0.2)))
        a = G.resolve({"gear": "bevel", "module": 2, "teeth": 16, "other": 32, "width": 8}, {})
        b = G.resolve({"gear": "bevel", "width": 8}, {}, a)
        self.assertEqual((b["teeth"], b["other"]), (32, 16))
        self.assertAlmostEqual(a["tooth"]["r"] * math.cos(math.atan(0.5)), 16)          # su primitivo, por fuera: m · z / 2

        def why(word, mate=None, **k):
            with self.assertRaises(ValueError) as e:
                G.resolve({"module": 2, "width": 8, **k}, {}, mate)
            self.assertIn(word, str(e.exception))
        why("elige con cuál", gear="wheel", teeth=30)
        why("sin alma", gear="worm", size=8, width=40)
        why("de 1 a 4", gear="worm", size=20, starts=5, width=40)
        why("más corto que un paso", gear="worm", size=20, width=5)
        why("demasiado ancho", gear="bevel", teeth=16, other=32, width=20)
        why("no hace pareja", gear="spur", teeth=20, mate=a)


class Motor(Base):
    def apart(self, d):
        """Lo que hay entre las dos piezas de un documento; falla si se tocan o se solapan."""
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], [b["valid"] for b in r["bodies"]]), ([], [True, True]))
        self.assertTrue(all(f["names"] and f["ref"] for f in r["topology"]["faces"]))
        a, b = [x["id"] for x in r["bodies"]]
        c = D.add(d, "combine", op="intersect", target=a, tools=[b])
        said = P.call(self.e, d)["failed"][0]["message"]
        d["features"].remove(D.get(d, c))
        self.assertIn("No se tocan: hay", said)
        return float(said.split("hay ")[1].split(" mm")[0].replace(",", ".")), r

    def test_a_worm_and_its_wheel(self):
        """En cualquier postura del sinfín, la corona se coloca sola sin tocarlo, a lo que da la holgura."""
        for starts, hand, way, turn in ((1, "right", 0, 0), (2, "left", 70, 130)):
            d = D.new_part("Sinfín")
            a = D.add(d, "gear", op="new", gear="worm", module=2, size=20, starts=starts, hand=hand, width=30, bore=6, gap=0.1, turn=turn)
            D.add(d, "gear", op="new", gear="wheel", mate=a, teeth=24, width=8, dir=way)
            gap, r = self.apart(d)
            self.assertTrue(0.02 < gap < 0.05, gap)                             # como mucho, la mitad de 0,1 por el coseno de 20°
            s = [s for s in D.plan(d)["steps"] if s["type"] == "gear"][1]
            self.assertLess(abs(r["bodies"][1]["volume"] / (area({**s, "pose": [[0, 0], [1, 0], 0]}) * 8) - 1), 1e-3)

    def test_two_bevels(self):
        for z, other, turn in ((16, 24, 0), (20, 14, 77)):
            d = D.new_part("Cónicos")
            a = D.add(d, "gear", op="new", gear="bevel", module=2, teeth=z, other=other, width=7, hub=4, bore=5, gap=0.1, turn=turn)
            D.add(d, "gear", op="new", gear="bevel", mate=a, width=7, dir=30)
            gap, r = self.apart(d)
            self.assertTrue(0.025 < gap < 0.05, gap)                            # por dentro del cono se estrecha con el diente
        self.assertEqual(P.face(r, f"{a}/side/hub")["kind"], "cylinder")

    def test_a_train(self):
        """Tres piezas a la vez; al cambiar los dientes de la primera, las otras se recolocan solas."""
        d = D.new_part("Tren")
        D.set_param(d, "z", 20)
        a = D.add(d, "gear", op="new", gear="spur", module=2, teeth="z", width=8, bore=6, gap=0.1, center=[3, "z/2"])
        D.add(d, "gear", op="new", gear="spur", mate=a, teeth=30, width=6, dir=25)
        D.add(d, "gear", op="new", gear="rack", mate=a, teeth=6, width=8, dir=-90)
        for z in (20, 24):
            D.set_param(d, "z", z)
            r = P.call(self.e, d)
            self.assertEqual(r["failed"], [])
            plan = [s for s in D.plan(d)["steps"] if s["type"] == "gear"]
            self.assertAlmostEqual(plan[1]["centers"], z + 30)
            for b, s, hole in zip(r["bodies"], plan, (PI * 9 * 8, 0, 0)):
                self.assertTrue(b["valid"])
                self.assertLess(abs(b["volume"] / (area(s) * s["width"] - hole) - 1), 5e-4)
            self.assertTrue(all(f["names"] and f["ref"] for f in r["topology"]["faces"]))
        self.assertEqual(P.face(r, f"{a}/side/bore")["kind"], "cylinder")
        D.get(d, a)["teeth"] = 3
        r = P.call(self.e, d)
        self.assertEqual(len(r["failed"]), 3)
        self.assertIn("entre 6 y 400", r["failed"][0]["message"])
        self.assertIn("hace pareja", r["failed"][1]["message"])

    def test_on_a_shaft(self):
        """Encima de una pieza, sumado, y con otra operación después."""
        d, _ = block()
        top = {"face": P.face(P.call(self.e, d), "f2/end")["ref"]}
        g = D.add(d, "gear", op="add", gear="spur", plane=top, module=1, teeth=18, width=5)
        r = P.call(self.e, d)
        s = next(s for s in D.plan(d)["steps"] if s["id"] == g)
        self.assertEqual((r["failed"], r["body"]["solids"]), ([], 1))
        self.assertLess(abs(r["body"]["volume"] / (24000 + 5 * area(s)) - 1), 1e-4)
        edge = next(e for e in r["topology"]["edges"] if any(f"{g}/side/tip3" in str(e["ref"]) for _ in "a") and f"{g}/end" in str(e["ref"]))
        D.add(d, "chamfer", distance=0.2, edges=[edge["ref"]])
        self.assertEqual(P.call(self.e, d)["failed"], [])


if __name__ == "__main__":
    unittest.main()
