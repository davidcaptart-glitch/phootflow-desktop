"""El lector CAD (D-517): sólidos inventados con el volumen conocido por fórmula, uno por cada forma poco común."""
import math
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cad_read import brep, geom, seam, solid, xt
from forms import engine as FE
from tests import xt_maker as M

X, Y, Z = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
T, F = True, False


def neg(v):
    return tuple(-q for q in v)


def plane(p, n):
    return {"type": "plane", "p": p, "axis": n, "x": X if abs(n[0]) < 0.5 else Y}


def circle(p, axis, x, r):
    return {"type": "circle", "p": p, "axis": axis, "x": x, "r": r}


def line(a, b):
    return {"type": "line", "p": a, "d": geom.unit(np.subtract(b, a)).tolist()}


def part(points, edges, faces):
    return {"vertices": [{"p": list(p), "tol": 0.0} for p in points], "approx": 0.0, "approx_count": 0,
            "edges": [{"curve": c, "flip": False, "a": a, "b": b, "tol": 0.0} for c, a, b in edges],
            "faces": [{"surface": s, "flip": f, "loops": [[list(q) for q in lp] for lp in loops], "kind": s["type"]} for s, f, loops in faces]}


def between_rings(side, flip, r, z0, z1):
    """Un tambor: dos tapas y una cara de alrededor entre dos aros."""
    return part([], [(circle((0, 0, z), Z, X, r), None, None) for z in (z0, z1)],
                [(plane((0, 0, z0), neg(Z)), F, [[(0, F)]]), (plane((0, 0, z1), Z), F, [[(1, T)]]), (side, flip, [[(0, T)], [(1, F)]])])


def half_drum(side, r=5.0, h=20.0):
    a, b, a1, b1 = (r, 0, 0), (-r, 0, 0), (r, 0, h), (-r, 0, h)
    edges = [(circle((0, 0, 0), Z, X, r), 0, 1), (circle((0, 0, h), Z, X, r), 2, 3), (line(a, a1), 0, 2), (line(b, b1), 1, 3),
             (line(b, a), 1, 0), (line(b1, a1), 3, 2)]
    return part([a, b, a1, b1], edges, [
        (side, F, [[(0, T), (3, T), (1, F), (2, F)]]), (plane((0, 0, 0), neg(Z)), F, [[(4, F), (0, F)]]),
        (plane((0, 0, h), Z), F, [[(1, T), (5, T)]]), (plane((0, 0, 0), neg(Y)), F, [[(4, T), (2, T), (5, F), (3, F)]])])


def spline_circle(z, r, n=240):
    t = np.linspace(0, 2 * np.pi, n + 1)
    p = np.column_stack([r * np.cos(t), r * np.sin(t), np.full(n + 1, z)])
    p[-1] = p[0]
    c = geom.interpolate(p, t)
    return {"type": "bspline", "degree": c["degree"], "poles": c["poles"].tolist(), "weights": None, "knots": c["knots"].tolist(), "mults": c["mults"]}


