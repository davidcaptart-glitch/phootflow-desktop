"""El croquis abierto, sin ventana: qué se mueve, qué cota cede al tirar, restricciones, recortar y redondear (`forms.sketch_edit`)."""
import math
import time
import unittest

from forms import doc as D
from forms import gestures as G
from forms import sketch_edit as SE
from sketch2d import model as M
from sketch2d import profile as PR


def rect(w=60, h=40, at=(0, 0)):
    p = D.new_part()
    f = G.draw_rect(p, "XY", at, (at[0] + w, at[1] + h))
    return p, f


def lines(p, f):
    """Abajo, derecha, arriba e izquierda."""
    return [e["id"] for e in D.get(p, f)["sketch"]["entities"] if e["type"] == "line"]


def box(sk):
    q = [e["p"] for e in sk["entities"] if e["type"] == "point"]
    return [round(v, 6) + 0.0 for v in (min(a for a, _ in q), min(b for _, b in q), max(a for a, _ in q), max(b for _, b in q))]


class Tirar(unittest.TestCase):
    def test_a_side_changes_its_own_measure(self):
        p, f = rect()
        low, right, top, left = lines(p, f)
        d = SE.Drag(p, f, right)
        self.assertEqual(d.measure0, 60)
        x = 15.3 * (1 if d.n[0] > 0 else -1)
        got = d.to(x, 1)
        self.assertEqual((box(got.sk), got.value, got.why), ([0, 0, 75, 40], 75, ""))
        self.assertEqual([q["value"] for q in got.sk["dims"]], [75, 40])
        self.assertEqual(box(d.to(0).sk), [0, 0, 60, 40])                    # volver lo deja igual
        d = SE.Drag(p, f, left)                                              # la del punto fijo: crece hacia ese lado, lo demás no se mueve
        got = d.to(-10 * (1 if d.n[0] > 0 else -1), 1)
        self.assertEqual((box(got.sk), got.value), ([-10, 0, 60, 40], 70))
        d = SE.Drag(p, f, top)
        got = d.to(5 * (1 if d.n[1] > 0 else -1))
        self.assertEqual(box(got.sk), [0, 0, 60, 45])
        self.assertEqual(box(D.get(p, f)["sketch"]), [0, 0, 60, 40])         # nada cambia hasta guardarlo

    def test_it_stops_and_says_why(self):
        p, f = rect()
        d = SE.Drag(p, f, lines(p, f)[1])
        s = 1 if d.n[0] > 0 else -1
        d.to(-50 * s)
        got = d.to(-70 * s, 1)
        self.assertIn("sin largo", got.why)
        self.assertEqual(box(got.sk), [0, 0, 1, 40])                         # se queda en lo último que cabía
        self.assertEqual((box(d.to(-30 * s, 1).sk), d.last.why), ([0, 0, 30, 40], ""))      # y al volver, sigue

    def test_a_corner_and_typing(self):
        p, f = rect()
        ln = [M.get(D.get(p, f)["sketch"], i) for i in lines(p, f)]
        d = SE.Drag(p, f, ln[1]["b"])
        self.assertEqual(len(d.release), 2)
        got = d.to((3.2, -4.9), 1)
        self.assertEqual((box(got.sk), [q["value"] for q in got.sk["dims"]]), ([0, 0, 63, 35], [63, 35]))
        d = SE.Drag(p, f, ln[1]["id"])
        got = d.typed(82.5, 82.5)
        self.assertEqual((box(got.sk), got.sk["dims"][0]["value"]), ([0, 0, 82.5, 40], 82.5))
        with self.assertRaises(SE.SketchError):
            d.typed(-3, -3)

    def test_without_its_measure_it_moves_and_typing_puts_it(self):
        p, f = rect()
        sk = D.get(p, f)["sketch"]
        sk["dims"].pop()                                                     # falta el fondo
        _sk, rep = SE.look(sk)
        low, right, top, left = lines(p, f)
        self.assertEqual((rep.dof, rep.loose), (1, [top]))                   # alargarse no es moverse
        d = SE.Drag(p, f, top)
        self.assertEqual((d.release, d.measure0), ([], 40))
        got = d.to(10 * (1 if d.n[1] > 0 else -1))
        self.assertEqual((box(got.sk), len(got.sk["dims"]), got.value), ([0, 0, 60, 50], 1, 50))
        got = d.typed(25, 25)
        self.assertEqual((box(got.sk), len(got.sk["dims"]), SE.look(got.sk)[1].dof), ([0, 0, 60, 25], 2, 0))

    def test_a_parameter_follows(self):
        p, f = rect()
        D.set_param(p, "ancho", 60)
        D.get(p, f)["sketch"]["dims"][0]["value"] = "ancho"
        d = SE.Drag(p, f, lines(p, f)[1])
        got = d.to(5 * (1 if d.n[0] > 0 else -1))
        self.assertEqual((got.params["ancho"]["value"], got.sk["dims"][0]["value"], box(got.sk)), (65, "ancho", [0, 0, 65, 40]))
        self.assertEqual(p["params"]["ancho"]["value"], 60)

    def test_circles_and_polygons(self):
        p = D.new_part()
        f = G.draw_circle(p, "XY", (10, 5), 8)
        c, k = (e["id"] for e in D.get(p, f)["sketch"]["entities"])
        got = SE.Drag(p, f, k).to(1.2, 1)
        self.assertEqual((round(M.get(got.sk, k)["r"], 9), got.value, got.pre), (9, 18, "Ø "))
        got = SE.Drag(p, f, c).to((4.4, 0), 1)
        self.assertEqual((M.xy(got.sk, c), round(M.get(got.sk, k)["r"], 9)), ((14, 5), 8))
        self.assertIn("sin radio", SE.Drag(p, f, k).to(-9).why)
        f = G.draw_polygon(p, "XY", (0, 0), (10, 0), 6)
        side = lines(p, f)[0]
        got = SE.Drag(p, f, side).to(-2 if SE.Drag(p, f, side).n[0] > 0 else 2)
        r = [math.hypot(*e["p"]) for e in got.sk["entities"] if e["type"] == "point"][1:]
        self.assertTrue(got.why or max(r) - min(r) < 1e-6)

    def test_it_is_quick_enough(self):
        p = D.new_part()
        G.draw_polygon(p, "XY", (0, 0), (10, 0), 12)
        f = p["features"][0]["id"]
        t = time.perf_counter()
        d = SE.Drag(p, f, lines(p, f)[0])
        for i in range(5):
            d.to(i * 0.1)
        self.assertLess(time.perf_counter() - t, 8)


