"""Revisar y arreglar chapas mal hechas a propósito (D-276), contra cuentas hechas a mano. Piezas sintéticas."""
import copy
import math
import os
import tempfile
import unittest

from forms import doc as D
from forms import engine as E
from forms import export as X
from forms import importer as I
from forms import sheet as S
from forms import sheet_check as C
from forms import sheet_fix as F
from sketch2d import model as M
from tests import forms_parts as P
from tests import test_forms_sheet as TS

add, disc, rect = TS.add, TS.disc, TS.rect

T = 1.5


def _bytes(p):
    with open(p, "rb") as f:
        return f.read()


class Minimos(unittest.TestCase):
    """Sin motor."""

    def test_minimums(self):
        self.assertEqual(C.minimums(1.5), {"hole_bend": 5.25, "hole_hole": 3.0, "hole_edge": 3.0, "hole": 1.5, "flange": 6.0, "radius": 1.5, "relief": 1.5, "corner": 1.0})
        self.assertEqual(C.minimums(0.5)["relief"], 1.0)
        self.assertEqual(C.minimums(1.5, {"flange": 9, "otra": 1, "hole": None})["flange"], 9)
        for bad in ({"flange": -1}, {"relief": 0}, {"hole": math.nan}):
            with self.assertRaises(ValueError):
                C.minimums(1.5, bad)
        for r in C.RULES.values():
            self.assertTrue(r[4])                                      # cada una dice de dónde sale

    def test_bend_profile_area(self):
        for g in (30, 90, 150):
            for r in (0, 0.5, 3):
                leg = 20.0
                loop, area = C._bend_loop(math.radians(g), r, T, leg)
                pts = []
                for e in loop:
                    if e["kind"] == "line":
                        pts.append(e["a"])
                        continue
                    a, b = (math.atan2(e[k][1] - e["c"][1], e[k][0] - e["c"][0]) for k in "ab")
                    b += 2 * math.pi if b < a else 0
                    run = [[e["c"][0] + e["r"] * math.cos(a + (b - a) * i / 400), e["c"][1] + e["r"] * math.sin(a + (b - a) * i / 400)] for i in range(400)]
                    pts += run if e["fwd"] else run[::-1]
                got = abs(sum(p[0] * q[1] - p[1] * q[0] for p, q in zip(pts, pts[1:] + pts[:1])) / 2)
                self.assertAlmostEqual(got, area, 1)