@unittest.skipUnless(FE.find(), "sin motor de sólidos")
class TestShapes(unittest.TestCase):
    def check(self, p, volume, faces, delta=1e-3):
        with tempfile.TemporaryDirectory() as d:
            s = solid.run({"solids": [seam.sew(p)]}, d)["solids"][0]
        self.assertTrue(s["ok"], s)
        self.assertAlmostEqual(s["volume"], volume, delta=delta)
        self.assertEqual(s["faces"], faces)

    def test_a_barrel_turned_from_a_curve(self):
        c, s = math.cos(1.0), math.sin(1.0)              # el perfil no está donde OCCT pone el cero
        poles = [[r * c, r * s, z] for r, z in ((5, 0), (9, 10), (5, 20))]
        side = {"type": "revolution", "p": (0, 0, 0), "axis": Z, "curve": {
            "type": "bspline", "degree": 2, "poles": poles, "weights": None, "knots": [0.0, 1.0], "mults": [3, 3]}}
        t = np.polynomial.Polynomial([0, 1])
        r = 5 * (1 - t) ** 2 + 18 * t * (1 - t) + 5 * t ** 2
        v = (r ** 2).integ()
        self.check(between_rings(side, T, 5.0, 0.0, 20.0), 20 * math.pi * (v(1) - v(0)), 3)

    def test_a_turned_circle_takes_the_side_of_the_face(self):
        side = {"type": "revolution", "p": (0, 0, 0), "axis": Z, "curve": circle((10, 0, 0), Y, X, 5.0)}
        z, w = np.polynomial.legendre.leggauss(40)
        volume = float(np.sum(w * 3 * math.pi * (10 + np.sqrt(25 - (3 * z) ** 2)) ** 2))
        self.check(between_rings(side, F, 14.0, -3.0, 3.0), volume, 3)

    def test_extruded_and_offset_surfaces(self):
        v = math.pi * 25 * 20 / 2
        self.check(half_drum({"type": "extrusion", "d": Z, "curve": circle((0, 0, 0), Z, X, 5.0)}), v, 4)
        inner = {"type": "cylinder", "p": (0, 0, 0), "axis": Z, "x": X, "r": 4.0}
        self.check(half_drum({"type": "offset", "base": inner, "d": 1.0}), v, 4)

    def test_a_dome_turned_from_a_curve_ends_in_a_point(self):
        poles = [[5.0, 0.0, 0.0], [5.0, 0.0, 6.0], [0.0, 0.0, 6.0]]
        side = {"type": "revolution", "p": (0, 0, 0), "axis": Z, "curve": {
            "type": "bspline", "degree": 2, "poles": poles, "weights": None, "knots": [0.0, 1.0], "mults": [3, 3]}}
        t = np.polynomial.Polynomial([0, 1])
        r, z = 5 * (1 - t) ** 2 + 10 * t * (1 - t), 12 * t * (1 - t) + 6 * t ** 2
        v = (r ** 2 * z.deriv()).integ()
        volume = math.pi * (v(1) - v(0))
        p = part([], [(circle((0, 0, 0), Z, X, 5.0), None, None)], [(plane((0, 0, 0), neg(Z)), F, [[(0, F)]]), (side, T, [[(0, T)]])])
        self.check(p, volume, 2, 1e-2)

    def test_a_wall_swept_from_a_closed_curve(self):
        """Como la guarda el archivo: una curva periódica con los nudos sin repetir, que da la vuelta entera."""
        n, r = 60, 5.0
        a = 2 * np.pi * np.arange(-1, n + 2) / n
        k = r / (2 / 3 + math.cos(2 * math.pi / n) / 3)               # los polos, para que la curva pase por el círculo
        for ring in (lambda z: {"type": "bspline", "degree": 3, "poles": np.column_stack([k * np.cos(a), k * np.sin(a), 0 * a + z]).tolist(),
                                "weights": None, "knots": [float(q) for q in range(-3, n + 4)], "mults": [1] * (n + 7)},
                     lambda z: {"type": "ellipse", "p": (0, 0, z), "axis": Z, "x": X, "r": 5.0, "r2": 3.0}):
            low, high = ring(0.0), ring(8.0)
            p = part([], [(low, None, None), (high, None, None)],
                     [(plane((0, 0, 0), neg(Z)), F, [[(0, F)]]), (plane((0, 0, 8), Z), F, [[(1, T)]]),
                      ({"type": "extrusion", "d": Z, "curve": low}, F, [[(0, T)], [(1, F)]])])
            self.check(p, 8 * math.pi * 5 * low.get("r2", 5.0), 3, 1e-2)

    def test_a_pipe_elbow(self):
        side = {"type": "torus", "p": (0, 0, 0), "axis": Z, "x": X, "r": 20.0, "r2": 4.0}
        edges = [(circle((20, 0, 0), Y, X, 4.0), None, None), (circle((0, 20, 0), X, Y, 4.0), None, None)]
        faces = [(plane((20, 0, 0), neg(Y)), F, [[(0, F)]]), (plane((0, 20, 0), neg(X)), F, [[(1, F)]]), (side, F, [[(0, T)], [(1, T)]])]
        self.check(part([], edges, faces), math.pi * 16 * 20 * math.pi / 2, 3)

    def test_edges_that_cross_the_start_of_a_closed_curve(self):
        side = {"type": "cylinder", "p": (0, 0, 0), "axis": Z, "x": X, "r": 5.0}
        low, high = spline_circle(0.0, 5.0), spline_circle(20.0, 5.0)
        edges = [(low, 0, 1), (low, 1, 0), (high, 2, 3), (high, 3, 2)]           # 1 y 3 pasan por el principio de la curva
        faces = [(plane((0, 0, 0), neg(Z)), F, [[(1, F), (0, F)]]), (plane((0, 0, 20), Z), F, [[(2, T), (3, T)]]),
                 (side, F, [[(0, T), (1, T)], [(3, F), (2, F)]])]
        self.check(part([(0, 5, 0), (0, -5, 0), (0, 5, 20), (0, -5, 20)], edges, faces), 500 * math.pi, 3)

    def test_a_loose_line_inside_a_face(self):
        """Una arista que la misma cara recorre de ida y vuelta: el archivo la trae y el sólido no la necesita."""
        with tempfile.TemporaryDirectory() as d:
            s = solid.run({"solids": [seam.sew(q) for q in brep.solids(xt.read(M.box(slit=True).data()))]}, d)["solids"][0]
        self.assertTrue(s["ok"], s)
        self.assertAlmostEqual(s["volume"], 6000, delta=1e-6)
        self.assertEqual(s["edges"], 12)


