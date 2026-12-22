"""FORMS: vaciar, chaflán, revolución, patrones, simetría y ranura. Los volúmenes están calculados a mano."""
import copy
import math
import unittest

from forms import doc as D
from forms import engine as E
from sketch2d import edit as ED
from sketch2d import geom as GE
from sketch2d import model as M
from tests import forms_parts as P

PI = math.pi


def block(w=60, h=40, t=10):
    d = D.new_part("Bloque")
    for k, v in {"ancho": w, "alto": h, "grueso": t}.items():
        D.set_param(d, k, v)
    sk, _, ln = P.rect_sketch(w=w, h=h)
    D.add(d, "extrude", sketch=D.add(d, "sketch", plane="XY", sketch=sk), op="new", distance="grueso")
    return d, ln


@unittest.skipUnless(P.HAS, P.WHY)
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def ok(self, d, volume, solids=1, rel=1e-7):
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertTrue(r["body"]["valid"])
        self.assertEqual(r["body"]["solids"], solids)
        self.assertLess(abs(r["body"]["volume"] - volume), rel * volume, (r["body"]["volume"], volume))
        for f in r["topology"]["faces"]:
            self.assertTrue(f["names"], ("cara sin nombre", f["kind"], f["center"]))
        return r

    def bad(self, d, *words, code=None):
        r = P.call(self.e, d)
        self.assertEqual(len(r["failed"]), 1, r["failed"])
        for w in words:
            self.assertIn(w, r["failed"][0]["message"])
        if code:
            self.assertEqual(r["failed"][0]["code"], code)
        return r


class Chaflan(Base):
    def test_one_edge_and_a_new_size(self):
        d, _ = block()
        r = self.ok(d, 24000)
        c = D.add(d, "chamfer", distance=2, edges=[P.edge(r, (30, 0, 10))["ref"]])
        r = self.ok(d, 24000 - 2 * 60)
        self.assertEqual(P.face(r, f"{c}/chamfer/k1")["kind"], "plane")
        self.assertAlmostEqual(P.face(r, f"{c}/chamfer/k1")["area"], 60 * 2 * math.sqrt(2))
        D.set_param(d, "ancho", 90)
        D.set_param(d, "grueso", 20)
        self.ok(d, 90 * 40 * 20 - 2 * 90)
        D.get(d, c)["distance"] = 50
        self.bad(d, "No cabe un chaflán de 50 mm")
        D.get(d, c)["distance"] = 0
        self.bad(d, "mayor que cero")

    def test_the_rim_of_a_hole(self):
        d, _, _ = P.plate(r=0)
        top = {"face": P.face(P.call(self.e, d), "f2/end")["ref"]}
        sk, _ = P.circle_sketch([((20, "cx"), (15, "cy"), None)])
        D.add(d, "hole", sketch=D.add(d, "sketch", plane=top, sketch=sk), diameter="diam", depth=None)
        r = P.call(self.e, d)
        D.add(d, "chamfer", distance=1, edges=[next(e["ref"] for e in r["topology"]["edges"] if e["kind"] == "circle"
                                                    and abs(e["center"][2] - 8) < 1e-9)])
        cone = PI * 1 / 3 * (25 + 30 + 36) - PI * 25
        self.ok(d, 60 * 40 * 8 - PI * 25 * 8 - cone)


