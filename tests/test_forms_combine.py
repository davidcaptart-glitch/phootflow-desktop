"""FORMS: varios cuerpos en una pieza y unir, restar e intersecar. Todos los volúmenes, sabidos de antemano."""
import json
import math
import os
import tempfile
import unittest

from forms import doc as D
from forms import export as X
from forms import holes as H
from forms import session as SS
from sketch2d import model as M
from tests import forms_parts as P
from tests.test_forms_holes import turns
from tests.test_forms_ops import Base

PI = math.pi


def box(d, x, y, w, h, t, z=0.0, op="new"):
    """Un prisma recto: su operación."""
    sk, *_ = P.rect_sketch(x=x, y=y, w=w, h=h, dw=str(w), dh=str(h))
    return D.add(d, "extrude", sketch=D.add(d, "sketch", plane="XY", offset=z, sketch=sk), op=op, distance=t)


def rod(d, plane, r, length, at=(0.0, 0.0), start=0.0, op="new"):
    sk = M.new_sketch()
    c = M.add_point(sk, *at)
    M.add_constraint(sk, "fixed", [c])
    M.add_circle(sk, c, r)
    return D.add(d, "extrude", sketch=D.add(d, "sketch", plane=plane, offset=start, sketch=sk), op=op, distance=length)


def two(second, *a, **k):
    """Un bloque de 60 × 40 × 20 (48 000 mm³) y otro cuerpo."""
    d = D.new_part("Prueba")
    return d, box(d, 0, 0, 60, 40, 20), second(d, *a, **k)


def mix(d, op, target, *tools, **k):
    return D.add(d, "combine", op=op, target=target, tools=list(tools), keep=k.pop("keep", False), **k)


