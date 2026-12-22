"""Reglas de VECTOR con la vista girada: con giros rectos (90°, 180°, −90°) se ven y miden el eje que toca; con un
giro libre no hay reglas."""
import unittest

import tests._qt_env  # noqa: F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication

import vector_history as VH

APP = QApplication.instance() or QApplication([])


class RulersTest(unittest.TestCase):
    def canvas(self):
        import vector_canvas as VC
        import vector_model as VM
        cv = VC.VectorCanvas()
        cv.resize(800, 600)
        cv.set_document(VM.new_document(), VH.History())
        cv.doc["view"]["rulers"] = True
        cv.zoom, cv.pan = 0.5, [100.0, 50.0]
        return cv

    def ticks(self, cv, top=True):
        import vector_snap as VSN
        step, parts = VSN.ruler_steps(cv.zoom)
        ax = cv._ruler_axes()[0 if top else 1]
        o = dict(zip("xy", cv._origin()))[ax]
        return ax, list(cv._ruler_ticks(ax, 0 if top else 1, o, step / parts, parts, 800 if top else 600))

    def test_free_angle_hides(self):
        cv = self.canvas()
        cv.set_rotation(20)
        self.assertFalse(cv.rulers_fit())
        self.assertIsNone(cv._ruler_hit(100, 5))

    def test_axes_by_angle(self):
        cv = self.canvas()
        for deg, axes in ((0, ("x", "y")), (90, ("y", "x")), (180, ("x", "y")), (-90, ("y", "x"))):
            cv.set_rotation(deg)
            self.assertTrue(cv.rulers_fit(), deg)
            self.assertEqual(cv._ruler_axes(), axes, deg)
            self.assertEqual(cv._ruler_hit(100, 5), "top")
            self.assertFalse(cv.grab().isNull())

    def test_ticks_match_screen(self):
        """Cada marca está donde cae ese valor del eje en la pantalla, también con el valor bajando."""
        cv = self.canvas()
        for deg in (0, 90, 180, -90):
            cv.set_rotation(deg)
            for top in (True, False):
                ax, ticks = self.ticks(cv, top)
                self.assertTrue(ticks, (deg, top))
                o = dict(zip("xy", cv._origin()))[ax]
                for v, s, _major, _half in ticks[:20]:
                    w = cv.to_world(*((s, 10) if top else (10, s)))
                    self.assertAlmostEqual(w[0 if ax == "x" else 1], o + v, delta=1.0 / cv.zoom, msg=(deg, top))
            if deg == 180:     # la regla de arriba baja hacia la derecha
                vals = [v for v, *_ in self.ticks(cv, True)[1]]
                pos = [s for _v, s, *_ in self.ticks(cv, True)[1]]
                self.assertLess(pos[vals.index(max(vals))], pos[vals.index(min(vals))])

    def test_guide_from_ruler_is_parallel_on_screen(self):
        """La guía que se saca de la regla de arriba se ve horizontal en la pantalla, gire como gire la página."""
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        cv = self.canvas()
        for deg, axis in ((0, "y"), (90, "x"), (180, "y")):
            cv.set_rotation(deg)
            cv.drag = None
            ev = QMouseEvent(QMouseEvent.MouseButtonPress, QPointF(300, 5), QPointF(300, 5), Qt.LeftButton,
                             Qt.LeftButton, Qt.NoModifier)
            cv.mousePressEvent(ev)
            self.assertEqual(cv.drag["mode"], "guide", deg)
            self.assertEqual(cv.drag["new"]["axis"], axis, deg)
            cv.drag = None


if __name__ == "__main__":
    unittest.main()
