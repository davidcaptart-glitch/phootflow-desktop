"""Herramientas de la capa técnica en el lienzo real (D-216, pieza 3): ratón y teclado con QTest."""
import math
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_model as VM  # noqa: E402
import vector_technical as VTE  # noqa: E402
import vector_technical_draw as TD  # noqa: E402
import vector_technical_ui as VTEU  # noqa: E402
from sketch2d import geom as GE  # noqa: E402
from sketch2d import model as SM  # noqa: E402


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
        APP.processEvents()                                    # el panel Contornos se abre y el lienzo se ajusta
        self.view0 = (self.c.zoom, list(self.c.pan))

    def tearDown(self):
        self.c.zoom, self.c.pan = self.view0[0], list(self.view0[1])
        self.c.set_tool("select")
        while self.v.history.undo_stack:
            self.v.undo()

    def scr(self, x_mm, y_mm):
        wx, wy = TD.mm_to_world(self.lay, x_mm, y_mm)
        sx, sy = self.c.to_screen(wx, wy)
        return QPoint(round(sx), round(sy))

    def hover(self, x, y, mods=Qt.NoModifier):
        """Mover el ratón sin botones (sin pantalla, QTest.mouseMove no siempre llega al lienzo)."""
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent
        p = QPointF(self.scr(x, y))
        ev = QMouseEvent(QEvent.MouseMove, p, QPointF(self.c.mapToGlobal(p.toPoint())), Qt.NoButton, Qt.NoButton,
                         mods)
        QApplication.sendEvent(self.c, ev)

    def click(self, x, y, mods=Qt.NoModifier):
        p = self.scr(x, y)
        self.hover(x, y, mods)
        QTest.mouseClick(self.c, Qt.LeftButton, mods, p)

    def ents(self, t=None):
        sk = TD.layer_sketch(self.v.doc, self.lay)
        return [e for e in sk["entities"] if t is None or e["type"] == t], sk

    def test_line_by_clicks_and_typed(self):
        self.c.set_tool("tec_line")
        self.assertEqual(self.c.tool, "tec_line")
        self.click(10, 10)
        self.hover(40, 10)
        QTest.keyClicks(self.c, "120/4")
        self.assertEqual(self.c.tech_tools().draft.fields[0], "120/4")
        QTest.keyClick(self.c, Qt.Key_Return)
        lines, sk = self.ents("line")
        self.assertEqual(len(lines), 1)
        from sketch2d import model as SM
        a, b = SM.xy(sk, lines[0]["a"]), SM.xy(sk, lines[0]["b"])
        self.assertAlmostEqual(math.dist(a, b), 30.0, places=6)    # exacto: lo escrito, no el clic
        self.assertIn("Línea de 30 mm", self.v.st_msg.text())
        self.hover(60, 30)                   # Tab: a la casilla del ángulo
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
        self.hover(50.4, 10.3)
        self.assertEqual(t.snap_name, "Extremo")
        self.click(50.4, 10.3)
        self.click(50, 40)
        QTest.keyClick(self.c, Qt.Key_Escape)
        lines, sk = self.ents("line")
        shared = set(lines[0]["a"].split()) | {lines[0]["b"]}
        self.assertIn(lines[1]["a"], {lines[0]["a"], lines[0]["b"]}, "el segundo empieza en el extremo")
        self.hover(50.4, 10.3)
        p = self.scr(50.4, 10.3)
        QTest.mouseMove(self.c, p)
        self.c.tech_tools().move(type("E", (), {"modifiers": lambda s: Qt.ControlModifier})(),
                                 *self.c.to_world(p.x(), p.y()))
        self.assertEqual(t.snap_name, "", "Ctrl: sin imán")
        _ = shared

    def test_circle_construction_and_undo(self):
        self.c.set_tool("tec_circle")
        self.hover(30, 30)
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
        self.hover(30, 40)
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

    def _cross(self):
        self.c.set_tool("tec_line")
        self.click(0, 0)
        self.click(100, 0)
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.click(30, -10)
        self.click(30, 10)
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.click(70, -10)
        self.click(70, 10)
        QTest.keyClick(self.c, Qt.Key_Escape)

    def horizontal(self):
        lines, sk = self.ents("line")
        out = []
        for e in lines:
            a, b = SM.xy(sk, e["a"]), SM.xy(sk, e["b"])
            if abs(a[1]) < 1e-9 and abs(b[1]) < 1e-9:
                out.append(tuple(sorted((round(a[0], 6), round(b[0], 6)))))
        return sorted(out)

    def test_trim_hover_red_then_click(self):
        self._cross()
        self.c.set_tool("tec_trim")
        t = self.c.tech_tools()
        self.hover(50, 0.3)
        self.assertTrue(t.edit.pv.ok)
        self.assertEqual(t.edit.pv.show[0][0], "remove")
        n = len(self.v.history.undo_stack)
        self.click(50, 0.3)
        (a0, a1), (b0, b1) = self.horizontal()          # quedan los dos tramos de fuera de los cruces
        self.assertAlmostEqual(a1, 30, delta=0.3)
        self.assertAlmostEqual(b0, 70, delta=0.3)
        self.assertLess(a0, 0.3)
        self.assertEqual(len(self.v.history.undo_stack), n + 1)
        self.assertIn("Ctrl+Z", self.v.st_msg.text())

    def test_trim_lonely_asks_then_deletes(self):
        self.c.set_tool("tec_line")
        self.click(0, 40)
        self.click(50, 40)
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.c.set_tool("tec_trim")
        self.click(25, 40)
        self.assertIn("¿Borrarla entera?", self.v.st_msg.text())
        self.assertEqual(len(self.ents("line")[0]), 1)
        self.click(25, 40)
        self.assertEqual(self.ents("line")[0], [])

    def test_extend_and_circle_refused(self):
        self.c.set_tool("tec_line")
        self.click(0, 0)
        self.click(20, 0)
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.click(50, -10)
        self.click(50, 10)
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.c.set_tool("tec_circle")
        self.click(0, 60)
        QTest.keyClicks(self.c, "5")
        QTest.keyClick(self.c, Qt.Key_Return)
        self.c.set_tool("tec_extend")
        self.hover(5, 60)
        self.assertEqual(self.v.st_msg.text(), "Un círculo no tiene extremos: no se puede alargar.")
        self.click(18, 0.2)
        wall = [x for x, _ in self.horizontal() if x > 40]
        (a, b), = self.horizontal()
        self.assertAlmostEqual(b, 50, delta=0.5)          # llega a la pared (donde la dejó el clic)

    def test_fillet_typed_radius_and_too_big(self):
        self.c.set_tool("tec_line")
        self.click(0, 0)
        self.click(40, 0)
        self.click(40, 30)
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.c.set_tool("tec_fillet")
        self.hover(20, 0)
        QTest.keyClicks(self.c, "50")
        self.click(20, 0)
        self.hover(40, 15)
        self.assertIn("máximo R", self.v.st_msg.text())
        self.click(40, 15)
        self.assertEqual(self.ents("arc")[0], [])
        QTest.keyClick(self.c, Qt.Key_Backspace)
        QTest.keyClick(self.c, Qt.Key_Backspace)
        QTest.keyClicks(self.c, "6")
        self.click(40, 15)
        arcs, sk = self.ents("arc")
        self.assertEqual(len(arcs), 1)
        self.assertAlmostEqual(GE.curve(sk, arcs[0]).r, 6, places=9)

    def test_split_with_midpoint_snap(self):
        self.c.set_tool("tec_line")
        self.click(0, 0)
        self.click(80, 0)
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.c.set_tool("tec_split")
        self.click(40.4, 0.2)                     # el imán lo lleva al punto medio
        (a0, a1), (b0, b1) = self.horizontal()
        self.assertAlmostEqual(a1 - a0, b1 - b0, places=5)

    def test_hints_for_the_pill(self):
        import vector_canvas as VC
        for t in ("tec_line", "tec_circle", "tec_arc", "tec_ellipse", "tec_spline", "tec_point", "tec_trim",
                  "tec_extend", "tec_fillet", "tec_split"):
            self.assertTrue(VC.HINTS.get(t), t)
        self.assertIn("Tab: ángulo", VC.HINTS["tec_line"])
        self.assertIn("Ctrl: sin imán", VC.HINTS["tec_line"])

    def test_new_layer_notice_goes_away(self):
        VTEU.new_layer(self.v)
        self.assertTrue(self.v.vx_toast.isVisible())
        # se quita solo: 4,5 s desde el último aviso (el autoguardado lo sustituye por «Guardado» al 1,5 s)
        for _ in range(400):
            if not self.v.vx_toast.isVisible():
                break
            QTest.qWait(100)
        self.assertFalse(self.v.vx_toast.isVisible())
        self.v.undo()

    def _draw(self, *ents):
        self.v._do("dibujar", lambda tx: TD.add_entities(tx, self.v.doc, self.lay, list(ents)))

    def test_contours_panel_opens_and_reports(self):
        import vector_technical_contours_ui as VCU
        d = self.v.host.docks["contours"]
        self.assertTrue(d.isVisible())                       # la capa técnica nueva lo abre
        panel = self.v.contours_panel
        self._draw({"type": "line", "a": [0.4, 0], "b": [120, 0]}, {"type": "line", "a": [120, 0], "b": [120, 60]},
                   {"type": "line", "a": [120, 60], "b": [0, 60]}, {"type": "line", "a": [0, 60], "b": [0, 0]})
        panel.refresh()
        self.assertEqual([i.kind for i in panel.report.items], ["open"])
        self.assertEqual(panel.count.text(), "1 aviso")
        self.assertFalse(panel.forms.isEnabled())               # abierto: a FORMS no, y dice por qué
        self.assertTrue(panel.why.isVisibleTo(panel))
        self.assertIn("No se puede llevar aún: abierto aquí", panel.why.text())
        card = next(panel.body.itemAt(k).widget() for k in range(panel.body.count())
                    if hasattr(panel.body.itemAt(k).widget(), "go"))
        QTest.mouseClick(card.go, Qt.LeftButton)
        wx, wy = TD.mm_to_world(self.lay, *card.item.p)
        sx, sy = self.c.to_screen(wx, wy)
        self.assertAlmostEqual(sx, self.c.width() / 2, delta=1)
        self.assertAlmostEqual(sy, self.c.height() / 2, delta=1)
        self.assertGreaterEqual(self.c.zoom * VTE.PX_PER_MM * 12, self.c.width() / 3 - 1)   # se ve el hueco
        self.assertEqual(self.c._tech_flash[0], self.lid)
        self.c.grab()                                          # pinta el anillo sin fallar
        # cerrado: «listo para FORMS», y se puede llevar
        self.v.undo()
        self._draw({"type": "line", "a": [0, 0], "b": [120, 0]}, {"type": "line", "a": [120, 0], "b": [120, 60]},
                   {"type": "line", "a": [120, 60], "b": [0, 60]}, {"type": "line", "a": [0, 60], "b": [0, 0]})
        panel.refresh()
        self.assertTrue(panel.report.ok)
        self.assertEqual(panel.count.text(), "todo cerrado")
        self.assertEqual((panel.forms.isEnabled(), panel.forms.text(), panel.why.isVisibleTo(panel)), (True, "Llevar a FORMS", False))
        VCU.toggle(self.v)
        self.assertFalse(d.isVisible())
        VCU.toggle(self.v)
        self.assertTrue(d.isVisible())

    def test_contours_panel_refreshes_alone_and_without_layer(self):
        panel = self.v.contours_panel
        self._draw({"type": "line", "a": [0, 0], "b": [10, 0]})
        for _ in range(100):                                   # se rehace solo tras el cambio
            QTest.qWait(50)
            if panel.report.count_text() == "1 aviso":
                break
        self.assertEqual(panel.report.count_text(), "1 aviso")
        self.assertIn("va suelta", panel.report.items[0].detail)
        normal = next(n for n in self.v.doc["root"]["children"] if n.get("layer") and not VTE.is_technical(n))
        self.c.active_layer = normal["id"]
        panel.refresh()
        self.assertIsNone(panel.report)
        self.c.active_layer = self.lid

    def test_contour_markers_fixed_size_click_highlights(self):
        import vector_render as VR
        import vector_technical_contours_ui as VCU
        panel = self.v.contours_panel
        self._draw({"type": "line", "a": [0.4, 0], "b": [120, 0]}, {"type": "line", "a": [120, 0], "b": [120, 60]},
                   {"type": "line", "a": [120, 60], "b": [0, 60]}, {"type": "line", "a": [0, 60], "b": [0, 0]},
                   {"type": "circle", "c": [120, 30], "r": 4})
        panel.refresh()
        ms = VCU._markers(self.c)
        self.assertEqual([m[1].kind for m in ms], ["open", "cross", "cross"])   # el cruce, en sus dos sitios
        red = __import__("PySide6.QtGui", fromlist=["QColor"]).QColor(VCU.COLORS["error"])

        def red_px(img, s):
            c = img.pixelColor(round(s.x()), round(s.y()))
            return abs(c.red() - red.red()) < 30 and abs(c.green() - red.green()) < 30

        for z in (self.c.zoom, self.c.zoom * 4):              # mismo tamaño en pantalla a cualquier zoom
            self.c.zoom = z
            VCU.go_to(self.c, self.lay, panel.report.items[0].p, zoom=False)   # el punto en el centro
            self.c._tech_flash = None
            img = self.c.grab().toImage()
            s = VCU._markers(self.c)[0][0]
            self.assertTrue(red_px(img, s))
            self.assertFalse(red_px(img, QPointF(s.x() + VCU.MARK_PX + 4, s.y())))
        self.c.zoom = self.view0[0]
        # exportar: sin marcas
        img = VR.render_image(self.v.doc, 0, 2.0)
        ab = self.v.doc["artboards"][0]
        wx, wy = TD.mm_to_world(self.lay, *panel.report.items[0].p)
        for dx in (-2, 0, 2):
            for dy in (-2, 0, 2):
                self.assertFalse(red_px(img, QPointF((wx - ab["x"]) * 2 + dx, (wy - ab["y"]) * 2 + dy)))
        # clic en la marca: se resalta su aviso y no se elige nada
        s = VCU._markers(self.c)[1][0]
        QTest.mouseClick(self.c, Qt.LeftButton, Qt.NoModifier, QPoint(round(s.x()), round(s.y())))
        self.assertEqual(panel.highlighted, 1)
        self.assertEqual(self.c.sel, [])
        # sin capa técnica activa ni panel: sin marcas
        normal = next(n for n in self.v.doc["root"]["children"] if n.get("layer") and not VTE.is_technical(n))
        self.c.active_layer = normal["id"]
        panel.refresh()
        self.assertEqual(VCU._markers(self.c), [])
        self.c.active_layer = self.lid

    def test_palette_has_tech_tools(self):
        import vector_layout as VXL
        VTEU.sync(self.v)
        VXL.select_group(self.v, "tech")
        VTEU.fix_icons(self.v)
        for t in ("tec_line", "tec_circle", "tec_arc", "tec_ellipse", "tec_spline", "tec_point", "tec_trim",
                  "tec_extend", "tec_fillet", "tec_split"):
            self.assertIn(t, self.v.vx_tool_btn)
            self.assertFalse(self.v.vx_tool_btn[t].icon().isNull())


if __name__ == "__main__":
    unittest.main()