class Revolucion(Base):
    def profile(self, x=10.0, w=5.0, h=20.0):
        """Rectángulo a `x` del eje, que es una línea de construcción."""
        sk, p, ln = P.rect_sketch(x=x, w=w, h=h, dw=str(w), dh=str(h))
        a, b = M.add_point(sk, 0, -5, construction=True), M.add_point(sk, 0, 30, construction=True)
        ax = M.add_line(sk, a, b, construction=True)
        for q in (a, b):
            M.add_constraint(sk, "fixed", [q])
        return sk, ln, ax

    def test_a_ring_whole_and_in_part(self):
        d = D.new_part()
        sk, ln, ax = self.profile()
        D.add(d, "revolve", sketch=D.add(d, "sketch", plane="XZ", sketch=sk), axis=ax)
        whole = PI * (15 ** 2 - 10 ** 2) * 20
        r = self.ok(d, whole)
        self.assertEqual(sorted(f["kind"] for f in r["topology"]["faces"]), ["cylinder", "cylinder", "plane", "plane"])
        for a in (90, -90, 200):
            D.get(d, "f2")["angle"] = a
            r = self.ok(d, whole * abs(a) / 360)
            self.assertAlmostEqual(P.face(r, "f2/end")["area"], 100)
        D.get(d, "f2")["axis"] = "Y"                            # el eje del plano da lo mismo que la línea
        self.ok(d, whole * 200 / 360)

    def test_sphere_and_torus(self):
        d = D.new_part()                                        # media luna con su lado recto en el eje
        sk = M.new_sketch()
        c, a, b = M.add_point(sk, 0, 0), M.add_point(sk, 0, -10), M.add_point(sk, 0, 10)
        ln = M.add_line(sk, b, a)
        M.add_arc(sk, c, a, b, True)
        D.add(d, "revolve", sketch=D.add(d, "sketch", plane="XZ", sketch=sk), axis=ln)
        self.ok(d, 4 / 3 * PI * 1000)
        d = D.new_part()
        sk = M.new_sketch()
        M.add_circle(sk, M.add_point(sk, -20, 3), 4)            # al otro lado del eje
        D.add(d, "revolve", sketch=D.add(d, "sketch", plane="XZ", sketch=sk), axis="Y")
        self.ok(d, 2 * PI * 20 * PI * 16)

    def test_cut_a_groove_and_failures(self):
        d, _ = block(60, 60, 20)
        sk = M.new_sketch()
        M.add_circle(sk, M.add_point(sk, 15, 20), 2)
        s = D.add(d, "sketch", plane={"face": P.face(P.call(self.e, d), "f2/side/e6")["ref"]}, sketch=sk)
        cut = D.add(d, "revolve", sketch=s, axis="X", op="cut")
        r = P.call(self.e, d)                                   # el eje es el de la cara: por el origen, hacia lo ancho
        self.assertEqual((r["failed"], r["body"]["volume"] < 72000), ([], True))
        D.get(d, cut)["off"] = True
        sk, ln, ax = self.profile(x=-2)
        s = D.add(d, "sketch", plane="XZ", sketch=sk)
        v = D.add(d, "revolve", sketch=s, axis=ax, op="add")
        self.bad(d, "cruza el eje")
        D.get(d, s)["sketch"] = M.clean({**sk, "entities": [e for e in sk["entities"] if e["id"] != ax]})
        self.bad(d, "eje ya no existe", code="lost")
        D.get(d, v)["angle"] = 400
        D.get(d, v)["axis"] = "Y"
        self.bad(d, "0 a 360")


