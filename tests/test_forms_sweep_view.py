"""El barrido en la ventana de FORMS: tocar la forma y el recorrido, sus puntos blancos, las esquinas y los arreglos de un clic."""
import math
import unittest

import forms_sweep_card as SW
from forms import doc as D
from forms import way as W
from sketch2d import geom as GE
from sketch2d import model as M
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_combine import box
from tests.test_forms_loft import circle

WAVE = {"degree": 3, "poles": [[0, 0], [20, 30], [50, 30], [60, -20], [90, 0]], "knots": [0, 0, 0, 0, .5, 1, 1, 1, 1]}


def path(d, *pts, plane="XZ"):
    sk = M.new_sketch()
    ps = [M.add_point(sk, *p) for p in pts]
    for a, b in zip(ps, ps[1:]):
        M.add_line(sk, a, b)
    return D.add(d, "sketch", plane=plane, sketch=sk)


def hook(r=3.0):
    """Recta, media vuelta de radio `r` y recta de vuelta."""
    sk = M.new_sketch()
    a, b, c, e, f = (M.add_point(sk, *p) for p in ((0, 0), (40, 0), (40, r), (40, 2 * r), (0, 2 * r)))
    M.add_line(sk, a, b)
    arc = M.add_arc(sk, c, b, e, ccw=True)
    M.add_line(sk, e, f)
    return sk, arc


class Recorrido(unittest.TestCase):
    def test_names(self):
        sk = M.new_sketch()
        M.add_ellipse(sk, M.add_point(sk, 0, 0), (7.5, 0), 8 / 15)
        self.assertEqual(W.shape_name(sk, [(-7.5, -4), (7.5, 4)]), ("Elipse", "15 × 8"))
        sk = M.new_sketch()
        M.add_bspline(sk, WAVE["poles"], 3, WAVE["knots"])
        self.assertEqual(W.path_name(sk), "Una curva con tres puntos")
        self.assertEqual(W.path_name(hook()[0]), "Dos líneas y un arco")

    def test_drag_a_free_curve_only_moves_what_is_near(self):
        sk = M.new_sketch()
        e = M.add_bspline(sk, WAVE["poles"], 3, WAVE["knots"])
        keys = W.handles(sk)
        new = W.drag(sk, keys[1][0], (45, 40))
        c = GE.curve(new, M.get(new, e))
        self.assertLess(math.dist(c.point(.5), (45, 40)), 1e-9)
        self.assertLess(math.dist(c.point(0), (0, 0)), 1e-9)
        self.assertEqual(M.get(sk, e)["poles"], WAVE["poles"])                            # el de entrada no cambia

    def test_drag_the_end_of_an_arc_keeps_it_an_arc(self):
        sk, arc = hook()
        new = W.drag(sk, ("p", M.get(sk, arc)["e"]), (40, 20))
        self.assertLess(M.arc_error(new, M.get(new, arc)), 1e-9)
        self.assertAlmostEqual(abs(W._angle(new, M.get(new, arc))), math.pi)

    def test_open_an_arc_and_join_a_gap(self):
        sk, arc = hook()
        new = W.open_arc(sk, arc, 7)
        self.assertAlmostEqual(M.radius(new, M.get(new, arc)), 7)
        self.assertLess(M.arc_error(new, M.get(new, arc)), 1e-9)
        self.assertAlmostEqual(max(e["p"][1] for e in new["entities"] if e["type"] == "point"), 14)      # la recta de vuelta se aparta entera
        sk = M.new_sketch()
        for a, b in (((0, 0), (0, 50)), ((.3, 50), (40, 50))):
            M.add_line(sk, M.add_point(sk, *a), M.add_point(sk, *b))
        self.assertAlmostEqual(W.gap(sk)["mm"], .3)
        new = W.join(sk)
        self.assertIsNone(W.gap(new))
        self.assertEqual((M.problems(new), len(W.handles(new))), ([], 3))

    def test_what_is_tapped(self):
        m = SW.fresh()
        with self.assertRaises(ValueError):
            SW.tap(m, None)
        m = SW.tap(m, {"kind": "path", "sketch": "b"})                                    # al revés también vale
        self.assertEqual(m["ask"], "shape")
        with self.assertRaises(ValueError):
            SW.tap(m, {"kind": "shape", "sketch": "b", "pick": None})
        m = SW.tap(m, {"kind": "shape", "sketch": "a", "pick": None})
        self.assertEqual((m["ask"], SW.full(m)), ("", True))
        m = SW.tap({**m, "ask": "path"}, {"kind": "edge", "ref": {"e": 1}})
        m = SW.tap(m, {"kind": "edge", "ref": {"e": 2}})
        self.assertEqual(len(m["path"]["edges"]), 2)
        self.assertEqual(len(SW.tap(m, {"kind": "edge", "ref": {"e": 1}})["path"]["edges"]), 1)


