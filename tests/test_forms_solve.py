"""FORMS: parámetros y solucionador de cotas (§9.5)."""
import math
import time
import unittest

from forms import params as PA
from forms import solve as SO
from sketch2d import model as M


def rect(w=40.0, h=30.0, drive=True):
    """Rectángulo con su esquina fija y sus cotas «ancho» y «alto»."""
    sk = M.new_sketch()
    p = [M.add_point(sk, *q) for q in ((0, 0), (w, 0), (w, h), (0, h))]
    ln = [M.add_line(sk, p[i], p[(i + 1) % 4]) for i in range(4)]
    M.add_constraint(sk, "fixed", [p[0]])
    for i in (0, 2):
        M.add_constraint(sk, "horizontal", [ln[i]])
        M.add_constraint(sk, "vertical", [ln[i + 1]])
    if drive:
        M.add_dim(sk, "linear", [ln[0]], value={"expr": "ancho"}, driving=True)
        M.add_dim(sk, "linear", [ln[1]], value={"expr": "alto"}, driving=True)
    return sk, p, ln


class Cuentas(unittest.TestCase):
    def test_expressions(self):
        v = PA.resolve({"alto": {"value": 4}, "r": {"expr": "alto / 8"}, "d": {"expr": "2*r + max(1, 3)^2"}})
        self.assertEqual((v["r"], v["d"]), (0.5, 10.0))
        for bad in ("__import__('os')", "a.b", "[1]", "1 if 1 else 2", "9**9**9", "1/0", "", "'x'", "sqrt(-1)"):
            with self.assertRaises(PA.ParamError):
                PA.evaluate(bad)
        with self.assertRaisesRegex(PA.ParamError, "círculo: a → b → a"):
            PA.resolve({"a": {"expr": "b"}, "b": {"expr": "a"}})


class Resolver(unittest.TestCase):
    def test_rectangle_follows_its_dims(self):
        sk, p, ln = rect()
        out, rep = SO.solve(sk, {"ancho": 95.0, "alto": 12.5})
        self.assertTrue(rep.ok, rep.message)
        self.assertEqual((rep.dof, rep.free, rep.redundant), (0, [], []))
        for q, want in zip(p, ((0, 0), (95, 0), (95, 12.5), (0, 12.5))):
            self.assertLess(math.dist(M.xy(out, q), want), 1e-6)
        self.assertEqual(M.xy(sk, p[1]), (40.0, 0.0))            # la entrada no cambia

    def test_what_is_missing(self):
        sk, p, ln = rect(drive=False)
        rep = SO.solve(sk)[1]
        self.assertEqual((rep.dof, set(rep.free)), (2, {p[1], p[2], p[3]}))

    def test_what_is_left_over_and_what_clashes(self):
        sk, p, ln = rect()
        extra = M.add_dim(sk, "linear", [ln[2]], value={"expr": "ancho"}, driving=True)
        rep = SO.solve(sk, {"ancho": 50.0, "alto": 30.0})[1]
        self.assertEqual((rep.ok, rep.redundant), (True, [extra]))
        sk["dims"][-1]["value"] = 60.0
        out, rep = SO.solve(sk, {"ancho": 50.0, "alto": 30.0})
        self.assertFalse(rep.ok)
        self.assertIn(extra, rep.conflict)
        self.assertIs(out, sk)                                   # tal como estaba

    def test_tangent_slot(self):
        """Ranura: dos arcos y dos líneas tangentes; cambiar radio y distancia la deja tangente."""
        sk = M.new_sketch()
        c1, c2 = M.add_point(sk, 0, 0), M.add_point(sk, 20, 0)
        a, b, c, d = (M.add_point(sk, *q) for q in ((0, 5), (0, -5), (20, -5), (20, 5)))
        arc1 = M.add_arc(sk, c1, a, b)
        l1 = M.add_line(sk, b, c)
        arc2 = M.add_arc(sk, c2, c, d)
        l2 = M.add_line(sk, d, a)
        M.add_constraint(sk, "fixed", [c1])
        M.add_constraint(sk, "horizontal", [c1, c2])
        for arc, ln in ((arc1, l1), (arc1, l2), (arc2, l1), (arc2, l2)):
            M.add_constraint(sk, "tangent", [arc, ln])
        self.assertEqual(SO.solve(sk)[1].dof, 3)                  # los dos radios y la distancia
        M.add_constraint(sk, "equal", [arc1, arc2])
        M.add_dim(sk, "radius", [arc1], value=8.0, driving=True)
        M.add_dim(sk, "linear", [c1, c2], value=33.0, driving=True)
        out, rep = SO.solve(sk)
        self.assertTrue(rep.ok, rep.message)
        self.assertEqual((rep.dof, M.problems(out)), (0, []))
        for q, want in ((a, (0, 8)), (b, (0, -8)), (c, (33, -8)), (d, (33, 8))):
            self.assertLess(math.dist(M.xy(out, q), want), 1e-6)

    def test_circles_angles_and_symmetry(self):
        sk = M.new_sketch()
        o = M.add_point(sk, 0, 0)
        ax = M.add_line(sk, o, M.add_point(sk, 30, 0))
        arm = M.add_line(sk, o, M.add_point(sk, 20, 10))
        big, small = M.add_circle(sk, M.add_point(sk, 1, 1), 9), M.add_circle(sk, o, 4)
        side = M.add_circle(sk, M.add_point(sk, 16, 0), 5)
        M.add_constraint(sk, "fixed", [ax])
        M.add_constraint(sk, "concentric", [big, small])
        M.add_constraint(sk, "tangent", [big, side])
        M.add_constraint(sk, "horizontal", [o, M.get(sk, side)["c"]])
        M.add_dim(sk, "angle", [ax, arm], value=math.radians(70), driving=True)
        M.add_dim(sk, "linear", [arm], value=25, driving=True)
        M.add_dim(sk, "diameter", [big], value=24, driving=True)
        M.add_dim(sk, "radius", [side], value=3, driving=True)
        out, rep = SO.solve(sk)
        self.assertTrue(rep.ok, rep.message)
        end = M.xy(out, M.get(out, arm)["b"])
        self.assertLess(math.dist(end, (25 * math.cos(math.radians(70)), 25 * math.sin(math.radians(70)))), 1e-6)
        self.assertLess(math.dist(M.xy(out, M.get(out, side)["c"]), (15, 0)), 1e-6)
        self.assertAlmostEqual(M.get(out, big)["r"], 12, delta=1e-9)

    def test_bad_values_are_said(self):
        sk, p, ln = rect()
        for vals in ({"ancho": 10.0}, {"ancho": -3.0, "alto": 2.0}, {"ancho": 0.0, "alto": 2.0}):
            out, rep = SO.solve(sk, vals)
            self.assertFalse(rep.ok)
            self.assertTrue(rep.message)
            self.assertIs(out, sk)

    def test_two_hundred_constraints(self):
        sk, vals = big_sketch()
        n = len(sk["constraints"]) + len(sk["dims"])
        self.assertGreaterEqual(n, 200)
        t = []
        for _ in range(3):
            t0 = time.thread_time()               # lo que gasta esto, no el reloj: con el PC cargado no vale
            out, rep = SO.solve(sk, vals)
            t.append(time.thread_time() - t0)
        self.assertTrue(rep.ok, rep.message)
        self.assertEqual(rep.dof, 0)
        self.assertLess(min(t), 0.25)                            # el umbral (50 ms) se mide aparte: aquí, sin sobresaltos


