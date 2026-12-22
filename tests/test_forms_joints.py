"""FORMS: uniones de un ensamblaje, solo las cuentas (sin motor de sólidos)."""
import math
import time
import unittest

import numpy as np

from forms import joints as J

ID = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]
X, Y, Z = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
DOWN = (0.0, 0.0, -1.0)


def pose(t=(0, 0, 0), w=(0, 0, 0)):
    return np.column_stack([J._exp(np.array(w, float)), np.array(t, float)])


def faces(i, a, b, pa=(0, 0, 20), na=Z, pb=(0, 0, 0), nb=DOWN, d=0.0, **k):
    return J.Joint(i, "faces", a, b, pa, na, pb, nb, d, **k)


def axes(i, a, b, pa=(0, 0, 0), pb=(0, 0, 0), na=Z, nb=Z, **k):
    return J.Joint(i, "axes", a, b, pa, na, pb, nb, **k)


class Uniones(unittest.TestCase):
    def ok(self, r, js):
        w = J._World(r.poses, js)
        self.assertLess(np.abs(w.miss(js, r.poses)).max(), 1e-7)
        for m in r.poses.values():
            self.assertLess(np.abs(m[:, :3] @ m[:, :3].T - np.eye(3)).max(), 1e-12)
            self.assertGreater(np.linalg.det(m[:, :3]), 0)

    def test_face_to_face_moves_the_least(self):
        js = [faces("j1", "a", "b", d=5)]
        r = J.solve({"a": ID, "b": pose((13, 7, 90))}, {"a"}, js)
        self.assertLess(np.abs(r.poses["b"] - [[1, 0, 0, 13], [0, 1, 0, 7], [0, 0, 1, 25]]).max(), 1e-10)
        self.assertEqual((r.dof, r.free["b"]["text"], r.free["a"]["text"]), (3, "Se desliza por la cara y gira sobre ella", "Está quieta"))
        r = J.solve({"a": ID, "b": pose((13, 7, 90), (math.pi, 0, 0))}, {"a"}, js)       # justo del revés
        self.ok(r, js)
        self.assertEqual(r.clash, [])
        js = [faces("j1", "a", "b", flip=True)]
        r = J.solve({"a": ID, "b": pose((13, 7, 90), (0.4, -1, 2))}, {"a"}, js)
        self.ok(r, js)
        self.assertAlmostEqual((r.poses["b"][:, :3] @ DOWN)[2], 1)

    def test_a_bolt_in_its_hole(self):
        js = [axes("j1", "a", "b", (30, 20, 0), (0, 0, 5))]
        r = J.solve({"a": ID, "b": pose((80, -20, 40), (0.5, 0.3, 1))}, {"a"}, js)
        self.ok(r, js)
        self.assertEqual((r.dof, r.free["b"]["text"]), (2, "Gira alrededor de su eje y se desliza por él"))
        t = r.free["b"]["turn"][0]
        self.assertEqual(t["d"], [0, 0, 1])
        self.assertTrue(np.allclose(t["p"][:2], (30, 20)))
        js.append(faces("j2", "a", "b"))
        r = J.solve(r.poses, {"a"}, js)
        self.ok(r, js)
        self.assertEqual((r.dof, r.free["b"]["text"], r.extra), (1, "Gira alrededor de un eje", []))
        js.append(axes("j3", "a", "b", (50, 20, 0), (20, 0, 5)))                       # otro tornillo a la misma distancia: ya no gira
        r = J.solve(r.poses, {"a"}, js)
        self.ok(r, js)
        self.assertEqual((r.dof, r.free["b"]["text"], r.extra), (0, "No se mueve", []))
        js.append(faces("j4", "a", "b", (5, 5, 20)))                                     # repite lo que ya decía otra
        self.assertEqual(J.solve(r.poses, {"a"}, js).extra, ["j4"])

    def test_which_one_does_not_fit_and_by_how_much(self):
        js = [axes("j1", "a", "b", (0, 0, 0), (0, 0, 0)), faces("j2", "a", "b"), axes("j3", "a", "b", (50, 0, 0), (47, 0, 0)),
              faces("j5", "a", "c")]
        start = {"a": ID, "b": pose((3, 3, 3)), "c": pose((0, 0, 50))}
        r = J.solve(start, {"a"}, js)
        self.assertEqual([(c.joint, c.with_) for c in r.clash], [("j3", ["j1"])])
        self.assertAlmostEqual(r.clash[0].mm, 3, places=4)
        self.ok(r, [js[0], js[1], js[3]])                                              # las demás se cumplen
        js = [faces("j1", "a", "b"), faces("j2", "a", "b", d=4)]
        r = J.solve({"a": ID, "b": ID}, {"a"}, js)
        self.assertEqual([(c.joint, c.with_, round(c.mm, 4)) for c in r.clash], [("j2", ["j1"], 4)])
        r = J.solve({"a": ID, "b": ID}, {"a", "b"}, js[:1])                               # las dos quietas
        self.assertEqual([(c.joint, c.with_, round(c.mm, 6)) for c in r.clash], [("j1", [], 20)])

    def test_the_angle_of_a_door(self):
        hinge = axes("j1", "a", "b", (0, 0, 0), (0, 0, 0))
        r = J.solve({"a": ID, "b": ID}, {"a"}, [hinge])
        for v in (90, -90, 180, 37.5, -120, 0):
            js = [hinge, J.Joint("j2", "angle", "a", "b", na=X, nb=X, value=v, turn=Z)]
            r = J.solve(r.poses, {"a"}, js)
            self.ok(r, js)
            self.assertEqual(r.clash, [])
            d = r.poses["b"][:, :3] @ X
            self.assertAlmostEqual((math.degrees(math.atan2(d[1], d[0])) - v + 180) % 360 - 180, 0, places=6)
            self.assertEqual(r.free["b"]["text"], "Se desliza en Z")
        for v in (0, 60, 90, 180):                                                    # sin bisagra
            js = [J.Joint("j2", "angle", "a", "b", na=X, nb=X, value=v)]
            r = J.solve({"a": ID, "b": ID}, {"a"}, js)
            self.assertAlmostEqual(math.degrees(math.acos(max(-1, min(1, (r.poses["b"][:, :3] @ X)[0])))), v, places=4)
            self.assertEqual(r.dof, 4 if v in (0, 180) else 5)

    def test_fixed_follows(self):
        rel = pose((10, 0, 0), (0, 0, 1)).ravel().tolist()
        js = [J.Joint("j1", "fixed", "b", "c", rel=rel), faces("j2", "a", "b")]
        r = J.solve({"a": ID, "b": pose((0, 0, 70)), "c": pose((10, 0, 70), (0, 0, 1))}, {"a"}, js)
        self.ok(r, js)
        self.assertTrue(np.allclose(r.poses["c"][:, 3], (10, 0, 20)))
        self.assertEqual(r.dof, 3)                                                    # se mueven juntas

    def test_a_ring_that_needs_all_to_move(self):
        """Cuatro barras con ejes: colocar una a una no basta, y al cerrar queda un solo movimiento."""
        bar = lambda i, a, b, la: axes(i, a, b, (la, 0, 0), (0, 0, 0))  # noqa: E731
        js = [axes("j1", "a", "b"), bar("j2", "b", "c", 40), bar("j3", "c", "d", 80), axes("j4", "a", "d", (100, 0, 0), (70, 0, 0))]
        js += [faces(f"k{k}", "a", k, (0, 0, 0), Z, (0, 0, 0), Z, flip=True) for k in "bcd"]
        start = {"a": ID, "b": pose((0, 0, 0), (0, 0, 1)), "c": pose((9, 30, 0), (0, 0, 0.3)), "d": pose((90, 50, 0), (0, 0, -1))}
        r = J.solve(start, {"a"}, js)
        self.assertEqual(r.clash, [])
        self.ok(r, js)
        self.assertEqual(r.dof, 1)
        js[2] = bar("j3", "c", "d", 8)                                                 # barras cortas: 40 + 8 + 20 no llegan a 100
        js[3] = axes("j4", "a", "d", (100, 0, 0), (20, 0, 0))
        r = J.solve(start, {"a"}, js)
        self.assertEqual([c.joint for c in r.clash], ["j4"])
        self.assertAlmostEqual(r.clash[0].mm, 32, places=2)
        self.assertLessEqual({"j1", "j2", "j3"}, set(r.clash[0].with_))

    def test_nothing_still_and_nothing_joined(self):
        js = [faces("j1", "a", "b")]
        r = J.solve({"a": pose((1, 2, 3)), "b": ID, "c": ID}, set(), js)
        self.assertEqual(r.loose, [["a", "b"]])
        self.assertEqual(r.poses["a"].tolist(), pose((1, 2, 3)).tolist())                    # la primera manda
        self.assertEqual(r.free["c"]["text"], "Libre del todo: no tiene ninguna unión")
        self.assertEqual(r.dof, 6 + 3 + 6)

    def test_many_at_random(self):
        rng = np.random.default_rng(7)
        for _ in range(60):
            js = [axes("j1", "a", "b", (30, 20, 0), (0, 0, 5)), faces("j2", "a", "b", d=2.5)]
            r = J.solve({"a": pose(rng.normal(0, 200, 3), rng.normal(0, 2, 3)), "b": pose(rng.normal(0, 200, 3), rng.normal(0, 2, 3))}, {"a"}, js)
            self.assertEqual((r.clash, r.dof), ([], 1))
            self.ok(r, js)
            again = J.solve(r.poses, {"a"}, js)
            self.assertTrue(all(again.poses[k] is not None and np.array_equal(again.poses[k], r.poses[k]) for k in "ab"))      # ya puestas: ni un bit

    def test_far_and_big(self):
        js = [axes("j1", "a", "b", (30, 20, 0), (0, 0, 5)), faces("j2", "a", "b", d=2.5)]
        r = J.solve({"a": pose((90000, -80000, 0), (0.1, 1, 0.2)), "b": ID}, {"a"}, js)
        self.assertEqual((r.clash, r.dof), ([], 1))

    def test_time(self):
        n = 100
        js, poses = [], {"a": ID}
        for i in range(n):
            k = f"t{i}"
            poses[k] = pose((i * 3.0, 90, 40), (0.3, 0.2, i))
            js += [axes(f"x{i}", "a", k, (10.0 * i, 0, 0)), faces(f"y{i}", "a", k)]
        t = time.perf_counter()
        r = J.solve(poses, {"a"}, js)
        took = time.perf_counter() - t
        self.assertEqual((r.clash, r.dof), ([], n))
        self.assertLess(took, 8, f"{took:.2f} s")
        print(f"\n{2 * n} uniones: {took:.2f} s")


if __name__ == "__main__":
    unittest.main()
