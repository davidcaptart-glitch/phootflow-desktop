"""sketch2d (4): contornos cerrados, agujeros e incidencias."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sketch2d import edit as ED  # noqa: E402
from sketch2d import model as M  # noqa: E402
from sketch2d import profile as PF  # noqa: E402


def rect(sk, x0, y0, x1, y1, shared=True):
    if shared:
        p = [M.add_point(sk, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    else:
        p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [M.add_line(sk, p[i], p[(i + 1) % 4]) for i in range(4)]


class ProfileTest(unittest.TestCase):
    def test_plate_with_holes(self):
        """Una placa de 100×60 con dos agujeros de Ø10 y una ranura: área exacta."""
        sk = M.new_sketch()
        rect(sk, 0, 0, 100, 60)
        M.add_circle(sk, (20, 30), 5)
        M.add_circle(sk, (80, 30), 5)
        # ranura: dos líneas y dos semicírculos (r = 4) de x = 40 a x = 60
        a, b, c, d = (M.add_point(sk, *q) for q in ((40, 26), (60, 26), (60, 34), (40, 34)))
        M.add_line(sk, a, b)
        M.add_arc(sk, (60, 30), b, c, ccw=True)
        M.add_line(sk, c, d)
        M.add_arc(sk, (40, 30), d, a, ccw=True)
        p = PF.profiles(sk)
        self.assertTrue(p.ok, p.issues)
        self.assertEqual(len(p.loops), 4)
        self.assertEqual(len(p.regions), 1)
        r = p.regions[0]
        self.assertEqual(len(r.holes), 3)
        slot = 20 * 8 + math.pi * 16
        want = 6000 - 2 * math.pi * 25 - slot
        self.assertAlmostEqual(PF.region_area(p, r), want, places=10)
        outer = p.loops[r.outer]
        self.assertAlmostEqual(abs(outer.area), 6000, places=10)
        self.assertTrue(all(p.loops[h].depth == 1 for h in r.holes))

    def test_orientation(self):
        sk = M.new_sketch()
        ids = rect(sk, 0, 0, 10, 10)
        # dar la vuelta a una línea no cambia el lazo
        ln = M.get(sk, ids[1])
        ln["a"], ln["b"] = ln["b"], ln["a"]
        p = PF.profiles(sk)
        L = p.loops[0]
        self.assertAlmostEqual(abs(L.area), 100, places=12)
        cw = L.oriented(ccw=False)
        self.assertEqual(len(cw), 4)
        self.assertEqual(sorted(e for e, _ in cw), sorted(ids))

    def test_endpoints_by_distance(self):
        sk = M.new_sketch()
        rect(sk, 0, 0, 10, 10, shared=False)                           # puntos propios, mismas coordenadas
        p = PF.profiles(sk)
        self.assertTrue(p.ok, p.issues)
        self.assertEqual(len(p.loops), 1)

    def test_island_in_hole(self):
        sk = M.new_sketch()
        rect(sk, 0, 0, 100, 100)
        rect(sk, 10, 10, 90, 90)
        rect(sk, 40, 40, 60, 60)
        p = PF.profiles(sk)
        self.assertEqual(sorted(L.depth for L in p.loops), [0, 1, 2])
        self.assertEqual(len(p.regions), 2)
        areas = sorted(PF.region_area(p, r) for r in p.regions)
        self.assertAlmostEqual(areas[0], 400, places=10)
        self.assertAlmostEqual(areas[1], 10000 - 6400, places=10)

    def test_open_branch_cross(self):
        sk = M.new_sketch()
        a, b, c = (M.add_point(sk, *q) for q in ((0, 0), (10, 0), (10, 10)))
        M.add_line(sk, a, b)
        M.add_line(sk, b, c)
        p = PF.profiles(sk)
        self.assertEqual(sorted(i.kind for i in p.issues), ["open", "open"])
        self.assertEqual(p.loops, [])
        self.assertIn("abierto", p.issues[0].message)
        sk = M.new_sketch()
        rect(sk, 0, 0, 10, 10)
        M.add_line(sk, (5, -5), (5, 15))
        p = PF.profiles(sk)
        kinds = [i.kind for i in p.issues]
        self.assertIn("cross", kinds)
        self.assertEqual(p.loops, [])
        sk = M.new_sketch()
        ids = rect(sk, 0, 0, 10, 10)
        M.add_line(sk, M.get(sk, ids[0])["a"], (-10, -10))
        p = PF.profiles(sk)
        self.assertIn("branch", [i.kind for i in p.issues])

    def test_curves_and_far_origin(self):
        """Elipse entera, B-spline cerrada y arco de elipse + línea, a 100 m del origen."""
        sk = M.new_sketch()
        o = 100000.0
        M.add_ellipse(sk, (o, o), (30, 10), 0.5)
        P = [(o + 100, o), (o + 120, o + 20), (o + 140, o), (o + 120, o - 20), (o + 100, o)]
        M.add_bspline(sk, P, degree=2, knots=[0, 0, 0, 0.25, 0.5, 1, 1, 1])
        e = M.get(sk, M.add_ellipse(sk, (o + 200, o), (20, 0), 0.5, 0.0, math.pi))
        M.add_line(sk, (o + 180, o), (o + 220, o))
        p = PF.profiles(sk)
        self.assertTrue(p.ok, p.issues)
        self.assertEqual(len(p.loops), 3)
        areas = sorted(abs(L.area) for L in p.loops)
        a_full = math.pi * math.hypot(30, 10) * math.hypot(30, 10) * 0.5
        self.assertTrue(any(abs(x - a_full) < 1e-7 for x in areas), areas)
        self.assertTrue(any(abs(x - math.pi * 20 * 10 / 2) < 1e-7 for x in areas), areas)
        del e

    def test_fillet_keeps_profile_closed(self):
        sk = M.new_sketch()
        ids = rect(sk, 0, 0, 40, 20)
        out, _ = ED.fillet(sk, ids[0], ids[1], 5, (20, 0), (40, 10))
        p = PF.profiles(out)
        self.assertTrue(p.ok, p.issues)
        self.assertAlmostEqual(abs(p.loops[0].area), 800 - (25 - math.pi * 25 / 4), places=10)


if __name__ == "__main__":
    unittest.main()


class ArcRuleTest(unittest.TestCase):
    """Arco sobredeterminado: mandan centro e inicio; lo que no cuadra es incidencia, no otro dibujo."""

    def test_create_validates(self):
        sk = M.new_sketch()
        with self.assertRaises(ValueError):
            M.add_arc(sk, (0, 0), (10, 0), (0, 10.001))
        M.add_arc(sk, (0, 0), (10, 0), (0, 10 + 5e-7))                 # dentro de la tolerancia

    def test_move_point_reports_and_profile_refuses(self):
        sk = M.new_sketch()
        c = M.add_point(sk, 0, 0)
        a, b = M.add_point(sk, 10, 0), M.add_point(sk, -10, 0)
        arc = M.add_arc(sk, c, a, b, ccw=True)
        M.add_line(sk, b, a)
        self.assertTrue(PF.profiles(sk).ok)
        self.assertEqual(M.move_point(sk, b, -10, 0.0000001), [])       # a la tolerancia: nada
        found = M.move_point(sk, b, -12, 0)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["ent"], arc)
        self.assertAlmostEqual(found[0]["error"], 2.0, places=12)
        self.assertIn("mandan el centro y el inicio", found[0]["message"])
        self.assertTrue(any("misma distancia" in p for p in M.problems(sk)))
        p = PF.profiles(sk)
        self.assertIn("arc_radius", [i.kind for i in p.issues])
        self.assertEqual(p.loops, [])
        # lo que se dibuja sigue la regla: radio del inicio (10), no el del fin
        from sketch2d import geom as GE
        self.assertAlmostEqual(GE.curve(sk, M.get(sk, arc)).r, 10, places=12)
        M.move_point(sk, b, -10, 0)
        self.assertTrue(PF.profiles(sk).ok)

    def test_area_of_a_curve_that_adds_almost_nothing(self):
        """Una curva que va hacia el origen de las cuentas no suma área: la integral no puede buscar un error relativo a cero."""
        from sketch2d import geom as GE
        calls = [0]

        class Count(GE.BSpline):
            def point(self, t):
                calls[0] += 1
                return super().point(t)
        for poles in ([(100, 100), (110, 110), (125, 125), (140, 140)], [(120, 80), (123, 81), (126, 79), (129, 80)],
                      [(0.1, 0.3), (0.2, 0.6), (0.3, 0.9), (0.7, 2.1)]):
            for o in ((0.0, 0.0), poles[0], (124.5, 80.0)):
                calls[0] = 0
                cv = Count(3, poles, [0, 0, 0, 0, 1, 1, 1, 1])
                got = PF._area_term(cv, o)
                self.assertLess(calls[0], 1000)
                p = [(x - o[0], y - o[1]) for x, y in poles]           # exacta para una Bézier cúbica
                c = {(0, 1): 6, (0, 2): 3, (0, 3): 1, (1, 2): 3, (1, 3): 3, (2, 3): 6}
                want = sum(k * (p[i][0] * p[j][1] - p[j][0] * p[i][1]) for (i, j), k in c.items()) / 20
                self.assertAlmostEqual(got, want, places=9)

    def test_self_crossing_is_still_found(self):
        from sketch2d import geom as GE
        from sketch2d import intersect as IX
        k = [0, 0, 0, 0, 1, 1, 1, 1]
        self.assertEqual(len(IX.self_intersect(GE.BSpline(3, [(0, 0), (30, 20), (-20, 20), (10, 0)], k))), 1)
        self.assertEqual(IX.self_intersect(GE.BSpline(3, [(0, 0), (3, 5), (7, 5), (10, 0)], k)), [])