class SitioConNombre(unittest.TestCase):
    def test_a_fixed_point_follows_its_formula(self):
        sk = M.new_sketch()
        p = M.add_point(sk, 40, 7)
        c = M.add_constraint(sk, "fixed", [p])
        next(x for x in sk["constraints"] if x["id"] == c)["at"] = {"0": ["largo / 2", 40.0]}
        got, rep = SO.solve(sk, {"largo": 120.0})
        self.assertEqual((rep.ok, M.get(got, p)["p"], got["constraints"][0]["at"]), (True, [60, 7], {"0": ["largo / 2", 60]}))
        self.assertEqual(M.get(SO.solve(got, {"largo": 100.0})[0], p)["p"], [50, 7])
        M.get(got, p)["p"] = [33, 7]                                                       # lo han movido a mano: ahí se queda
        self.assertEqual(M.get(SO.solve(got, {"largo": 100.0})[0], p)["p"], [33, 7])
        self.assertFalse(SO.solve(sk, {})[1].ok)                                            # falta el parámetro: se dice


def big_sketch(n: int = 25):
    """Escalera de n peldaños: 8 restricciones o cotas por peldaño."""
    sk = M.new_sketch()
    a, b = M.add_point(sk, 0, 0), M.add_point(sk, 0, 10)
    M.add_constraint(sk, "fixed", [a])
    first = M.add_line(sk, a, b)
    M.add_constraint(sk, "vertical", [first])
    M.add_dim(sk, "linear", [first], value={"expr": "alto"}, driving=True)
    for i in range(1, n + 1):
        c, d = M.add_point(sk, 10 * i, 0), M.add_point(sk, 10 * i, 10)
        low, up, v = M.add_line(sk, a, c), M.add_line(sk, b, d), M.add_line(sk, c, d)
        M.add_constraint(sk, "horizontal", [low])
        M.add_constraint(sk, "parallel", [low, up])
        M.add_constraint(sk, "vertical", [v])
        M.add_dim(sk, "linear", [low], value={"expr": "paso"}, driving=True)
        o = M.add_point(sk, 10 * i - 5, 5)
        k = M.add_circle(sk, o, 2)
        M.add_dim(sk, "horizontal", [a, o], value={"expr": "paso / 2"}, driving=True)
        M.add_dim(sk, "vertical", [a, o], value={"expr": "alto / 2"}, driving=True)
        M.add_dim(sk, "radius", [k], value={"expr": "paso / 5"}, driving=True)
        q = M.add_point(sk, 10 * i - 3, 5)
        M.add_constraint(sk, "point_on", [q, k])
        M.add_constraint(sk, "horizontal", [o, q])
        a, b = c, d
    return sk, {"alto": 11.0, "paso": 10.5}


if __name__ == "__main__":
    unittest.main()
