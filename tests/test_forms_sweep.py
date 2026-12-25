"""FORMS: el barrido de cualquier forma. El volumen, por Pappus: el área por lo que anda su centro."""
import math
import unittest

from forms import doc as D
from forms import tube as TU
from sketch2d import model as M
from tests import forms_parts as P
from tests.test_forms_loft import circle, rect
from tests.test_forms_ops import Base

PI = math.pi
WAVE = {"degree": 3, "poles": [[0, 0], [20, 30], [50, 30], [60, -20], [90, 0]], "knots": [0, 0, 0, 0, .5, 1, 1, 1, 1]}


def path(d, *items, plane="XZ"):
    """Un croquis de recorrido: puntos seguidos (rectas) o una curva libre."""
    sk = M.new_sketch()
    if isinstance(items[0], dict):
        M.add_bspline(sk, items[0]["poles"], items[0]["degree"], items[0]["knots"])
    else:
        ps = [M.add_point(sk, *p) for p in items]
        for a, b in zip(ps, ps[1:]):
            M.add_line(sk, a, b)
    return D.add(d, "sketch", plane=plane, sketch=sk)


class Recorrido(unittest.TestCase):
    def test_a_free_leg_measures_what_it_is(self):
        # un cuarto de círculo escrito como curva libre: mide lo mismo que el arco
        k = math.sqrt(.5)
        sk = M.new_sketch()
        M.add_bspline(sk, [[10, 0], [10, 10], [0, 10]], 2, [0, 0, 0, 1, 1, 1], [1, k, 1])
        legs, closed = TU._sketched(sk, None)
        self.assertFalse(closed)
        self.assertAlmostEqual(TU.length(legs[0]), 5 * PI, places=7)
        self.assertTrue(all(abs(math.hypot(*c) - .1) < 1e-3 for _, _, c in legs[0]["at"]))

    def test_through_points(self):
        ps = [[0, 0, 0], [30, 0, 10], [40, 30, 20], [0, 40, 0]]
        for closed in (False, True):
            s = TU.through(ps, closed)
            for p in ps:
                self.assertLess(min(math.dist(p, q) for q in s["_d"][1]), 0.2)
        self.assertLess(math.dist(s["at"][0][1], s["at"][-1][1]), 1e-6)                  # cerrada, sin pico donde se junta