class Ranura(Base):
    def slot(self, d, build, **kw):
        sk = M.new_sketch()
        ids = build(sk)
        top = {"face": P.face(P.call(self.e, d), "f2/end")["ref"]}
        s = D.add(d, "sketch", plane=top, sketch=sk)
        return D.add(d, "slot", sketch=s, width=6, **{"depth": 4, **kw}), s, ids

    def test_straight(self):
        d, _ = block()
        f, s, ln = self.slot(d, lambda sk: M.add_line(sk, M.add_point(sk, 20, 20), M.add_point(sk, 40, 20)))
        r = self.ok(d, 24000 - (20 * 6 + PI * 9) * 4)
        self.assertEqual(P.face(r, f"{f}/side/{ln}.a")["kind"], "cylinder")
        self.assertEqual(P.face(r, f"{f}/side/{ln}.l")["area"], 80)
        D.get(d, f)["depth"] = None
        self.ok(d, 24000 - (20 * 6 + PI * 9) * 10)
        D.get(d, f)["depth"] = 4
        ref = P.edge(P.call(self.e, d), (30, 23, 10))["ref"]
        c = D.add(d, "chamfer", distance=0.5, edges=[ref])
        r = self.ok(d, 24000 - (20 * 6 + PI * 9) * 4 - self.rim(0.5), rel=1e-6)
        D.get(d, c)["off"] = True
        D.get(d, f)["width"] = 100
        self.assertTrue(P.call(self.e, d)["body"]["valid"])

    def rim(self, c):
        """El chaflán sigue la cadena tangente: todo el borde de la ranura."""
        return 0.5 * c * c * 40 + PI / 3 * c * (9 + 3 * (3 + c) + (3 + c) ** 2) - PI * 9 * c

    def test_along_an_arc_both_ways(self):
        for ccw in (True, False):
            d, _ = block(80, 80)
            f, s, a = self.slot(d, lambda sk: M.add_arc(sk, M.add_point(sk, 40, 40), M.add_point(sk, 60, 40),
                                                        M.add_point(sk, 40, 60), ccw))
            sweep = PI / 2 if ccw else 3 * PI / 2
            r = self.ok(d, 64000 - (sweep * 20 * 6 + PI * 9) * 4)
            self.assertAlmostEqual(P.face(r, f"{f}/side/{a}.{'r' if ccw else 'l'}")["radius"], 23)
        D.get(d, f)["width"] = 45
        self.bad(d, "demasiado ancha")
        D.get(d, f)["width"] = 30
        self.bad(d, "consigo misma")

    def test_a_line_cut_in_two_keeps_what_hangs_from_it(self):
        d, _ = block()
        f, s, ln = self.slot(d, lambda sk: M.add_line(sk, M.add_point(sk, 20, 20), M.add_point(sk, 40, 20)))
        ref = P.face(P.call(self.e, d), f"{f}/side/{ln}.l")["ref"]
        old = D.get(d, s)["sketch"]
        D.get(d, s)["sketch"] = ED.split(old, ln, [0.4 * GE.curve(old, M.get(old, ln)).t1])[0]
        p = D.add(d, "push", face=ref, distance=-1)
        r = P.call(self.e, d)
        # dos ranuras seguidas: el lado ahora son dos paredes; o las sigue, o lo dice
        self.assertTrue(r["failed"] and r["failed"][0]["code"] in ("doubt", "lost") or r["body"]["valid"])
        self.assertEqual([x["feature"] for x in r["failed"]] or [p], [p])

    def test_outside_and_lost(self):
        d, _ = block()
        f, s, ln = self.slot(d, lambda sk: M.add_line(sk, M.add_point(sk, 200, 20), M.add_point(sk, 240, 20)))
        self.bad(d, "no toca la pieza")
        D.get(d, f)["lines"] = ["e99"]
        self.bad(d, "ya no existe", code="lost")


class Vaciar(Base):
    def test_a_box_with_and_without_lid(self):
        d, _ = block(60, 40, 30)
        r = self.ok(d, 72000)
        s = D.add(d, "shell", thickness=2, open=[P.face(r, "f2/end")["ref"]])
        r = self.ok(d, 72000 - 56 * 36 * 28)
        self.assertAlmostEqual(P.face(r, f"{s}/in/(f2/start)")["area"], 56 * 36)
        self.assertAlmostEqual(P.face(r, "f2/end")["area"], 60 * 40 - 56 * 36)       # el borde es la cara de siempre
        D.get(d, s)["open"] = []
        self.ok(d, 72000 - 56 * 36 * 26)
        D.set_param(d, "ancho", 100)
        self.ok(d, 120000 - 96 * 36 * 26)

    def test_after_a_round_and_a_hole(self):
        d, _ = block(60, 40, 30)
        r = P.call(self.e, d)
        D.add(d, "fillet", radius=5, edges=[P.edge(r, (0, 0, 15))["ref"]])
        r = P.call(self.e, d)
        D.add(d, "shell", thickness=2, open=[P.face(r, "f2/end")["ref"]])
        out, inn = 60 * 40 - (25 - PI * 25 / 4), 56 * 36 - (9 - PI * 9 / 4)
        self.ok(d, out * 30 - inn * 28)

    def test_a_wall_thicker_than_a_small_face(self):
        """Un chaflán de 1 y redondeos de 2 con pared de 3: por dentro no queda ninguno."""
        d, _ = block(60, 40, 30)
        r = P.call(self.e, d)
        D.add(d, "fillet", radius=2, edges=[P.edge(r, (x, y, 15))["ref"] for x in (0, 60) for y in (0, 40)])
        r = P.call(self.e, d)
        D.add(d, "shell", thickness=3, open=[P.face(r, "f2/end")["ref"]])
        self.ok(d, (2400 - (16 - 4 * PI)) * 30 - 54 * 34 * 27)
        d, _ = block(60, 40, 30)
        r = P.call(self.e, d)
        D.add(d, "chamfer", distance=1, edges=[P.edge(r, (30, 0, 0))["ref"]])
        D.add(d, "shell", thickness=3, open=[P.face(P.call(self.e, d), "f2/end")["ref"]])
        self.ok(d, 72000 - 30 - 54 * 34 * 27)

    def test_too_thick_is_said(self):
        d, _ = block(60, 40, 30)
        s = D.add(d, "shell", thickness=2, open=[P.face(P.call(self.e, d), "f2/end")["ref"]])
        for t in (20, 21, 25, 30, 45, 100):
            D.get(d, s)["thickness"] = t
            r = self.bad(d, "No cabe una pared")
            self.assertAlmostEqual(r["body"]["volume"], 72000)
        D.get(d, s)["thickness"] = 19.5
        self.ok(d, 72000 - 21 * 1 * 10.5)