class Cuentas(Base):
    def vol(self, d):
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertTrue(r["body"]["valid"])
        return r["body"]["volume"]

    def why(self, d, *words):
        """El motivo de que la última operación no salga; lo demás se queda como estaba."""
        r = P.call(self.e, d)
        self.assertEqual([f["feature"] for f in r["failed"]], [d["features"][-1]["id"]])
        for w in words:
            self.assertIn(w, r["failed"][0]["message"])
        self.assertEqual(len(r["bodies"]), 2)
        return r

    def test_two_bodies_do_not_mix(self):
        d, a, b = two(box, 50, 10, 30, 20, 20)
        r = P.call(self.e, d)
        self.assertEqual([(x["id"], x["solids"], x["faces"]) for x in r["bodies"]], [(a, 1, 6), (b, 1, 6)])
        self.assertAlmostEqual(r["bodies"][1]["volume"], 12000, places=6)
        self.assertEqual(r["body"]["bbox"][1][0].__round__(6), 80)
        self.assertEqual({f["body"] for f in r["topology"]["faces"]}, {a, b})
        self.assertEqual({(f["ref"] or {}).get("body") for f in r["topology"]["faces"]}, {None, b})      # el primero no lo dice: como lo guardado antes
        self.assertEqual(D.bodies(d), [a, b])

    def test_boxes(self):
        for op, want in (("union", 56000), ("subtract", 44000), ("intersect", 4000)):
            d, a, b = two(box, 50, 10, 30, 20, 20)
            mix(d, op, a, b)
            self.assertAlmostEqual(self.vol(d), want, places=5)
            r = P.call(self.e, d)
            self.assertEqual([x["id"] for x in r["bodies"]], [a])
            # al revés: la herramienta es la otra
            d, a, b = two(box, 50, 10, 30, 20, 20)
            mix(d, op, b, a)
            self.assertAlmostEqual(self.vol(d), {"subtract": 8000}.get(op, want), places=5)

    def test_two_crossed_cylinders(self):
        """Lo común a dos cilindros iguales cruzados es 16/3·r³ (Steinmetz), sin π."""
        for op, want in (("intersect", 16 / 3 * 1000), ("union", 2 * PI * 100 * 60 - 16 / 3 * 1000), ("subtract", PI * 100 * 60 - 16 / 3 * 1000)):
            d = D.new_part()
            a, b = rod(d, "XY", 10, 60, start=-30), rod(d, "YZ", 10, 60, start=-30)
            mix(d, op, a, b, pieces=True)
            self.assertAlmostEqual(self.vol(d) / want, 1, places=5)

    def test_several_tools_and_keeping_them(self):
        d, a, b = two(rod, "XY", 5, 40, (15, 20), -10)
        c = rod(d, "XY", 4, 40, (45, 20), -10)
        k = mix(d, "subtract", a, b, c, keep=True)
        r = P.call(self.e, d)
        self.assertEqual([x["id"] for x in r["bodies"]], [a, b, c])
        self.assertAlmostEqual(r["bodies"][0]["volume"], 48000 - PI * 20 * (25 + 16), places=4)
        self.assertAlmostEqual(r["bodies"][1]["volume"], PI * 25 * 40, places=4)
        D.get(d, k)["keep"] = False
        self.assertEqual([x["id"] for x in P.call(self.e, d)["bodies"]], [a])

    def test_why_not(self):
        d, a, b = two(box, 70, 0, 10, 10, 10)
        mix(d, "union", a, b)
        for op in D.COMBINE:
            d["features"][-1]["op"] = op
            self.why(d, "No se tocan", "10 mm")
        d, a, b = two(box, 60, 0, 10, 10, 10)                          # pegados por una cara
        mix(d, "subtract", a, b)
        self.why(d, "solo toca la pieza por fuera")
        d["features"][-1]["op"] = "union"
        self.assertAlmostEqual(self.vol(d), 49000, places=6)
        d, a, b = two(box, 60, 40, 10, 10, 20)                         # por una arista
        mix(d, "union", a, b)
        self.why(d, "arista")
        d, a, b = two(box, -5, -5, 80, 80, 40)
        mix(d, "subtract", a, b)
        self.why(d, "queda vacío")
        d, a, b = two(box, 10, 10, 5, 5, 5, 5)
        mix(d, "union", a, b)
        self.why(d, "entera dentro")

    def test_loose_pieces_only_if_accepted(self):
        d, a, b = two(box, 25, -5, 10, 60, 30, -5)
        k = mix(d, "subtract", a, b)
        self.why(d, "2 trozos")
        D.get(d, k)["pieces"] = True
        self.assertAlmostEqual(self.vol(d), 40000, places=5)

    def test_wrong_choices(self):
        d, a, b = two(box, 50, 10, 30, 20, 20)
        k = mix(d, "union", a)
        self.why(d, "Falta elegir la herramienta")
        D.get(d, k)["tools"] = [a]
        self.why(d, "mismo cuerpo")
        D.get(d, k)["tools"] = ["f99"]
        self.why(d, "ya no existe")
        D.get(d, k)["tools"] = [b]
        mix(d, "union", a, b)
        r = P.call(self.e, d)
        self.assertIn("ya se ha gastado", r["failed"][0]["message"])
        self.assertAlmostEqual(r["body"]["volume"], 56000, places=5)

    def test_each_operation_works_on_its_body(self):
        """Una cara o una arista del segundo cuerpo llevan allí la operación; sin elegir nada, va al primero."""
        d, a, b = two(box, 100, 0, 20, 20, 10)
        r = P.call(self.e, d)
        top = next(f for f in r["topology"]["faces"] if f["body"] == b and f["names"] == [b + "/end"])
        sk = M.new_sketch()
        M.add_constraint(sk, "fixed", [M.add_point(sk, 110, 10)])
        h = D.add(d, "hole", sketch=D.add(d, "sketch", plane={"face": top["ref"]}, sketch=sk), diameter=6, depth=None)
        D.add(d, "push", face=top["ref"], distance=5)
        rod(d, "XY", 5, 30, (15, 20), op="cut")
        v = [x["volume"] for x in P.call(self.e, d)["bodies"]]
        self.assertAlmostEqual(v[0], 48000 - PI * 25 * 20, places=4)
        self.assertAlmostEqual(v[1], 20 * 20 * 15 - PI * 9 * 15, places=4)
        D.add(d, "linear", of=[h], dir="X", step=5.0, count=2)          # el patrón, en el cuerpo de lo que repite
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertLess(r["bodies"][1]["volume"], v[1] - 1)
        self.assertAlmostEqual(r["bodies"][0]["volume"], v[0], places=4)
        e = [next(e for e in r["topology"]["edges"] if e["body"] == k and e["ref"])["ref"] for k in (a, b)]
        D.add(d, "fillet", radius=1, edges=e)
        self.assertIn("cuerpos distintos", P.call(self.e, d)["failed"][0]["message"])

    def test_the_result_is_editable_like_any_other(self):
        """Las caras de los dos siguen con su nombre, y cambiar una medida de antes lo rehace todo."""
        d, a, b = two(rod, "XY", 5, 40, (30, 20), -10)
        mix(d, "union", a, b)
        r = P.call(self.e, d)
        rim = next(e for e in r["topology"]["edges"] if e.get("radius") and abs(e["mid"][2] - 30) < 1e-6)
        D.add(d, "chamfer", distance=1, edges=[rim["ref"]])
        cone = PI * 25 * 1 - PI / 3 * (25 + 20 + 16)
        self.assertAlmostEqual(self.vol(d), 48000 + PI * 25 * 20 - cone, places=4)
        D.get(d, b)["distance"] = 50
        self.assertAlmostEqual(self.vol(d), 48000 + PI * 25 * 30 - cone, places=4)

    def test_saving_and_undoing(self):
        d, a, b = two(box, 50, 10, 30, 20, 20)
        s = SS.Session(self.e, D.new_form("Prueba", d))
        before = json.dumps(s.doc)
        s.change("Restar", lambda p: mix(p, "subtract", a, b))
        self.assertAlmostEqual(s.shown["body"]["volume"], 44000, places=5)
        again = D.clean(json.loads(D.dumps(s.doc)))
        self.assertEqual(again["parts"], s.doc["parts"])
        self.assertEqual(again["version"], 2)
        s.undo()
        self.assertEqual(json.dumps(s.doc), before)
        self.assertAlmostEqual(s.shown["body"]["volume"], 60000, places=5)


