"""FORMS: la transición entre perfiles. Los volúmenes de caras rectas, por la fórmula del prismatoide."""
import math
import unittest

from forms import doc as D
from sketch2d import model as M
from tests import forms_parts as P
from tests.test_forms_ops import Base, block

PI = math.pi


def rect(d, w, h, z, x=0.0, y=0.0, hole=None):
    """Un rectángulo centrado en (x, y)."""
    sk = M.new_sketch()
    ps = [M.add_point(sk, x + a * w / 2, y + b * h / 2) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for i in range(4):
        M.add_line(sk, ps[i], ps[(i + 1) % 4])
    if hole:
        M.add_circle(sk, M.add_point(sk, x, y), hole)
    return D.add(d, "sketch", plane="XY", offset=z, sketch=sk)


def circle(d, r, z, x=0.0, y=0.0, hole=None):
    sk = M.new_sketch()
    c = M.add_point(sk, x, y)
    for k in (r, hole):
        if k:
            M.add_circle(sk, c, k)
    return D.add(d, "sketch", plane="XY", offset=z, sketch=sk)


def ngon(d, n, r, z):
    sk = M.new_sketch()
    ps = [M.add_point(sk, r * math.cos(2 * PI * i / n), r * math.sin(2 * PI * i / n)) for i in range(n)]
    for i in range(n):
        M.add_line(sk, ps[i], ps[(i + 1) % n])
    return D.add(d, "sketch", plane="XY", offset=z, sketch=sk)


def ellipse(d, a, b, z):
    sk = M.new_sketch()
    M.add_ellipse(sk, M.add_point(sk, 0, 0), (a, 0), b / a)
    return D.add(d, "sketch", plane="XY", offset=z, sketch=sk)


def dot(d, z):
    sk = M.new_sketch()
    M.add_point(sk, 0, 0)
    return D.add(d, "sketch", plane="XY", offset=z, sketch=sk)


def loft(d, *sks, **k):
    return D.add(d, "loft", sections=[{"sketch": s} for s in sks], **{"op": "new", **k})


class Rectas(Base):
    def test_between_two_rectangles(self):
        d = D.new_part("Tolva")
        a, b = rect(d, 60, 40, 0), rect(d, 30, 20, 50)
        f = loft(d, a, b, ruled=True)
        want = 50 / 6 * (2400 + 600 + 4 * 45 * 30)
        r = self.ok(d, want)
        self.assertEqual(len(r["topology"]["faces"]), 6)
        self.assertAlmostEqual(P.face(r, f"{f}/end")["area"], 600)
        D.get(d, b)["offset"] = 100
        self.ok(d, 2 * want)
        D.get(d, f)["ruled"] = False                                    # con dos perfiles da lo mismo
        self.ok(d, 2 * want, rel=1e-6)

    def test_cone_and_point(self):
        d = D.new_part("Cono")
        loft(d, circle(d, 20, 0), circle(d, 10, 60), ruled=True)
        self.ok(d, PI * 60 / 3 * (400 + 100 + 200), rel=1e-6)
        d = D.new_part("Pirámide")
        loft(d, rect(d, 60, 60, 0), dot(d, 90), ruled=True)
        r = self.ok(d, 3600 * 30, rel=1e-6)
        self.assertEqual(len(r["topology"]["faces"]), 5)
        d = D.new_part("Al revés")
        loft(d, dot(d, 0), rect(d, 60, 60, 90), ruled=True)
        self.ok(d, 3600 * 30, rel=1e-6)

    def test_different_shapes(self):
        """De hexágono a elipse y de cuadrado a círculo: entre las dos áreas, y con sus dos bocas exactas."""
        d = D.new_part("Mango")
        f = loft(d, ngon(d, 6, 20, 0), ellipse(d, 30, 12, 70), ruled=True)
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        lo, hi = PI * 360 * .9, 1.5 * math.sqrt(3) * 400 * 1.1
        self.assertTrue(70 * min(lo, hi) * .8 < r["body"]["volume"] < 70 * max(lo, hi) * 1.1)
        self.assertAlmostEqual(P.face(r, f"{f}/start")["area"], 1.5 * math.sqrt(3) * 400, places=3)
        self.assertAlmostEqual(P.face(r, f"{f}/end")["area"], PI * 360, places=3)
        self.assertTrue(all(x["names"] for x in r["topology"]["faces"]))
        d = D.new_part("Boca")
        f = loft(d, rect(d, 50, 50, 0), circle(d, 25, 40), ruled=True)
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], r["body"]["valid"]), ([], True))
        self.assertTrue(40 * PI * 625 < r["body"]["volume"] < 40 * 2500)

    def test_hollow(self):
        d = D.new_part("Reductor")
        f = loft(d, circle(d, 30, 0, hole=27), circle(d, 15, 80, hole=12), ruled=True)
        r = self.ok(d, PI * 80 / 3 * ((900 + 225 + 450) - (729 + 144 + 324)), rel=1e-6)
        self.assertEqual(len(r["topology"]["faces"]), 4)
        self.assertAlmostEqual(P.face(r, f"{f}/start")["area"], PI * (900 - 729), places=5)


