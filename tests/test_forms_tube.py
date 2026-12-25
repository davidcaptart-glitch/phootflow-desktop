"""FORMS: un tubo a lo largo de un recorrido. Los volúmenes, por Pappus: la sección por lo que mide el centro."""
import math
import unittest

from forms import doc as D
from forms import tube as T
from sketch2d import model as M
from tests import forms_parts as P
from tests.test_forms_ops import Base, block

PI = math.pi


def tube(d, points=None, **k):
    return D.add(d, "tube", **{"op": "new", "diameter": 20, "bend": 30, **({"points": points} if points else {}), **k})


def ell(r=30.0, a=100.0, b=80.0):
    """Lo que mide el centro de una L con su codo."""
    return a + b - 2 * r + PI / 2 * r


class Cuentas(unittest.TestCase):
    """Sin motor: qué cabe y qué no."""

    def why(self, points, *words, **k):
        with self.assertRaises(ValueError) as c:
            T.resolve({"diameter": 20, "bend": 30, "points": points, **k}, {})
        for w in words:
            self.assertIn(w, str(c.exception))
        return c.exception

    def test_lengths_and_expressions(self):
        r = T.resolve({"diameter": "d", "bend": "2*d", "points": [[0, 0, 0], ["l", 0, 0], ["l", 80, 0]]}, {"d": 15, "l": 100})
        self.assertAlmostEqual(r["length"], ell())
        self.assertEqual([s["name"] for s in r["path"]], ["t1", "t1~t2", "t2"])
        r = T.resolve({"diameter": 20, "bend": 30, "bends": {"2": 12}, "points": [[0, 0, 0], [100, 0, 0], [100, 80, 0], [100, 80, 90]]}, {})
        self.assertAlmostEqual(r["length"], 270 - 24 - 60 + PI / 2 * 42)

    def test_a_bend_that_does_not_fit_says_how_much(self):
        L3 = [[0, 0, 0], [100, 0, 0], [100, 80, 0]]
        e = self.why(L3, "demasiado cerrado", "pasar de 10 mm", bend=10)
        self.assertEqual(e.where, [100, 0, 0])
        self.why(L3, "no cabe", "Como mucho, 80 mm", bend=90)
        T.resolve({"diameter": 20, "bend": 80, "points": L3}, {})
        self.why([[0, 0, 0], [100, 0, 0], [100, 50, 0], [0, 50, 0]], "Como mucho, 25 mm", bend=30)
        self.why([[0, 0, 0], [15, 0, 0], [15, 100, 0]], "no cabe", "Como mucho, 15 mm", bend=30)
        self.why([[0, 0, 0], [8, 0, 0], [8, 100, 0]], "Alarga el tramo", bend=30)
        self.why(L3, "Falta el radio", bend=None)

    def test_bad_paths(self):
        self.why([[0, 0, 0], [100, 0, 0], [20, 0, 0]], "vuelve sobre sí mismo")
        self.why([[0, 0, 0], [0, 0, 0]], "son el mismo")
        self.why([[0, 0, 0]], "al menos dos")
        self.why([[0, 0], [5, 5]], "tres medidas")
        self.why([[0, 0, 0], [9, 0, 0]], "no tiene hueco", "como mucho 10 mm", wall=10)
        self.why([[0, 0, 0], [9, 0, 0]], "mayor que cero", diameter=0)
        self.why([[0, 0, 0], [100, 0, 0], [100, 80, 0]], "ya no está", bends={"7": 20})

    def test_it_crosses_itself(self):
        loop = [[0, 0, 0], [200, 0, 0], [200, 100, 0], [100, 100, 0], [100, -100, 0]]
        e = self.why(loop, "se cruza consigo mismo")
        self.assertLess(math.dist(e.where, [100, 0, 0]), 25)
        up = [[*p[:2], z] for p, z in zip(loop, (0, 0, 0, 40, 40))]
        T.resolve({"diameter": 20, "bend": 30, "points": up}, {})                   # por encima, pasa

    def test_two_legs_just_apart(self):
        u = lambda w: [[0, 0, 0], [200, 0, 0], [200, w, 0], [0, w, 0]]  # noqa: E731
        T.resolve({"diameter": 20, "bend": 10.01, "points": u(20.02)}, {})
        hook = lambda y: [[0, 0, 0], [200, 0, 0], [200, 100, 0], [60, 100, 0], [60, y, 0]]  # noqa: E731
        T.resolve({"diameter": 20, "bend": 15, "points": hook(20.5)}, {})
        self.why(hook(19.0), "pasan a 19 mm", bend=15)


