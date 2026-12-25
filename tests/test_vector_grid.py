"""Rejilla isométrica de VECTOR: cruces, imán, lienzo, deshacer y guardar."""
import math
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEvent, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import vector_grid as VGR  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_snap as VSN  # noqa: E402

app = QApplication.instance() or QApplication([])
ISO = {"size": 20.0, "every": 5, "kind": "iso", "angle": 30.0}


class Engine(unittest.TestCase):
    def test_cruces(self):
        st = VGR.iso(ISO)
        a = math.radians(30)
        for i in range(-4, 5):              # todos los puntos i·u + j·v de la red son cruces
            for j in range(-4, 5):
                p = ((i + j) * 20 * math.cos(a), (j - i) * 20 * math.sin(a))
                q = VGR.nearest(st, p[0] + 3.1, p[1] - 2.7)
                self.assertAlmostEqual(q[0], p[0], places=9)
                self.assertAlmostEqual(q[1], p[1], places=9)

    def test_las_lineas_pasan_por_los_cruces(self):
        for x0, y0, x1, y1, _ in VGR.lines(ISO, (-50, -50, 90, 70)):
            n = 0
            for k in range(401):
                x, y = x0 + (x1 - x0) * k / 400, y0 + (y1 - y0) * k / 400
                q = VGR.nearest(VGR.iso(ISO), x, y)
                d = math.hypot(x1 - x0, y1 - y0)
                n += abs((x1 - x0) * (q[1] - y0) - (y1 - y0) * (q[0] - x0)) / d < 1e-6
            self.assertGreater(n, 100)

    def test_normalizar(self):
        self.assertEqual(VGR.normalize({"size": 8, "every": 4}), {"size": 8.0, "every": 4, "kind": "rect", "angle": 30.0})
        self.assertEqual(VGR.normalize({"size": "x", "every": 0, "kind": "otra", "angle": float("nan"), "z": 1}),
                         {"size": 10.0, "every": 1, "kind": "rect", "angle": 30.0, "z": 1})

    def test_iman(self):
        doc = VM.new_document(200, 200)
        doc["grid"] = dict(ISO)
        doc["view"]["snap_grid"] = True
        t = VSN.targets(doc)
        x, y, _, _ = VSN.snap_point(t, 36, 21, 1)
        self.assertAlmostEqual(x, 2 * 20 * math.cos(math.radians(30)))
        self.assertAlmostEqual(y, 20)
        dx, dy, _, _ = VSN.snap_delta(t, (3, 3, 13, 13), 30, 14, 1)
        self.assertEqual(VGR.nearest(t.iso, 3 + dx, 3 + dy), (3 + dx, 3 + dy))


class View(unittest.TestCase):
    def setUp(self):
        import vector
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.v = vector.VectorView(self.tmp.name)
        self.v.resize(1300, 800)
        self.v.show()
        app.processEvents()

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        app.processEvents()
        self.tmp.cleanup()

    def drag(self, a, b, mods=Qt.NoModifier):
        c = self.v.canvas
        for typ, p, btn in ((QEvent.MouseButtonPress, a, Qt.LeftButton), (QEvent.MouseMove, b, Qt.NoButton),
                            (QEvent.MouseButtonRelease, b, Qt.LeftButton)):
            s = QPointF(*c.to_screen(*p))
            held = Qt.NoButton if typ == QEvent.MouseButtonRelease else Qt.LeftButton
            app.sendEvent(c, QMouseEvent(typ, s, QPointF(c.mapToGlobal(s.toPoint())), btn, held, mods))

    def test_menu_dibujar_deshacer_y_reabrir(self):
        v, c = self.v, self.v.canvas
        import actions.bind as AB
        AB.run("vector.view.grid_iso")
        self.assertEqual(v.doc["grid"]["kind"], "iso")
        self.assertTrue(c.view_opt("grid"))
        v._fill_view_menu()
        self.assertTrue(next(a for a in v.view_menu.actions() if a.text() == "Cuadrícula isométrica").isChecked())
        c.set_view_opt("snap_grid", True)
        c.set_view_opt("snap_points", False)
        c.set_tool("line")
        st = VGR.iso(v.doc["grid"])
        a, b = VGR.nearest(st, 100, 100), VGR.nearest(st, 180, 146)
        self.drag((a[0] + 1, a[1] - 1), (b[0] - 1.2, b[1] + .8))
        n = v.doc["children"][-1]["children"][-1] if "children" in v.doc else VM.layers(v.doc)[-1]["children"][-1]
        self.assertAlmostEqual(n["x1"], a[0], places=5)
        self.assertAlmostEqual(n["y2"], b[1], places=5)
        c.grab()
        c.set_rotation(20)                                    # girada y muy alejada: se pinta igual
        c.zoom = 0.02
        c._cache = None
        c.grab()
        p = os.path.join(self.tmp.name, "iso.pfvector")
        VM.save(v.doc, p)
        self.assertEqual(VM.load(p)["grid"], v.doc["grid"])
        v.undo(), v.undo()
        self.assertEqual(v.doc["grid"]["kind"], "rect")

    def test_opciones(self):
        def accept():
            d = self.v._grid_dlg
            d.kind.setCurrentIndex(1)
            d.angle.setCurrentIndex(1)
            d.size_px.setValue(16)
            d.accept()
        QTimer.singleShot(0, accept)
        self.v.grid_dialog()
        self.assertEqual((self.v.doc["grid"]["kind"], self.v.doc["grid"]["angle"], self.v.doc["grid"]["size"]),
                         ("iso", 26.565, 16.0))


if __name__ == "__main__":
    unittest.main()