class Repetir(Base):
    def holes(self, **over):
        d, _, _ = P.plate(ancho=120, alto=80, diam=6, **over)
        top = {"face": P.face(P.call(self.e, d), "f2/end")["ref"]}
        sk, (self.c,) = P.circle_sketch([((20, "cx"), (15, "cy"), None)])
        h = D.add(d, "hole", sketch=D.add(d, "sketch", plane=top, sketch=sk), diameter="diam", depth=None)
        return d, h

    def test_grid_of_holes(self):
        d, h = self.holes()
        p = D.add(d, "linear", of=[h], dir="X", step=15, count=6, dir2="Y", step2="cy", count2=4)
        each = PI * 9 * 8
        r = self.ok(d, 120 * 80 * 8 - 24 * each)
        self.assertAlmostEqual(P.face(r, f"{p}/6x4/{h}/side/{self.c}")["at"][0], 95)
        D.get(d, p)["count"] = 3
        self.ok(d, 120 * 80 * 8 - 12 * each)
        D.get(d, p)["count"] = 9                                 # la última se sale
        self.bad(d, "no toca la pieza")
        for k, v, say in (("count", 2.5, "entero"), ("count", 0, "entero"), ("step", 0, "cero"), ("count", 5000, "Como mucho"),
                          ("dir2", "X", "la misma"), ("of", [], "Falta"), ("of", ["f77"], "ya no existe")):
            e = copy.deepcopy(d)
            D.get(e, p).update({"count": 3, k: v})
            self.bad(e, say)

    def test_a_round_on_a_copy_stays_there(self):
        d, h = self.holes()
        p = D.add(d, "linear", of=[h], dir="X", step=20, count=4)
        r = P.call(self.e, d)
        ref = next(e["ref"] for e in r["topology"]["edges"] if e["kind"] == "circle"
                   and math.dist(e["center"], (60, 15, 8)) < 1e-6)
        f = D.add(d, "fillet", radius=1, edges=[ref])
        for step, n in ((20, 4), (25, 4), (25, 3), (14, 7)):
            D.get(d, p).update(step=step, count=n)
            r = P.call(self.e, d)
            self.assertEqual(r["failed"], [])
            self.assertLess(math.dist(r["rounds"][f][0]["center"], (20 + 2 * step, 15, 8)), 1e-6)
        D.get(d, p)["count"] = 2
        r = P.call(self.e, d)
        self.assertEqual([x["code"] for x in r["failed"]], ["lost"])

    def test_circle_round_an_axis_and_a_cylinder(self):
        d = D.new_part("Brida")
        D.set_param(d, "n", 6)
        sk, _ = P.circle_sketch([((30, "30"), (10, "10"), (40, "40"))])
        D.add(d, "extrude", sketch=D.add(d, "sketch", sketch=sk), op="new", distance=10)
        r = P.call(self.e, d)
        top = {"face": P.face(r, "f2/end")["ref"]}
        side = next(f for f in r["topology"]["faces"] if f["kind"] == "cylinder")
        sk, _ = P.circle_sketch([((60, "60"), (10, "10"), None)])
        h = D.add(d, "hole", sketch=D.add(d, "sketch", plane=top, sketch=sk), diameter=5, depth=None)
        c = D.add(d, "circular", of=[h], axis={"face": side["ref"], "d": [0, 0, 1]}, count="n")
        full = PI * 1600 * 10
        r = self.ok(d, full - 6 * PI * 6.25 * 10)
        at = [f["at"] for f in r["topology"]["faces"] if f"{c}/3/" in f["names"][0]][0]
        self.assertLess(math.dist(at[:2], (30 + 30 * math.cos(2 * PI / 3), 10 + 30 * math.sin(2 * PI / 3))), 1e-9)
        D.set_param(d, "n", 8)
        self.ok(d, full - 8 * PI * 6.25 * 10)
        D.get(d, c).update(count=3, angle=90)                    # de 0 a 90: tres, cada 45
        r = self.ok(d, full - 3 * PI * 6.25 * 10)
        at = [f["at"] for f in r["topology"]["faces"] if f"{c}/3/" in f["names"][0]][0]
        self.assertLess(math.dist(at[:2], (30, 40)), 1e-9)
        D.get(d, c)["axis"]["d"] = [1, 0, 0.1]
        self.bad(d, "ha girado", code="doubt")

    def test_bosses_and_a_pattern_of_a_pattern(self):
        d, h = self.holes()
        top = {"face": P.face(P.call(self.e, d), "f2/end")["ref"]}
        sk, _ = P.circle_sketch([((60, "60"), (60, "60"), (5, "5"))])
        b = D.add(d, "extrude", sketch=D.add(d, "sketch", plane=top, sketch=sk), op="add", distance=7)
        a = D.add(d, "linear", of=[b, h], dir="X", step=16, count=2)
        self.ok(d, 76800 - 2 * PI * 72 + 2 * PI * 25 * 7)
        D.add(d, "mirror", of=[a, b, h], plane="YZ", offset=55)
        r = P.call(self.e, d)                                    # los reflejados: x = 50 y 34; taladros en 90 y 74
        self.assertEqual(r["failed"], [])
        self.assertAlmostEqual(r["body"]["volume"], 76800 - 4 * PI * 72 + 4 * PI * 25 * 7, 4)

    def test_mirror_the_whole_part(self):
        d, h = self.holes()
        r = P.call(self.e, d)
        side = next(f for f in r["topology"]["faces"] if f["kind"] == "plane" and f["frame"]["n"] == [-1, 0, 0])
        m = D.add(d, "mirror", of="body", plane={"face": side["ref"]})
        r = self.ok(d, 2 * (76800 - PI * 72))
        self.assertAlmostEqual(r["body"]["bbox"][0][0], -120)
        self.assertIn(f"{m}/m/f2/end", P.face(r, "f2/end")["names"])             # la cara de arriba es una sola
        c = D.add(d, "chamfer", distance=1, edges=[P.edge(r, (0, 0, 8))["ref"]])
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        D.get(d, m)["offset"] = 10
        self.assertEqual(P.call(self.e, d)["body"]["solids"], 2)
        self.assertTrue(D.uses(d, m) == [c] and h in D.uses(d, "f3"))

    def test_what_cannot_be_repeated(self):
        d, h = self.holes()
        r = P.call(self.e, d)
        f = D.add(d, "fillet", radius=1, edges=[P.edge(r, (0, 0, 4))["ref"]])
        p = D.add(d, "linear", of=[f], dir="X", step=20, count=2)
        self.bad(d, "no se puede repetir")
        D.get(d, p)["of"] = [h]
        D.get(d, h)["off"] = True
        self.bad(d, "apagada")


if __name__ == "__main__":
    unittest.main()
