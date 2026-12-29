"""FORMS: doblar una chapa por una línea dibujada y hacerla doblada desde un perfil, contra cuentas hechas a mano. Piezas sintéticas."""
import math
import unittest

from forms import doc as D
from forms import engine as E
from forms import sheet as S
from sketch2d import model as M
from tests import forms_parts as P
from tests.test_forms_sheet import add, disc, rect

Q = math.pi / 2


def lines(*ls):
    sk = M.new_sketch()
    ids, pts = [], {}
    at = lambda p: pts.setdefault(p, None) or pts.update({p: M.add_point(sk, *p)}) or pts[p]  # noqa: E731
    for a, b in ls:
        ids.append(M.add_line(sk, at(a), at(b)))
    return sk, ids


def plate(w=100, h=40, t=2.0):
    d = D.new_part("Chapa")
    add(d, rect(0, 0, w, h), "XY", t)
    return d


def bend(d, *ls, offset=2.0, **kw):
    sk, ids = lines(*ls)
    f = D.add(d, "sketch", plane="XY", offset=offset, sketch=sk)
    return D.add(d, "bend", sketch=f, lines=ids, **{"angle": 90, "radius": 2, **kw})


class Perfil(unittest.TestCase):
    """Sin motor."""

    def test_same_as_the_profile(self):
        """Lo dibujado y las cuentas de `profile` dan el mismo canto."""
        sk, _ = lines(((0, 0), (50, 0)), ((50, 0), (50, 30)))
        loop = S.fold_loop(S.chain(sk), 2, 2)                  # gira hacia la chapa: por fuera, radio 4
        self.assertEqual([e["id"] for e in loop], ["e3.a", "e3.e5.a", "e5.a", "end", "e5.b", "e3.e5.b", "e3.b", "start"])
        self.assertAlmostEqual(math.dist(loop[0]["a"], loop[0]["b"]), 46)
        self.assertAlmostEqual(math.dist(loop[2]["a"], loop[2]["b"]), 26)
        self.assertEqual([round(e["r"], 9) for e in loop if e["kind"] == "circle"], [4, 2])
        for a, b in zip(loop, loop[1:] + loop[:1]):            # cerrado, en su orden
            end = a["b"] if a["fwd"] else a["a"]
            self.assertLess(math.dist(end, b["a"] if b["fwd"] else b["b"]), 1e-9)

    def test_order_does_not_matter(self):
        sk, _ = lines(((50, 0), (50, 30)), ((0, 0), (50, 0)), ((50, 30), (80, 30)))
        self.assertEqual([x[1:] for x in S.chain(sk)][0][0] in ((0, 0), (80, 30)), True)
        self.assertEqual(len(S.chain(sk)), 3)

    def test_says_why_not(self):
        for ls, say in ((((0, 0), (9, 0)), ((9, 0), (9, 9)), ((9, 9), (0, 0))), "cerrado"), ((((0, 0), (9, 0)), ((20, 0), (30, 0))), "partido"), \
                ((((0, 0), (9, 0)), ((9, 0), (9, 9)), ((9, 0), (20, 5))), "ramifica"):
            with self.assertRaisesRegex(ValueError, say):
                S.chain(lines(*ls)[0])
        with self.assertRaisesRegex(ValueError, "no caben"):
            S.fold_loop(S.chain(lines(((0, 0), (3, 0)), ((3, 0), (3, 30)))[0]), 2, 2)