@unittest.skipUnless(FE.find(), "sin motor de sólidos")
class TestLumps(unittest.TestCase):
    def build(self, *parts):
        with tempfile.TemporaryDirectory() as d:
            r = solid.build([seam.sew(p) for p in parts], d)["solids"]
        self.assertTrue(all(s["ok"] for s in r), r)
        return [s["volume"] for s in r]

    def test_half_a_cone_ends_in_its_tip(self):
        """El contorno pasa por la punta, donde no hay ángulo: no es una vuelta entera ni necesita costura."""
        a, b, tip = (5, 0, 0), (-5, 0, 0), (0, 0, 12)
        cone = {"type": "cone", "p": (0, 0, 0), "axis": neg(Z), "x": X, "r": 5.0, "sin": 5 / 13, "cos": 12 / 13}
        half = part([a, b, tip], [(circle((0, 0, 0), Z, X, 5.0), 0, 1), (line(a, tip), 0, 2), (line(b, tip), 1, 2), (line(b, a), 1, 0)], [
            (cone, F, [[(0, T), (2, T), (1, F)]]), (plane((0, 0, 0), neg(Z)), F, [[(3, F), (0, F)]]),
            (plane((0, 0, 0), neg(Y)), F, [[(3, T), (1, T), (2, F)]])])
        self.assertAlmostEqual(self.build(half)[0], math.pi * 25 * 12 / 6, places=6)
        self.assertEqual(len(seam.sew(half)["edges"]), 4)

    def test_loose_pieces_and_a_closed_hollow(self):
        """Un cuerpo de dos trozos son dos sólidos; lo que está cerrado por dentro de uno es un hueco suyo."""
        def drum(r, z0, z1, lump):
            p = between_rings({"type": "cylinder", "p": (0, 0, 0), "axis": Z, "x": X, "r": r}, F, r, z0, z1)
            for f in p["faces"]:
                f["lump"] = lump
            return p
        big, hole, other = drum(10.0, 0.0, 20.0, 3), drum(3.0, 5.0, 10.0, 3), drum(2.0, 30.0, 35.0, 5)
        for f in hole["faces"]:
            f["flip"], f["loops"] = not f["flip"], [[[i, not w] for i, w in lp] for lp in f["loops"]]
        for p, n in ((hole, 2), (other, 4)):
            for f in p["faces"]:
                f["loops"] = [[[i + n, w] for i, w in lp] for lp in f["loops"]]
        body = {**big, "faces": big["faces"] + other["faces"] + hole["faces"], "edges": big["edges"] + hole["edges"] + other["edges"]}
        got = seam.lumps(body)
        self.assertEqual([(len(p["faces"]), len(p["edges"])) for p in got], [(6, 4), (3, 2)])
        for v, want in zip(self.build(*got), (math.pi * (100 * 20 - 9 * 5), math.pi * 4 * 5)):
            self.assertAlmostEqual(v, want, places=6)