@unittest.skipUnless(P.HAS, P.WHY)
class Barrido(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:                       # solo la ventana: sus pruebas ya corren en su archivo
        locals()[_n] = None

    def ready(self, bad=False):
        for _k in range(80):
            V.wait(50)
            if not self.w.busy and self.w.trial and self.w.trial["asked"] == self.w.swp:
                break
        self.idle()
        self.assertEqual(bool(self.w.sweep_bad()), bad, self.w.sweep_bad())
        self.assertEqual(self.w.ui.sweep_go.isEnabled(), not bad)

    def notes(self):
        return [n[1] for n in self.w.sweep_notes(self.w.swp_scene, self.w.sweep_bad())]

    def test_a_handle_from_two_sketches(self):
        """Un bloque con su asa: ya sabe cuál es cada croquis; se cambia, se mueve un punto, se hace, se deshace y se vuelve a abrir."""
        w = self.w
        w.change("Bloque", lambda p: box(p, 0, -20, 40, 40, 60), True)
        self.idle()

        def two(p):
            circle(p, 4, 0, x=120)
            path(p, (35, 10), (70, 10), (70, 50), (35, 50))
        w.change("Croquis", two)
        self.idle()
        was = self.vol
        w.set_tool("sweep")
        self.ready()
        self.assertEqual((w.swp["op"], w.swp["bend"], w.ui.r_title.text()), ("add", 5.5, "Barrido"))
        self.assertEqual(self.notes(), ["Llega bien a la pieza"])
        self.assertIn("Esquinas:sharp", w.ui.card)
        w.ui.card["Esquinas:sharp"].click()
        self.ready()
        # un punto blanco, arrastrado en el lienzo
        k = next(d for d in w.swp_scene.dots if abs(d[1][0] - 70) < 1e-6 and d[1][1] == 50)
        lay = w.v.stamp
        lay.held = k
        lay.now = ((80.0, 50.0), None, [])
        lay.release()
        self.ready()
        self.assertTrue(any(abs(d[1][0] - 80) < 1e-6 for d in w.swp_scene.dots))
        w.ui.card["Al final:thin"].click()
        self.ready()
        self.assertEqual(w.swp["end"], .5)
        w.ui.card["Al final:same"].click()
        self.ready()
        w.ui.sweep_go.click()
        self.idle()
        self.assertEqual((w.tool, w.s.failed, w.feature()["type"], w.op_name(w.sel)), ("select", [], "sweep", "Barrido 1"))
        self.assertGreater(self.vol, was + 1000)
        self.assertFalse(any(s["free"] for s in w._sketches().values()))                  # la forma y el recorrido ya se han usado
        fid = w.sel
        w.ui.card["Con la pieza:new"].click()
        self.idle()
        self.assertEqual(len(w.s.shown["bodies"]), 2)
        w.undo()
        self.idle()
        w.redo_sweep(fid)
        self.idle()
        self.assertEqual((w.swp["edit"], w.swp["ask"]), (fid, "shape"))
        w.set_tool("select")
        w.undo()
        self.idle()
        self.assertAlmostEqual(self.vol, was)

    def test_it_crosses_and_one_click_opens_it(self):
        w = self.w

        def go(p):
            circle(p, 6.5, 0, x=120)
            D.add(p, "sketch", plane="XZ", sketch=hook(3.2)[0])
        w.change("Croquis", go, True)
        self.idle()
        w.set_tool("sweep")
        self.ready(True)
        self.assertEqual((w.swp["op"], self.notes()), ("new", ["Se cruza en una curva"]))
        self.assertIn("ghost-sweep-" + SW.T.DANGER, [n["id"] for n in w.v.sc["nodes"]])
        self.assertIn("Tubo de Ø 6", w.ui.card)
        w.ui.card["Ver dónde"].click()
        w.ui.card["Abrir la curva a 7 mm"].click()
        self.ready()
        self.assertEqual(self.notes(), [])
        w.undo()
        self.ready(True)
        w.ui.card["Tubo de Ø 6"].click()
        self.ready()
        w.ui.sweep_go.click()
        self.idle()
        self.assertEqual(w.s.failed, [])

    def test_a_gap_is_joined(self):
        w = self.w

        def go(p):
            circle(p, 3, 0, x=120)
            sk = M.new_sketch()
            for a, b in (((0, 0), (0, 50)), ((.3, 50), (40, 50))):
                M.add_line(sk, M.add_point(sk, *a), M.add_point(sk, *b))
            D.add(p, "sketch", plane="XZ", sketch=sk)
        w.change("Croquis", go, True)
        self.idle()
        w.set_tool("sweep")
        self.ready(True)
        self.assertEqual(self.notes(), ["El recorrido está abierto"])
        w.ui.card["Juntarlas"].click()
        self.ready()

    def test_along_an_edge_and_by_hand(self):
        """Tocando en el lienzo: la forma por dentro y una arista de la pieza; corta."""
        w = self.w
        w.change("Bloque", lambda p: box(p, 0, 0, 60, 40, 20), True)
        self.idle()
        for r, y in ((3, -30), (5, -60)):
            w.change("Forma", lambda p, r=r, y=y: circle(p, r, 0, x=30, y=y) and None, True)
            self.idle()
        self.idle()
        w.set_tool("sweep")
        self.idle()
        self.assertEqual(w.swp["ask"], "shape")                                           # hay dos: no se elige sola
        self.click((30, -30, 0))
        self.idle()
        self.assertEqual(w.swp["ask"], "path", self.said)
        k = next(i for i, e in enumerate(w.v.shown.edges) if [round(x) for x in e["mid"]] == [30, 0, 20])
        w._did("way", w.v.stamp._edge(k))
        self.ready()
        self.assertNotIn("Esquinas:sharp", w.ui.card)
        was = self.vol
        w.ui.card["Con la pieza:cut"].click()
        self.ready()
        w.ui.card["Girar"].setText("90°")
        w.ui.card["Girar"].setModified(True)
        w.ui.card["Girar"].editingFinished.emit()
        self.ready()
        self.assertEqual(w.swp["twist"], 90)
        w.apply()
        self.idle()
        self.assertEqual(w.s.failed, [])
        self.assertLess(self.vol, was - 100)
        w.set_tool("sweep")
        w._did("way", None)
        self.assertIn("Toca un", self.said[-1])


if __name__ == "__main__":
    unittest.main()