def drawn(fn):
    """Una pieza con un croquis hecho a mano: `fn(sk)`."""
    p, sk = D.new_part(), M.new_sketch()
    ids = fn(sk)
    f = D.add(p, "sketch", plane="XY", sketch=sk)
    return p, f, ids


def points(sk, eid):
    return SE.points_of(M.get(sk, eid))


def closed(sk):
    r = PR.profiles(sk)
    return len(r.regions), len(r.issues)


class Trozos(unittest.TestCase):
    """Con un croquis grande, la cuenta se hace solo con lo que se mueve, y el resultado es el mismo."""

    def test_only_what_hangs_together(self):
        p, f = rect()
        sk = D.get(p, f)["sketch"]
        far = []
        for k in range(12):
            c = M.add_point(sk, 8 + 4 * k, 20)
            e = M.add_circle(sk, c, 1.0)
            M.add_dim(sk, "diameter", [e], value=2.0, driving=True)
            far += [c, e]
        side = lines(p, f)[1]
        d = SE.Drag(p, f, side)
        self.assertFalse(set(far) & {e["id"] for e in d.sk["entities"]})
        got = d.to(-15.2, 1)                                                 # + es hacia dentro
        self.assertEqual((got.why, got.value, box(got.sk)), ("", 75, [0, 0, 75, 40]))
        self.assertEqual([e["id"] for e in got.sk["entities"]], [e["id"] for e in d.full["entities"]])
        whole = SE.look(got.sk, {})                                          # resuelto entero, no se mueve nada
        self.assertTrue(whole[1].ok)
        for a, b in zip(got.sk["entities"], whole[0]["entities"]):
            if a["type"] == "point":
                self.assertLess(math.dist(a["p"], b["p"]), 1e-6)
        moved = SE.touched(d.full, got.sk)
        self.assertIn(side, moved)
        self.assertFalse(moved & set(far))
        self.assertTrue(all(a is b for a, b in zip(d.full["entities"], got.sk["entities"]) if a["id"] in far))      # ni se copia