class TestCurvesOnSurfaces(unittest.TestCase):
    def curve(self, surface, uv):
        x = M.Xt()
        s = x.add(surface[0], **surface[1])
        flat = x.add("NURBS_CURVE", degree=1, n_vertices=2, vertex_dim=2, n_knots=2,
                     bspline_vertices=x.add("BSPLINE_VERTICES", vertices=[q for p in uv for q in p]),
                     knot_mult=x.add("KNOT_MULT", mult=[2, 2]), knots=x.add("KNOT_SET", knots=[0.0, 1.0]))
        i = x.add("SP_CURVE", surface=s, b_curve=x.add("B_CURVE", nurbs=flat))
        g = brep._Geo(xt.read(x.data()))
        return g.curve(i), max(g.approx.values(), default=0.0)

    def test_a_straight_line_on_a_cylinder_is_a_helix(self):
        c, err = self.curve(("CYLINDER", {"pvec": (0, 0, 0), "axis": Z, "x_axis": X, "radius": 0.005}), ((0, 0), (3, 0.02)))
        t = np.linspace(0, 1, 57)
        want = np.column_stack([5 * np.cos(3 * t), 5 * np.sin(3 * t), 20 * t])
        self.assertLess(np.abs(geom.curve_points(c, t) - want).max(), 2e-5)
        self.assertTrue(0 < err <= 1e-5)

    def test_a_corner_in_the_middle_stays_a_corner(self):
        def at(t):
            t = np.atleast_1d(t)
            return np.column_stack([t, np.abs(t - 1), np.sin(3 * t)])
        c, gap = geom.fit(at, [0.0, 1.0, 2.5], 1e-5, 800)
        t = np.linspace(0, 2.5, 501)
        self.assertLessEqual(gap, 1e-5)
        self.assertLess(np.abs(geom.curve_points({"type": "bspline", **c}, t) - at(t)).max(), 1.2e-5)
        self.assertEqual([m for k, m in zip(c["knots"], c["mults"]) if k == 1.0], [3])
        self.assertEqual(sum(c["mults"]), len(c["poles"]) + 4)

    def test_on_a_plane_it_is_exact(self):
        c, err = self.curve(("PLANE", {"pvec": (0, 0, 0.01), "normal": Z, "x_axis": Y}), ((0, 0), (0.003, 0.004)))
        np.testing.assert_allclose(geom.curve_points(c, [0, 1]), [[0, 0, 10], [-4, 3, 10]], atol=1e-12)
        self.assertEqual(err, 0)

    def test_spun_swept_and_offset_nodes(self):
        x = M.Xt()
        ln = x.add("LINE", pvec=(0.005, 0, 0), direction=Z)
        a = x.add("SPUN_SURF", profile=ln, base=(0, 0, 0), axis=Z)
        b = x.add("SWEPT_SURF", section=ln, sweep=Y)
        c = x.add("OFFSET_SURF", surface=x.add("PLANE", pvec=(0, 0, 0), normal=Z, x_axis=X), offset=0.002)
        g = brep._Geo(xt.read(x.data()))
        self.assertEqual([g.surface(i)["type"] for i in (a, b, c)], ["revolution", "extrusion", "offset"])
        self.assertEqual((g.surface(a)["curve"]["p"][0], g.surface(c)["d"]), (5, 2))


if __name__ == "__main__":
    unittest.main()
