"""La ventana de FORMS de verdad: dibujar, empujar, escribir, árbol, repetir, fallos, importar y guardar. Y el dibujo
paso a paso (`forms.draft`), sin ventana."""
import copy
import math
import os
import shutil
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
import numpy as np
from PySide6.QtCore import QEventLoop, QPoint, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import forms_prefs as FPR
import theme as T
from forms import doc as D
from forms import draft as DR
from forms import engine as E
from forms import gestures as G
from forms import holes as H
from forms import store as ST
from tests import forms_parts as P
from tests.test_forms_combine import box, rod

APP = QApplication.instance() or QApplication([])
XY = G.frame_of("XY")


def wait(ms=30, until=None, most=15000):
    loop = QEventLoop()
    if until is None:
        QTimer.singleShot(ms, loop.quit)
        loop.exec()
        return True
    t = 0
    while not until() and t < most:
        wait(20)
        t += 20
    return until()


class Dibujo(unittest.TestCase):
    def test_rect_circle_and_typed(self):
        d = DR.Draft("rect", "XY")
        self.assertIsNone(d.click((0, 0)))
        d.hover((-5, 8))
        self.assertEqual(d.typed("60x40"), ("rect", {"a": (0, 0), "b": (-60, 40)}))      # hacia donde va el ratón
        d = DR.Draft("rect", "XY")
        d.click((0, 0))
        self.assertEqual(d.typed("10 × -4,5")[1]["b"], (10, -4.5))
        d = DR.Draft("circle", "XY")
        d.click((1, 2))
        for bad in ("0", "-3", "a", "3x4"):
            with self.assertRaises(ValueError):
                d.typed(bad)
        self.assertEqual(d.typed("7,5"), ("circle", {"c": (1, 2), "r": 3.75}))     # se escribe el diámetro
        d = DR.Draft("circle", "XY", by_radius=True)
        d.click((1, 2))
        self.assertEqual(d.typed("7,5"), ("circle", {"c": (1, 2), "r": 7.5}))

    def test_the_magnet_gives_round_measures(self):
        def got(tool, p, step, a=(1.3, 2), **k):
            d = DR.Draft(tool, "XY", **k)
            d.click(a)
            d.hover(d.round(DR.snap(p, XY, [], 0.01, None, step)).p)
            return d.measure()
        self.assertEqual(got("circle", (4.1, 4.3), 1), ("Diámetro", "Ø 7 mm"))
        self.assertEqual(got("circle", (4.1, 4.3), 5), ("Diámetro", "Ø 10 mm"))
        self.assertEqual(got("circle", (4.1, 4.3), 1, by_radius=True), ("Radio", "3 mm"))
        self.assertEqual(got("rect", (21.1, 14.4), 1), ("Ancho y alto", "20 × 12 mm"))
        self.assertEqual(got("line", (4.1, 4.3), 0.5), ("Largo", "3,5 mm"))
        d = DR.Draft("circle", "XY")
        d.click((0, 0))
        s = d.round(DR.snap((3, 4.01), XY, [("end", (3.0, 4.1))], 1, None, 1))
        self.assertEqual(s.p, (3.0, 4.1))                             # en un punto de la pieza manda el punto

    def test_lines_close_and_arcs(self):
        d = DR.Draft("line", "XY")
        for p in ((0, 0), (10, 0), (10, 10)):
            self.assertIsNone(d.click(p))
        kind, got = d.click((0, 0))
        self.assertEqual((kind, got["closed"], len(got["points"])), ("path", True, 3))
        d = DR.Draft("arc", "XY")
        d.click((-5, 0))
        d.click((5, 0))
        got = d.click((0, 5)) or d.finish()
        self.assertEqual(got[0], "path")
        arc = np.array(DR.arc_points((-5, 0), (5, 0), (0, 5)))
        self.assertTrue(np.allclose(np.hypot(*arc.T), 5))

    def test_snap(self):
        s = DR.snap((0.3, 0.2), XY, [("origin", (0.0, 0.0))], 1.0, None, 1.0)
        self.assertEqual(tuple(s.p), (0.0, 0.0))
        self.assertTrue(s.text)
        s = DR.snap((23.0, 5.2), XY, [], 1.0, (0.0, 5.0), 10.0)
        self.assertEqual((s.axis, s.p[1]), (0, 5.0))                  # a lo largo de X desde el último punto
        self.assertTrue(DR.inside([[(0, 0), (4, 0), (4, 4), (0, 4)], [(1, 1), (2, 1), (2, 2), (1, 2)]], (3, 3)))
        self.assertFalse(DR.inside([[(0, 0), (4, 0), (4, 4), (0, 4)], [(1, 1), (2, 1), (2, 2), (1, 2)]], (1.5, 1.5)))


class SinMotor(unittest.TestCase):
    def test_it_opens_and_says_so(self):
        from forms_view import FormsView

        class None_:
            packages, python, broken = "", None, ""
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        w = FormsView(cfg, None_())
        said = []
        w.ui.say = lambda t, *a: said.append(t)
        w.set_tool("rect")
        self.assertEqual(w.tool, "select")
        self.assertFalse(w.change("x", lambda p: None))
        self.assertEqual(len(said), 2)
        w.save_now()
        self.assertEqual(ST.listing(cfg), [])                         # mirar no guarda nada
        w.deleteLater()


@unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin OpenGL")
class Ventana(unittest.TestCase):
    def test_a_result_after_closing_is_dropped(self):
        w = self.w
        w.change("Bloque", lambda p: box(p, 0, 0, 60, 40, 20), True)
        w.shutdown()
        with mock.patch.object(w.v, "show_result") as shown:
            w._show()
        shown.assert_not_called()

    def test_a_document_with_operations_without_a_screen(self):
        """Tubo, partir, engranaje…: aún no tienen botón, pero un documento que los traiga se ve, se eligen y dicen su nombre."""
        w, ids = self.w, []

        def go(p):
            ids[:] = [D.add(p, "tube", op="new", diameter=10, bend=12, points=[[0, 0, 0], [40, 0, 0], [40, 40, 0]])]
            ids.append(D.add(p, "split", plane="YZ", offset=10, keep="both"))
            ids.append(D.add(p, "gear", op="new", gear="spur", module=1, teeth=20, width=5, center=[0, 80]))
        self.assertTrue(w.change("Nuevas", go, True))
        self.idle()
        self.assertEqual((w.s.failed, [w.op_name(i) for i in ids]), ([], ["Tubo 1", "Partir 1", "Engranaje recto 1"]))
        for i in ids:
            w.select(i)
            self.idle()
            self.assertEqual(w.sel, i)

    def test_the_options_go_to_their_own_row_when_they_do_not_fit(self):
        w, ui = self.w, self.w.ui
        w.change("Bloque", lambda p: box(p, 0, 0, 60, 40, 20), True)
        for wide, low in ((1340, True), (2200, False), (1340, True)):
            w.resize(wide, 820)
            w.set_tool("linear")
            w.set_opt("linear.dir2", "Y")
            self.idle()
            self.assertEqual((ui.ctx2.isVisible(), w.width()), (low, wide))
            self.assertGreaterEqual(ui.opt_area.viewport().width(), ui.opt_box.minimumSizeHint().width())
        w.set_tool("select")
        self.idle()
        self.assertFalse(ui.ctx2.isVisible())

    def test_union_on_an_empty_part_does_not_fail(self):
        w = self.w
        w.set_tool("union")
        w._show()
        self.idle()
        self.assertEqual(D.alive(w.part), [])

    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        from forms_view import FormsView
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.w = w = FormsView(self.cfg, self.e)
        w.setStyleSheet(T.QSS + w.styleSheet())
        self.said = []
        say = w.ui.say
        w.ui.say = lambda t, *a: (self.said.append(t), say(t))
        w._warn = w._info = self.said.append
        w._ask = lambda t: (self.said.append(t), True)[1]
        w.resize(1300, 820)
        w.show()
        wait(120)
        self.v = w.v
        if not self.v.r.ok:
            self.skipTest("sin OpenGL 3.3")

    def tearDown(self):
        self.idle()
        self.w.close()
        self.w.deleteLater()

    def idle(self):
        wait(20)
        self.assertTrue(wait(until=lambda: not self.w.busy))
        wait(30)

    def plate(self):
        self.w._set_doc(D.new_form("Placa", P.plate()[0]), False)
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-6)

    @property
    def vol(self):
        return self.w.s.shown["body"]["volume"]

    @property
    def types(self):
        return [f["type"] for f in self.w.part["features"]]

    def at(self, p, pane=None) -> QPoint:
        """Dónde cae un punto de la pieza en una de las vistas."""
        from render3d import gizmo as GZ
        pane = self.v.layout3d.active if pane is None else pane
        x, y, w, h = self.v.layout3d.rects(self.v.width(), self.v.height())[pane]
        q, _ = GZ.project(self.v.layout3d.cams[pane], w, h, G.ZUP[:3, :3] @ np.array(p, float))
        return QPoint(round(x + q[0, 0]), round(y + q[0, 1]))

    def click(self, p, pane=None):
        QTest.mouseMove(self.v, self.at(p, pane))
        QTest.mouseClick(self.v, Qt.LeftButton, Qt.NoModifier, self.at(p, pane))

    def type(self, text):
        QTest.keyClicks(self.v, text)
        QTest.keyClick(self.v, Qt.Key_Return)
        self.idle()

    def begin(self, tool, on="XY"):
        """Una herramienta de dibujo, ya dentro del croquis: en un plano, o en la cara que se toca."""
        self.w.set_tool(tool)
        if self.w.tool == "sketch":
            self.w.enter_sketch(on) if isinstance(on, str) else self.click(on)
            self.idle()
        self.assertEqual((self.w.tool, bool(self.w.skt)), (tool, True), self.said)

    def test_draw_push_and_type(self):
        w = self.w
        self.assertTrue(w.ui.empty.isVisible())
        self.begin("rect")
        self.assertFalse(w.ui.empty.isVisible())
        self.click((0, 0, 0))
        QTest.mouseMove(self.v, self.at((30, 20, 0)))
        self.type("60x40")
        self.assertEqual(self.types, ["sketch"])
        self.assertTrue(next(iter(self.v.sketches.values()))["free"])
        w.set_tool("push")
        self.click((30, 20, 0))
        self.assertIsNotNone(self.v._push)
        self.type("8")
        self.assertEqual(self.types, ["sketch", "extrude"])
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-6)
        w.ui.fit()
        w.set_tool("hole")
        w.set_opt("hole.d", "10")
        self.click((30, 20, 8))
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * 8 - math.pi * 25 * 8, delta=1e-3)
        w.set_tool("slot")
        w.set_opt("slot.depth", "2")
        w.set_opt("slot.w", "4")
        self.click((8, 10, 8))
        self.click((8, 30, 8))
        self.idle()
        self.assertEqual(self.types[-1], "slot")
        self.assertEqual(w.s.failed, [])
        n = len(self.types)
        w.undo()
        self.idle()
        self.assertLess(len(self.types), n)
        w.redo()
        self.idle()
        self.assertEqual(len(self.types), n)
        self.assertEqual(self.said[1:2], ["Empújalo (P) para darle volumen"])

    def test_drag_and_type_in_the_four_views(self):
        self.plate()
        self.w.ui.set_mode("quad")
        self.w.ui.fit()
        self.w.set_tool("push")
        wait(60)
        self.assertEqual(len(self.v.layout3d.rects(100, 100)), 4)
        main = self.v.layout3d.main
        a, b = self.at((30, 20, 8), main), self.at((30, 20, 13), main)
        QTest.mousePress(self.v, Qt.LeftButton, Qt.NoModifier, a)
        self.assertIsNotNone(self.v._push)
        QTest.mouseMove(self.v, (a + b) / 2)
        QTest.mouseMove(self.v, b)
        self.assertAlmostEqual(self.v._push.d, 5, delta=0.51)         # con el imán a la rejilla
        self.assertEqual(len(self.v.faces), 1)                        # la cara elegida es la misma en las cuatro
        d = self.v._push.d
        QTest.mouseRelease(self.v, Qt.LeftButton, Qt.NoModifier, b)
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * (8 + d), delta=1e-6)
        self.click((30, 0, 5), 0)                                     # en el alzado: un clic y la medida
        self.assertIsNotNone(self.v._push)
        self.type("-2,125")
        self.assertAlmostEqual(self.vol, 60 * 37.875 * (8 + d), delta=1e-6)
        self.click((30, 2.125, 5), 0)
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.assertIsNone(self.v._push)
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.assertEqual(self.w.tool, "select")

    def test_edges_patterns_and_the_tree(self):
        self.plate()
        w = self.w
        w.set_tool("fillet")
        k = next(i for i, e in enumerate(self.v.shown.edges) if np.allclose(e["mid"], (30, 0, 8)))
        self.assertEqual(self.v.edge_at(self.at((25, 0, 8)).x(), self.at((25, 0, 8)).y()), k)
        self.click((25, 0, 8))
        self.assertEqual(self.v.edges, [k])
        self.type("1,5")
        self.assertEqual((self.types[-1], w.feature()["radius"]), ("fillet", 1.5))
        w.set_value(w.sel, "radius", 2)
        self.idle()
        self.assertEqual(w.part["features"][-1]["radius"], 2)
        # un agujero y sus copias
        w.set_tool("hole")
        w.set_opt("hole.d", "4")
        self.click((10, 20, 8))
        self.idle()
        before = self.vol
        w.set_tool("linear")
        for key, v in (("linear.dir", "X"), ("linear.step", "ancho / 4"), ("linear.count", "3")):
            w.set_opt(key, v)
        w.apply()
        self.idle()
        self.assertEqual((self.types[-1], w.s.failed), ("linear", []))
        self.assertAlmostEqual(before - self.vol, 2 * math.pi * 4 * 8, delta=1e-3)
        # el árbol: una fila por operación, con su croquis dentro, y la propiedad se cambia escribiendo
        root = w.ui.tree.topLevelItem(0)
        rows = [root.child(k) for k in range(root.childCount())]
        self.assertEqual(sum(1 + r.childCount() for r in rows), len(self.types))
        self.assertEqual(sum(r.childCount() for r in rows), self.types.count("sketch"))
        self.assertEqual(root.child(root.childCount() - 1).text(1), "×3")
        e = w.ui.fields["count"]
        e.setText("2")
        e.editingFinished.emit()
        self.idle()
        self.assertAlmostEqual(before - self.vol, math.pi * 4 * 8, delta=1e-3)
        self.assertFalse(w.type_value(w.sel, "count", "nada / 2"))    # una cuenta que no vale no cambia nada
        self.assertIn("nada", self.said[-1])

    def test_the_hole_card(self):
        w = self.w
        self.begin("rect")
        self.click((0, 0, 0))
        self.type("60x40")
        w.set_tool("push")
        self.click((30, 20, 0))
        self.type("12")
        w.ui.fit()
        w.set_tool("hole")
        w.ui.card["Agujero:thread"].click()                      # la tarjeta es la del próximo agujero
        self.assertEqual((w.hole["thread"]["size"], w.opts["hole.d"], w.part["features"][-1]["type"]), ("M6", "5", "extrude"))
        self.click((15, 20, 12))
        self.idle()
        full = 60 * 40 * 12
        self.assertAlmostEqual(self.vol, full - math.pi * 6.25 * 12, delta=1e-3)
        fid = w.sel
        self.assertEqual((w.ui.note(w.feature()), w.s.shown["threads"][0]["through"]), ("M6", True))
        self.v.grab()                                            # la marca de rosca se pinta
        w.ui.card["Hecha:model"].click()                         # y ahora la del que se acaba de poner
        self.idle()
        self.assertEqual((w.s.failed, w.feature()["thread"]["make"]), ([], "model"))
        self.assertLess(self.vol, full - math.pi * 6.25 * 12)
        said = []
        w._info = said.append
        with tempfile.TemporaryDirectory() as d:
            w.export(os.path.join(d, "a.stl"))
            self.idle()
        self.assertIn("va en la geometría", said[0])
        w.undo()
        self.idle()
        self.assertEqual((w.sel, w.feature()["thread"]["make"]), (fid, "tap"))
        c = w.ui.card["Cabeza"]
        c.setCurrentIndex(c.findData("bore"))
        c.activated.emit(c.currentIndex())
        self.idle()
        self.assertEqual((w.s.failed, w.feature()["head"]["screw"]), ([], "M6"))
        w.ui.card["Ancho"].setText("12")
        w.ui.card["Ancho"].editingFinished.emit()
        self.idle()
        self.assertEqual(w.feature()["head"]["d"], 12)
        w.set_tool("select")
        w.select("")
        self.assertNotIn("Fondo de rosca", w.ui.fields)          # sin la herramienta, vuelven las propiedades de la pieza

    def test_typing_a_measure(self):
        """Mientras se escribe se ve la herramienta; escribir otra vez deja el cálculo de antes, y nunca se pierde lo escrito."""
        w = self.w
        self.plate()
        top = next(f for f in w.s.shown["topology"]["faces"] if f.get("frame") and f["frame"]["n"][2] > 0.9)
        w.change("Agujero", lambda p: G.drill(p, top, (30, 20), 4.0, 3.0))
        self.idle()
        fid, before = w.part["features"][-1]["id"], self.vol
        w.select(fid)
        ghost = lambda: next((n for n in self.v.sc["nodes"] if n["id"] == "ghost-typed"), None)      # noqa: E731
        wide = lambda: float(np.ptp(self.v.sc["meshes"][ghost()["mesh"]]["prims"][0]["pos"][:, 0]))   # noqa: E731
        real, calls = w.engine.call, []

        def slow(op, data=None, *a):                             # una pieza que tarda: deja de esperar si se lo piden
            calls.append(op)
            soft = a[3] if len(a) > 3 else None
            if op == "rebuild" and soft is not None and hold[0] and soft.wait(5):
                raise E.EngineError("cancelled")
            return real(op, data, *a) if op == "rebuild" else real(op, data)
        hold = [False]
        w.engine.call = lambda op, data=None, *a, **k: slow(op, data, *a) if op == "rebuild" else (calls.append(op), real(op, data, *a, **k))[1]
        self.addCleanup(lambda: setattr(w.engine, "call", real))

        def write(text, enter=True):
            e = w.ui.fields["Diámetro"]
            w.activateWindow()
            e.setFocus()
            e.selectAll()
            QTest.keyClicks(e, text)
            if enter:
                QTest.keyClick(e, Qt.Key_Return)
        write("8", False)
        self.assertTrue(wait(until=ghost))
        self.assertAlmostEqual(wide(), 8, delta=0.1)
        self.assertGreaterEqual(len(self.v.typed_lines), 2)      # su contorno, por encima: dentro de la pieza no se vería
        self.assertEqual((self.vol, w.feature()["diameter"], "rebuild" in calls), (before, 4.0, False))   # la pieza, sin tocar
        write("hola", False)
        self.assertEqual((ghost(), self.v.typed_lines), (None, []))      # lo que no es una medida no se enseña
        write("6")
        self.idle()
        self.assertIsNone(ghost())
        self.assertAlmostEqual(self.vol, 60 * 40 * 8 - math.pi * 9 * 3, delta=1e-3)
        hold[0] = True                                           # ahora, una que tarda: 7, y sin esperar, 9
        write("7")
        wait(60)
        self.assertTrue(w.busy)
        n = len(calls)
        write("9", False)
        self.assertTrue(wait(until=lambda: not w.busy, most=2000))      # se ha dejado al teclear
        self.assertEqual((w.feature()["diameter"], w.s.stale, w.ui.fields["Diámetro"].text()), (7, True, "9"))   # ni lo de antes ni lo de ahora se pierde
        hold[0] = False
        QTest.keyClick(w.ui.fields["Diámetro"], Qt.Key_Return)
        self.idle()
        self.assertEqual((w.feature()["diameter"], w.s.stale, calls[n:].count("rebuild")), (9, False, 1))
        self.assertAlmostEqual(self.vol, 60 * 40 * 8 - math.pi * 81 / 4 * 3, delta=1e-3)
        hold[0] = True                                           # y si se arrepiente y no escribe nada más, la pieza se pone al día sola
        write("5")
        wait(60)
        write("5", False)
        self.assertTrue(wait(until=lambda: not w.busy, most=2000))
        hold[0] = False
        QTest.keyClick(w.ui.fields["Diámetro"], Qt.Key_Return)
        self.assertTrue(wait(until=lambda: not w.busy and not w.s.stale, most=6000))
        self.assertAlmostEqual(self.vol, 60 * 40 * 8 - math.pi * 25 / 4 * 3, delta=1e-3)
        w.undo()
        self.idle()
        self.assertEqual(w.feature()["diameter"], 9)

    def bodies(self):
        """El bloque de 60 × 40 × 20 y un cilindro aparte que lo atraviesa."""
        w = self.w
        w.change("Bloque", lambda p: box(p, 0, 0, 60, 40, 20), True)
        self.idle()
        w.change("Cilindro", lambda p: rod(p, "XY", 5, 40, (30, 20), -10), True)
        self.idle()
        return D.alive(w.part)

    def test_combining_shows_it_first_and_changes_nothing_until_applied(self):
        w = self.w
        a, b = self.bodies()
        doc, cyl = copy.deepcopy(w.s.doc), math.pi * 25
        w.set_tool("subtract")
        self.idle()
        self.assertEqual((w.mix["target"], w.mix["tools"]), (a, [b]))                  # con dos cuerpos está claro
        self.assertEqual(self.v.roles, {a: "piece", b: "tool"})
        self.assertAlmostEqual(w.trial["body"]["volume"], 48000 - cyl * 20, places=4)
        self.assertIn("46,43", w.ui.mix_say.text())
        self.assertIn(f"ghost-{b}", {n["id"] for n in self.v.sc["nodes"]})             # la herramienta, translúcida
        self.assertEqual(w.s.doc["parts"], doc["parts"])
        for _ in range(3):                                                             # probar muchas veces no pierde la pieza
            for op in ("union", "intersect", "subtract"):
                w.set_tool(op)
                self.idle()
        w.set_tool("select")
        self.idle()
        self.assertEqual((w.s.doc["parts"], self.v.roles), (doc["parts"], {}))
        self.assertAlmostEqual(self.vol, 48000 + cyl * 40, places=4)
        w.set_tool("subtract")
        self.idle()
        w.apply()
        self.idle()
        self.assertEqual((w.tool, w.feature()["type"], w.ui.note(w.feature())), ("select", "combine", "Extrusión 1 − Extrusión 2"))
        self.assertAlmostEqual(self.vol, 48000 - cyl * 20, places=4)
        w.ui.mix_keep.click()                                                          # se edita en el árbol
        self.idle()
        self.assertEqual(len(w.s.shown["bodies"]), 2)
        w.undo()
        self.idle()
        w.undo()
        self.idle()
        self.assertEqual(w.s.doc["parts"], doc["parts"])

    def pull(self, axis, px=0, free=False):
        """Tira de una flecha o de un aro de la vista activa `px` píxeles a lo largo (0 = solo la toca)."""
        v, i = self.v, self.v.layout3d.active
        x, y, *_ = v.layout3d.rects(v.width(), v.height())[i]
        h = next(o for o in v.handles(i) if o["id"] == axis)
        if h["kind"] == "ring":
            k = int(np.flatnonzero(h["front"][:-1] & h["front"][1:])[3])
            a, b = h["pts"][k], h["pts"][k + 8 if px else k]
        else:
            a = h["pts"].mean(axis=0)
            b = a + (h["pts"][1] - h["pts"][0]) / np.linalg.norm(h["pts"][1] - h["pts"][0]) * px
        a, b = (QPoint(round(x + q[0]), round(y + q[1])) for q in (a, b))
        mod = Qt.ControlModifier if free else Qt.NoModifier
        QTest.mousePress(v, Qt.LeftButton, mod, a)
        if px:
            QTest.mouseMove(v, (a + b) / 2)
            QTest.mouseMove(v, b)
        QTest.mouseRelease(v, Qt.LeftButton, mod, b)

    def box_of(self, k):
        return np.round(self.w.body_box(k), 6).tolist()

    def test_moving_a_body_with_the_mouse_and_with_the_measure(self):
        w = self.w
        w.change("Bloque", lambda p: box(p, 0, 0, 60, 40, 20), True)
        self.idle()
        w.change("Otro", lambda p: box(p, 100, 10, 20, 20, 20), True)
        self.idle()
        a, b = D.alive(w.part)
        parts = copy.deepcopy(w.s.doc["parts"])
        w.set_tool("move")
        self.idle()
        self.assertEqual(w.mv["body"], b)                                              # el último, el elegido en el árbol
        w.set_tool("select")
        w.select("")
        w.set_tool("move")
        self.idle()
        self.assertEqual(w.mv["body"], "")                                             # con dos y sin elegir, se pregunta
        self.click((110, 20, 20))
        self.assertEqual(w.mv["body"], b)
        self.pull("x", 60)
        far = w.mv["by"][0]
        self.assertGreater(far, 0)
        self.assertEqual(w.mv["by"][1:], [0, 0])
        self.assertEqual(w.s.doc["parts"], parts)                                      # aún no ha cambiado nada
        m = np.array(next(n for n in self.v.sc["nodes"] if n["id"] == f"body-{b}")["matrix"])
        self.assertAlmostEqual(m[0, 3], far, places=6)                                 # pero ya se ve ahí
        QTest.keyClicks(self.v, "-40")                                                 # la medida de ese mismo arrastre
        QTest.keyClick(self.v, Qt.Key_Return)
        self.assertEqual(w.mv["by"], [-40, 0, 0])
        QTest.keyClick(self.v, Qt.Key_Return)
        self.idle()
        self.assertEqual((w.tool, w.feature()["type"], w.ui.note(w.feature())), ("select", "move", "X -40 mm"))
        self.assertEqual(self.box_of(b), [[60, 10, 0], [80, 30, 20]])
        self.assertEqual(self.box_of(a), [[0, 0, 0], [60, 40, 20]])
        e = w.ui.fields["by:2"]                                                        # se edita en el árbol
        e.setText("2 * 5")
        e.editingFinished.emit()
        self.idle()
        self.assertEqual(self.box_of(b), [[60, 10, 10], [80, 30, 30]])
        w.undo()
        self.idle()
        w.undo()
        self.idle()
        self.assertEqual(w.s.doc["parts"], parts)

    def test_the_magnet_leaves_it_touching(self):
        w = self.w
        w.change("Bloque", lambda p: box(p, 0, 0, 60.123456, 40, 20), True)
        self.idle()
        w.change("Otro", lambda p: box(p, 75, 10, 20, 20, 20), True)
        self.idle()
        a, b = D.alive(w.part)
        self.v.set_view("top")
        w.set_tool("move")
        i = self.v.layout3d.active
        px = 14.876544 / self.v._scale(i, (85, 20, 20))
        self.pull("x", -px + 2)
        self.assertAlmostEqual(w.mv["by"][0], -14.876544, places=9)
        w.apply()
        self.idle()
        w.change("Unir", lambda p: D.add(p, "combine", op="union", target=a, tools=[b]))
        self.idle()
        self.assertFalse(w.s.failed)
        self.assertAlmostEqual(self.vol, 60.123456 * 800 + 8000, places=4)

    def test_turning_and_why_not(self):
        w = self.w
        w.change("Bloque", lambda p: box(p, 0, 0, 60, 40, 20), True)
        self.idle()
        a = D.alive(w.part)[0]
        w.set_tool("rotate")
        self.idle()
        self.pull("z", 1)
        self.assertEqual(w.mv["turns"][0]["axis"], "Z")
        self.assertEqual(w.mv["turns"][0]["angle"] % 15, 0)
        self.type("90")
        self.assertEqual(w.mv["turns"], [{"axis": "Z", "angle": 90}])
        w.use_move({**w.mv, "turns": [{"axis": "Z", "angle": 360.0}]})
        self.assertIn("No gira", w.ui.mv_say.text())
        self.assertFalse(w.ui.mv_go.isEnabled())
        n = len(w.part["features"])
        w.apply()
        self.idle()
        self.assertEqual(len(w.part["features"]), n)
        w.use_move({**w.mv, "turns": [{"axis": "Z", "angle": 90.0}, {"axis": "X", "angle": 90.0}]})
        w.apply()
        self.idle()
        self.assertEqual(w.ui.note(w.feature()), "Z 90° · X 90°")
        self.assertEqual(self.box_of(a), [[10, 10, -20], [50, 30, 40]])                 # alrededor de su centro (30, 20, 10)
        w.set_tool("move")
        w.use_move({**w.mv, "by": [5.0, 0.0, 0.0]})
        QTest.keyClick(self.v, Qt.Key_Escape)                                          # Esc: vuelve a su sitio; otro, suelta la herramienta
        self.assertEqual((w.mv["by"], w.tool), ([0, 0, 0], "move"))
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.assertEqual(w.tool, "select")

    def test_choosing_the_bodies_and_why_not(self):
        w = self.w
        a, b = self.bodies()
        w.change("Lejos", lambda p: box(p, 100, 0, 10, 10, 10), True)
        self.idle()
        c = D.alive(w.part)[-1]
        w.select("")
        w.set_tool("union")
        self.idle()
        self.assertEqual(w.mix["target"], "")                                          # con tres hay que elegir
        self.click((5, 5, 20))
        self.click((105, 5, 10))
        self.idle()
        self.assertEqual((w.mix["target"], w.mix["tools"]), (a, [c]))
        self.assertIn("No se tocan", w.ui.mix_say.text())
        self.assertFalse(w.ui.mix_go.isEnabled())
        n = len(w.part["features"])
        w.apply()
        self.idle()
        self.assertEqual(len(w.part["features"]), n)                                   # no se añade un paso que falla
        w.ui.mix_tools[c].click()
        self.idle()
        w.ui.mix_tools[b].click()
        self.idle()
        self.assertTrue(w.ui.mix_go.isEnabled())
        self.assertEqual(w.trial_bad(), "")

    def test_repeating_one_of_several_bodies(self):
        w = self.w
        a, b = self.bodies()
        w.set_opt("what", "body")
        w.set_opt("linear.step", "100")
        n = len(w.part["features"])
        w.select("")
        w.set_tool("linear")
        w.apply()
        self.idle()
        self.assertEqual(len(w.part["features"]), n)                                   # no se adivina cuál
        w.select(b)
        w.set_tool("linear")
        w.apply()
        self.idle()
        self.assertFalse(w.s.shown["failed"])
        v = {x["id"]: x["volume"] for x in w.s.shown["bodies"]}
        self.assertAlmostEqual(v[a], 48000, places=4)
        self.assertAlmostEqual(v[b], 3 * math.pi * 25 * 40, places=4)

    def test_a_drawing_can_be_a_body_of_its_own(self):
        w = self.w
        w.change("Bloque", lambda p: box(p, 0, 0, 60, 40, 20), True)
        self.idle()
        w.set_opt("push.op", "new")
        w.change("Dibujo", lambda p: G.draw_circle(p, w.s.shown["topology"]["faces"][5], (15, 20), 5))
        self.idle()
        sk = w.part["features"][-1]["id"]
        w._did("pull", {"sketch": sk, "d": 10.0, "pick": None})
        self.idle()
        self.assertEqual(len(w.s.shown["bodies"]), 2)

    def test_how_threads_are_shown_changes_nothing_else(self):
        ini = QSettings(os.path.join(tempfile.mkdtemp(), "s.ini"), QSettings.IniFormat)
        with mock.patch.object(FPR, "_q", lambda: ini):
            w = self.w
            w.look_threads()
            self.idle()
            self.begin("rect")
            self.click((0, 0, 0))
            self.type("60x40")
            w.set_tool("push")
            self.click((30, 20, 0))
            self.type("12")
            w.ui.fit()
            w.set_tool("hole")
            w.use_hole(H.with_thread(w.next_hole(), "M", "M6", make="model"))
            self.click((15, 20, 12))
            self.idle()
            simple, doc = self.vol, copy.deepcopy(w.s.doc)
            self.assertTrue(w.s.shown["simple"])
            self.assertEqual(w.ui.note(w.feature()), "M6 · modelada")
            self.assertIsNotNone(self.v.r.opts["strokes"])
            files = []
            with tempfile.TemporaryDirectory() as d:
                for k in ("simple", "detail"):
                    w.ui.th_act[k].trigger()                     # desde la barra de vista
                    self.idle()
                    self.assertEqual((ini.value("forms/threads", "simple"), w.s.shown["simple"]), (k, k == "simple"))
                    w._info = lambda t: None
                    w.export(os.path.join(d, k + ".stl"))
                    self.idle()
                    w.export(os.path.join(d, k + ".step"))
                    self.idle()
                    with open(os.path.join(d, k + ".stl"), "rb") as f:
                        files.append((f.read(), {x: v for x, v in w.engine.call("measure", {"path": os.path.join(d, k + ".step"), "format": "STEP"}).items()
                                                 if x in ("volume", "solids", "kinds", "valid", "bbox")}))
            self.assertLess(self.vol, simple - 10)               # ahora se ve la hélice
            self.assertIsNone(self.v.r.opts["strokes"])
            self.assertEqual(files[0], files[1])                 # los mismos triángulos, el mismo volumen y las mismas caras: la misma mano
            self.assertEqual(w.s.doc["parts"], doc["parts"])                  # y la receta, ni tocarla
            FPR.set_threads("simple")                            # desde Ajustes
            self.idle()
            self.assertAlmostEqual(self.vol, simple, places=6)

    def test_a_failure_is_shown_and_deleting_warns(self):
        self.plate()
        w = self.w
        w.set_tool("fillet")
        self.click((25, 0, 8))
        self.type("300")
        self.assertEqual(len(w.s.failed), 1)
        self.assertTrue(w.ui.warn.isVisible())
        self.assertIn("Redondeo 1", w.ui.warn_lbl.text())
        self.assertIsNotNone(w.s.shown)                               # se sigue viendo la última buena
        w.toggle_off(w.sel)
        self.idle()
        self.assertFalse(w.ui.warn.isVisible())
        w.delete("f1")
        self.assertIn("se borrarán también", self.said[-1])
        self.idle()
        self.assertEqual(self.types, [])

    def test_revolve_and_draw_on_the_front(self):
        w = self.w
        w.ui.look("front")
        self.begin("rect", (10, 0, 5))                           # de frente, donde no hay nada es ese plano
        self.click((10, 0, 0))
        QTest.mouseMove(self.v, self.at((20, 0, 20)))
        self.type("10x20")
        self.assertEqual(w.part["features"][0]["plane"], "XZ")
        w.set_tool("revolve")
        self.click((15, 0, 10))
        self.idle()
        self.assertEqual((self.types, w.s.failed), (["sketch", "revolve"], []))
        self.assertAlmostEqual(self.vol, math.pi * (20 ** 2 - 10 ** 2) * 20, delta=1e-3)

    def test_import_export_save_and_versions(self):
        from forms import export as X
        w = self.w
        src = os.path.join(self.cfg, "pieza.step")
        X.export(self.e, P.plate()[0], src)
        w._choose_body = lambda r: (0, "new", False)
        w._ask = lambda t: False                              # reconocerla se prueba en `test_forms_recognize_view`
        self.assertTrue(w.open_path(src))
        self.idle()
        self.assertEqual((self.types, w.s.doc["name"]), (["import"], "pieza"))
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)
        self.assertEqual(w.source_of(w.part["features"][0])[1], "ok")
        w.export(os.path.join(self.cfg, "sale.stl"))
        self.idle()
        self.assertTrue(os.path.getsize(os.path.join(self.cfg, "sale.stl")))
        self.assertIn("coincide", self.said[-1])
        w.save_now(True)
        self.assertEqual(len([r for r in w.versions() if r["label"]]), 1)
        pid = w.s.doc["id"]
        w.set_color("#AA3322")
        self.idle()
        w.restore(w.versions()[0]["path"])
        self.idle()
        self.assertNotEqual(w.part.get("color"), "#AA3322")
        w.new_doc()
        self.idle()
        self.assertEqual(self.types, [])
        self.assertEqual([r["id"] for r in ST.listing(self.cfg)], [pid])
        self.assertTrue(w.open_id(pid))
        self.idle()
        self.assertAlmostEqual(self.vol, 60 * 40 * 8, delta=1e-3)
        w._warn = self.said.append
        bad = os.path.join(self.cfg, "mala.step")
        with open(bad, "w") as f:
            f.write("no es un STEP")
        w.open_path(bad)
        self.idle()
        self.assertIn("No se ha podido importar «mala.step»", self.said[-1])

    def test_the_academy_guide_can_be_followed(self):
        """La guía «Forms: de un boceto a una pieza con agujero roscado», paso a paso y con lo que dice que se toque."""
        w, ui = self.w, self.w.ui
        self.begin("rect", (50, -50, 0))
        self.click((0, 0, 0))
        QTest.mouseMove(self.v, self.at((20, 15, 0)))
        self.type("60x40")
        w.set_tool("push")
        self.click((30, 20, 0))
        self.type("12")
        self.assertAlmostEqual(self.vol, 60 * 40 * 12, places=5)
        w.set_tool("hole")
        ui.card["Agujero:thread"].click()
        self.assertEqual(ui.card["Medida"].currentText(), "M6")
        ui.card["Hecha:model"].click()
        self.assertIn("Holgura", ui.card)
        # falló una vez sin repetirse (22/12/2026): si vuelve, aquí queda por qué no llegó el clic
        before = {"ocupada": w.busy, "ratón": self.v._press, "herramienta": self.v.work, "lista": self.v.ready, "activa": w.isActiveWindow(),
                  "dónde": self.v.plane_at(*self.at((25, 18, 12)).toTuple())}
        self.click((25, 18, 12))
        self.idle()
        self.assertEqual(self.types, ["sketch", "extrude", "sketch", "hole"], (self.said, before, w.s.failed, w.s.error))
        w.set_tool("select")
        w.select(w.part["features"][2]["id"])
        for k, v in ((0, "15"), (1, "20")):
            e = next(e for key, e in ui.fields.items() if key.startswith("pt:") and key.endswith(f":{k}"))
            e.setText(v)
            e.editingFinished.emit()
            self.idle()
        t = w.s.shown["threads"][0]
        self.assertEqual((t["label"], t["make"], [round(c, 6) for c in t["at"]]), ("M6", "model", [15, 20, 12]))
        w.select(w.part["features"][3]["id"])
        self.assertIn("Fondo de rosca", ui.card)
        self.assertIn("Cabeza", ui.card)
        w.set_tool("chamfer")
        for p in ((30, 0, 12), (60, 20, 12)):
            self.click(p)
        self.type("1")
        self.assertEqual((self.types[-1], w.s.failed), ("chamfer", []))
        w.save_now(True)
        self.assertIn("Guardada, con una versión", self.said[-1])
        told = []
        w._info = told.append
        for ext in ("step", "stl"):
            path = os.path.join(self.cfg, "placa." + ext)
            w._save_path, w._format = (lambda *_a, path=path: path), (lambda ext=ext: "." + ext)
            w.export_dialog()
            self.assertTrue(wait(until=lambda: not w.busy, most=60000))
            wait(30)
            self.assertGreater(os.path.getsize(path), 10000)
            self.assertIn("el volumen coincide", told[-1])
            self.assertIn("la hélice va en la geometría", told[-1])

    def test_moving_it_to_another_window_loses_nothing(self):
        self.plate()
        from PySide6.QtWidgets import QMainWindow
        before = self.v.grab_image(1.0)
        other = QMainWindow()
        size = self.w.size()
        other.setCentralWidget(self.w)
        self.addCleanup(other.deleteLater)
        self.w.setFixedSize(size)
        other.show()
        wait(200)
        self.assertTrue(self.v.r.ok)
        after = self.v.grab_image(1.0)
        imgs = [i.convertToFormat(i.Format.Format_RGB32) for i in (before, after)]
        a, b = (np.array(i.constBits(), np.uint8).astype(int) for i in imgs)
        self.assertEqual(a.shape, b.shape)
        self.assertLess(np.abs(a - b).mean(), 0.5)
        self.assertGreater(a.std(), 5)                                # no es una imagen vacía
        self.w.set_tool("push")
        self.click((30, 20, 8))
        self.assertIsNotNone(self.v._push)
        self.v.cancel_push()
        self.w.setParent(None)


if __name__ == "__main__":
    unittest.main()