class Curvas(unittest.TestCase):
    """Arco, elipse y curva libre: van con el ratón, no abren el contorno y conservan lo tangente."""

    def test_an_arc_that_rounds_a_corner(self):
        p, f = rect()
        sk = D.get(p, f)["sketch"]
        ln = [M.get(sk, i) for i in lines(p, f)]
        D.get(p, f)["sketch"], _n = SE.fillet(sk, ln[1]["b"], 5)
        arc = next(e["id"] for e in D.get(p, f)["sketch"]["entities"] if e["type"] == "arc")
        d = SE.Drag(p, f, arc)
        self.assertEqual((d.pre, d.measure0), ("R ", 5))
        got = d.to(-1.2, 1)                                                  # hacia dentro: el arco va con el ratón y el radio crece
        self.assertEqual((got.why, got.value, round(M.radius(got.sk, M.get(got.sk, arc)), 6)), ("", 8, 8))
        self.assertEqual((box(got.sk)[2:], closed(got.sk)), ([60, 40], (1, 0)))
        D.get(p, f)["sketch"], _n = SE.fillet(D.get(p, f)["sketch"], ln[1]["a"], 4)      # la otra: sus dos lados tienen cota y ceden los dos
        low = D.get(p, f)["sketch"]["entities"][-1]["id"]
        d2 = SE.Drag(p, f, low)
        got = d2.to(1)                                                       # hacia la esquina, sin imán: el radio mengua
        self.assertAlmostEqual(got.value, 4 - 1 / (2 ** 0.5 - 1), 5)
        self.assertAlmostEqual(math.dist((d2.hand[0] + d2.n[0], d2.hand[1] + d2.n[1]), M.xy(got.sk, M.get(got.sk, low)["c"])), got.value, 5)
        self.assertEqual((box(got.sk)[2:], closed(got.sk)), ([60, 40], (1, 0)))
        got = d2.typed(6.5, 6.5)                                             # escrita, exacta, y la placa sigue midiendo lo mismo
        self.assertEqual((got.value, box(got.sk)[2:], closed(got.sk)), (6.5, [60, 40], (1, 0)))
        self.assertIn(6.5, [q["value"] for q in got.sk["dims"]])
        self.assertTrue(d.to(80).why and d.to(-80).why)                      # no cabe
        self.assertEqual(closed(d.last.sk), (1, 0))

    def test_the_end_of_a_slot_makes_it_longer(self):
        def go(sk):
            a, b, c, d, u, v = (M.add_point(sk, *q) for q in ((0, 0), (40, 0), (40, 10), (0, 10), (40, 5), (0, 5)))
            low, up = M.add_line(sk, a, b), M.add_line(sk, c, d)
            r, left = M.add_arc(sk, u, b, c), M.add_arc(sk, v, d, a)
            M.add_constraint(sk, "fixed", [a])
            M.add_constraint(sk, "horizontal", [low])
            for q in ((low, r), (up, r), (up, left), (low, left)):
                M.add_constraint(sk, "tangent", q)
            M.add_dim(sk, "linear", [low], value=40, driving=True)
            M.add_dim(sk, "radius", [r], value=5, driving=True)
            return r
        p, f, r = drawn(go)
        for at in ((45, 5), (40 + 5 * 0.6, 5 + 5 * 0.8)):                    # se coja por donde se coja
            d = SE.Drag(p, f, r, at=at)
            got = d.to(d.pulled(at, (at[0] + 7.2, at[1] + 2)), 1)
            self.assertEqual((got.why, got.value, SE.name_of(got.sk, d.lead), closed(got.sk)), ("", 47, "Ancho", (1, 0)))
            self.assertAlmostEqual(M.radius(got.sk, M.get(got.sk, r)), 5, 6)

    def test_an_arc_on_a_line_bulges(self):
        def go(sk):
            a, b, c = M.add_point(sk, 0, 0), M.add_point(sk, 20, 0), M.add_point(sk, 10, 0)
            ln = M.add_line(sk, a, b)
            M.add_constraint(sk, "fixed", [a])
            M.add_constraint(sk, "horizontal", [ln])
            M.add_dim(sk, "linear", [ln], value=20, driving=True)
            return ln, M.add_arc(sk, c, b, a)
        p, f, (ln, e) = drawn(go)
        d = SE.Drag(p, f, e, at=(10, 10))
        got = d.to(5.3, 1)
        self.assertEqual((got.why, d.release, got.pre), ("", [], "R "))
        c, r = M.xy(got.sk, M.get(got.sk, e)["c"]), M.radius(got.sk, M.get(got.sk, e))
        self.assertAlmostEqual(c[1] + r, 15, 6)                              # pasa por donde se ha llevado
        self.assertEqual((box({"entities": [M.get(got.sk, q) for q in points(got.sk, ln)]}), closed(got.sk)), ([0, 0, 20, 0], (1, 0)))

    def test_an_ellipse_by_the_axis_you_take(self):
        p, f, (c, e) = drawn(lambda sk: (lambda c: (c, M.add_ellipse(sk, c, (20, 0), 0.5)))(M.add_point(sk, 10, 5)))
        d = SE.Drag(p, f, e, at=(30, 5))
        self.assertEqual((d.measure0, SE.name_of(d.sk, d.lead)), (40, "Eje mayor"))
        got = d.to(d.pulled((30, 5), (33.3, 9)), 1)
        q = M.get(got.sk, e)
        self.assertEqual((got.value, [round(v, 9) for v in q["major"]], round(q["ratio"] * 23.5, 9), got.why), (47, [23.5, 0], 10, ""))
        d = SE.Drag(p, f, e, at=(10, 15))
        self.assertEqual((d.measure0, SE.name_of(d.sk, d.lead)), (20, "Eje menor"))
        got = d.to(d.pulled((10, 15), (12, 35)))                             # pasa a ser el mayor: la forma es la que se ve
        q = M.get(got.sk, e)
        self.assertEqual((got.value, [round(v, 9) + 0.0 for v in q["major"]], round(q["ratio"], 9), SE.name_of(got.sk, d.lead)), (60, [0, 30], round(2 / 3, 9), "Eje mayor"))
        self.assertAlmostEqual(math.dist(d.grip.grip(got.sk), (10, 35)), 0, 9)
        self.assertEqual(M.xy(got.sk, c), (10, 5))
        self.assertIn("sin tamaño", d.to(-40).why)
        self.assertEqual(d.typed(24, 24).value, 24)
        a = (10 + 20 * math.cos(0.5), 5 + 10 * math.sin(0.5))                # cogida entre los dos: lo cogido va debajo del ratón
        d = SE.Drag(p, f, e, at=a)
        got = d.to(d.pulled(a, (a[0] + 4, a[1])))
        self.assertAlmostEqual(d.grip.grip(got.sk)[0], a[0] + 4, 9)
        with self.assertRaisesRegex(SE.SketchError, "elipse"):
            SE.dimension(d.sk, [e])

    def test_half_an_ellipse_takes_its_line_along(self):
        def go(sk):
            a, b, c = M.add_point(sk, -20, 0), M.add_point(sk, 20, 0), M.add_point(sk, 0, 0)
            ln = M.add_line(sk, a, b)
            M.add_constraint(sk, "horizontal", [ln])
            return ln, M.add_ellipse(sk, c, (20, 0), 0.5, 0, math.pi)
        p, f, (ln, e) = drawn(go)
        self.assertEqual(closed(D.get(p, f)["sketch"]), (1, 0))
        got = SE.Drag(p, f, e, at=(0, 10)).to(5)
        self.assertEqual((got.value, closed(got.sk)), (30, (1, 0)))
        d = SE.Drag(p, f, e, at=(19.5, 2))
        got = d.to(5)
        self.assertEqual((got.value, got.why, closed(got.sk)), (50, "", (1, 0)))
        self.assertAlmostEqual(math.dist(*SE._ends(got.sk, M.get(got.sk, ln))), 50, 6)
        got = SE.Drag(p, f, ln).to(3)                                        # y la línea sola no se la lleva: se dice
        self.assertIn("arco de elipse", got.why)
        self.assertEqual(closed(got.sk), (1, 0))

    def test_a_free_curve_goes_through_where_you_take_it(self):
        from sketch2d.spline import spline_through
        P = [(0, 0), (10, 12), (25, 14), (40, 6), (50, 0)]

        def go(sk):
            s = spline_through(P)
            ln = M.add_line(sk, M.add_point(sk, 50, 0), M.add_point(sk, 0, 0))
            return ln, M.add_bspline(sk, s["poles"], s["degree"], s["knots"])
        p, f, (ln, e) = drawn(go)
        sk = D.get(p, f)["sketch"]
        d = SE.Drag(p, f, e, at=(25, 14))
        got = d.to(d.pulled((25, 14), (27.2, 21.9)), 1)
        self.assertEqual([round(v, 6) for v in d.grip.grip(got.sk)], [27, 22])
        self.assertEqual((closed(got.sk), box(got.sk), got.why), ((1, 0), [0, 0, 50, 0], ""))
        with self.assertRaises(SE.SketchError):
            d.typed(3, 3)
        self.assertEqual(M.get(d.to((0, 0)).sk, e)["poles"], M.get(sk, e)["poles"])      # volver la deja igual
        a = M.get(sk, ln)["a"]
        got = SE.Drag(p, f, a).to((6, -4))                                   # la punta de la línea se lleva la de la curva
        self.assertEqual((M.get(got.sk, e)["poles"][-1], closed(got.sk)), ([56, -4], (1, 0)))
        D.get(p, f)["sketch"], did = SE.dimension(sk, [ln])                  # y también al escribir una medida
        self.assertEqual(closed(SE.set_dim(D.get(p, f)["sketch"], did, 70)), (1, 0))
        M.add_constraint(D.get(p, f)["sketch"], "fixed", [e])
        with self.assertRaisesRegex(SE.SketchError, "Fija"):
            SE.Drag(p, f, e)

    def test_where_it_was_smooth_it_still_is(self):
        """Dos tramos de Bézier con la unión suave, entre dos líneas a las que llega tangente."""
        poles = [(0, 0), (0, 10), (5, 20), (20, 20), (35, 20), (40, 10), (40, 0)]

        def go(sk):
            a, b, c, d = (M.add_point(sk, *q) for q in ((0, 0), (0, -20), (40, -20), (40, 0)))
            for q in ((a, b), (b, c), (c, d)):
                M.add_line(sk, *q)
            return M.add_bspline(sk, poles, 3, [0] * 4 + [0.5] * 3 + [1] * 4)
        p, f, e = drawn(go)
        d = SE.Drag(p, f, e, at=(20, 20))
        got = d.to((3, 5))
        q = M.get(got.sk, e)["poles"]
        self.assertEqual([round(v, 6) for v in d.grip.grip(got.sk)], [23, 25])
        cross = lambda a, b, c: (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])      # noqa: E731
        self.assertAlmostEqual(cross(*q[2:5]), 0, 6)
        self.assertAlmostEqual(q[1][0], 0, 9)                                # sigue saliendo recta de la línea
        self.assertAlmostEqual(q[5][0], 40, 9)
        self.assertEqual((q[0], q[-1], closed(got.sk)), ([0, 0], [40, 0], (1, 0)))
        got = d.to((0, -400))
        self.assertTrue(got.why or closed(got.sk))

    def test_a_loose_end_and_a_loop(self):
        p, f, e = drawn(lambda sk: M.add_bspline(sk, [(0, 0), (10, 10), (20, 10), (30, 0)], 3, [0] * 4 + [1] * 4))
        got = SE.Drag(p, f, e, at=(30, 0)).to((5, 2))
        self.assertEqual(M.get(got.sk, e)["poles"], [[0, 0], [10, 10], [25, 12], [35, 2]])
        loop = [(10, 0), (10, 5.5), (5.5, 10), (0, 10), (-5.5, 10), (-10, 5.5), (-10, 0), (-10, -5.5), (-5.5, -10), (0, -10), (5.5, -10), (10, -5.5), (10, 0)]
        p, f, e = drawn(lambda sk: M.add_bspline(sk, loop, 3, [0] * 4 + [1] * 3 + [2] * 3 + [3] * 3 + [4] * 4))
        self.assertEqual(closed(D.get(p, f)["sketch"]), (1, 0))
        d = SE.Drag(p, f, e, at=(10, 0))
        got = d.to((4, 1))
        self.assertEqual((closed(got.sk), [round(v, 6) for v in d.grip.grip(got.sk)]), ((1, 0), [14, 1]))