class Barrido(Base):
    def one(self, d, vol, places=4, rel=None):
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertEqual((r["failed"], [b["valid"] for b in r["bodies"]]), ([], [True] * len(r["bodies"])))
        self.assertTrue(all(f["names"] and f["ref"] for f in r["topology"]["faces"]))
        v = r["bodies"][-1]["volume"]
        self.assertAlmostEqual(v / vol if rel else v, 1 if rel else vol, delta=rel or 10 ** -places)
        return r

    def test_straight_and_round_corners(self):
        d = D.new_part("Marco")
        a = rect(d, 6, 4, 0)
        p = path(d, (0, 0), (0, 50), (40, 50))
        s = D.add(d, "sweep", op="new", profile={"sketch": a}, sketch=p, bend=10)
        r = self.one(d, 24 * (40 + 30 + 5 * PI))
        self.assertEqual(len(r["topology"]["faces"]), 2 + 2 * 3 + 2)                     # de lado se juntan: el plano es el mismo
        self.assertTrue(P.face(r, f"{s}/start") and P.face(r, f"{s}/end"))
        D.get(d, s)["corner"] = "sharp"
        self.one(d, 24 * 90)

    def test_sharp_corners_growing_and_twisting(self):
        """En pico y cambiando de tamaño o girando: las dos rectas comparten la sección del inglete, sin escalón."""
        for end, twist in ((.5, 0), (1, 40), (1.5, 25)):
            d = D.new_part("Pico")
            D.add(d, "sweep", op="new", profile={"sketch": rect(d, 6, 4, 0)}, sketch=path(d, (0, 0), (0, 50), (40, 50), (60, 20)), corner="sharp", end=end, twist=twist)
            whole = 90 + math.hypot(20, 30)
            r = self.one(d, 24 * whole * (1 + end + end * end) / 3, rel=2e-3)
            self.assertEqual(r["bodies"][0]["solids"], 1)
            if not twist:
                self.assertEqual(len(r["topology"]["faces"]), 2 + 4 * 3)

    def test_a_shape_drawn_apart_is_carried(self):
        d = D.new_part("Aparte")
        s = D.add(d, "sweep", op="new", profile={"sketch": circle(d, 3, 0, x=80)}, sketch=path(d, (0, 0), (0, 50)), carry=True)
        r = self.one(d, 9 * PI * 50)
        self.assertAlmostEqual(r["bodies"][0]["bbox"][1][0], 3, places=3)
        del D.get(d, s)["carry"]
        self.assertAlmostEqual(P.call(self.e, d)["bodies"][0]["bbox"][1][0], 83, places=3)

    def test_an_off_center_shape_and_a_hole(self):
        """La forma no está en el recorrido: su centro anda más que él."""
        d = D.new_part("Codo")
        a = circle(d, 3, 0, x=8, hole=2)
        sk = M.new_sketch()
        c = M.add_point(sk, 20, 0)
        M.add_arc(sk, c, M.add_point(sk, 0, 0), M.add_point(sk, 20, 20), ccw=False)
        p = D.add(d, "sketch", plane="XZ", sketch=sk)
        D.add(d, "sweep", op="new", profile={"sketch": a}, sketch=p)
        self.one(d, PI * 5 * 12 * PI / 2)

    def test_free_curve(self):
        d = D.new_part("Asa")
        a = rect(d, 8, 5, 0)                                                             # no está de frente: se lleva hasta el principio
        p = path(d, WAVE, plane="XY")
        D.add(d, "sweep", op="new", profile={"sketch": a}, sketch=p)
        sk = D.get(d, p)["sketch"]
        long = TU.length(TU._sketched(sk, None)[0][0])
        self.one(d, 40 * long, rel=5e-4)

    def test_from_any_plane(self):
        """La forma se dibuja donde sea y se lleva al principio del recorrido."""
        d = D.new_part("Asa")
        sk = M.new_sketch()
        ps = [M.add_point(sk, *p) for p in ((10, 10), (18, 10), (18, 15), (10, 15))]
        for i in range(4):
            M.add_line(sk, ps[i], ps[(i + 1) % 4])
        a = D.add(d, "sketch", plane="YZ", offset=25, sketch=sk)
        D.add(d, "sweep", op="new", profile={"sketch": a}, sketch=path(d, (0, 0), (30, 0), (30, 40), plane="XY"), bend=8)
        self.one(d, 40 * (22 + 32 + 4 * PI))

    def test_a_loop_that_crosses(self):
        d = D.new_part("Lazo")
        a = circle(d, 2, 0)
        lazo = {"degree": 3, "poles": [[0, 0], [100, 60], [-60, 60], [40, 0]], "knots": [0, 0, 0, 0, 1, 1, 1, 1]}
        s = D.add(d, "sweep", op="new", profile={"sketch": a}, sketch=path(d, lazo, plane="XY"))
        self.bad(d, "Se cruza consigo mismo")
        D.get(d, s).pop("sketch")
        D.get(d, s).update(points=[[0, 0, 0], [40, 30, 5], [20, 50, 10], [0, 30, 15], [40, 0, 20]], smooth=True)      # el mismo lazo, pasando por encima
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])

    def test_tube_on_a_free_curve(self):
        d = D.new_part("Tubo")
        p = path(d, WAVE, plane="XY")
        t = D.add(d, "tube", op="new", diameter=6, wall=1, sketch=p)
        long = TU.length(TU._sketched(D.get(d, p)["sketch"], None)[0][0])
        self.one(d, PI * (9 - 4) * long, rel=1e-3)
        D.get(d, t)["diameter"] = 40
        self.bad(d, "mm de radio")

    def test_points_in_space(self):
        d = D.new_part("Gancho")
        a = circle(d, 2, 0)
        s = D.add(d, "sweep", op="new", profile={"sketch": a}, points=[[0, 0, 0], [0, 0, 30], [30, 0, 40], [30, 30, 40]], smooth=True)
        long = TU.length(TU.through(D.get(d, s)["points"], False))
        self.one(d, 4 * PI * long, rel=1e-3)
        D.get(d, s).update(points=[[0, 0, 0], [0, 0, 30], [30, 0, 40], [30, 30, 0]], closed=True)
        long = TU.length(TU.through(D.get(d, s)["points"], True))
        self.one(d, 4 * PI * long, rel=1e-3)

    def test_grows_and_turns(self):
        d = D.new_part("Cuerno")
        a = rect(d, 10, 10, 0)
        s = D.add(d, "sweep", op="new", profile={"sketch": a}, points=[[0, 0, 0], [0, 0, 60]], end=0.5)
        self.one(d, 60 / 3 * (100 + 50 + 25))
        D.get(d, s).update(end=1, twist=90)
        self.one(d, 6000, rel=5e-4)

    def test_along_edges(self):
        d = D.new_part("Moldura")
        b = rect(d, 60, 40, 0)
        e = D.add(d, "extrude", op="new", sketch=b, distance=10)
        r = P.call(self.e, d)
        top = [x for x in r["topology"]["edges"] if all(abs(q[2] - 10) < 1e-6 for q in x["ends"])]
        self.assertEqual(len(top), 4)
        sk = M.new_sketch()
        M.add_circle(sk, M.add_point(sk, 0, 0), 2)
        c = D.add(d, "sketch", plane="XY", offset=80, sketch=sk)
        s = D.add(d, "sweep", op="new", profile={"sketch": c}, edges=[x["ref"] for x in top], corner="sharp")
        self.one(d, 4 * PI * 200)
        self.assertEqual(len(P.call(self.e, d)["bodies"]), 2)
        D.get(d, s)["op"] = "cut"                                                   # media caña… un cuarto, que está en la arista
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertLess(r["bodies"][0]["volume"], 24000 - PI * 180)
        D.get(d, s)["corner"] = "round"
        self.bad(d, "hacen esquina")
        self.assertTrue(e)

    def test_what_cannot_be(self):
        d = D.new_part("No")
        a = rect(d, 10, 10, 0)
        s = D.add(d, "sweep", op="new", profile={"sketch": a}, points=[[0, 0, 0], [0, 0, 40], [40, 0, 40]], bend=3)
        self.bad(d, "Se cruza en una curva: tiene 3 mm de radio y la forma necesita más de 5")
        D.get(d, s).update(bend=6, points=[[0, 0, 0], [0, 0, 40], [40, 0, 40], [40, 0, 20], [-40, 0, 20]])
        self.bad(d, "Se cruza consigo mismo")
        for more, why in (({"end": 0}, "entre 0,01"), ({"closed": True, "end": 2}, "cerrado"), ({"closed": True, "twist": 45}, "vueltas enteras"), ({"corner": "x"}, "en pico"),
                          ({"profile": {"sketch": "nada"}}, "No encuentro la forma")):
            x = D.new_part("No")
            a = rect(x, 4, 4, 0)
            D.add(x, "sweep", **{"op": "new", "profile": {"sketch": a}, "points": [[0, 0, 0], [0, 0, 40], [40, 0, 40]], "bend": 6, **more})
            self.bad(x, why)


if __name__ == "__main__":
    unittest.main()