class Suaves(Base):
    def test_through_three(self):
        """Pasa por los tres perfiles, sin quiebros: una cara por lado."""
        d = D.new_part("Jarrón")
        f = loft(d, circle(d, 20, 0), circle(d, 35, 40), circle(d, 15, 90))
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], r["body"]["valid"], len(r["topology"]["faces"])), ([], True, 3))
        self.assertAlmostEqual(P.face(r, f"{f}/end")["area"], PI * 225, places=4)
        x = r["body"]["bbox"]
        self.assertGreater(x[1][0], 34.999)
        D.get(d, f)["ruled"] = True
        want = PI / 3 * (40 * (400 + 1225 + 700) + 50 * (1225 + 225 + 525))
        self.ok(d, want, rel=1e-6)

    def test_names_follow_the_height(self):
        """Con varios tramos, cada cara sabe en cuál está; y el número no cambia al mover un perfil."""
        d = D.new_part("Torre")
        s = [circle(d, r, z) for r, z in ((20, 0), (30, 30), (10, 90))]
        f = loft(d, *s, ruled=True)
        for z in (30, 60):
            D.get(d, s[1])["offset"] = z
            r = P.call(self.e, d)
            side = sorted((x for x in r["topology"]["faces"] if "/side/" in x["names"][0]), key=lambda x: x["center"][2])
            self.assertEqual([x["names"][0][-2:] for x in side], ["#1", "#2"])
            self.assertTrue(side[0]["names"][0].startswith(f))

    def test_turning_a_corner(self):
        """Un conducto que sale de un plano y acaba en otro."""
        d = D.new_part("Codo")
        a = rect(d, 20, 20, 0, x=60)
        sk = M.new_sketch()
        ps = [M.add_point(sk, x, y) for x, y in ((-10, 50), (10, 50), (10, 70), (-10, 70))]
        for i in range(4):
            M.add_line(sk, ps[i], ps[(i + 1) % 4])
        b = D.add(d, "sketch", plane="YZ", sketch=sk)
        loft(d, a, b, ruled=True)
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], r["body"]["valid"], len(r["topology"]["faces"])), ([], True, 6))

    def test_on_a_body(self):
        d, _ = block()
        top = {"face": P.face(P.call(self.e, d), "f2/end")["ref"]}
        sk, _, _ = P.rect_sketch(x=10, y=10, w=40, h=20, dw="40", dh="20")
        a = D.add(d, "sketch", plane=top, sketch=sk)
        sk, _, _ = P.rect_sketch(x=20, y=15, w=20, h=10, dw="20", dh="10")
        b = D.add(d, "sketch", plane=top, offset=30, sketch=sk)
        loft(d, a, b, op="add", ruled=True)
        self.ok(d, 24000 + 30 / 6 * (800 + 200 + 4 * 30 * 15), rel=1e-6)
        D.set_param(d, "grueso", 25)
        self.ok(d, 60000 + 30 / 6 * (800 + 200 + 4 * 30 * 15), rel=1e-6)


