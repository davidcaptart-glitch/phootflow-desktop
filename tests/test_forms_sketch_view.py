"""El croquis abierto en su sitio, con la ventana real: abrir, elegir, acotar, dibujar dentro, terminar y cancelar (`forms_sketch_card`)."""
import unittest
from unittest import mock

import numpy as np

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest

from forms import doc as D
from forms import gestures as G
from sketch2d import model as M
from tests.test_forms_view import Ventana as Base
from tests.test_forms_view import wait


class Croquis(Base):
    def setUp(self):
        super().setUp()
        self.plate()

    @property
    def sk(self):
        return D.get(self.w.part, self.fid)["sketch"]

    @property
    def fid(self):
        return next(f["id"] for f in self.w.part["features"] if f["type"] == "sketch")

    def lines(self):
        return [e["id"] for e in self.sk["entities"] if e["type"] == "line"]

    def open(self):
        self.assertTrue(self.w.open_sketch(self.fid))
        self.idle()

    def key(self, k, mod=Qt.NoModifier):
        QTest.keyClick(self.v, k, mod)

    def test_double_click_opens_it_and_esc_closes_it(self):
        n = len(self.w.s._undo)
        QTest.mouseDClick(self.v, Qt.LeftButton, Qt.NoModifier, self.at((30, 20, 8)))
        self.idle()
        self.assertEqual(self.w.skt["fid"], self.fid)
        self.assertEqual(self.v.open.rep.dof, 0)
        self.assertTrue(self.w.ui.sk_head.isVisible())
        self.assertTrue(self.v.dimmed)
        self.key(Qt.Key_Escape)
        self.idle()
        self.assertIsNone(self.w.skt)
        self.assertIsNone(self.v.open)
        self.assertFalse(self.w.ui.sk_head.isVisible())
        self.assertFalse(self.v.dimmed)
        self.assertEqual(len(self.w.s._undo), n)                # abrir y cerrar no es un cambio

    def test_another_piece_closes_the_open_sketch(self):
        self.open()
        self.w.new_doc()                                        # «Nueva» o «Abrir» con el croquis a medias: antes quedaba abierto el de la otra pieza
        self.idle()
        self.assertIsNone(self.w.skt)
        self.assertIsNone(self.v.open)
        self.assertFalse(self.w.ui.sk_head.isVisible())
        self.assertFalse(self.w.part["features"])

    def test_a_measure_is_one_step_and_the_piece_follows(self):
        self.open()
        n = len(self.w.s._undo)
        self.click((60, 20, 0))                                 # escribir es lo mismo que tirar de ella: cambia el ancho
        self.assertEqual(len(self.v.open.on), 1)
        self.type("75")
        self.idle()
        self.assertEqual(len(self.w.s._undo), n + 1)
        self.assertAlmostEqual(self.vol, 75 * 40 * 8, delta=1e-3)
        self.w.undo()
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)
        self.assertIsNotNone(self.w.skt)                        # deshacer no lo cierra
        self.w.redo()
        self.idle()
        self.w.cancel_sketch()
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)
        self.assertIsNone(self.w.skt)
        self.w.redo()                                           # y lo cancelado se recupera
        self.idle()
        self.assertAlmostEqual(self.vol, 75 * 40 * 8, delta=1e-3)

    def test_without_a_measure_it_is_yellow_until_it_has_one(self):
        self.open()
        top = self.lines()[2]
        d = next(d["id"] for d in self.sk["dims"] if d["of"] != [self.lines()[0]])
        self.w.sketch_pick([d])
        self.key(Qt.Key_Delete)
        self.idle()
        self.assertEqual((self.v.open.rep.dof, len(self.sk["dims"])), (1, 1))
        self.assertIn(top, self.v.open.free)
        self.w.sketch_pick([self.lines()[1]])
        self.w.set_tool("dim")                                  # D
        self.idle()
        self.assertEqual((self.v.open.rep.dof, len(self.sk["dims"])), (0, 2))
        self.assertEqual(self.v.open.on, [self.sk["dims"][-1]["id"]])

    def test_drawing_goes_inside(self):
        self.open()
        n = len(self.w.part["features"])
        self.w.set_tool("circle")
        self.assertIsNotNone(self.w.skt)
        self.click((20, 20, 0))
        QTest.mouseMove(self.v, self.at((26, 20, 0)))
        self.type("10")
        self.idle()
        self.assertEqual(len(self.w.part["features"]), n)
        self.assertEqual(sum(e["type"] == "circle" for e in self.sk["entities"]), 1)
        self.w.set_tool("select")
        self.w.finish_sketch()
        self.idle()
        self.assertEqual(self.w.s.failed, [])

    def test_constraints_say_why_not_and_other_tools_close_it(self):
        self.open()
        self.w.sketch_pick([self.lines()[0]])
        n = len(self.w.s._undo)
        self.w.sketch_constrain("vertical")
        self.assertEqual(len(self.w.s._undo), n)
        self.assertTrue(self.said[-1])
        corner = M.get(self.sk, self.lines()[1])["b"]
        self.w.sketch_round(corner)
        self.idle()
        self.assertEqual(sum(e["type"] == "arc" for e in self.sk["entities"]), 1)
        self.assertLess(self.vol, 60 * 40 * 8)
        self.assertEqual(self.w.s.failed, [])
        self.w.set_tool("fillet")
        self.assertIsNone(self.w.skt)

    def cam(self):
        return self.v.layout3d.cams[self.v.layout3d.active]

    def test_a_new_sketch_looks_straight_and_comes_back(self):
        """D-514: se elige la cara, se ve de frente y sin perspectiva, y al salir la vista es la de antes."""
        w = self.w
        w.ui.look("persp")
        w.ui.fit()
        self.idle()
        was = self.cam().state()
        w.begin_sketch()
        self.assertEqual((w.tool, w.skt), ("sketch", None))
        self.click((60, 20, 4))
        self.idle()
        self.assertEqual((w.tool, self.cam().ortho, bool(w.skt)), ("select", True, True))
        up = self.cam().axes()
        self.assertTrue(np.allclose(up, [[0, 0, -1], [0, 1, 0], [1, 0, 0]], atol=1e-6), up)      # el lado, con lo de arriba arriba (la escena tiene Y arriba)
        w.set_tool("circle")
        w._did("circle", {"where": self.v.open.where, "c": (0, 0), "r": 2})
        self.idle()
        front = self.cam().state()
        self.cam().spin(20, 30)
        self.cam().view, self.cam().ortho = "persp", False       # girada con el ratón
        self.assertTrue(w.sketch_front())
        self.assertTrue(np.allclose(self.cam().axes(), up, atol=1e-6))
        self.assertEqual(self.cam().state()["view"], front["view"])
        w.finish_sketch()
        self.idle()
        self.assertEqual((self.cam().state(), self.types, w.sketch_front()), (was, ["sketch", "extrude", "sketch"], False))
        w.open_sketch(w.part["features"][0]["id"])                # y al reabrir uno, igual
        self.idle()
        self.assertTrue(self.cam().ortho)
        w.cancel_sketch()
        self.idle()
        self.assertEqual(self.cam().state(), was)

    def test_where_a_sketch_can_go(self):
        w, n = self.w, len(self.types)
        w.set_tool("rect")                                       # una tecla de dibujo: primero dónde, y luego esa herramienta
        self.assertEqual((w.tool, w.skn["draw"]), ("sketch", "rect"))
        w.enter_sketch("XZ")
        self.idle()
        self.assertEqual((w.tool, w.part["features"][-1]["plane"]), ("rect", "XZ"))
        w.finish_sketch()                                        # vacío: no se queda
        self.idle()
        self.assertEqual((len(self.types), w.skt), (n, None))
        w.begin_sketch()
        w.sketch_off(25)
        w.enter_sketch("XY")
        self.idle()
        self.assertEqual((self.types[-2:], self.v.open.frame["o"]), (["helper", "sketch"], [0, 0, 25]))
        w.cancel_sketch()
        self.idle()
        self.assertEqual(len(self.types), n)
        w.select("")
        self.click((10, 8, 8))
        w.begin_sketch()                                         # con una cara ya elegida, directamente en ella
        self.idle()
        self.assertTrue(w.skt)
        w.cancel_sketch()
        self.idle()

    def test_not_on_a_curved_face(self):
        self.w.change("Un tubo", lambda p: (p["features"].clear(), D.add(p, "extrude", sketch=G.draw_circle(p, "XY", (0, 0), 20), op="new", distance=40)) and None)
        self.idle()
        self.w.ui.look("front")
        self.w.ui.fit()
        self.w.begin_sketch()
        self.click((0, -20, 20))
        self.assertIn("esta es curva", self.said[-1])
        self.assertEqual((self.w.tool, self.w.skt), ("sketch", None))

    def test_drawing_with_nothing_open_leaves_it_open(self):
        self.begin("rect", (15, 10, 8))
        self.click((15, 10, 8))
        QTest.mouseMove(self.v, self.at((25, 18, 8)))
        self.type("20x10")
        self.idle()
        self.assertEqual((self.w.skt["fid"], self.v.open.rep.dof), (self.w.part["features"][-1]["id"], 0))
        self.w.cancel_sketch()                                  # es nuevo: cancelar lo quita entero, y rehacer lo recupera
        self.idle()
        self.assertEqual(self.types, ["sketch", "extrude"])
        self.w.redo()
        self.w.redo()
        self.idle()
        self.assertEqual(self.types, ["sketch", "extrude", "sketch"])


    # --- tirar
    def drag(self, a, b, keys="", mod=Qt.NoModifier, drop=True):
        p, q = self.at(a), self.at(b)
        QTest.mouseMove(self.v, p)
        QTest.mousePress(self.v, Qt.LeftButton, Qt.NoModifier, p)
        for k in (0.3, 0.7, 1.0):
            self.move(p + (q - p) * k, mod)
        if keys:
            QTest.keyClicks(self.v, keys)
        if drop:
            QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, q)

    def move(self, at, mod=Qt.NoModifier):
        at = QPointF(at)
        self.v.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, at, self.v.mapToGlobal(at), Qt.NoButton, Qt.LeftButton, mod))

    def dims(self):
        return [d["value"] for d in self.sk["dims"]]

    def test_pull_a_line(self):
        self.open()
        n = len(self.w.s._undo)
        self.drag((60, 20, 0), (75.2, 20, 0), drop=False)
        got = self.v.open.held["got"]
        self.assertEqual((got.value, got.why), (75, ""))
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)       # aún no se ha rehecho nada
        self.assertTrue(wait(until=lambda: any(q["id"] == "ghost-typed" for q in self.v.sc["nodes"])))      # pero se ve cómo queda
        self.move(self.at((75.2, 20, 0)))                       # Qt repite por su cuenta el último sitio que le dio QTest
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, self.at((75, 20, 0)))
        self.idle()
        self.assertEqual(len(self.w.s._undo), n + 1)
        self.assertAlmostEqual(self.vol, 75 * 40 * 8, delta=1e-3)
        self.assertEqual(self.w.part["params"]["ancho"]["value"], 75)   # su medida era un parámetro: cambia él
        self.w.undo()
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)

    def test_while_pulling_the_piece_keeps_its_color_and_the_old_one_is_dashed(self):
        self.open()
        ids = lambda: [q["id"] for q in self.v.sc["nodes"]]      # noqa: E731
        before = ids()
        self.drag((60, 20, 0), (75.2, 20, 0), drop=False)
        self.assertTrue(wait(until=lambda: "ghost-typed" in ids()))
        self.move(self.at((75.2, 20, 0)))                       # el ratón de verdad también mueve lo que se está tirando
        self.assertTrue(self.v._aside and not {n["id"] for n in self.v._aside} & set(ids()))      # la nueva, en el sitio de la de antes
        node = next(q for q in self.v.sc["nodes"] if q["id"] == "ghost-typed")
        mat = self.v.sc["materials"][self.v.sc["meshes"][node["mesh"]]["prims"][0]["mat"]]
        first = self.v._aside[0]
        self.assertEqual(mat.get("alpha", "opaque"), "opaque")
        self.assertNotEqual(first["mesh"], node["mesh"])
        L = self.v.open
        moving = [d for d in L.sk["dims"] if L._moving(d)]
        self.assertEqual([L.dim_much(d) for d in moving], ["75"])      # su cota va en verde; la otra no
        e = self.w.ui.fields[f"dim:{moving[0]['id']}"]
        self.assertEqual((e.text(), e.said()), ("ancho", ("75 mm", "= ancho")))
        root = self.w.ui.tree.topLevelItem(0)
        self.assertEqual(root.child(0).child(0).text(1), "75 × 40")      # y su fila del árbol
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.idle()
        self.assertEqual((sorted(ids()), self.v._aside, e.said()[0]), (sorted(before), [], "60 mm"))

    def test_pulling_only_redraws_what_moves(self):
        self.open()
        self.drag((60, 20, 0), (75.2, 20, 0), drop=False)
        for k in (76.2, 77.2):                                  # la primera vez se pinta tal cual y la segunda se guarda
            self.move(self.at((k, 20, 0)))
            self.v.grab()
        L = self.v.open
        with mock.patch.object(L, "_still") as still, mock.patch.object(self.v.r, "draw"):
            for k in (78.2, 79.2):
                self.move(self.at((k, 20, 0)))
                self.v.grab()
        self.assertFalse(still.called)
        self.assertTrue(L.moved and len(L.moved) < len(L.sk["entities"] + L.sk["dims"]))
        QTest.keyClick(self.v, Qt.Key_Escape)

    def test_the_panel_says_how_much_and_where_from(self):
        self.w.select("f1")
        said = {k: e.said() for k, e in self.w.ui.fields.items() if k.startswith("dim:")}
        self.assertEqual(sorted(said.values()), [("40 mm", "= alto"), ("60 mm", "= ancho")])
        self.w.select("f2")
        e = self.w.ui.fields["distance"]
        self.assertEqual((e.text(), e.said()), ("grueso", ("8 mm", "= grueso")))
        e.setText("12,5")
        self.assertEqual(e.said(), ("12,5 mm", ""))
        e.setText("nada / 2")
        self.assertEqual(e.said(), ("", ""))                    # lo que no se puede calcular se lee como se escribió

    def test_pull_and_type_and_escape(self):
        self.open()
        n, was = len(self.w.s._undo), self.sk
        self.drag((60, 20, 0), (75, 20, 0), drop=False)
        self.key(Qt.Key_Escape)
        self.assertIsNone(self.v.open.held)
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, self.at((75, 20, 0)))
        self.idle()
        self.assertEqual((len(self.w.s._undo), self.sk), (n, was))
        self.assertIsNotNone(self.w.skt)
        self.drag((60, 20, 0), (70, 20, 0), keys="82,5")
        self.key(Qt.Key_Return)
        self.idle()
        self.assertEqual(len(self.w.s._undo), n + 1)
        self.assertAlmostEqual(self.vol, 82.5 * 40 * 8, delta=1e-3)

    def test_pull_a_corner_and_the_limit(self):
        self.open()
        self.drag((60, 40, 0), (66, 47, 0))
        self.idle()
        self.assertAlmostEqual(self.vol, 66 * 47 * 8, delta=1e-3)
        n = len(self.w.s._undo)
        self.drag((66, 20, 0), (20, 20, 0), drop=False)
        self.move(self.at((-15, 20, 0)))
        self.assertIn("sin largo", self.v.open.held["got"].why)
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, self.at((-15, 20, 0)))
        self.idle()
        self.assertEqual(len(self.w.s._undo), n + 1)
        self.assertAlmostEqual(self.vol, 1 * 47 * 8, delta=1e-3)       # lo último que cabía
        self.assertIn("sin largo", " ".join(self.said))

    def test_pull_a_circle_and_ctrl_takes_the_magnet_off(self):
        self.w.change("Círculo", lambda p: D.add(p, "extrude", sketch=G.draw_circle(p, "XY", (100, 20), 10), op="add", distance=8))
        self.idle()
        self.w.ui.fit()
        self.w.open_sketch(self.w.part["features"][2]["id"])
        self.idle()
        self.drag((100, 10, 0), (100, 6.3, 0), mod=Qt.ControlModifier)
        self.idle()
        d = self.w.part["features"][2]["sketch"]["dims"][0]["value"]
        self.assertAlmostEqual(d, 27.4, delta=0.8)
        self.assertNotEqual(d, round(d))

    def curves(self):
        """Tres piezas de 8 mm: una elipse, una curva libre cerrada con una línea y una placa con una esquina redondeada."""
        from sketch2d.spline import spline_through

        def add(p, name, fn):
            sk = M.new_sketch()
            fn(sk)
            f = D.add(p, "sketch", plane="XY", sketch=sk)
            D.add(p, "extrude", sketch=f, op="add", distance=8)
            return f

        def free(sk):
            s = spline_through([(0, 60), (15, 78), (35, 80), (50, 70), (60, 60)])
            M.add_line(sk, M.add_point(sk, 60, 60), M.add_point(sk, 0, 60))
            M.add_bspline(sk, s["poles"], s["degree"], s["knots"])
        ids = []
        self.w.change("Curvas", lambda p: ids.extend((add(p, "e", lambda sk: M.add_ellipse(sk, M.add_point(sk, 100, 20), (25, 0), 0.6)), add(p, "c", free))))
        self.idle()
        self.assertEqual(self.w.s.failed, [])
        self.w.ui.fit()
        return ids

    def test_pull_an_ellipse(self):
        e, _c = self.curves()
        self.w.open_sketch(e)
        self.idle()
        n = len(self.w.s._undo)
        self.drag((125, 20, 0), (135.1, 20, 0), drop=False)
        H = self.v.open.held
        self.assertEqual((H["got"].value, H["got"].why, self.v.open.lead_name()), (70, "", "Eje mayor"))
        self.move(self.at((135.1, 20, 0)))
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, self.at((135.1, 20, 0)))
        self.idle()
        self.assertEqual((len(self.w.s._undo), self.w.s.failed), (n + 1, []))
        q = next(x for x in D.get(self.w.part, e)["sketch"]["entities"] if x["type"] == "ellipse")
        self.assertEqual([round(q["major"][0], 6), round(q["major"][0] * q["ratio"], 6)], [35, 15])
        self.click((100, 35, 0))                                # el otro eje, escrito
        self.type("20")
        self.idle()
        q = next(x for x in D.get(self.w.part, e)["sketch"]["entities"] if x["type"] == "ellipse")
        self.assertAlmostEqual(q["major"][0] * q["ratio"], 10, 6)

    def test_pull_a_free_curve(self):
        import math
        _e, c = self.curves()
        self.w.open_sketch(c)
        self.idle()
        was = self.vol
        curve = lambda: next(x for x in D.get(self.w.part, c)["sketch"]["entities"] if x["type"] == "bspline")      # noqa: E731
        tips = (curve()["poles"][0], curve()["poles"][-1])
        self.drag((35, 80, 0), (38, 91, 0), drop=False)
        H = self.v.open.held
        self.assertLess(math.dist(H["drag"].grip.grip(self.v.open.sk), (38, 91)), 1e-6)
        self.v.grab()
        self.move(self.at((38, 91, 0)))
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, self.at((38, 91, 0)))
        self.idle()
        self.assertEqual(((curve()["poles"][0], curve()["poles"][-1]), self.w.s.failed), (tips, []))
        self.assertGreater(self.vol, was + 500)
        self.w.undo()
        self.idle()
        self.assertAlmostEqual(self.vol, was, delta=1e-3)

    def test_pull_a_rounded_corner(self):
        self.w.select("f1")
        sk = self.sk
        from forms import sketch_edit as SE
        p = next(e["id"] for e in sk["entities"] if e["type"] == "point" and e["p"] == [60.0, 40.0])
        self.w.change("Esquina", lambda q: SE.put(q, self.fid, SE.fillet(sk, p, 8, self.w._vals())[0]))
        self.idle()
        self.open()
        a = 0.5 ** 0.5
        self.drag((52 + 8 * a, 32 + 8 * a, 0), (52 + 4 * a, 32 + 4 * a, 0), drop=False)
        got = self.v.open.held["got"]
        self.assertEqual((got.pre, got.why), ("R ", ""))
        r = got.value
        self.assertGreater(r, 12)                               # hacia dentro: el arco va con el ratón
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, self.at((52 + 4 * a, 32 + 4 * a, 0)))
        self.idle()
        self.assertAlmostEqual(self.vol, 8 * (60 * 40 - (1 - 3.141592653589793 / 4) * r * r), delta=1e-2)

    def test_what_leans_on_it_is_told(self):
        """Un redondeo que ya no cabe no se rompe en silencio."""
        self.w.set_tool("fillet")
        self.w.change("Redondeo", lambda p: D.add(p, "fillet", radius=15, edges=[dict(e["ref"]) for e in self.v.shown.edges if abs(e["mid"][2] - 4) < .1]))
        self.idle()
        self.assertEqual(self.w.s.failed, [])
        self.w.set_tool("select")
        self.open()
        self.drag((60, 20, 0), (22, 20, 0))
        self.idle()
        self.assertTrue(self.w.s.failed)
        self.assertTrue(any("edondeo" in t for t in self.said))


for _n in [n for n in dir(Base) if n.startswith("test_")]:        # las de siempre ya se pasan en su archivo
    setattr(Croquis, _n, None)
del Base

if __name__ == "__main__":
    unittest.main()
