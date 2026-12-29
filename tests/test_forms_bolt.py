"""FORMS: la rosca por fuera y su tapa, contra las tablas de `threads` y entre sí. Piezas sintéticas."""
import json
import math
import os
import subprocess
import unittest

from forms import bolt as BO
from forms import doc as D
from forms import engine as E
from forms import holes as HO
from forms import threads as TH
from tests import forms_parts as P
from tests.test_forms_sheet import add, disc, rect


APART = """
import sys, json, tempfile
sys.path[:0] = [sys.argv[2], sys.argv[1]]
from forms import occt_ops as O
out, got, was = [], [], O.helix
def helix(*a):
    r = was(*a)
    got.append(r[0].shape)
    return r
O.helix = helix
def both(a, b):
    return O.volume(O.BRepAlgoAPI_Common(a, b).Shape())
for p in json.load(sys.stdin):
    got.clear()
    r = O._rebuild(p, tempfile.gettempdir(), None)
    a, b = got
    t = O.gp_Trsf()
    t.SetRotation(O.gp_Ax1(O.gp_Pnt(0, 0, 0), O.gp_Dir(0, 0, 1)), 3.14159)
    out.append([r["failed"], len(r["bodies"]), both(a, b), both(a, O.BRepBuilderAPI_Transform(b, t, True).Shape())])
print(json.dumps(out))
"""


class Cuentas(unittest.TestCase):
    """Sin motor."""

    def test_same_flanks_as_the_nut(self):
        for r in TH.ROWS:
            o, i = BO.outer(r), BO.inner(r)
            self.assertEqual((o["mid"], o["pitch"]), (i["mid"], i["pitch"]))
            self.assertAlmostEqual(o["major"], r["d"])
            self.assertLessEqual(o["major"], i["major"] + 1e-9)
            self.assertLessEqual(o["minor"], i["minor"] + 1e-9)
            for t in (o, i):                                   # el diente nunca llega a cerrarse
                self.assertGreater(HO.width(t, t["major"] / 2), 0)

    def test_trapezoidal(self):
        """Tr 20 × 4 (ISO 2904): el tornillo tiene su fondo en 15,5 y la tuerca el suyo en 20,5."""
        r = TH.find("Tr", "Tr 20", 4)
        self.assertAlmostEqual(BO.outer(r)["minor"], 15.5)
        self.assertAlmostEqual(BO.inner(r)["major"], 20.5)

    def test_the_gap_is_not_taken_twice(self):
        f = {"kind": "M", "size": "M20", "pitch": 2.5, "gap": 0.2}
        for had, own in ((0.2, 0.1), (0, 0.3), (0.5, 0)):
            c = BO.resolve_cap({"to": "x", "gap": 0.3}, {}, {"thread": {**f, "gap": had}})
            self.assertAlmostEqual(c["own"], own)

    def test_biggest(self):
        self.assertEqual((BO.biggest(20)["size"], BO.biggest(21)["size"], BO.biggest(47.9)["size"]), ("M20", "M20", "M45"))
        self.assertIsNone(BO.biggest(0.5))


