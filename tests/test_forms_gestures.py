"""FORMS: dibujar en una cara, empujar, tirar y escribir la medida (§9.1). La ventana, en `test_forms_view`."""
import copy
import math
import unittest

from forms import doc as D
from forms import engine as E
from forms import gestures as G
from forms import session as SS
from tests import forms_parts as P

MESH = {"deflection": 0.05, "angle": 10.0}


@unittest.skipUnless(P.HAS, P.WHY)
class Gestos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        self.s = SS.Session(self.e, D.new_form("Placa", P.plate()[0]), MESH)
        self.s.rebuild()

    def face(self, *names):
        return P.face(self.s.shown, *names)

    def do(self, fn):
        r = self.s.change("x", fn)
        self.assertEqual(r["failed"], [], r["failed"])
        self.assertTrue(r["body"]["valid"])
        return r["body"]["volume"]

    def test_an_edge_of_another_piece_seen_flat(self):
        import numpy as np
        fr = G.WORLD["XY"]
        m = np.eye(4)
        m[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]                                    # un cuarto de vuelta y a 100 mm por encima
        m[:3, 3] = 10, 20, 100
        ln = {"kind": "line", "ends": [[0, 0, 0], [30, 0, 5]], "mid": [15, 0, 2.5]}
        self.assertEqual(G.flat_edge(fr, ln, m), {"line": ((10, 20), (10, 50))})
        full = {"kind": "circle", "ends": [[5, 0, 0], [5, 0, 0]], "mid": [-5, 0, 0], "center": [0, 0, 0], "radius": 5,
                "path": [[5, 0, 0], [0, 5, 0], [-5, 0, 0], [0, -5, 0], [5, 0, 0]]}
        self.assertEqual(G.flat_edge(fr, full, m), {"circle": ((10, 20), 5)})
        half = {**full, "ends": [[5, 0, 0], [-5, 0, 0]], "mid": [0, 5, 0], "path": full["path"][:3]}
        self.assertEqual(G.flat_edge(fr, half, m), {"arc": ((10, 25), (10, 15), (5, 20), (10, 20))})
        with self.assertRaisesRegex(G.GestureError, "de punta"):
            G.flat_edge(fr, {"kind": "line", "ends": [[0, 0, 0], [0, 0, 9]], "mid": [0, 0, 4]}, m)
        m[:3, :3] = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
        with self.assertRaisesRegex(G.GestureError, "de frente"):
            G.flat_edge(fr, full, m)
        doc = D.new_part()
        f = D.get(doc, G.project_edge(doc, "XY", {"arc": ((5, 0), (-5, 0), (0, 5), (0, 0))}, "Tubo"))
        self.assertTrue(all(e.get("construction") for e in f["sketch"]["entities"]))
        self.assertEqual((f["name"], f["taken"], next(e for e in f["sketch"]["entities"] if e["type"] == "arc")["ccw"]), ("Arista proyectada 1", "Tubo", True))

    def test_pulling_the_cap_changes_the_distance(self):
        n = len(self.s.part["features"])
        v = self.do(lambda d: G.push(d, self.face("f2/end"), 3.25))
        self.assertAlmostEqual(v, 60 * 40 * 11.25, delta=1e-6)
        self.assertEqual((len(self.s.part["features"]), self.s.part["params"]["grueso"]), (n, {"value": 11.25}))
        with self.assertRaisesRegex(G.GestureError, "Como mucho 11.25 mm"):
            G.push(copy.deepcopy(self.s.part), self.face("f2/end"), -12)
        D.get(self.s.part, "f2")["distance"] = "grueso / 2"            # una cuenta: se le suma, y sigue siendo una cuenta
        self.s.rebuild()
        self.assertAlmostEqual(self.do(lambda d: G.push(d, self.face("f2/end"), -1)), 60 * 40 * 4.625, delta=1e-6)

    def test_pushing_a_side_is_an_operation_that_follows(self):
        side = lambda: self.face("f2/side/e6")  # noqa: E731
        v = self.do(lambda d: G.push(d, side(), 5))
        self.assertAlmostEqual(v, 65 * 40 * 8, delta=1e-6)
        f = self.s.part["features"][-1]
        self.assertEqual((f["type"], f["distance"]), ("push", 5.0))
        v = self.do(lambda d: G.push(d, side(), 2.5))                 # otra vez: suma al mismo empujón
        self.assertEqual((len(self.s.part["features"]), self.s.part["features"][-1]["distance"]), (3, 7.5))
        self.assertAlmostEqual(self.do(lambda d: D.set_param(d, "ancho", 80)), 87.5 * 40 * 8, delta=1e-6)
        self.do(lambda d: G.push(d, side(), -7.5))                    # de vuelta a cero: se quita
        self.assertEqual(len(self.s.part["features"]), 2)
        self.assertAlmostEqual(self.do(lambda d: G.push(d, side(), -10)), 70 * 40 * 8, delta=1e-6)

    def test_draw_on_a_face_and_push_it(self):
        top = self.face("f2/end")
        self.do(lambda d: G.pull(d, G.draw_rect(d, top, (10, 10), (30, 25)), -3))
        v = self.s.result["body"]["volume"]
        self.assertAlmostEqual(v, 60 * 40 * 8 - 20 * 15 * 3, delta=1e-6)
        v = self.do(lambda d: G.push(d, self.face("f4/end"), -2))     # el fondo del corte: más hondo
        self.assertEqual(D.get(self.s.part, "f4")["distance"], -5)
        self.assertAlmostEqual(v, 60 * 40 * 8 - 20 * 15 * 5, delta=1e-6)
        v = self.do(lambda d: G.pull(d, G.draw_circle(d, self.face("f2/end"), (45, 20), 6), 4))
        self.assertAlmostEqual(v, 60 * 40 * 8 - 1500 + math.pi * 36 * 4, delta=1e-6)
        cyl = next(f for f in self.s.shown["topology"]["faces"] if f["kind"] == "cylinder")
        with self.assertRaisesRegex(G.GestureError, "curva"):
            G.push(copy.deepcopy(self.s.part), cyl, 1)
        rim = P.edge(self.s.shown, (39, 20, 12), "circle")
        self.do(lambda d: G.round_edges(d, [rim], 1))
        self.assertEqual([f["type"] for f in self.s.part["features"]][-2:], ["extrude", "fillet"])
        for _ in range(4):
            self.s.undo()
        self.assertAlmostEqual(self.s.shown["body"]["volume"], 60 * 40 * 8, delta=1e-6)

    def test_the_preview_is_the_real_thing(self):
        """El prisma que se enseña al arrastrar tiene el volumen de lo que se añadirá."""
        from forms import export as X
        self.do(lambda d: G.pull(d, G.draw_circle(d, self.face("f2/end"), (30, 20), 6), -8.0001))   # con agujero
        sh = G.Shown(self.s.shown)
        i = next(k for k, f in enumerate(sh.faces) if f["names"] == ["f2/end"])
        pos, tri = sh.prism(i)
        m = G.stretch(sh.faces[i]["frame"], 2.5)
        c = X.check(*X.weld(pos @ m[:3, :3].T + m[:3, 3], tri))
        self.assertTrue(c["closed"])
        self.assertLess(abs(c["volume"] / (sh.faces[i]["area"] * 2.5) - 1), 1e-3)


if __name__ == "__main__":
    unittest.main()