class Motor(Base):
    def test_an_ell_solid_and_hollow(self):
        d = D.new_part("Tubo")
        D.set_param(d, "dia", 20)
        f = tube(d, [[0, 0, 0], [100, 0, 0], [100, 80, 0]], diameter="dia")
        r = self.ok(d, PI * 100 * ell())
        self.assertEqual(sorted(x["kind"] for x in r["topology"]["faces"]), ["cylinder", "cylinder", "plane", "plane", "torus"])
        self.assertAlmostEqual(P.face(r, f"{f}/end")["center"][1], 80)
        D.get(d, f)["wall"] = 2
        r = self.ok(d, PI * (100 - 64) * ell())
        self.assertEqual(P.face(r, f"{f}/inner/t1~t2")["kind"], "torus")
        self.assertAlmostEqual(P.face(r, f"{f}/start")["area"], PI * 36)
        D.set_param(d, "dia", 30)
        self.ok(d, PI * (225 - 169) * ell())

    def test_in_space_and_closed(self):
        d = D.new_part("Tubo")
        pts = [[0, 0, 0], [100, 0, 0], [100, 80, 0], [100, 80, 90], [20, 130, 120]]
        f = tube(d, pts, wall=1.5)
        want = T.resolve(D.get(d, f), {})["length"]
        r = self.ok(d, PI * (100 - 8.5 ** 2) * want)
        self.assertEqual(len(r["topology"]["faces"]), 2 * 7 + 2)
        d = D.new_part("Marco")
        tube(d, [[0, 0, 0], [100, 0, 0], [100, 80, 0], [0, 80, 0]], closed=True, wall=2)
        self.ok(d, PI * 36 * (360 - 8 * 30 + 2 * PI * 30))

    def test_it_joins_and_cuts(self):
        d, _ = block()
        b = D.bodies(d)[0]
        tube(d, [[30, 20, 0], [30, 20, 50], [30, 100, 50]], op="add", diameter=10, bend=20, body=b)
        self.ok(d, 24000 + PI * 25 * (130 - 40 + PI * 10 - 10), rel=1e-6)
        d, _ = block()
        tube(d, [[-5, 20, 5], [30, 20, 5], [30, 50, 5]], op="cut", diameter=4, bend=8)
        self.ok(d, 24000 - PI * 4 * (30 + 20 - 16 + PI * 4))
        tube(d, [[0, 0, 200], [50, 0, 200]], op="cut")
        self.bad(d, "no toca la pieza")

    def test_along_a_sketch(self):
        d = D.new_part("Tubo")
        sk = M.new_sketch()
        a, b, c, e = (M.add_point(sk, *p) for p in ((0, 0), (100, 0), (100, 80), (60, 120)))
        o = M.add_point(sk, 60, 80)
        l1, l2 = M.add_line(sk, a, b), M.add_line(sk, b, c)
        arc = M.add_arc(sk, o, c, e)
        s = D.add(d, "sketch", plane="XZ", sketch=sk)
        f = tube(d, sketch=s)
        r = self.ok(d, PI * 100 * (ell() + PI / 2 * 40))
        self.assertEqual(P.face(r, f"{f}/side/{arc}")["kind"], "torus")
        self.assertEqual(P.face(r, f"{f}/side/{l1}~{l2}")["kind"], "torus")
        self.assertAlmostEqual(r["body"]["bbox"][1][2], 130, places=4)
        D.get(d, f)["bend"] = 5
        r = self.bad(d, "demasiado cerrado")
        self.assertTrue(all(abs(x - y) < 1e-6 for x, y in zip(r["failed"][0]["where"], (100, 0, 0))))
        D.get(d, f).update(bend=30, lines=["e99"])
        self.bad(d, "ya no existe", code="lost")

    def test_a_ring_and_a_branch(self):
        d = D.new_part("Aro")
        sk = M.new_sketch()
        M.add_circle(sk, M.add_point(sk, 5, 5), 40)
        f = tube(d, sketch=D.add(d, "sketch", plane="XY", sketch=sk), wall=3, bend=None)
        r = self.ok(d, PI * 51 * 2 * PI * 40)
        self.assertEqual(len(r["topology"]["faces"]), 2)
        D.get(d, f)["diameter"] = 90
        self.bad(d, "Un arco de 40 mm")
        sk = M.new_sketch()
        o = M.add_point(sk, 0, 0)
        for q in ((50, 0), (0, 50), (-50, 0)):
            M.add_line(sk, o, M.add_point(sk, *q))
        d = D.new_part("Y")
        tube(d, sketch=D.add(d, "sketch", plane="XY", sketch=sk))
        self.bad(d, "se ramifica")

    def test_later_work_holds_on(self):
        """Un redondeo en la boca y un patrón siguen valiendo al cambiar el tubo; y es un cuerpo como los demás."""
        d = D.new_part("Tubo")
        f = tube(d, [[0, 0, 0], [100, 0, 0], [100, 80, 0]])
        r = self.ok(d, PI * 100 * ell())
        rim = [e for e in r["topology"]["edges"] if e["kind"] == "circle" and abs(e["center"][1] - 80) < 1e-6][0]
        D.add(d, "chamfer", distance=1, edges=[rim["ref"]])
        cut = PI * (100 - (100 + 90 + 81) / 3)
        self.ok(d, PI * 100 * ell() - cut)
        D.get(d, f)["points"][2][1] = 120
        self.ok(d, PI * 100 * ell(b=120) - cut)
        self.assertEqual(D.bodies(d), [f])
        self.assertTrue(D.has_body(d))
        D.add(d, "linear", of=[f], dir="Z", step=60, count=2)
        r = P.call(self.e, d)
        self.assertEqual(r["body"]["solids"], 2, r["failed"])


if __name__ == "__main__":
    unittest.main()