@unittest.skipUnless(P.HAS, P.WHY)
class Arreglar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    edge = TS.Desplegar.edge

    def base(self, *flanges, r=2.0, length=25, **kw):
        d = D.new_part("Chapa")
        add(d, rect(0, 0, 120, 80), "XY", T)
        for p in flanges:
            D.add(d, "flange", edges=[self.edge(d, p)], length=length, radius=r, **kw)
        return d

    def review(self, d, mins=None):
        return F.review(self.e, D.plan(d), mins)

    def codes(self, r):
        return [(x["group"], x["code"]) for x in r["items"]]

    def do(self, d, x, option=""):
        """Aplica un arreglo y devuelve la revisión de después."""
        F.apply(d, x, option)
        got = self.e.call("rebuild", {**D.plan(d), "topology": False})
        self.assertEqual(got["failed"], [])
        return self.review(d)

    def one(self, r, code):
        got = [x for x in r["items"] if x["code"] == code]
        self.assertEqual(len(got), 1, self.codes(r))
        return got[0]

    # ---------------------------------------------------------------- bien hecha: nada que decir
    def test_a_good_part_is_left_alone(self):
        d = self.base((120, 40, T), (60, 0, T), (0, 40, T))
        add(d, disc(60, 40, 4), "XY", 10, "cut", both=True)
        r = self.review(d)
        self.assertEqual(r["items"], [])
        self.assertTrue(r["unfold"]["ok"])

    # ---------------------------------------------------------------- lo seguro
    def test_relief_cuts(self):
        d = self.base((120, 40, T), **{"from": 20, "to": 20})
        r = self.review(d)
        x = self.one(r, "relief")
        self.assertEqual((x["group"], x["short"], len(x["at3"])), ("safe", "2 cortes de 1,5 × 3,5 mm", 2))
        v0 = r["sheet"]["volume"]
        done, last = F.safe(self.e, d, D.plan)
        self.assertEqual((len(done), last["items"]), (1, []))
        self.assertAlmostEqual(v0 - last["sheet"]["volume"], 2 * 1.5 * 3.5 * T, 6)
        self.assertEqual(F.done(d)[0]["after"], "2 de 1,5 × 3,5 mm")
        self.assertEqual(last["unfold"]["size"], r["unfold"]["size"])

    def test_radius_keeps_the_outside(self):
        for more in ({}, {"from": 20, "to": 20}):
            d = self.base((120, 40, T), r=0.5, **more)
            r = self.review(d)
            self.assertEqual(self.one(r, "radius")["short"], "Radio de 0,5 a 1,5 mm")
            _done, last = F.safe(self.e, d, D.plan)
            self.assertEqual(last["items"], [])
            self.assertEqual([b["r"] for b in last["unfold"]["bends"]], [1.5])
            c = F.compare(r, last)
            self.assertTrue(c["same_outside"])
            # por fuera, 122 y 25: hasta donde empieza el pliegue nuevo, y su franja
            self.assertAlmostEqual(last["unfold"]["size"][0], 120 + 2.0 - 3.0 + 25 - 3.0 + S.width(math.pi / 2, 1.5, T, {}), 5)

    def test_a_sharp_bend_gets_a_radius(self):
        for y, w in ((0, 80), (20, 40)):
            d = D.new_part("Pico")
            add(d, rect(0, 0, 120, 80), "XY", T)
            add(d, rect(120, y, T, w), "XY", 25, "add")
            r = self.review(d)
            self.assertEqual(self.codes(r)[0], ("safe", "sharp"))
            self.assertFalse(r["unfold"]["ok"])
            _done, last = F.safe(self.e, d, D.plan)
            self.assertEqual(last["items"], [])
            self.assertTrue(last["unfold"]["ok"])
            self.assertTrue(F.compare(r, last)["same_outside"])
            self.assertEqual(last["unfold"]["bends"][0]["r"], 1.5)

    def test_corner(self):
        d = self.base((60, 0, T), (120, 40, T), r=0.3)
        r = self.review(d, {"radius": 0.3})
        x = self.one(r, "corner")
        self.assertAlmostEqual(x["now"], 0.3 * math.sqrt(2), 4)
        _done, last = F.safe(self.e, d, D.plan, {"radius": 0.3})
        self.assertEqual(last["items"], [])
        self.assertGreaterEqual(min([w["gap"] for w in last["sheet"]["walls"]], default=9), 1 - 1e-6)
        self.assertTrue(last["unfold"]["ok"])

    def test_a_wider_radius_at_a_corner(self):
        """El pliegue más ancho pisaría la punta del de al lado: se recorta, y la pieza sigue abriéndose."""
        d = self.base((60, 80, T), r=0.5)
        D.add(d, "flange", edges=[self.edge(d, (0, 40, T))], length=25, radius=2)
        r = self.review(d)
        self.assertEqual(self.codes(r), [("safe", "radius")])
        done, last = F.safe(self.e, d, D.plan)
        self.assertEqual((len(done), last["items"]), (2, []))
        self.assertTrue(last["unfold"]["ok"], last["unfold"]["notes"])
        self.assertTrue(F.compare(r, last)["same_outside"])
        self.assertEqual(F.done(d)[1], {"id": done[1], "what": "Recorte en el rincón de dos pliegues", "before": "0 mm", "after": "1 mm", "safe": True})

    def test_what_the_user_unticks_stays(self):
        d = self.base((120, 40, T), r=0.5, **{"from": 20, "to": 20})
        r = self.review(d)
        _done, last = F.safe(self.e, d, D.plan, skip=[F.key(self.one(r, "relief"))])
        self.assertEqual(self.codes(last), [("safe", "relief")])
        self.assertEqual([x["what"] for x in F.done(d)], ["Radio del pliegue 1"])

    # ---------------------------------------------------------------- lo que decide el usuario
    def test_hole_near_a_bend(self):
        d = self.base((120, 40, T))
        add(d, disc(114, 40, 4), "XY", 10, "cut", both=True)                      # a 2 mm de donde empieza el pliegue
        r = self.review(d)
        x = self.one(r, "hole_bend")
        self.assertEqual((x["group"], x["title"]), ("ask", "Agujero a 2 mm del pliegue: quedaría ovalado"))
        self.assertEqual([o["id"] for o in x["options"]], ["move", "keep", "remove"])
        self.assertAlmostEqual(x["options"][0]["by"], 3.25, 4)
        self.assertAlmostEqual(x["options"][0]["to3"][0], 110.75, 4)
        for opt, holes in (("move", 1), ("remove", 0)):
            k = copy.deepcopy(d)
            last = self.do(k, x, opt)
            self.assertEqual(last["items"], [])
            self.assertEqual(last["unfold"]["holes"], holes)
        with self.assertRaises(ValueError):
            F.apply(d, x, "keep")

    def test_hole_near_the_edge_and_two_together(self):
        d = self.base((120, 40, T))
        add(d, disc(20, 6, 5), "XY", 10, "cut", both=True)
        x = self.one(self.review(d), "hole_edge")
        self.assertAlmostEqual(x["now"], 1.0, 5)
        self.assertEqual(self.do(d, x, "move")["items"], [])
        d = self.base((120, 40, T))
        for cx in (50, 60):
            add(d, disc(cx, 40, 4.5), "XY", 10, "cut", both=True)
        x = self.one(self.review(d), "hole_hole")
        self.assertEqual([o["id"] for o in x["options"]], ["move", "join", "keep", "remove"])
        self.assertAlmostEqual(x["options"][0]["by"], 2.0, 4)
        for opt, holes in (("move", 2), ("join", 1), ("remove", 1)):
            last = self.do(copy.deepcopy(d), x, opt)
            self.assertEqual((last["items"], last["unfold"]["holes"]), ([], holes), opt)

    def test_tiny_hole(self):
        d = self.base((120, 40, T))
        add(d, disc(60, 40, 0.5), "XY", 10, "cut", both=True)
        x = self.one(self.review(d), "hole")
        self.assertEqual(x["options"][0]["text"], "Agrandarlo a 1,5 mm")
        self.assertEqual(self.do(d, x, "grow")["items"], [])

    def test_facing_holes(self):
        d = self.base((120, 40, T), (0, 40, T))
        add(d, disc(40, 14, 3), "YZ", 10, "cut", both=True)                       # la de la izquierda
        f = D.add(d, "sketch", plane="YZ", sketch=disc(42, 14, 3), offset=115)
        D.add(d, "extrude", sketch=f, op="cut", distance=20)
        r = self.review(d)
        x = self.one(r, "facing")
        self.assertAlmostEqual(x["now"], 2.0, 5)
        self.assertEqual([o["id"] for o in x["options"]], ["move1", "move2", "keep", "remove1", "remove2"])
        for opt in ("move1", "move2", "remove1"):
            self.assertEqual(self.do(copy.deepcopy(d), x, opt)["items"], [], opt)

    def test_short_flange(self):
        d = self.base((120, 40, T), length=4.5)
        r = self.review(d)
        x = self.one(r, "flange")
        self.assertAlmostEqual(x["now"], 4.5, 5)
        self.assertEqual([o["id"] for o in x["options"]], ["grow", "keep", "remove"])
        k = copy.deepcopy(d)
        last = self.do(k, x, "grow")
        self.assertEqual(last["items"], [])
        self.assertAlmostEqual(last["unfold"]["size"][0] - r["unfold"]["size"][0], 1.5, 5)
        F.apply(d, x, "remove")
        got = self.e.call("rebuild", {**D.plan(d), "topology": False})
        self.assertEqual(got["failed"], [])
        self.assertAlmostEqual(got["body"]["volume"], 120 * 80 * T, 5)

    def test_a_step_is_fixed_in_a_copy(self):
        """Lo mismo con una pieza traída de un STEP, girada y movida; el archivo no cambia y la copia sale en STEP."""
        d = self.base((120, 40, T), r=0.5, **{"from": 20, "to": 20})
        add(d, disc(113, 40, 4), "XY", 10, "cut", both=True)
        D.add(d, "rotate", about=[5, 6, 7], turns=[{"axis": "X", "angle": 33}, {"axis": "Z", "angle": 21}])
        with tempfile.TemporaryDirectory() as t:
            src = os.path.join(t, "mal.step")
            X.export(self.e, d, src)
            raw = _bytes(src)
            part = D.new_part("Copia")
            I.bring(part, I.look(self.e, src), 0, t)

            def plan(p):
                return D.plan(p, files=t)
            r = F.review(self.e, plan(part))
            self.assertEqual({x["code"] for x in r["items"]}, {"radius", "relief", "hole_bend"})
            done, last = F.safe(self.e, part, plan)
            self.assertEqual((len(done), self.codes(last)), (2, [("ask", "hole_bend")]))
            F.apply(part, last["items"][0], "move")
            last = F.review(self.e, plan(part))
            self.assertEqual(last["items"], [])
            self.assertTrue(last["unfold"]["ok"])
            out = os.path.join(t, "bien.step")
            X.export(self.e, part, out, files=t)
            self.assertGreater(os.path.getsize(out), 1000)
            self.assertEqual(_bytes(src), raw)
            # deshacer uno solo: los demás siguen
            part["features"] = [f for f in part["features"] if f["id"] != done[-1]]
            self.assertIn("radius", {x["code"] for x in F.review(self.e, plan(part))["items"]})

    def test_a_hole_in_the_way_of_a_radius(self):
        """El pliegue nuevo pisaría el agujero: el radio no se ofrece hasta mover el agujero."""
        d = self.base((120, 40, T), r=0.5)
        add(d, disc(115.5, 40, 4), "XY", 10, "cut", both=True)
        r = self.review(d)
        self.assertEqual(self.one(r, "radius")["group"], "no")
        r = self.do(d, self.one(r, "hole_bend"), "move")
        self.assertEqual(self.one(r, "radius")["group"], "safe")

    # ---------------------------------------------------------------- lo que no se toca
    def test_what_is_not_safe_is_said(self):
        d = D.new_part("Tubo")
        add(d, disc(0, 0, 20), "XY", 60)
        add(d, disc(0, 0, 18), "XY", 60, "cut")
        r = self.review(d)
        self.assertEqual({x["group"] for x in r["items"]}, {"no"})
        self.assertIn("tubo cerrado", r["error"])
        d = self.base((120, 40, T))
        add(d, rect(110, 30, 7, 20), "XY", 10, "cut", both=True)                  # una ventana a 3 mm
        x = self.one(self.review(d), "hole_bend")
        self.assertEqual((x["group"], x.get("options")), ("no", None))
        with self.assertRaises(ValueError):
            F.apply(d, x)

    def test_a_stale_fix_is_refused(self):
        """La pieza cambia debajo de un arreglo: falla y se dice, no hace otra cosa."""
        d = self.base((120, 40, T))
        add(d, disc(114, 40, 4), "XY", 10, "cut", both=True)
        fid = F.apply(d, self.one(self.review(d), "hole_bend"), "move")
        sk = next(x for x in reversed(d["features"]) if x["type"] == "sketch")["sketch"]
        for e in M.curves(sk):
            e["r"] = 3.0                                                          # el agujero ya es otro
        failed = self.e.call("rebuild", {**D.plan(d), "topology": False})["failed"]
        self.assertEqual([f["feature"] for f in failed], [fid])
        self.assertIn("no se toca", failed[0]["message"])


if __name__ == "__main__":
    unittest.main()
