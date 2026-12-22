"""Herramientas de la capa técnica en el lienzo real (D-216, pieza 3): ratón y teclado con QTest."""
import math
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_model as VM  # noqa: E402
import vector_technical as VTE  # noqa: E402
import vector_technical_draw as TD  # noqa: E402
import vector_technical_ui as VTEU  # noqa: E402


class CanvasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import vector
        import vector_layout as VXL
        cls.v = vector.VectorView(tempfile.mkdtemp())
        VXL.install(cls.v, None)
        cls.v.resize(1300, 820)
        cls.v.show()
        APP.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.v.save_timer.stop()
        cls.v.hide()

    def setUp(self):
        self.lid = VTEU.new_layer(self.v)
        self.c = self.v.canvas
        self.lay = VM.find(self.v.doc, self.lid)[0]

    def tearDown(self):
        self.c.set_tool("select")
        while self.v.history.undo_stack:
            self.v.undo()

    def scr(self, x_mm, y_mm):
        wx, wy = TD.mm_to_world(self.lay, x_mm, y_mm)
        sx, sy = self.c.to_screen(wx, wy)
        return QPoint(round(sx), round(sy))

    def click(self, x, y, mods=Qt.NoModifier):
        p = self.scr(x, y)
        QTest.mouseMove(self.c, p)
        QTest.mouseClick(self.c, Qt.LeftButton, mods, p)

    def ents(self, t=None):
        sk = TD.layer_sketch(self.v.doc, self.lay)
        return [e for e in sk["entities"] if t is None or e["type"] == t], sk

    def test_line_by_clicks_and_typed(self):
        self.c.set_tool("tec_line")
        self.assertEqual(self.c.tool, "tec_line")
        self.click(10, 10)
        QTest.mouseMove(self.c, self.scr(40, 10))
        QTest.keyClicks(self.c, "120/4")
        self.assertEqual(self.c.tech_tools().draft.fields[0], "120/4")
        QTest.keyClick(self.c, Qt.Key_Return)
        lines, sk = self.ents("line")
        self.assertEqual(len(lines), 1)
        from sketch2d import model as SM
        a, b = SM.xy(sk, lines[0]["a"]), SM.xy(sk, lines[0]["b"])
        self.assertAlmostEqual(math.dist(a, b), 30.0, places=6)    # exacto: lo escrito, no el clic
        self.assertIn("Línea de 30 mm", self.v.st_msg.text())
        QTest.mouseMove(self.c, self.scr(60, 30))                   # Tab: a la casilla del ángulo
        QTest.keyClicks(self.c, "50")
        QTest.keyClick(self.c, Qt.Key_Tab)
        QTest.keyClicks(self.c, "90")
        self.assertEqual(self.c.tech_tools().draft.fields, ["50", "90"])
        QTest.keyClick(self.c, Qt.Key_Return)
        lines, sk = self.ents("line")
        a, b = SM.xy(sk, lines[1]["a"]), SM.xy(sk, lines[1]["b"])
        self.assertAlmostEqual(b[0] - a[0], 0, places=9)
        self.assertAlmostEqual(b[1] - a[1], 50, places=9)
        QTest.keyClick(self.c, Qt.Key_Escape)                       # acaba la cadena
        self.assertFalse(self.c.tech_tools().draft.busy)

    def test_snap_to_endpoint_and_ctrl(self):
        self.c.set_tool("tec_line")
        self.click(10, 10)
        self.click(50, 10)
        QTest.keyClick(self.c, Qt.Key_Escape)
        t = self.c.tech_tools()
        QTest.mouseMove(self.c, self.scr(50.4, 10.3))
        self.assertEqual(t.snap_name, "Extremo")
        self.click(50.4, 10.3)
        self.click(50, 40)
        QTest.keyClick(self.c, Qt.Key_Escape)
        lines, sk = self.ents("line")
        shared = set(lines[0]["a"].split()) | {lines[0]["b"]}
        self.assertIn(lines[1]["a"], {lines[0]["a"], lines[0]["b"]}, "el segundo empieza en el extremo")
        QTest.mouseMove(self.c, self.scr(50.4, 10.3))
        p = self.scr(50.4, 10.3)
        QTest.mouseMove(self.c, p)
        self.c.tech_tools().move(type("E", (), {"modifiers": lambda s: Qt.ControlModifier})(),
                                 *self.c.to_world(p.x(), p.y()))
        self.assertEqual(t.snap_name, "", "Ctrl: sin imán")
        _ = shared

    def test_circle_construction_and_undo(self):
        self.c.set_tool("tec_circle")
        QTest.mouseMove(self.c, self.scr(30, 30))
        QTest.keyClick(self.c, Qt.Key_Q)
        self.assertTrue(self.c.tech_tools().construction)
        self.click(30, 30)
        QTest.keyClicks(self.c, "12,5")
        QTest.keyClick(self.c, Qt.Key_Return)
        circles, _ = self.ents("circle")
        self.assertEqual(len(circles), 1)
        self.assertAlmostEqual(circles[0]["r"], 12.5, places=9)
        self.assertTrue(circles[0].get("construction"))
        QTest.keyClick(self.c, Qt.Key_Q)
        self.v.undo()
        self.assertEqual(self.ents("circle")[0], [])

    def test_bad_number_is_refused(self):
        self.c.set_tool("tec_circle")
        self.click(30, 30)
        QTest.keyClicks(self.c, "12/")
        QTest.keyClick(self.c, Qt.Key_Return)
        self.assertEqual(self.ents("circle")[0], [])
        self.assertIn("no es un número", self.v.st_msg.text())

    def test_spline_double_click(self):
        self.c.set_tool("tec_spline")
        for p in ((10, 10), (20, 18), (30, 12)):
            self.click(*p)
        QTest.mouseDClick(self.c, Qt.LeftButton, Qt.NoModifier, self.scr(30, 12))
        self.assertEqual(len(self.ents("bspline")[0]), 1)

    def test_one_undo_step_per_entity(self):
        self.c.set_tool("tec_arc")
        n = len(self.v.history.undo_stack)
        self.click(30, 30)
        self.click(40, 30)
        QTest.mouseMove(self.c, self.scr(30, 40))
        self.click(20, 30)
        self.assertEqual(len(self.v.history.undo_stack), n + 1)
        self.assertEqual(len(self.ents("arc")[0]), 1)

    def test_refused_on_normal_layer(self):
        normal = next(l for l in VM.layers(self.v.doc) if not VTE.is_technical(l))
        self.c.active_layer = normal["id"]
        self.v._sync_tree_selection()
        self.c.set_tool("tec_line")
        self.assertNotEqual(self.c.tool, "tec_line")
        self.assertIn("capa técnica", self.v.st_msg.text())
        self.c.active_layer = self.lid
        self.c.set_tool("tec_line")
        self.c.active_layer = normal["id"]
        VTEU.sync(self.v)
        self.assertFalse(self.c.tool.startswith("tec_"))   # salir de la capa técnica suelta la herramienta
        self.c.active_layer = self.lid

    def test_point_is_seen(self):
        self.c.set_tool("tec_point")
        self.click(70, 30)
        sk = self.ents("point")[1]
        self.assertTrue(any(e["type"] == "point" and math.dist(e["p"], (70, 30)) < 0.5 for e in sk["entities"]))
        img = self.c.grab().toImage()
        q = self.scr(70, 30)
        blue = [img.pixelColor(q.x() + dx, q.y()) for dx in (-3, -2, 2, 3)]
        self.assertTrue(all(c.blue() > 150 and c.red() < 160 for c in blue), "cruz azul en el punto")

    def test_palette_has_tech_tools(self):
        import vector_layout as VXL
        VTEU.sync(self.v)
        VXL.select_group(self.v, "tech")
        VTEU.fix_icons(self.v)
        for t in ("tec_line", "tec_circle", "tec_arc", "tec_ellipse", "tec_spline", "tec_point"):
            self.assertIn(t, self.v.vx_tool_btn)
            self.assertFalse(self.v.vx_tool_btn[t].icon().isNull())


if __name__ == "__main__":
    unittest.main()