@unittest.skipUnless(P.HAS, P.WHY)
class Motor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine(test=True)

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def run_(self, d, **kw):
        return self.e.call("rebuild", {**D.plan(d), "topology": True, **kw})

    def good(self, d, **kw):
        r = self.run_(d, **kw)
        self.assertEqual(r["failed"], [])
        self.assertEqual([(b["valid"], b["solids"]) for b in r["bodies"]], [(True, 1)] * len(r["bodies"]))
        return r

    def why(self, d):
        return self.run_(d)["failed"][0]["message"]

    def rod(self, dia=20, long=30, base=True, bore=0):
        d = D.new_part("Tornillo")
        if base:
            add(d, rect(-20, -20, 40, 40), "XY", 5)
        f = D.add(d, "sketch", plane="XY", offset=5 if base else 0, sketch=disc(0, 0, dia / 2))
        D.add(d, "extrude", sketch=f, op="add" if base else "new", distance=long)
        if bore:
            add(d, disc(0, 0, bore / 2), "XY", 100, op="cut", through=True)
        return d

    def wall(self, d, dia=20):
        r = self.run_(d)
        return next(f["ref"] for f in r["topology"]["faces"] if f["kind"] == "cylinder" and abs(f["radius"] - dia / 2) < 1e-6)

    def thread(self, d, dia=20, **kw):
        own = {k: kw.pop(k) for k in ("length", "other") if k in kw}
        return D.add(d, "thread", face=self.wall(d, dia), **own, thread={"kind": "M", "size": "M20", "pitch": 2.5, "gap": 0.2, "make": "model", **kw})

    def test_volume(self):
        """La rosca quita lo que dicen las cuentas, y nada se sale de su diámetro."""
        for kw in ({}, {"gap": 0}, {"hand": "left"}, {"length": 20}, {"size": "M20", "kind": "MF", "pitch": 1.5}):
            with self.subTest(kw):
                d = self.rod()
                self.thread(d, **kw)
                L = kw.get("length", 30)
                r = self.good(d)
                t = BO.outer(TH.find(kw.get("kind", "M"), "M20", kw.get("pitch", 2.5)), kw.get("gap", 0.2))
                lead = (t["major"] - t["minor"]) / 2
                full = 8000 + math.pi * 100 * (30 - L) + HO.removed(t, L)
                chamfer = math.pi * lead * lead * t["major"] / 2                    # como mucho, el chaflán de la punta entero
                v = r["bodies"][0]["volume"]
                self.assertLess(v, full + 1)
                self.assertGreater(v, full - chamfer)
                m, = r["threads"]
                self.assertEqual((m["to"], m["left"], m["n"][2]), (L, kw.get("hand") == "left", 1))
                self.assertAlmostEqual(m["at"][2], 35 - L)

    def test_a_hollow_neck(self):
        d = self.rod(bore=14)
        self.thread(d)
        self.good(d)
        d = self.rod(bore=17)
        self.thread(d)
        self.assertRegex(self.why(d), "La pared mide 1,5 mm")

    def test_turned_down(self):
        """Un cilindro más ancho que su rosca se tornea en ese tramo."""
        d = self.rod(dia=22)
        self.thread(d, dia=22, length=15)
        r = self.good(d, simple=True)
        self.assertEqual({round(f["radius"], 6) for f in r["topology"]["faces"] if f["kind"] == "cylinder"}, {11, 9.8})
        self.good(d)

    def test_for_the_shop(self):
        d = self.rod()
        self.thread(d, make="tap")
        r = self.good(d)
        self.assertEqual([round(f["radius"], 6) for f in r["topology"]["faces"] if f["kind"] == "cylinder"], [10])
        self.assertEqual(r["threads"][0]["make"], "tap")

    def test_other_end(self):
        d = self.rod(base=False)
        f = self.thread(d, length=10)
        self.assertEqual(self.good(d)["threads"][0]["n"][2], 1)
        D.get(d, f)["other"] = True
        self.assertEqual(self.good(d)["threads"][0]["n"][2], -1)

    def test_cap(self):
        """La tapa entra enroscada: con sus hélices de verdad no comparten nada, y girada media vuelta sí."""
        plans = []
        for hand, kind, size, pitch, dia in (("right", "M", "M20", 2.5, 20), ("left", "M", "M20", 2.5, 20), ("right", "Tr", "Tr 20", 4, 20)):
            d = self.rod(dia=dia, long=16)
            f = self.thread(d, dia=dia, hand=hand, kind=kind, size=size, pitch=pitch)
            c = D.add(d, "cap", to=f, wall=2.4, top=2.4, gap=0.2, ribs=24)
            self.assertEqual(D.alive(d), [D.bodies(d)[0], c])
            plans.append(D.plan(d))
        r = subprocess.run([self.e.python, "-c", APART, self.e.packages, os.getcwd()], input=json.dumps(plans), capture_output=True, text=True, timeout=110)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        for failed, two, on, half in json.loads(r.stdout.splitlines()[-1]):
            self.assertEqual((failed, two), ([], 2))
            self.assertLess(on, 1e-3)
            self.assertGreater(half, 50)

    def test_any_length(self):
        """Con estos largos la costura de un cilindro cae donde el surco cruza el corte: OCCT daba sólidos válidos y mal."""
        for long, L, kw, dia in ((14, None, {"kind": "MF", "size": "M48", "pitch": 3}, 48), (30, 16.25, {"kind": "MF", "size": "M48", "pitch": 3}, 48), (11, None, {}, 20), (20, None, {}, 20)):
            with self.subTest((long, L)):
                d = self.rod(dia=dia, long=long, bore=dia - 10 if dia > 30 else 0)
                f = self.thread(d, dia=dia, length=L, **kw)
                D.add(d, "cap", to=f, gap=0.2)
                self.good(d)

    def test_says_why_not(self):
        for kw, say in (({"size": "M24", "pitch": 3}, "necesita Ø 24"), ({"length": 50}, "no puede medir 50"), ({"length": 4}, "dos vueltas"), ({"gap": 2}, "holgura")):
            with self.subTest(say):
                d = self.rod()
                self.thread(d, **kw)
                self.assertRegex(self.why(d), say)
        d = self.rod(bore=10)
        self.thread(d, dia=10)
        self.assertRegex(self.why(d), "de un agujero")


if __name__ == "__main__":
    unittest.main()