@unittest.skipUnless(P.HAS, P.WHY)
class Motor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def built(self, d):
        r = self.e.call("rebuild", {**D.plan(d), "topology": True})
        self.assertEqual(r["failed"], [])
        return r

    def flat(self, d, k=None):
        return S.unfold(S.read(self.e, D.plan(d)), {"k": k or S.K})

    def why(self, d):
        return self.e.call("rebuild", {**D.plan(d), "topology": True})["failed"][0]["message"]

    def test_opens_to_what_was_drawn(self):
        """Doblada y abierta, la chapa vuelve a ser la que se dibujó."""
        for kw in ({}, {"angle": -90}, {"angle": 45, "radius": 5}, {"angle": 120, "start": True}, {"k": 0.33}, {"flip": True}):
            with self.subTest(kw):
                d = plate()
                if kw.get("flip"):
                    kw = {"flip": ["e3"]}
                bend(d, ((60, -5), (60, 45)), **kw)
                r = self.built(d)
                u = self.flat(d, kw.get("k"))
                self.assertEqual(len(u["bends"]), 1)
                w = sorted(u["size"])
                self.assertAlmostEqual(w[1], 100, 6)
                self.assertAlmostEqual(w[0], 40, 6)
                g, rad = math.radians(abs(kw.get("angle", 90))), kw.get("radius", 2)
                strip = g * (rad + kw.get("k", S.K) * 2)
                self.assertAlmostEqual(r["bodies"][0]["volume"], 40 * (2 * (100 - strip) + g * ((rad + 2) ** 2 - rad ** 2) / 2), 4)

    def test_box_from_a_cross(self):
        """Una cruz plana y cuatro líneas: una caja, en una sola operación. Los pliegues empiezan en la línea."""
        d = D.new_part("Caja")
        add(d, rect(-20, 0, 100, 40), "XY", 1.0)
        add(d, rect(0, -20, 60, 80), "XY", 1.0, op="add")
        bend(d, ((0, 5), (0, 35)), ((60, 0), (60, 40)), ((0, 0), (60, 0)), ((10, 40), (50, 40)), offset=1.0, radius=1, start=True)
        r = self.built(d)
        u = self.flat(d)
        self.assertEqual(len(u["bends"]), 4)
        self.assertAlmostEqual(u["area"], 100 * 40 + 80 * 60 - 60 * 40, 4)
        z = [v[2] for e in r["topology"]["edges"] for v in e["ends"]]
        self.assertAlmostEqual(max(z), 1 + 1 + 20 - Q * 1.44, 5)
        self.assertAlmostEqual(min(z), 0, 6)

    def test_two_bends_one_after_the_other(self):
        """La segunda línea va en el trozo que ya ha girado: gira con él."""
        d = plate(120)
        bend(d, ((80, 0), (80, 40)), ((100, 0), (100, 40)))
        self.built(d)
        u = self.flat(d)
        self.assertEqual(len(u["bends"]), 2)
        self.assertAlmostEqual(max(u["size"]), 120, 6)

    def test_window_across_the_bend(self):
        """Una ventana en medio del pliegue deja dos tiras: se doblan las dos."""
        d = plate()
        add(d, rect(50, 10, 20, 20), "XY", 2, op="cut", through=True)
        bend(d, ((60, 0), (60, 9)))
        self.built(d)
        self.assertAlmostEqual(self.flat(d)["area"], 4000 - 400, 4)

    def test_holes_travel(self):
        d = plate()
        add(d, disc(80, 20, 4), "XY", 2, op="cut", through=True)
        bend(d, ((60, 0), (60, 40)))
        r = self.built(d)
        self.assertAlmostEqual(self.flat(d)["area"], 4000 - 16 * math.pi, 4)
        c = [e["center"] for e in r["topology"]["edges"] if e["kind"] == "circle" and abs(e["radius"] - 4) < 1e-9]
        self.assertEqual(sum(p[2] > 10 for p in c), 2, c)

    def test_later_steps_find_their_face(self):
        """Lo que se haga después en lo que ha girado se apoya en su cara."""
        d = plate()
        bend(d, ((60, 0), (60, 40)))
        r = self.built(d)
        f = next(f for f in r["topology"]["faces"] if f["kind"] == "plane" and f["area"] > 500 and abs(f["frame"]["n"][0]) > 0.9)
        D.add(d, "push", face=f["ref"], distance=1)
        self.built(d)

    def test_says_why_not(self):
        cases = [(lambda d: add(d, disc(60, 20, 4), "XY", 2, op="cut", through=True), ((60, 0), (60, 9)), {}, "agujero"),
                 (lambda d: None, ((60, 60), (60, 90)), {}, "sobre la chapa"),
                 (lambda d: None, ((60, 0), (70, 40)), {}, "borde inclinado"),
                 (lambda d: None, ((1, 0), (1, 40)), {}, "dos lados"),
                 (lambda d: None, ((60, 0), (60, 40)), {"angle": 180}, "menos de 180"),
                 (lambda d: None, ((60, 0), (60, 40)), {"k": 0.7}, "0,5")]
        for before, ln, kw, say in cases:
            with self.subTest(say):
                d = plate()
                before(d)
                bend(d, ln, **kw)
                self.assertRegex(self.why(d), say)

    def fold(self, d, *ls, plane="XZ", **kw):
        sk, ids = lines(*ls)
        f = D.add(d, "sketch", plane=plane, sketch=sk)
        return D.add(d, "fold", sketch=f, lines=ids, **{"thickness": 2, "radius": 2, "length": 40, **kw})

    def test_profile(self):
        """Una Z dibujada: la línea es una cara, y abierta mide lo que dicen las cuentas."""
        way = ((0, 0), (30, 0)), ((30, 0), (30, 25)), ((30, 25), (60, 25))
        for kw, big in (({}, 1), ({"other": True}, 1), ({"both": True}, 1), ({"back": True}, 1)):
            with self.subTest(kw):
                d = D.new_part("Zeta")
                self.fold(d, *way, **kw)
                self.built(d)
                u = self.flat(d)
                self.assertEqual(len(u["bends"]), 2)
                # cada esquina: 2 + 2 por dentro o 2 por fuera, según el lado de la chapa; en una Z hay una de cada
                self.assertAlmostEqual(max(u["size"]), 85 - 2 * (4 + 2) + 2 * Q * (2 + S.K * 2), 5)
                self.assertAlmostEqual(min(u["size"]), 40, 6)

    def test_profile_and_bend(self):
        """Un perfil doblado y, después, otra línea."""
        d = D.new_part("Escuadra")
        self.fold(d, ((0, 0), (60, 0)), ((60, 0), (60, 30)))
        self.built(d)
        self.assertEqual(len(self.flat(d)["bends"]), 1)


if __name__ == "__main__":
    unittest.main()
