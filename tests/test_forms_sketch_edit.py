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
