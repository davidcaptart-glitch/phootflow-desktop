"""VECTOR: nodo raster (ILLUSTRATION STUDIO fase 1b) — píxeles, historial, guardar y pintar."""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

import vector_history as VH  # noqa: E402
import vector_raster as VRA  # noqa: E402
from draw.input import Sample  # noqa: E402


def stroke(n, pts, brush=None, color="#FF0000", erase=False):
    st = VRA.begin(n, brush or {"size": 12, "hardness": 1}, color, erase)
    st.add([Sample(x, y, 1.0) for x, y in pts])
    VRA.flushed(n, st.flush())
    return st.end()


class TestRaster(unittest.TestCase):
    def setUp(self):
        VRA.forget()

    def test_make_and_coords(self):
        n = VRA.make(100, 50, 800, 600, scale=0.5)
        self.assertEqual(n["type"], "raster")
        self.assertEqual(VRA.local_to_px(n, 110, 60), (20.0, 20.0))
        m = [2, 0, 0, 2, 10, 0]   # el nodo escalado ×2 y movido en el mundo
        self.assertEqual(VRA.world_to_px(n, m, 10 + 2 * 110, 2 * 60), (20.0, 20.0))
        self.assertAlmostEqual(VRA.px_scale(m, n), 1.0)

    def test_history_undo_redo(self):
        n = VRA.make(0, 0, 500, 500)
        h = VH.History()
        e1 = stroke(n, [(10, 10), (200, 10)])
        with h.begin("Pintar") as tx:
            VRA.commit(tx, n, e1)
        first = VRA.pixels(n).surface.read(0, 0, 256, 256).copy()
        self.assertEqual(n["rev"], 1)
        self.assertIsNotNone(n["bounds"])
        e2 = stroke(n, [(10, 10), (200, 200)], color="#0000FF")
        with h.begin("Pintar") as tx:
            VRA.commit(tx, n, e2)
        h.undo()
        np.testing.assert_array_equal(VRA.pixels(n).surface.read(0, 0, 256, 256), first)
        self.assertEqual(n["rev"], 1)
        h.undo()
        self.assertEqual(VRA.pixels(n).surface.tiles, {})
        self.assertIsNone(n["bounds"])
        h.redo()
        h.redo()
        self.assertEqual(n["rev"], 2)
        self.assertGreater(VRA.alpha_at(n, 100, 100), 200)

    def test_cancelled_transaction_restores(self):
        n = VRA.make(0, 0, 100, 100)
        h = VH.History()
        e = stroke(n, [(10, 10), (60, 10)])
        tx = h.begin("Pintar")
        VRA.commit(tx, n, e)
        tx.cancel()
        self.assertEqual(VRA.pixels(n).surface.tiles, {})

    def test_save_and_reload(self):
        with tempfile.TemporaryDirectory() as d:
            n = VRA.make(0, 0, 600, 300)
            stroke(n, [(-50, 20), (400, 280)], {"size": 30, "hardness": 0.5, "opacity": 0.6}, "#336699")
            before = VRA.pixels(n).surface.read(-60, 0, 420, 300).astype(int)
            self.assertGreater(VRA.save(n, d), 1)
            self.assertTrue(n["src"].startswith(d))
            self.assertEqual(VRA.save(n, d), 0)          # nada nuevo
            VRA.forget()
            after = VRA.pixels(n).surface.read(-60, 0, 420, 300).astype(int)
            self.assertLessEqual(int(np.abs(after - before).max()), 2)   # alfa normal en disco: ±1–2
            # borrar todo y guardar quita los archivos
            st = VRA.begin(n, {"size": 900, "hardness": 1}, erase=True)
            st.add([Sample(200, 150, 1.0)])
            VRA.flushed(n, st.flush())
            e = st.end()
            VRA.pixels(n).touch(list(e.keys()))
            VRA.save(n)
            self.assertEqual([f for f in os.listdir(n["src"]) if f.endswith(".png")], [])

    def test_damaged_tile_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            n = VRA.make(0, 0, 10, 10)
            n["src"] = d
            with open(os.path.join(d, "0_0.png"), "wb") as f:
                f.write(b"no es un png")
            with open(os.path.join(d, "nada.txt"), "w") as f:
                f.write("x")
            self.assertEqual(VRA.pixels(n).surface.tiles, {})

    def test_flatten(self):
        n = VRA.make(0, 0, 300, 300)
        stroke(n, [(20, 20), (120, 20)], color="#00FF00")
        img, box = VRA.flatten(n)
        self.assertEqual(img.shape[:2], (box[3] - box[1], box[2] - box[0]))
        self.assertEqual(tuple(img[img.shape[0] // 2, img.shape[1] // 2]), (0, 255, 0, 255))

    def test_qt_paint(self):
        from PySide6.QtGui import QImage, QPainter, QTransform
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        n = VRA.make(0, 0, 300, 300)
        stroke(n, [(20, 40), (280, 40)], {"size": 20, "hardness": 1}, "#FF0000")
        img = QImage(300, 300, QImage.Format_ARGB32_Premultiplied)
        img.fill(0xFFFFFFFF)
        p = QPainter(img)
        p.setTransform(QTransform())
        VRA.paint(p, n)
        p.end()
        c = img.pixelColor(150, 40)
        self.assertEqual((c.red(), c.green(), c.blue()), (255, 0, 0))
        c = img.pixelColor(150, 150)
        self.assertEqual((c.red(), c.green(), c.blue()), (255, 255, 255))
        # cambiar la tesela cambia la imagen en caché (versión)
        stroke(n, [(20, 150), (280, 150)], {"size": 20, "hardness": 1}, "#0000FF")
        img.fill(0xFFFFFFFF)
        p = QPainter(img)
        VRA.paint(p, n)
        p.end()
        self.assertEqual(img.pixelColor(150, 150).blue(), 255)


class TestDocument(unittest.TestCase):
    def setUp(self):
        VRA.forget()

    def test_duplicate_gets_own_folder(self):
        import copy
        with tempfile.TemporaryDirectory() as d:
            n = VRA.make(0, 0, 300, 300)
            stroke(n, [(20, 20), (200, 20)])
            VRA.save(n, d)
            dup = copy.deepcopy(n)
            dup["id"] = "r_copia"
            VRA.save(dup, d)
            self.assertTrue(dup["src"].endswith("r_copia"))
            self.assertNotEqual(dup["src"], n["src"])
            self.assertEqual(sorted(os.listdir(dup["src"])), sorted(os.listdir(n["src"])))

    def test_model_geometry_svg(self):
        import vector_geom as VG
        import vector_model as VM
        import vector_svg as VS
        doc = VM.new_document()
        lay = VM.layers(doc)[0]
        n = VRA.make(10, 20, 300, 300, scale=0.5)
        lay["children"].append(n)
        VM.normalize(doc)
        self.assertNotIn("style", n)
        self.assertEqual(VG.shape_subs(n), [])                 # sin pintar: sin caja
        with VH.History().begin("Pintar") as tx:
            VRA.commit(tx, n, stroke(n, [(20, 20), (100, 20)], {"size": 10, "hardness": 1}))
        b = VG.world_bbox(doc, n["id"])
        self.assertTrue(b and 10 + 10 * 0.5 <= b[0] + 5 and b[2] <= 10 + 110 * 0.5 + 1)
        self.assertEqual(VG.baked(dict(n, transform=[2, 0, 0, 2, 0, 0])), {})   # los píxeles no se hornean
        svg = VS.to_svg(doc)
        self.assertIn('data-pf-type="raster"', svg)
        self.assertIn("data:image/png;base64,", svg)


class TestCanvas(unittest.TestCase):
    """La herramienta Pintar en el lienzo de Vector: trazo, caché en tres partes y deshacer."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_paint_tool_on_canvas(self):
        import vector_canvas as VC
        import vector_model as VM
        VRA.forget()
        doc = VM.new_document()
        cv = VC.VectorCanvas()
        cv.resize(800, 600)
        h = VH.History()
        cv.set_document(doc, h)
        cv.zoom, cv.pan = 1.0, [0.0, 0.0]
        cv.set_tool("paint")
        a = doc["artboards"][0]
        x, y = a["x"] + 50, a["y"] + 50
        rt = cv.raster
        rt.set_brush("ink")
        self.assertTrue(rt.press(x, y, Sample(x, y, 1.0)))
        self.assertTrue(rt.active)
        self.assertIsNotNone(rt.below)
        for i in range(1, 20):
            rt.move(x + i * 5, y, Sample(x + i * 5, y, 1.0))
        cv.grab()                                              # pinta con la caché en tres partes
        rt.release()
        self.assertFalse(rt.active)
        nodes = VRA.raster_nodes(doc)
        self.assertEqual(len(nodes), 1)
        n = nodes[0]
        self.assertGreater(VRA.alpha_at(n, *VG_local(doc, n, x + 40, y)), 200)
        h.undo()                                               # un paso: el trazo y el nodo nuevo
        cv.touch()
        self.assertEqual(VRA.raster_nodes(doc), [])
        h.redo()
        cv.touch()
        self.assertEqual(len(VRA.raster_nodes(doc)), 1)
        cv.grab()
        # segundo trazo en el mismo nodo (no crea otro)
        rt.press(x, y + 30, Sample(x, y + 30, 1.0))
        rt.release()
        self.assertEqual(len(VRA.raster_nodes(doc)), 1)


class TestViewRotation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def canvas(self):
        import vector_canvas as VC
        import vector_model as VM
        cv = VC.VectorCanvas()
        cv.resize(800, 600)
        cv.set_document(VM.new_document(), VH.History())
        cv.zoom, cv.pan = 0.5, [100.0, 50.0]
        return cv

    def test_round_trip_and_centre(self):
        cv = self.canvas()
        centre = cv.to_world(400, 300)
        cv.set_rotation(30)
        w = cv.to_world(400, 300)
        self.assertAlmostEqual(w[0], centre[0], places=6)    # gira alrededor del centro de la vista
        self.assertAlmostEqual(w[1], centre[1], places=6)
        for sx, sy in ((0, 0), (123, 456), (800, 600)):
            x, y = cv.to_world(sx, sy)
            bx, by = cv.to_screen(x, y)
            self.assertAlmostEqual(bx, sx, places=6)
            self.assertAlmostEqual(by, sy, places=6)
        import vector_geom as VG
        self.assertEqual([round(v, 9) for v in VG.apply(cv.view(), *cv.to_world(10, 20))], [10, 20])
        cv.set_rotation(390)
        self.assertAlmostEqual(cv.rotation, 30)
        cv.set_rotation(0)
        self.assertEqual(cv.rotation, 0.0)

    def test_zoom_anchor_and_pan(self):
        cv = self.canvas()
        cv.set_rotation(-45)
        before = cv.to_world(200, 100)
        cv.set_zoom(2.0, (200, 100))
        after = cv.to_world(200, 100)
        self.assertAlmostEqual(before[0], after[0], places=6)
        self.assertAlmostEqual(before[1], after[1], places=6)
        # desplazar con el ratón mueve el dibujo con el ratón aunque la vista esté girada
        w = cv.to_world(300, 300)
        ux, uy = cv._unrotate(40, -10)
        cv.pan = [cv.pan[0] + ux, cv.pan[1] + uy]
        s = cv.to_screen(*w)
        self.assertAlmostEqual(s[0], 340, places=6)
        self.assertAlmostEqual(s[1], 290, places=6)

    def test_paints_rotated(self):
        cv = self.canvas()
        cv.doc["view"]["grid"] = True
        cv.doc["guides"] = [{"id": "g1", "axis": "x", "pos": 100.0}]
        cv.set_rotation(20)
        img = cv.grab()                                         # mesas, cuadrícula, guías y sin reglas
        self.assertFalse(img.isNull())
        self.assertIsNone(cv._ruler_hit(5, 5))


def VG_local(doc, n, wx, wy):
    import vector_geom as VG
    return VG.apply(VG.inv(VG.world_matrix(doc, n["id"])), wx, wy)


class TestStabilizerMoved(unittest.TestCase):
    def test_same_behaviour(self):
        from draw.stabilize import Stabilizer
        s = Stabilizer(2)
        out = [s.add(i, 0, 1.0) for i in range(6)]
        self.assertAlmostEqual(out[-1][0], 3.0)
        self.assertEqual(len(s.finish()), 4)


if __name__ == "__main__":
    unittest.main()
