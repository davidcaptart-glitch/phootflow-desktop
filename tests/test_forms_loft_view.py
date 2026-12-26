"""La transición entre formas en la ventana de FORMS: el orden, suave o recta, los puntos blancos y sus arreglos de un clic."""
import math
import unittest

import numpy as np

import forms_loft_card as LO
from forms import doc as D
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_combine import box
from tests.test_forms_loft import circle, dot, rect


class Tarjeta(unittest.TestCase):
    def test_order_turns_and_what_is_saved(self):
        m = {**LO.fresh("new"), "sections": [{"sketch": "a", "pick": None}, {"sketch": "b", "pick": None, "turn": 40.0}, {"sketch": "c", "pick": ["e1"], "turn": 0.0}]}
        self.assertTrue(LO.twisted(m))
        self.assertFalse(LO.twisted(LO.straight(m)))
        self.assertEqual([x["sketch"] for x in LO.moved(m, [2, 0, 1])["sections"]], ["c", "a", "b"])
        self.assertEqual(LO.data(m)["sections"], [{"sketch": "a"}, {"sketch": "b", "turn": 40.0}, {"sketch": "c", "pick": ["e1"]}])
        self.assertFalse(LO.without(m, 1)["ask"])
        self.assertTrue(LO.without(LO.without(m, 1), 0)["ask"])                            # con una sola hay que tocar otra

    def test_turning_goes_the_way_the_piece_goes(self):
        ring = np.array([(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0), (0, 0, 0)], float)
        r = LO.Rim(ring, 1)
        self.assertLess(math.dist(r.shifted((0, 0, 0), 90), (10, 0, 0)), 1e-9)
        self.assertLess(math.dist(LO.Rim(ring, -1).shifted((0, 0, 0), 90), (0, 10, 0)), 1e-9)
        self.assertAlmostEqual(r.degrees((0, 0, 0), (0, 10, 0)), -90)
        self.assertEqual(len(r.corners()), 4)


@unittest.skipUnless(P.HAS, P.WHY)
class Transicion(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:                       # solo la ventana: sus pruebas ya corren en su archivo
        locals()[_n] = None

    def ready(self, bad=False):
        for _k in range(80):
            V.wait(50)
            if not self.w.busy and self.w.trial and self.w.trial["asked"] == self.w.lft:
                break
        self.idle()
        self.assertEqual(bool(self.w.loft_bad()), bad, self.w.loft_bad())
        self.assertEqual(self.w.ui.loft_go.isEnabled(), not bad)

    def said_rows(self):
        return [(r["say"], r["where"]) for r in self.w.lft_scene.rows]

    def test_a_vase(self):
        """Tres croquis a su altura: ya van puestos y en orden; se tuerce, se endereza, se hace, se cambia en el árbol y se deshace."""
        w = self.w
        w.change("Croquis", lambda p: (circle(p, 29, 92), rect(p, 66, 66, 0), circle(p, 17, 48)) and None, True)
        self.idle()
        w.set_tool("loft")
        self.ready()
        self.assertEqual(self.said_rows(), [("Cuadrado 66", "abajo"), ("Círculo Ø 34", "a 48 mm"), ("Círculo Ø 58", "a 92 mm")])
        self.assertEqual((w.ui.r_title.text(), w.lft["op"], len(w.lft_scene.dots)), ("Transición entre formas", "new", 3))
        self.assertNotIn("Enderezar solo", w.ui.card)
        # un punto blanco, girado: el motor lo pone donde se ha soltado
        lay = w.v.stamp
        rim = lay.sc.rim(2)
        lay.held = lay.sc.dots[2]
        lay.now = lay.turned(2, rim.at(rim.near(lay.held[2]) + rim.far[-1] * .13), 0.0)
        at = lay.now[1]
        lay.release()
        self.ready()
        self.assertLess(math.dist(w.lft_scene.dots[2][2], at), .1)
        w.ui.card["Enderezar solo"].click()
        self.ready()
        self.assertFalse(LO.twisted(w.lft))
        w.ui.card["Paso:straight"].click()
        self.ready()
        w.ui.loft_go.click()
        self.idle()
        self.assertEqual((w.tool, w.s.failed, w.feature()["type"], w.feature()["ruled"]), ("select", [], "loft", True))
        self.assertFalse(any(s["free"] for s in w._sketches().values()))
        straight, fid = self.vol, w.sel
        w.ui.card["Paso:smooth"].click()
        self.idle()
        self.assertNotAlmostEqual(self.vol, straight, 0)
        w.undo()
        self.idle()
        self.assertAlmostEqual(self.vol, straight)
        w.redo_loft(fid)
        self.ready()
        self.assertEqual((w.lft["edit"], len(w.lft_scene.dots)), (fid, 3))
        w.set_tool("select")
        self.assertAlmostEqual(self.vol, straight)

    def test_out_of_order(self):
        w = self.w
        w.change("Croquis", lambda p: (rect(p, 40, 40, 0), circle(p, 10, 30), circle(p, 20, 60)) and None, True)
        self.idle()
        w.set_tool("loft")
        self.ready()
        w.ui.card["Formas"].ordered.emit([0, 2, 1])
        self.ready(True)
        w.ui.card["Ponerlas en orden"].click()
        self.ready()
        w.ui.card["Formas"].dropped.emit(1)
        self.ready()
        self.assertEqual(self.said_rows(), [("Cuadrado 40", "abajo"), ("Círculo Ø 40", "a 60 mm")])
        # la que falta, tocada en el lienzo, entra en su sitio
        w.use_loft({**w.lft, "ask": True})
        self.ready()
        mid = next(k for k, s in w._sketches().items() if k not in [x["sketch"] for x in w.lft["sections"]])
        w._did("way", {"kind": "shape", "sketch": mid, "pick": None})
        self.ready()
        self.assertEqual([r[1] for r in self.said_rows()], ["abajo", "a 30 mm", "a 60 mm"])
        w._did("way", None)
        self.assertIn("Añadir otra forma", self.said[-1])

    def test_on_a_piece_up_to_a_point(self):
        """Tocando en el lienzo: un cuadrado y una punta, que se suma al bloque."""
        w = self.w
        w.change("Bloque", lambda p: box(p, 0, 0, 40, 40, 20), True)
        self.idle()
        was = self.vol
        w.change("Forma", lambda p: (rect(p, 20, 20, 20, 20, 20), dot(p, 60)) and None, True)
        self.idle()
        a, b = list(w._sketches())[-2:]
        w.set_tool("loft")
        self.idle()
        self.assertEqual((w.lft["sections"], w.lft["ask"]), ([], True))
        self.click((20, 20, 20))
        self.idle()
        self.assertEqual([x["sketch"] for x in w.lft["sections"]], [a], self.said)
        with self.assertRaises(ValueError):
            w.tap_loft({"kind": "shape", "sketch": a, "pick": None})
        w._did("way", {"kind": "shape", "sketch": b, "pick": None})
        self.ready()
        self.assertEqual((self.said_rows()[1][0], w.lft["op"], len(w.lft_scene.dots)), ("Un punto", "add", 1))
        w.apply()
        self.idle()
        self.assertEqual(w.s.failed, [])
        self.assertGreater(self.vol, was + 1000)
        self.assertEqual(len(D.alive(w.part)), 1)


if __name__ == "__main__":
    unittest.main()