class Roscas(Base):
    def drilled(self, make="model"):
        """El bloque con un segundo cuerpo encima (20 × 20 × 10) que lleva una rosca M6 a izquierdas."""
        d, a, b = two(box, 20, 10, 20, 20, 10, 20)
        top = next(f for f in P.call(self.e, d)["topology"]["faces"] if f["names"] == [b + "/end"])
        sk = M.new_sketch()
        M.add_constraint(sk, "fixed", [M.add_point(sk, 30, 20)])
        kw = {"gap": 0} if make == "model" else {}
        h = D.add(d, "hole", sketch=D.add(d, "sketch", plane={"face": top["ref"]}, sketch=sk), **H.with_thread(H.plain(), "M", "M6", hand="left", make=make, **kw))
        return d, a, b, H.resolve(D.get(d, h), {})["thread"]

    def test_a_union_keeps_the_hand(self):
        d, a, b, th = self.drilled()
        mix(d, "union", a, b)
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertEqual([(m["label"], m["left"], m["want"], m["body"]) for m in r["threads"]], [("M6 izquierda", True, True, a)])
        self.assertLess(abs(r["body"]["volume"] - (48000 + 4000 - H.removed(th, 10))), 0.1)
        self.assertLess(turns(self.e, d, (30, 20, 25)), 0)
        r = self.e.call("rebuild", {**D.plan(d), "simple": True})
        self.assertTrue(r["simple"])
        self.assertAlmostEqual(r["body"]["volume"], 52000 - PI * (th["minor"] / 2) ** 2 * 10, places=4)

    def test_subtracting_does_not_leave_a_thread_that_is_not_there(self):
        d, a, b, th = self.drilled("tap")
        D.get(d, D.get(d, b)["sketch"])["offset"] = 15                 # ahora entra 5 mm en el bloque
        k = mix(d, "subtract", a, b)
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], r["threads"]), ([], []))
        self.assertAlmostEqual(r["body"]["volume"], 48000 - 5 * (400 - PI * 2.5 ** 2), places=4)
        D.get(d, k)["keep"] = True
        self.assertEqual([m["body"] for m in P.call(self.e, d)["threads"]], [b])


class Salida(Base):
    def test_every_body_goes_out(self):
        """También si se tocan: son dos sólidos cerrados, no uno mal cerrado."""
        with tempfile.TemporaryDirectory() as t:
            for x in (60, 100):
                d, a, b = two(box, x, 10, 20, 20, 20)
                for ext in (".step", ".stl", ".3mf"):
                    rep = X.export(self.e, d, os.path.join(t, "a" + ext))
                    self.assertEqual((rep["bodies"], rep["solids"], rep["closed"]), (2, 2, True))
                    self.assertAlmostEqual(rep["back"], 56000, delta=0.05)
                    self.assertIn("2 cuerpos", rep["say"][0])
            mix(d, "union", a, b)
            self.assertIn("No se tocan", X.export(self.e, d, os.path.join(t, "b.step"))["warnings"][0])


if __name__ == "__main__":
    unittest.main()
