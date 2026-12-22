"""FORMS: mover y girar un cuerpo dentro de la pieza. Todo, sabido de antemano."""
import math
import unittest

from forms import doc as D
from forms import gestures as G
from forms import holes as H
from forms import place as PL
from tests import forms_parts as P
from tests.test_forms_combine import box, mix, rod, two
from tests.test_forms_ops import Base

PI = math.pi


def move(d, body, x, y, z):
    return D.add(d, "move", body=body, by=[x, y, z])


def turn(d, body, at, *turns):
    return D.add(d, "rotate", body=body, about=list(at), turns=[{"axis": a, "angle": v} for a, v in turns])


class Matriz(unittest.TestCase):
    def test_quarters_are_exact_and_in_order(self):
        def go(turns, p, at=(0, 0, 0)):
            m = PL.matrix({"type": "rotate", "about": list(at), "turns": [{"axis": a, "angle": v} for a, v in turns]}, {})
            self.assertTrue(D.rigid(m))
            return [sum(m[4 * i + k] * p[k] for k in range(3)) + m[4 * i + 3] for i in range(3)]
        self.assertEqual(go([("Z", 90)], (1, 0, 0)), [0, 1, 0])
        self.assertEqual(go([("X", 90)], (0, 1, 0)), [0, 0, 1])
        self.assertEqual(go([("Y", -270)], (0, 0, 1)), [1, 0, 0])
        self.assertEqual(go([("Z", 90), ("X", 90)], (1, 0, 0)), [0, 0, 1])      # uno detrás de otro
        self.assertEqual(go([("Z", 180)], (0, 0, 7), (10, 5, 0)), [20, 10, 7])

    def test_what_cannot_be(self):
        for f, word in (({"type": "move", "by": [0, 0, 0]}, "No se mueve"), ({"type": "move", "by": [1, 2]}, "Faltan"),
                        ({"type": "move", "by": [1e9, 0, 0]}, "Demasiado lejos"), ({"type": "move", "by": ["ancho", 0, 0]}, "ancho"),
                        ({"type": "rotate", "turns": []}, "No gira"), ({"type": "rotate", "turns": [{"axis": "Z", "angle": 720}]}, "No gira"),
                        ({"type": "rotate", "turns": [{"axis": "X", "angle": 90}, {"axis": "X", "angle": -90}]}, "No gira"),
                        ({"type": "rotate", "turns": [{"axis": "W", "angle": 5}]}, "eje")):
            with self.assertRaises(ValueError) as e:
                PL.matrix(f, {})
            self.assertIn(word, str(e.exception))


