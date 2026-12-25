"""FORMS: partir un cuerpo por un plano. Entre los dos trozos, siempre el volumen de antes."""
import math
import unittest

from forms import doc as D
from forms import gestures as G
from forms import holes as H
from sketch2d import model as M
from tests import forms_parts as P
from tests.test_forms_combine import box, mix, rod
from tests.test_forms_ops import Base, block

PI = math.pi


class Partir(Base):
    def both(self, d, a, b, rel=1e-9):
        """Los dos trozos y lo que mide cada uno."""
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        got = [x["volume"] for x in r["bodies"]]
        self.assertEqual(len(got), 2)
        for x, y in zip(got, (a, b)):
            self.assertLess(abs(x - y), rel * y + 1e-9, got)
        self.assertTrue(all(f["names"] and f["ref"] for f in r["topology"]["faces"]))
        return r

    def test_in_two(self):
        d, _ = block()
        first = D.bodies(d)[0]
        s = G.split(d, "YZ", 20)
        r = self.both(d, 20 * 400, 40 * 400)                            # el nuevo es el que está hacia donde mira el plano
        self.assertEqual([x["id"] for x in r["bodies"]], [first, s])
        self.assertEqual(D.bodies(d), [first, s])
        self.assertEqual(D.alive(d), [first, s])
        cuts = [f for f in r["topology"]["faces"] if f"{s}/cut" in f["names"]]
        self.assertEqual([(f["body"], round(f["area"])) for f in cuts], [(first, 400), (s, 400)])
        self.assertEqual([f["frame"]["n"] for f in cuts], [[1, 0, 0], [-1, 0, 0]])
        D.set_param(d, "ancho", 100)
        self.both(d, 20 * 400, 80 * 400)
        D.get(d, s)["offset"] = 200
        self.bad(d, "pasa por fuera")

    def test_keep_one_side(self):
        d, _ = block()
        s = G.split(d, "YZ", 20, keep="front")
        self.ok(d, 40 * 400)
        D.get(d, s)["keep"] = "back"
        self.ok(d, 20 * 400)
        self.assertEqual(len(D.bodies(d)), 1)

    def test_by_a_face_and_go_on_working(self):
        """Por la prolongación de una cara; después cada trozo se trabaja por su lado, y se pueden volver a unir."""
        d = D.new_part("Escalón")
        a = box(d, 0, 0, 60, 40, 10)
        box(d, 0, 0, 20, 40, 30, op="add")
        r = P.call(self.e, d)
        step = next(f for f in r["topology"]["faces"] if f["kind"] == "plane" and abs(f["center"][2] - 10) < 1e-6 and f["frame"]["n"] == [0, 0, 1])
        s = G.split(d, step)
        r = self.both(d, 24000, 16000)
        top = next(f for f in r["topology"]["faces"] if f["body"] == s and abs(f["center"][2] - 30) < 1e-6)
        sk = M.new_sketch()
        M.add_point(sk, 10, 20)
        D.add(d, "hole", sketch=D.add(d, "sketch", plane={"face": top["ref"]}, sketch=sk), diameter=6, depth=None)
        r = self.both(d, 24000, 16000 - PI * 9 * 20)                    # solo agujerea el suyo
        e = next(e for e in r["topology"]["edges"] if e["body"] == s and e["kind"] == "line" and abs(e["mid"][2] - 30) < 1e-6 and e["length"] > 39)
        D.add(d, "chamfer", distance=1, edges=[e["ref"]])
        self.both(d, 24000, 16000 - PI * 9 * 20 - 20)
        mix(d, "union", a, s)
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], len(r["bodies"])), ([], 1))
        self.assertAlmostEqual(r["body"]["volume"], 40000 - PI * 180 - 20, places=4)
        self.assertEqual(D.alive(d), [a])

    def test_loose_pieces_are_asked(self):
        d = D.new_part("U")
        box(d, 0, 0, 60, 10, 20)
        box(d, 0, 10, 10, 30, 20, op="add")
        box(d, 50, 10, 10, 30, 20, op="add")
        s = G.split(d, "XZ", -25)                                        # el XZ mira hacia −Y
        self.bad(d, "salen 2 trozos sueltos", "Aceptar trozos sueltos")
        D.get(d, s)["pieces"] = True
        r = self.both(d, 2 * 10 * 15 * 20, 12000 + 2 * 10 * 15 * 20)
        self.assertEqual([x["solids"] for x in r["bodies"]], [2, 1])

    def test_a_round_one_through_its_axis(self):
        d = D.new_part("Barra")
        rod(d, "XY", 10, 50)
        G.split(d, "XZ")
        self.both(d, PI * 2500, PI * 2500)
        d = D.new_part("Barra")
        rod(d, "XY", 10, 50)
        G.split(d, "XY", 20)
        self.both(d, PI * 2000, PI * 3000)

    def test_its_operations_and_threads_go_with_it(self):
        """El patrón de un agujero que ha quedado en el trozo nuevo trabaja en él, y su rosca también."""
        d, _ = block(100, 40, 20)
        r = P.call(self.e, d)
        top = P.face(r, "f2/end")["ref"]
        sk = M.new_sketch()
        M.add_point(sk, 50, 10)
        h = D.add(d, "hole", sketch=D.add(d, "sketch", plane={"face": top}, sketch=sk), **H.with_thread(H.plain(), "M", "M6", make="model"))
        one = 80000 - P.call(self.e, d)["body"]["volume"]               # lo que quita un agujero roscado
        s = G.split(d, "YZ", 30)
        D.add(d, "linear", of=[h], dir="X", step=20, count=2)
        r = self.both(d, 24000, 56000 - 2 * one, rel=1e-4)
        self.assertEqual([x["body"] for x in r["threads"]], [s, s])

    def test_through_the_axis_of_a_thread(self):
        d, _ = block(60, 40, 20)
        sk = M.new_sketch()
        M.add_point(sk, 30, 20)
        top = P.face(P.call(self.e, d), "f2/end")["ref"]
        D.add(d, "hole", sketch=D.add(d, "sketch", plane={"face": top}, sketch=sk), **H.with_thread(H.plain(), "M", "M6", make="model"))
        whole = P.call(self.e, d)["body"]["volume"]
        self.assertLess(whole, 48000 - PI * 6.25 * 20)
        G.split(d, "YZ", 30)
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], r["body"]["valid"]), ([], True))
        self.assertLess(abs(r["body"]["volume"] / whole - 1), 1e-4)

    def test_material_and_colour_go_along(self):
        d, _ = block()
        a = D.bodies(d)[0]
        d["materials"], d["paint"] = {a: "PLA"}, {"ops": {}, "bodies": {a: "#FF0000"}, "faces": []}
        s = G.split(d, "YZ", 20)
        self.assertEqual((d["materials"][s], d["paint"]["bodies"][s]), ("PLA", "#FF0000"))
        with self.assertRaises(G.GestureError):
            G.split(D.new_part("Nada"), "XY")

    def test_twice(self):
        d, _ = block()
        a = G.split(d, "YZ", 20)
        b = G.split(d, "YZ", 40, body=a)
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], [round(x["volume"]) for x in r["bodies"]]), ([], [8000, 8000, 8000]))
        self.assertEqual(D.bodies(d)[1:], [a, b])


if __name__ == "__main__":
    unittest.main()