class NoSePuede(Base):
    def test_why(self):
        d = D.new_part("Mal")
        a, b = rect(d, 60, 40, 0), rect(d, 30, 20, 50)
        f = loft(d, a)
        self.bad(d, "al menos dos")
        op = D.get(d, f)
        op["sections"] = [{"sketch": a}, {"sketch": a}]
        self.bad(d, "dos veces")
        op["sections"] = [{"sketch": a}, {"sketch": b}]
        D.get(d, b)["offset"] = 0
        self.bad(d, "misma altura")
        D.get(d, b)["offset"] = 50
        c = rect(d, 20, 20, 20)
        d["features"].append(d["features"].pop(d["features"].index(op)))
        op["sections"].append({"sketch": c})
        self.bad(d, "El perfil 3 vuelve hacia atrás")
        D.get(d, c)["offset"] = 80
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        op["sections"][1] = {"sketch": "f99"}
        self.bad(d, "No encuentro el perfil 2")

    def test_holes_and_points(self):
        d = D.new_part("Mal")
        loft(d, circle(d, 20, 0, hole=10), circle(d, 20, 30))
        self.bad(d, "Unos perfiles tienen hueco y otros no")
        d = D.new_part("Mal")
        loft(d, circle(d, 20, 0), dot(d, 30), circle(d, 20, 60))
        self.bad(d, "El perfil 2 es un punto")
        d = D.new_part("Mal")
        loft(d, dot(d, 0), dot(d, 30))
        self.bad(d, "al menos un perfil cerrado")
        d = D.new_part("Abierto")
        sk = M.new_sketch()
        M.add_line(sk, M.add_point(sk, 0, 0), M.add_point(sk, 9, 0))
        loft(d, circle(d, 20, 0), D.add(d, "sketch", plane="XY", offset=30, sketch=sk))
        self.bad(d, "El perfil 2")


class Puntos(Base):
    """El punto de salida de cada perfil: si no se miran, la pieza se retuerce."""

    def test_straight_by_itself(self):
        d = D.new_part("Jarrón")
        a, b = rect(d, 20, 20, 0), circle(d, 6, 30)
        s = D.add(d, "loft", op="new", sections=[{"sketch": a}, {"sketch": b}])
        r = P.call(self.e, d)
        p, q = r["starts"][s]
        self.assertAlmostEqual(math.atan2(p[1], p[0]), math.atan2(q[1], q[0]), places=5)
        self.assertEqual(r["notes"], [])

    def test_turned_on_purpose(self):
        d = D.new_part("Retorcida")
        a, b = rect(d, 20, 20, 0), rect(d, 20, 20, 30)
        s = D.add(d, "loft", op="new", ruled=True, sections=[{"sketch": a}, {"sketch": b, "turn": 90}])
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], r["bodies"][0]["valid"]), ([], True))
        self.assertIn("se retuerce", " ".join(r["notes"]))
        # un cuadrado que gira un cuarto de vuelta con caras regladas: a la altura t, un cuadrado de lado² = 400 (t² + (1−t)²)
        self.assertAlmostEqual(r["bodies"][0]["volume"], 400 * 30 * 2 / 3, delta=0.5)
        self.assertTrue(all(f["names"] and f["ref"] for f in r["topology"]["faces"]))
        D.get(d, s)["sections"][1]["turn"] = 0
        self.assertAlmostEqual(P.call(self.e, d)["bodies"][0]["volume"], 12000, places=3)

    def test_different_shapes_and_a_hole(self):
        d = D.new_part("Tolva")
        a, b = rect(d, 30, 30, 0, hole=8), circle(d, 10, 25, hole=6)
        s = D.add(d, "loft", op="new", sections=[{"sketch": a}, {"sketch": b, "turn": 20}])
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertEqual((r["failed"], r["bodies"][0]["valid"]), ([], True))
        self.assertTrue(all(f["names"] and f["ref"] for f in r["topology"]["faces"]))
        D.get(d, s)["sections"][1]["turn"] = 400
        self.bad(d, "una vuelta")


if __name__ == "__main__":
    unittest.main()