class Dentro(unittest.TestCase):
    def test_what_is_drawn_joins_the_sketch(self):
        p, f = rect()
        q = D.new_part()
        G.draw_circle(q, "XY", (20, 20), 5)
        sk, new = SE.merge(D.get(p, f)["sketch"], q["features"][0]["sketch"])
        self.assertEqual(len(new), 2)
        pr = PR.profiles(sk)
        self.assertEqual((len(pr.regions), len(pr.regions[0].holes), SE.look(sk)[1].dof), (1, 1, 0))
        q = D.new_part()
        G.draw_path(q, "XY", [(60, 40), (80, 60)], [None], False)            # desde una esquina que ya estaba
        sk, new = SE.merge(D.get(p, f)["sketch"], q["features"][0]["sketch"], True)
        self.assertEqual((len(new), M.get(sk, new[-1])["construction"]), (2, True))
        self.assertEqual(len([c for c in sk["constraints"] if c["type"] == "fixed"]), 1)

    def test_constraints_and_dimensions(self):
        p = D.new_part()
        f = G.draw_path(p, "XY", [(0, 0), (30, 2), (32, 20)], [None, None], False)
        sk = D.get(p, f)["sketch"]
        a, b = lines(p, f)
        sk = SE.constrain(sk, "horizontal", [a])
        sk = SE.constrain(sk, "perpendicular", [a, b])
        self.assertAlmostEqual(M.xy(sk, M.get(sk, b)["a"])[0], M.xy(sk, M.get(sk, b)["b"])[0])
        with self.assertRaisesRegex(SE.SketchError, "ya se cumple"):
            SE.constrain(sk, "vertical", [b])
        with self.assertRaisesRegex(SE.SketchError, "[Qq]uita antes"):
            SE.constrain(sk, "parallel", [a, b])
        with self.assertRaisesRegex(SE.SketchError, "elige antes"):
            SE.constrain(sk, "tangent", [a])
        sk, d1 = SE.dimension(sk, [a])
        sk, _d = SE.dimension(sk, [b])
        self.assertEqual(SE.look(sk)[1].dof, 0)
        with self.assertRaisesRegex(SE.SketchError, "ya tiene"):
            SE.dimension(sk, [a])
        sk = SE.set_dim(sk, d1, 50)
        self.assertAlmostEqual(M.xy(sk, M.get(sk, a)["b"])[0], 50)
        n = len(sk["constraints"])
        self.assertEqual(len(SE.remove(sk, [d1])["dims"]), 1)
        self.assertLess(len(SE.remove(sk, [b])["constraints"]), n)

    def test_round_a_corner_and_trim(self):
        p, f = rect()
        sk = D.get(p, f)["sketch"]
        corner = M.get(sk, lines(p, f)[0])["a"]                              # la del punto fijo
        out, _n = SE.fillet(sk, corner, 6)
        pr = PR.profiles(out)
        self.assertEqual((len(pr.regions), pr.issues), (1, []))
        self.assertAlmostEqual(abs(pr.loops[pr.regions[0].outer].area), 2400 - 36 + math.pi * 9, places=6)
        self.assertTrue(SE.held(out))
        with self.assertRaisesRegex(SE.SketchError, "como mucho 40 mm"):
            SE.fillet(sk, corner, 45)
        q = D.new_part()
        G.draw_path(q, "XY", [(20, -10), (20, 50)], [None], False)
        sk, new = SE.merge(sk, q["features"][0]["sketch"])
        out, _n = SE.trim(sk, new[-1], (20, -5))
        self.assertAlmostEqual(min(M.xy(out, i)[1] for i in SE.points_of(M.get(out, new[-1]))), 0)


if __name__ == "__main__":
    unittest.main()
