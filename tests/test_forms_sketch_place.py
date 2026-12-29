"""El croquis como entidad propia (D-514), sin ventana: copias sueltas y enlazadas, cambiar de cara con lo que sale de él y varias operaciones del mismo."""
import copy
import math
import unittest

from forms import doc as D
from forms import gestures as G
from forms import session as SS
from forms import sketch_place as SP
from tests import forms_parts as P
from tests.test_forms_ops import Base

PI = math.pi


class Receta(unittest.TestCase):
    def setUp(self):
        self.p = D.new_part("a")
        self.sk = P.rect_sketch(x=0, y=0, w=10, h=10, dw="10", dh="10")[0]
        self.a = D.add(self.p, "sketch", plane="XY", sketch=copy.deepcopy(self.sk))

    def ids(self):
        return [f["id"] for f in self.p["features"]]

    def change(self, fn):
        was = copy.deepcopy(self.p)
        fn(self.p)
        SP.sync(self.p, was)

    def test_place(self):
        at = SP.resolve({"c": [5, 5], "x": 20, "y": "ancho/2", "a": 90}, {"ancho": 60.0})
        self.assertEqual(at, [15.0, 25.0, 90.0, 5.0, 5.0])
        for q, want in (((5, 5), (20, 30)), ((10, 5), (20, 35))):
            for u, v in zip(SP.moved(q, at), want):
                self.assertAlmostEqual(u, v)
        self.assertIsNone(SP.resolve({"c": [5, 5]}, {}))
        self.assertIsNone(SP.resolve(None, {}))
        for bad in ({}, 3, {"c": [1]}, {"c": [0, float("nan")]}, {"c": [0, 0], "x": 1e9}):
            with self.assertRaises(ValueError):
                SP.resolve(bad, {})

    def test_loose_and_linked(self):
        b = SP.copy_to(self.p, self.a, "XZ")
        c = SP.copy_to(self.p, self.a, "YZ", link=True)
        d = SP.copy_to(self.p, c, "YZ", link=True, offset=5)
        self.assertEqual((SP.twins(self.p, self.a), SP.twins(self.p, b)), ([c, d], []))
        get = lambda k: D.get(self.p, k)["sketch"]  # noqa: E731
        self.change(lambda p: get(d)["dims"].clear())             # se cambia una copia: cambian todas, también el primero
        self.assertEqual(get(self.a), get(d))
        self.assertEqual(get(c), get(d))
        self.assertNotEqual(get(b), get(d))
        self.change(lambda p: SP.release(p, c))
        self.change(lambda p: get(c)["entities"].clear())
        self.assertNotEqual(get(self.a), get(c))
        self.change(lambda p: p["features"].remove(D.get(p, d)))  # el que se queda solo ya no está enlazado
        self.assertNotIn("twin", D.get(self.p, self.a))

    def test_move_goes_after_what_it_leans_on(self):
        e = D.add(self.p, "extrude", sketch=self.a, op="new", distance=5)
        b = D.add(self.p, "sketch", plane="XY", sketch=copy.deepcopy(self.sk))
        x = D.add(self.p, "extrude", sketch=b, op="add", distance=20)
        h = D.add(self.p, "helper", what="plane", how="offset", on=["XY"], distance=40)
        SP.move_to(self.p, b, {"helper": h}, {"c": [0, 0], "x": 1, "y": 0, "a": 0})
        self.assertEqual(self.ids(), [self.a, e, h, b, x])
        SP.move_to(self.p, b, "XZ")
        self.assertNotIn("place", D.get(self.p, b))
        with self.assertRaises(SP.PlaceError):
            SP.move_to(self.p, self.a, {"face": {"name": f"{e}/top"}})

    def test_old_documents_do_not_change(self):
        doc = D.new_form("x", P.plate()[0])
        was = copy.deepcopy(doc)
        SP.sync(D.first(doc), D.first(was))
        self.assertEqual(doc, was)
        self.assertFalse(any("place" in s for s in D.plan(D.first(doc))["steps"]))


@unittest.skipUnless(P.HAS, P.WHY)
class Solido(Base):
    def session(self):
        s = SS.Session(self.e, D.new_form("Placa", P.plate()[0]))
        s.rebuild()
        return s

    def top(self, s):
        return max((f for f in s.shown["topology"]["faces"] if f["kind"] == "plane"), key=lambda f: f["center"][2])

    def test_copy_move_and_reuse(self):
        s = self.session()
        self.assertEqual(s.failed, [])
        v0, src = s.shown["body"]["volume"], next(f["id"] for f in s.part["features"] if f["type"] == "sketch")
        self.assertAlmostEqual(v0, 60 * 40 * 8)
        out = []
        s.change("copia", lambda p: out.append(SP.copy_to(p, src, G._plane(self.top(s)), {"c": [30, 20], "x": 30, "y": 20, "a": 90}, True)))
        fr = s.result["frames"][out[0]]
        self.assertAlmostEqual(abs(fr["x"][1]), 1.0)
        self.assertAlmostEqual(fr["o"][2], 8.0)
        s.change("alto", lambda p: out.append(D.add(p, "extrude", sketch=out[0], op="add", distance=5)))
        self.assertEqual(s.failed, [])
        lo, hi = s.shown["body"]["bbox"]
        self.assertAlmostEqual(hi[2] - lo[2], 13, places=4)
        self.assertAlmostEqual(hi[1] - lo[1], 60, places=4)        # girado: el largo va en Y
        s.change("a la cara de abajo", lambda p: SP.move_to(p, out[0], "XY", None))
        self.assertAlmostEqual(s.shown["body"]["volume"], v0, places=3)
        s.change("otra del mismo", lambda p: D.add(p, "extrude", sketch=src, op="add", distance=20))
        self.assertAlmostEqual(s.shown["body"]["volume"], 60 * 40 * 20, places=3)
        self.assertEqual(s.failed, [])


if __name__ == "__main__":
    unittest.main()
