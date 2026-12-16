"""Curva de puntos y curvas por canal de Studio (S2): motor, presets de Lightroom y editor."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env as QE  # noqa: E402
import studio_engine as SE  # noqa: E402


def hue(y):
    lab = SE.to_oklab(SE._lin(y))
    return np.arctan2(lab[..., 2], lab[..., 1]), np.hypot(lab[..., 1], lab[..., 2])


class Motor(unittest.TestCase):
    def setUp(self):
        self.y = np.random.default_rng(0).random((30, 40, 3)).astype(np.float32) * 0.8 + 0.1

    def test_monotona_y_pasa_por_los_puntos(self):
        pts = [[0, 0.05], [0.3, 0.2], [0.6, 0.7], [1, 0.95]]
        lut = SE.curve_lut(pts, 1001)
        self.assertTrue((np.diff(lut) >= -1e-7).all())
        for x, y in pts:
            self.assertAlmostEqual(float(lut[int(round(x * 1000))]), y, places=3)

    def test_identidad_no_cambia_nada(self):
        s = SE.new_settings()
        self.assertTrue(all(SE.is_identity(s[k]) for k in SE.CURVE_KEYS))
        np.testing.assert_array_equal(SE.point_curves(self.y, s), self.y)

    def test_la_maestra_conserva_el_tono(self):
        s = {"curve_pts": [[0, 0], [0.3, 0.2], [0.7, 0.85], [1, 1]]}
        h0, c0 = hue(self.y)
        h1, _ = hue(SE.point_curves(self.y, s))
        d = np.abs(np.angle(np.exp(1j * (h1 - h0))))[c0 > 0.03]
        self.assertLess(float(np.degrees(d).mean()), 2.0)

    def test_por_canal_solo_toca_su_canal(self):
        o = SE.point_curves(self.y, {"curve_r": [[0, 0], [0.5, 0.7], [1, 1]]})
        np.testing.assert_array_equal(o[..., 1:], self.y[..., 1:])
        self.assertGreater(float(o[..., 0].mean()), float(self.y[..., 0].mean()))

    def test_en_el_revelado(self):
        lin = SE._lin(self.y)
        a = SE.render(lin, SE.new_settings(sharpen=0, nr_color=0))
        b = SE.render(lin, SE.new_settings(sharpen=0, nr_color=0, curve_pts=[[0, 0], [0.5, 0.65], [1, 1]]))
        self.assertGreater(float(b.mean()), float(a.mean()) + 0.03)

    def test_puntos_sucios(self):
        self.assertEqual(SE.clean_points([[0.5, 0.5]]), SE.IDENTITY)
        self.assertEqual(SE.clean_points([[1.2, 1], [-1, 0], [0.5, "x"]]), [[0.0, 0.0], [1.0, 1.0]])


class Lightroom(unittest.TestCase):
    def test_xmp_y_lrtemplate(self):
        xmp = ('<rdf:Description xmlns:crs="c"><crs:ToneCurvePV2012><rdf:Seq><rdf:li>0, 20</rdf:li>'
               '<rdf:li>128, 140</rdf:li><rdf:li>255, 255</rdf:li></rdf:Seq></crs:ToneCurvePV2012>'
               '<crs:ToneCurvePV2012Green><rdf:Seq><rdf:li>0, 0</rdf:li><rdf:li>255, 255</rdf:li></rdf:Seq>'
               '</crs:ToneCurvePV2012Green></rdf:Description>')
        s, _, ignored = SE.lightroom_to_settings(xmp)
        self.assertAlmostEqual(s["curve_pts"][0][1], 20 / 255, places=4)
        self.assertNotIn("curve_g", s)  # la diagonal no se trae
        self.assertEqual(ignored, 0)
        lr = 's = { value = { settings = { ToneCurvePV2012Blue = { 0, 10, 255, 240, }, }, }, }'
        s, _, _ = SE.lightroom_to_settings(lr)
        self.assertAlmostEqual(s["curve_b"][1][1], 240 / 255, places=4)


class Editor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QE.app()

    def test_anadir_mover_y_quitar(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        import studio as ST
        ed = ST.CurveEditor()
        ed.resize(260, 240)
        ed.show()
        got = []
        ed.changed.connect(lambda k, pts, fin: got.append((k, pts, fin)))
        a = ed.area
        p = ed._to_px(0.5, 0.5)
        QTest.mousePress(a, Qt.LeftButton, Qt.NoModifier, QPoint(int(p.x()), int(p.y())))
        q = ed._to_px(0.5, 0.7)
        QTest.mouseMove(a, QPoint(int(q.x()), int(q.y())))
        QTest.mouseRelease(a, Qt.LeftButton, Qt.NoModifier, QPoint(int(q.x()), int(q.y())))
        k, pts, fin = got[-1]
        self.assertEqual((k, fin, len(pts)), ("curve_pts", True, 3))
        self.assertAlmostEqual(pts[1][1], 0.7, delta=0.03)
        QTest.mouseClick(a, Qt.RightButton, Qt.NoModifier, QPoint(int(q.x()), int(q.y())))
        self.assertEqual(len(got[-1][1]), 2)
        ed.set_channel("curve_r")
        p = ed._to_px(0.25, 0.25)
        QTest.mouseClick(a, Qt.LeftButton, Qt.NoModifier, QPoint(int(p.x()), int(p.y())))
        self.assertEqual(got[-1][0], "curve_r")
        ed.set_settings({"curve_g": [[0, 0], [0.4, 0.6], [1, 1]]})
        self.assertTrue(ed.btns["curve_g"].text().endswith("•"))
        ed.grab()  # se dibuja sin errores


if __name__ == "__main__":
    unittest.main()