class Motor(Base):
    def go(self, d, bad=0):
        r = P.call(self.e, d)
        self.assertEqual(len(r["failed"]), bad, r["failed"])
        return r

    def box(self, r, body, lo, hi):
        got = next(b for b in r["bodies"] if b["id"] == body)["bbox"]
        for a, b in zip([*got[0], *got[1]], [*lo, *hi]):
            self.assertAlmostEqual(a, b, places=6)

    def test_only_that_body_moves(self):
        d, a, b = two(box, 100, 0, 10, 20, 30)
        d["params"]["lejos"] = {"value": 7.0}
        move(d, b, "lejos * 2", -5, 1.25)
        r = self.go(d)
        self.box(r, a, (0, 0, 0), (60, 40, 20))
        self.box(r, b, (114, -5, 1.25), (124, 15, 31.25))
        self.assertAlmostEqual(r["body"]["volume"], 48000 + 6000, places=5)

    def test_turning(self):
        d, a, b = two(box, 100, 0, 10, 20, 30)
        turn(d, b, (100, 0, 0), ("Z", 90))
        self.box(self.go(d), b, (80, 0, 0), (100, 10, 30))
        d["features"][-1]["turns"].append({"axis": "X", "angle": 90})
        self.box(self.go(d), b, (80, -30, 0), (100, 0, 10))
        d["features"][-1].update(turns=[{"axis": "Z", "angle": 45}], about=[105, 10, 0])
        k = 15 / math.sqrt(2)
        self.box(self.go(d), b, (105 - k, 10 - k, 0), (105 + k, 10 + k, 30))

    def test_moved_to_touch_can_be_joined(self):
        """Lejos no se pueden unir; llevado al borde, sí. Y al quitar el paso vuelve a decir que no."""
        d, a, b = two(box, 100, 10, 20, 20, 20)
        k = move(d, b, -40, 0, 0)
        mix(d, "union", a, b)
        r = self.go(d)
        self.assertAlmostEqual(r["body"]["volume"], 48000 + 8000, places=5)
        self.box(r, a, (0, 0, 0), (80, 40, 20))
        D.get(d, k)["off"] = True
        self.assertIn("No se tocan: hay 40 mm", self.go(d, 1)["failed"][0]["message"])

    def test_a_drill_put_in_its_place(self):
        d, a, b = two(rod, "XY", 5, 40)
        turn(d, b, (0, 0, 0), ("Y", 90))
        move(d, b, 0, 20, 10)
        mix(d, "subtract", a, b)
        self.assertAlmostEqual(self.go(d)["body"]["volume"], 48000 - PI * 25 * 40, places=4)

    def test_faces_keep_their_names(self):
        """Un agujero hecho después, en la cara de arriba del cuerpo ya girado; y uno de antes, que se va con él."""
        d = D.new_part("Prueba")
        a = box(d, 0, 0, 60, 40, 20)
        r = self.go(d)
        top = next(f for f in r["topology"]["faces"] if f["kind"] == "plane" and f["frame"]["n"][2] > 0.9)
        G.drill(d, top, (10, 10), 6)
        turn(d, a, (0, 0, 0), ("X", 90))
        r = self.go(d)
        now = next(f for f in r["topology"]["faces"] if f["names"] == top["names"])
        for x, y in zip(now["frame"]["n"], (0, -1, 0)):
            self.assertAlmostEqual(x, y, places=9)
        G.push(d, now, 5)
        r = self.go(d)
        self.assertAlmostEqual(r["body"]["volume"], 60 * 40 * 25 - PI * 9 * 25, places=4)
        now = next(f for f in r["topology"]["faces"] if f["kind"] == "plane" and f["frame"]["n"][1] < -0.9)
        G.drill(d, now, (40, 10), 8)
        self.assertAlmostEqual(self.go(d)["body"]["volume"], 60 * 40 * 25 - PI * 9 * 25 - PI * 16 * 25, places=4)

    def test_what_was_done_goes_along(self):
        """Repetir después un agujero de antes: la copia sale de donde está ahora. Y un croquis sin usar sigue en su cara."""
        d = D.new_part("Prueba")
        a = box(d, 0, 0, 60, 40, 20)
        top = next(f for f in self.go(d)["topology"]["faces"] if f["kind"] == "plane" and f["frame"]["n"][2] > 0.9)
        h = G.drill(d, top, (10, 10), 6)
        G.draw_circle(d, top, (30, 30), 4)
        sk = d["features"][-1]["id"]
        move(d, a, 100, 0, 5)
        r = self.go(d)
        self.assertAlmostEqual(r["frames"][sk]["o"][2], 25, places=9)
        D.add(d, "linear", of=[h], dir="X", step=20, count=3)
        D.add(d, "hole", sketch=sk, diameter=8, depth=None)
        r = self.go(d)
        self.assertAlmostEqual(r["body"]["volume"], 48000 - 3 * PI * 9 * 20 - PI * 16 * 20, places=4)
        self.assertEqual(sum(f["kind"] == "cylinder" for f in r["topology"]["faces"]), 4)

    def test_threads_go_along_with_their_hand(self):
        d, a, b = two(box, 100, 0, 40, 40, 20)
        for left in (False, True):
            top = next(f for f in self.go(d)["topology"]["faces"] if f["body"] == b and f["kind"] == "plane" and f["frame"]["n"][2] > 0.9)
            h = H.with_thread(H.plain(), "M", "M6", make="model")
            h["thread"]["hand"] = "left" if left else "right"
            G.drill(d, top, (110 + 20 * left, 20), h["diameter"], h["depth"], h["thread"], h["head"])
        was = self.go(d)
        turn(d, b, (120, 20, 10), ("Y", 90), ("Z", 30))
        r = self.go(d)
        self.assertEqual([(t["left"], t["want"], t["body"]) for t in r["threads"]], [(False, False, b), (True, True, b)])
        self.assertAlmostEqual(r["body"]["volume"], was["body"]["volume"], delta=1e-6 * was["body"]["volume"])      # con sus hélices
        n = r["threads"][0]["n"]
        for x, y in zip(n, (-math.cos(math.radians(30)), -0.5, 0)):
            self.assertAlmostEqual(x, y, places=9)

    def test_why_not(self):
        d, a, b = two(box, 50, 10, 30, 20, 20)
        mix(d, "subtract", a, b)
        move(d, b, 5, 0, 0)
        self.assertIn("ya se ha gastado", self.go(d, 1)["failed"][0]["message"])
        d["features"][-1].update(body="f99")
        self.assertIn("ya no existe", self.go(d, 1)["failed"][0]["message"])
        d["features"][-1].update(body=a, by=[0, 0, 0])
        self.assertIn("No se mueve", self.go(d, 1)["failed"][0]["message"])
        d = D.new_part("Vacía")
        move(d, None, 1, 0, 0)
        self.assertIn("ningún cuerpo", self.go(d, 1)["failed"][0]["message"])


if __name__ == "__main__":
    unittest.main()
