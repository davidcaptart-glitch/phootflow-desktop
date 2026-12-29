"""El manejo de SolidWorks en la ventana de FORMS, con ratón y teclado de verdad (QTest)."""
import unittest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from actions import bind as AB
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_combine import box


@unittest.skipUnless(P.HAS, P.WHY)
class Forms(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:
        locals()[_n] = None

    def setUp(self):
        super().setUp()
        self.w.change("Bloque", lambda p: box(p, 0, 0, 60, 40, 20), True)
        self.idle()
        self.v.setFocus()
        V.wait(80)

    @property
    def cam(self):
        return self.v.layout3d.cams[self.v.layout3d.active]

    def pull(self, b, mods=Qt.NoModifier, a=(200, 200), z=(260, 240)):
        QTest.mousePress(self.v, b, mods, QPoint(*a))
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent
        self.v.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(*z), QPointF(self.v.mapToGlobal(QPoint(*z))), Qt.NoButton, b, mods))
        QTest.mouseRelease(self.v, b, mods, QPoint(*z))

    def test_a_mitad_de_un_dibujo_se_mira_por_otro_lado(self):
        w = self.w
        w.set_tool("line")
        c = self.v.width() // 2, self.v.height() // 2
        QTest.mouseClick(self.v, Qt.LeftButton, Qt.NoModifier, QPoint(*c))        # D-514: antes de dibujar se elige dónde
        V.wait(600)
        self.assertTrue(w.skt)
        self.assertEqual((w.tool, self.v.draft), ("line", None))
        QTest.mouseClick(self.v, Qt.LeftButton, Qt.NoModifier, QPoint(*c))
        self.assertIsNotNone(self.v.draft)
        was = self.cam.yaw
        self.pull(Qt.MiddleButton)
        self.assertNotEqual(self.cam.yaw, was)
        self.assertIsNotNone(self.v.draft)
        self.assertEqual(len(self.v.draft.pts), 1)
        QTest.mouseClick(self.v, Qt.LeftButton, Qt.NoModifier, QPoint(c[0] + 60, c[1] + 25))       # y el trazo sigue desde donde estaba
        self.assertEqual(len(self.v.draft.pts), 2)

    def test_medir_dice_el_angulo_y_lo_que_separa_las_caras(self):
        """Entre dos caras planas, «Medir» dice también a cuántos grados están o cuántos mm las separan."""
        from render3d.viewer import between
        self.assertEqual(between(((0, 0, 0), (0, 0, 1)), ((5, 5, -8), (0, 0, -1))), {"gap": 8})
        self.assertAlmostEqual(between(((0, 0, 0), (0, 0, 1)), ((5, 0, 0), (3 ** .5 / 2, 0, .5)))["angle"], 120)
        self.assertIsNone(between(None, ((0, 0, 0), (0, 0, 1))))
        w, got = self.w, []
        w.set_tool("dim")
        self.v.measured.connect(got.append)
        top, side = (next(f for f in self.v.shown.faces if round(f["frame"]["n"][k]) == s) for k, s in ((2, 1), (0, 1)))
        self.click(top["center"])
        if not self.v.face_at(*(lambda p: (p.x(), p.y()))(self.at(side["center"]))):
            self.skipTest("esa cara no se ve")
        self.click(side["center"])
        self.assertAlmostEqual(got[-1]["faces"]["angle"], 90)
        self.assertIn("caras a 90°", w.ui.m_much.text())

    def test_el_izquierdo_elige_y_no_gira(self):
        was = self.cam.state()
        self.pull(Qt.LeftButton)
        self.assertEqual(self.cam.state(), was)
        self.click(next(f for f in self.v.shown.faces if round(f["frame"]["n"][2]) == 1)["center"])
        self.assertEqual(len(self.v.chosen_faces()), 1)
        QTest.keyClick(self.v, Qt.Key_8, Qt.ControlModifier)
        V.wait(50)
        f = self.v.chosen_faces()[0]["frame"]["n"]
        self.assertAlmostEqual(float(self.cam.axes()[2] @ [f[0], f[2], -f[1]]), 1, places=5)

    def test_flechas_en_el_lienzo_y_no_en_el_arbol(self):
        was = self.cam.state()
        QTest.keyClick(self.v, Qt.Key_Left)
        V.wait(50)
        self.assertNotEqual(self.cam.state(), was)
        for k, m in ((Qt.Key_Up, Qt.ShiftModifier), (Qt.Key_Down, Qt.ControlModifier), (Qt.Key_Left, Qt.AltModifier), (Qt.Key_Z, Qt.NoModifier)):
            was = self.cam.state()
            QTest.keyClick(self.v, k, m)
            V.wait(30)
            self.assertNotEqual(self.cam.state(), was, k)
        QTest.keyClick(self.v, Qt.Key_1, Qt.ControlModifier)
        V.wait(30)
        self.assertEqual((self.cam.view, self.cam.roll), ("front", 0))
        for _k in range(3):
            QTest.keyClick(self.v, Qt.Key_Up)
        V.wait(30)
        self.assertLess(self.cam.eye()[1], self.cam.target[1])         # por debajo
        t = self.w.ui.tree
        t.setFocus()
        was = self.cam.state()
        QTest.keyClick(t, Qt.Key_Up)
        V.wait(50)
        self.assertEqual(self.cam.state(), was)

    def test_ordenes_y_la_barra_espaciadora(self):
        AB.run("forms.views.iso", external=False)
        self.assertEqual(self.cam.view, "iso")
        from PySide6.QtWidgets import QApplication, QMenu
        AB.run("forms.views.menu", external=False)
        V.wait(80)
        m = QApplication.activePopupWidget()
        self.assertIsInstance(m, QMenu)
        self.assertEqual([a.text().split("\t")[0] for a in m.actions()][:3], ["Alzado", "Alzado posterior", "Perfil izquierdo"])
        self.assertIn("Ctrl+1", m.actions()[0].text())
        m.close()


if __name__ == "__main__":
    unittest.main()
