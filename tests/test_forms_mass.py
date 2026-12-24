"""Peso y centro de gravedad de FORMS (D-295), con casos de resultado conocido."""
import copy
import math
import random
import unittest

from forms import assembly as A
from forms import doc as D
from forms import engine as E
from forms import mass as M
from forms import place as PL
from forms import weld as W
from sketch2d import model as SK
from tests import forms_parts as P
from tests.test_forms_weld import table
from tests.test_forms_weld_bend import bow

RHO = {"Acero": 7850.0, "Aluminio": 2700.0}


def body(i, size, at=(0, 0, 0)):
    a, b, c = size
    return {"id": i, "volume": a * b * c, "area": 2 * (a * b + b * c + a * c), "center": [p + s / 2 for p, s in zip(at, size)]}


def one(name="Pieza", material="", **more):
    return {"id": "p1", "name": name, "material": material, **more}


class Cuentas(unittest.TestCase):
    def near(self, a, b, d=1e-9):
        self.assertIsNotNone(a)
        for x, y in zip(a, b):
            self.assertAlmostEqual(x, y, delta=d)

    def test_two_materials(self):
        """Dos cubos de 100 pegados, acero y aluminio: el centro se va hacia el acero."""
        p = one(material="Acero", materials={"f2": "Aluminio"})
        r = M.part(p, [body("f1", (100, 100, 100)), body("f2", (100, 100, 100), (100, 0, 0))], RHO)
        self.assertAlmostEqual(r.kg, 10.55)
        self.near(r.center, ((7.85 * 50 + 2.7 * 150) / 10.55, 50, 50))
        self.assertEqual((r.volume, r.partial, r.missing), (2e6, False, []))
        self.assertAlmostEqual(M.part(p, [body("f1", (100,) * 3), body("f2", (100,) * 3)], RHO, pick={"f2"}).kg, 2.7)

    def test_nothing_is_supposed(self):
        p = one(materials={"f1": "Acero", "f2": "Kriptonita"})
        r = M.part(p, [body("f1", (100,) * 3), body("f2", (100,) * 3, (100, 0, 0)), body("f3", (100,) * 3)], RHO)
        self.assertEqual((r.partial, r.missing), (True, ["Pieza · cuerpo 2", "Pieza · cuerpo 3"]))
        self.assertAlmostEqual(r.kg, 7.85)
        self.near(r.center, (50, 50, 50))
        r = M.part(one(), [body("f1", (10,) * 3)], RHO)
        self.assertEqual((r.kg, r.center, r.partial), (None, None, True))
        self.assertIsNone(M.density("", None))

    def test_by_hand(self):
        p = one("Motor")
        M.set_weight(p, 3.2)
        r = M.part(p, [body("f1", (10,) * 3)], RHO)
        self.assertEqual((r.kg, r.center, r.loose, r.rows[0]["by"]), (3.2, None, ["Motor"], "hand"))
        M.set_weight(p, 3.2, (1, 2, 3))
        self.near(M.part(p, [body("f1", (10,) * 3)], RHO).center, (1, 2, 3))
        for bad in (0, -1, float("nan"), "3"):
            with self.assertRaises(ValueError):
                M.set_weight(p, bad)
        with self.assertRaises(ValueError):
            M.set_weight(p, 1, (1, 2))
        self.assertEqual(p["weight"]["kg"], 3.2)
        M.set_weight(p, None)
        self.assertNotIn("weight", p)

    def asm(self, n=2):
        d = A.new()
        d["parts"] = [{**one("Escuadra", "Acero"), "id": "p1"}, {**one("Tapa"), "id": "p2"}]
        d["copies"] = [{"id": f"c{i + 1}", "part": "p1", "m": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]} for i in range(n)]
        return d

    def test_turned_copies(self):
        d = self.asm()
        d["copies"][1]["m"] = PL.matrix({"type": "rotate", "about": [0, 0, 0], "turns": [{"axis": "Z", "angle": 90}]}, {})
        b = {"p1": [body("f1", (100, 20, 10))]}
        r = M.assembly(d, {"p1": d["parts"][0]}, b, RHO)
        self.near(r.rows[1]["center"], (-10, 50, 5))
        self.near(r.center, (20, 30, 5))
        self.assertAlmostEqual(r.kg, 2 * 0.157)
        rnd = random.Random(2)                                                      # girado todo, el centro gira con todo
        m = PL.matrix({"type": "rotate", "about": [rnd.uniform(-900, 900) for _ in range(3)], "turns": [{"axis": a, "angle": rnd.uniform(0, 360)} for a in "XYZ"]}, {})
        t = copy.deepcopy(d)
        for c in t["copies"]:
            k = c["m"]
            c["m"] = [sum(m[4 * i + q] * k[4 * q + j] for q in range(3)) + (m[4 * i + 3] if j == 3 else 0) for i in range(3) for j in range(4)]
        self.near(M.assembly(t, {"p1": d["parts"][0]}, b, RHO).center, M._to(m, r.center), 1e-8)

    def test_an_assembly_with_something_missing(self):
        d = self.asm(1)
        d["copies"].append({"id": "c9", "part": "p2", "m": [1, 0, 0, 500, 0, 1, 0, 0, 0, 0, 1, 0]})
        b = {"p1": [body("f1", (100,) * 3)], "p2": [body("f1", (10,) * 3)]}
        parts = {"p1": d["parts"][0], "p2": d["parts"][1]}
        r = M.assembly(d, parts, b, RHO)
        self.assertEqual((r.partial, r.missing), (True, ["Tapa"]))
        self.assertAlmostEqual(r.kg, 7.85)
        d["parts"][1]["weight"] = {"kg": 7.85, "center": [5, 5, 5]}                    # el de la pieza comprada, a mano y en su sitio
        r = M.assembly(d, parts, b, RHO)
        self.assertEqual((r.partial, r.rows[1]["by"]), (False, "hand"))
        self.near(r.center, ((50 + 505) / 2, 27.5, 27.5))
        self.assertEqual(M.assembly(d, parts, {"p1": b["p1"]}, RHO).rows[1]["kg"], 7.85)       # aunque no se pueda medir
        self.assertEqual(len(M.assembly(d, parts, b, RHO, pick={"c1"}).rows), 1)
        rows = M.in_materials([{"part": "p1", "count": 1}, {"part": "p2", "count": 1}], r)
        self.assertEqual([round(x["kg"], 3) for x in rows], [7.85, 7.85])

    def test_beads_apart(self):
        w = {"members": [{"id": "m1", "material": "Acero S235"}, {"id": "m2", "material": ""}], "plates": [],
             "beads": [{"id": "w1", "a": "m1", "b": "m2", "type": "fillet", "size": 4}, {"id": "w2", "a": "m1", "b": "m2", "type": "butt", "size": 2}]}
        r = M.beads(w, {"w1": [[[0, 0, 0], [1000, 0, 0]]], "w2": [[[0, 0, 0], [200, 0, 0]]]})
        self.assertEqual((r["mm"], r["unknown"]), (1200, ["w2"]))
        self.assertAlmostEqual(r["kg"], 16 * 1000 * 7.85e-6)


@unittest.skipUnless(P.HAS, P.WHY)
class Solidos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def bodies(self, part):
        r = self.e.call("rebuild", {**D.plan(part), "topology": True, "mesh": None})
        self.assertEqual(r["failed"], [])
        return r

    def near(self, a, b, d):
        self.assertLess(math.dist(a, b), d, (a, b))

    def block(self, pts, h, spline=False):
        p = D.new_part("Bloque")
        p["material"] = "Acero"
        sk = SK.new_sketch()
        if spline:
            SK.add_bspline(sk, pts, 3)
            SK.add_line(sk, pts[-1], pts[0])
        else:
            k = [SK.add_point(sk, *q) for q in pts]
            for i in range(len(k)):
                SK.add_line(sk, k[i], k[(i + 1) % len(k)])
        f = D.add(p, "sketch", plane="XY", sketch=sk)
        D.add(p, "extrude", sketch=f, op="new", distance=h)
        return p

    def test_box_and_l(self):
        p = self.block([(0, 0), (100, 0), (100, 40), (0, 40)], 10)
        r = M.part(p, self.bodies(p)["bodies"], RHO)
        self.assertAlmostEqual(r.kg, 0.314, 9)
        self.assertAlmostEqual(r.area, 2 * (4000 + 1000 + 400), 6)
        self.near(r.center, (50, 20, 5), 1e-6)
        p = self.block([(0, 0), (100, 0), (100, 20), (20, 20), (20, 100), (0, 100)], 10)
        c = (2000 * 50 + 1600 * 10) / 3600
        self.near(M.part(p, self.bodies(p)["bodies"], RHO).center, (c, c, 5), 1e-6)

    def test_a_free_curve(self):
        """Media luna de B-spline: contra la suma por puntos de su contorno."""
        poles = [(0, 0), (0, 60), (90, 90), (120, -10), (160, 70), (200, 0)]
        p = self.block(poles, 12, True)
        from sketch2d import geom as GE
        sk = p["features"][0]["sketch"]
        cv = GE.curve(sk, next(e for e in sk["entities"] if e["type"] == "bspline"))
        n = 40000
        q = [cv.point(cv.t0 + (cv.t1 - cv.t0) * i / n) for i in range(n + 1)]
        s = cx = cy = 0.0
        for (x0, y0), (x1, y1) in zip(q, q[1:] + q[:1]):
            k = x0 * y1 - x1 * y0
            s, cx, cy = s + k / 2, cx + (x0 + x1) * k / 6, cy + (y0 + y1) * k / 6
        r = M.part(p, self.bodies(p)["bodies"], RHO)
        self.assertAlmostEqual(r.volume / (abs(s) * 12), 1, 6)
        self.near(r.center, (cx / s, cy / s, 6), 1e-3)

    def test_welded_drilled_and_faced(self):
        d, w, m = table()
        part = D.first(d)
        r = self.bodies(part)
        cut = W.cutlist(w, W.solve(w))
        full = M.part(part, r["bodies"])
        self.assertAlmostEqual(full.kg / cut["kg"], 1, 2)
        feet = [g["id"] for g in w["plates"] if g["type"] == "foot"]
        bot = next(f for f in r["topology"]["faces"] if f["body"] == feet[0] and f["kind"] == "plane" and f["frame"]["n"][2] < -0.9)
        D.add(part, "skim", face=bot["ref"], distance=0.5)
        now = M.part(part, self.bodies(part)["bodies"])
        self.assertAlmostEqual(full.kg - now.kg, 4 * 6400 * 0.5 * 7850e-9, 8)
        self.assertGreater(now.center[2], full.center[2])
        self.near(now.center[:2], (600, 300), 0.5)
        lst = M.in_cutlist(cut, now)
        self.assertAlmostEqual(lst["kg"], now.kg, 9)
        self.assertFalse(lst["partial"])
        W.find(w, m["long"])["material"] = "Otro"
        now = M.part(part, self.bodies(part)["bodies"])
        self.assertEqual(now.missing, ["Travesaño largo"])
        lst = M.in_cutlist(cut, now)
        self.assertEqual([x["name"] for x in lst["rows"] if x["kg"] is None], ["Travesaño largo"])
        self.assertTrue(lst["partial"])

    def test_a_bent_tube(self):
        """Un arco simétrico: su centro está en medio, y a la altura que dan sus rectos y sus arcos."""
        w, _l, _m = bow(r=120)
        d = W.new_doc()
        d["parts"][0]["weld"] = w
        r = M.part(D.first(d), self.bodies(D.first(d))["bodies"])
        R, r1, r2 = 120, 21.2, 18.0
        arc = R * math.pi / 2
        up = 380 + (2 / math.pi) * (R + (r1 ** 2 + r2 ** 2) / (4 * R))             # el centro de un arco de tubo, no de una línea
        z = (2 * 380 * 190 + 560 * 500 + 2 * arc * up) / (2 * 380 + 560 + 2 * arc)
        self.near(r.center, (400, 0, z), 2e-3)

    def test_in_place(self):
        """Movida lejos y girada en el motor, sale lo mismo que con la matriz."""
        p = self.block([(0, 0), (100, 0), (100, 20), (20, 20), (20, 100), (0, 100)], 10)
        a = M.part(p, self.bodies(p)["bodies"], RHO)
        turn = {"about": [3, 4, 5], "turns": [{"axis": "X", "angle": 33}, {"axis": "Z", "angle": 71}]}
        D.add(p, "rotate", target="f2", **turn)
        b = M.part(p, self.bodies(p)["bodies"], RHO)
        self.near(b.center, M._to(PL.matrix({"type": "rotate", **turn}, {}), a.center), 1e-6)
        self.assertAlmostEqual(a.kg, b.kg, 9)


if __name__ == "__main__":
    unittest.main()
