"""Recorte de grupo (group_cutout): las piezas que no necesitan los modelos, con imágenes sintéticas."""
import unittest

import numpy as np

import group_cutout as GC
from smartcrop import BALL, PERSON


def _team(n=6, w=1200, h=800):
    """Personas en dos filas como cajas normalizadas."""
    objs = []
    for row, y0 in ((0, 0.2), (1, 0.5)):
        for k in range(n // 2):
            x0 = 0.08 + k * 0.28
            objs.append([PERSON, 0.9, x0, y0, x0 + 0.14, y0 + 0.4])
    objs.append([BALL, 0.6, 0.45, 0.85, 0.5, 0.93])
    return objs


class TestGroupCutout(unittest.TestCase):
    def test_tiles_cover_everyone(self):
        w, h = 1200, 800
        objs = _team()
        ts = GC.tiles(objs, w, h)
        self.assertTrue(ts)
        self.assertLess(len(ts), len(objs))           # menos pasadas que una por persona
        for _, x0, y0, x1, y1 in GC._boxes_px(objs, w, h, 0.0):
            self.assertTrue(any(tx0 <= x0 and ty0 <= y0 and tx1 >= x1 and ty1 >= y1
                                for _, tx0, ty0, tx1, ty1 in ts), (x0, y0, x1, y1))

    def test_keep_group_drops_far_blobs(self):
        w, h = 400, 300
        a = np.zeros((h, w), np.float32)
        a[100:200, 100:150] = 1                      # una persona
        a[10:30, 350:390] = 1                        # una mancha lejos
        objs = [[PERSON, 0.9, 100 / w, 100 / h, 150 / w, 200 / h]]
        out = GC._keep_group(a, objs)
        self.assertEqual(out[150, 120], 1)
        self.assertEqual(out[20, 370], 0)

    def test_decontaminate_removes_fringe(self):
        h, w = 80, 80
        bg = np.array([0, 200, 0], np.float32)       # fondo verde
        fg = np.array([200, 30, 30], np.float32)     # camiseta roja
        a = np.zeros((h, w), np.float32)
        a[:, 40:] = 1
        a[:, 38:40] = 0.5                            # borde a medias
        rgb = (fg * a[..., None] + bg * (1 - a[..., None])).astype(np.uint8)
        out = GC.decontaminate(rgb, a)
        edge = out[40, 38].astype(float)
        self.assertLess(edge[1], 80)                 # sin el verde del fondo
        self.assertGreater(edge[0], 150)

    def test_measure(self):
        w, h = 400, 300
        a = np.zeros((h, w), np.float32)
        a[50:250, 50:350] = 1
        a[120:180, 150:200] = 0                      # un hueco entre piernas
        objs = [[PERSON, 0.9, 60 / w, 60 / h, 200 / w, 240 / h], [PERSON, 0.9, 210 / w, 60 / h, 340 / w, 240 / h],
                [PERSON, 0.9, 0.9, 0.0, 1.0, 0.1]]   # alguien fuera del recorte
        m = GC.measure(a, objs)
        self.assertEqual((m["people"], m["people_in"]), (3, 2))
        self.assertEqual(m["holes"], 1)

    def test_without_models(self):
        """Sin modelos no se cae: sin IA, alfa vacío (quien llama avisa)."""
        rgb = np.full((60, 80, 3), 128, np.uint8)
        old = GC._isnet, GC._people
        GC._isnet = GC._people = lambda rgb: None
        try:
            a = GC.alpha(rgb, objs=[])
        finally:
            GC._isnet, GC._people = old
        self.assertEqual(a.shape, (60, 80))
        self.assertEqual(float(a.max()), 0.0)


class TestClean(unittest.TestCase):
    def test_body_solid_gaps_kept_floor_removed(self):
        h, w = 600, 800
        rgb = np.zeros((h, w, 3), np.uint8)
        rgb[:] = (60, 60, 70)                                   # pared
        rgb[450:] = (200, 150, 70)                              # parqué
        a = np.zeros((h, w), np.float32)
        a[100:560, 200:330] = 1                                 # dos «personas» con un hueco de verdad entre ellas
        a[100:560, 430:560] = 1
        rgb[100:560, 200:330] = (30, 90, 200)
        rgb[100:560, 430:560] = (30, 90, 200)
        a[300:340, 240:290] = 0.45                              # brazo a medias
        a[210:218, 480:488] = 0.0                               # agujero pequeño (rodilla)
        a[520:560, 330:430] = 1.0                               # el suelo entre los pies, colado
        rgb[520:560, 330:430] = (200, 150, 70)
        objs = [(GC.PERSON, 0.9, 200 / w, 100 / h, 330 / w, 560 / h), (GC.PERSON, 0.9, 430 / w, 100 / h, 560 / w, 560 / h)]
        self.assertGreater(GC.inner_semi(a), 0.001)
        out = GC.clean(rgb, a, objs)
        self.assertLess(GC.inner_semi(out), 0.0005)
        self.assertEqual(out[320, 265], 1.0)                    # el brazo, opaco
        self.assertEqual(out[214, 484], 1.0)                    # la rodilla, sin agujero
        self.assertLess(out[540, 380], 0.05)                    # el suelo entre los pies, fuera
        self.assertLess(out[300, 380], 0.05)                    # el hueco entre las dos, vacío
        b = np.zeros((h, w), np.float32)
        b[100:560, 200:560] = 1
        b[250:330, 320:440] = 0                                 # hueco grande rodeado (brazos en jarras): se queda
        rgb2 = rgb.copy()
        rgb2[100:560, 200:560] = (30, 90, 200)
        rgb2[250:330, 320:440] = (60, 60, 70)
        self.assertLess(GC.clean(rgb2, b, objs[:1])[290, 380], 0.05)


class TestGroupCutoutDialog(unittest.TestCase):
    def test_on_poster_is_only_a_view(self):
        import tests._qt_env  # noqa: F401
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])  # noqa: F841
        import group_cutout_ui as GU
        rgb = np.full((200, 300, 3), 120, np.uint8)
        a0 = np.zeros((200, 300), np.float32)
        a0[50:150, 100:200] = 1
        poster = np.zeros((200, 300, 3), np.uint8)
        poster[..., 1] = 200
        old = GC.detect
        GC.detect = lambda rgb: [[PERSON, 0.9, 1 / 3, 0.25, 2 / 3, 0.75]]
        try:
            dlg = GU.GroupCutoutDialog(None, rgb, sync=True, base=a0, poster=poster)
        finally:
            GC.detect = old
        self.assertEqual(dlg.back.currentData(), "poster")
        self.assertEqual(int(dlg.canvas._bg[10, 10, 1]), 200)          # se ve el cartel detrás
        out = dlg._rgba(True)
        self.assertTrue(np.array_equal(out[..., 3] > 127, a0 > 0.5))   # la máscara, la de siempre
        self.assertEqual(int(out[10, 10, 1]), int(rgb[10, 10, 1]))      # y el color, el de la foto

    def test_dialog_strokes(self):
        import tests._qt_env  # noqa: F401
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])  # noqa: F841
        import group_cutout_ui as GU
        from PySide6.QtCore import Qt
        rgb = np.full((200, 300, 3), 120, np.uint8)
        a0 = np.zeros((200, 300), np.float32)
        a0[50:150, 100:200] = 1
        old = GC.detect, GC.alpha
        GC.detect = lambda rgb: [[PERSON, 0.9, 1 / 3, 0.25, 2 / 3, 0.75]]
        GC.alpha = lambda rgb, objs=None, *a, **k: a0.copy()
        try:
            dlg = GU.GroupCutoutDialog(None, rgb, sync=True)
            QApplication.processEvents()
            self.assertIn("1 de 1 personas", dlg.info.text())
            import cutout_edit as CE
            dlg._paint_test(30, 20, 12, CE.ADD)
            self.assertGreater(dlg.alpha()[20, 30], 0.5)
            dlg._undo()
            self.assertEqual(dlg.alpha()[20, 30], 0)
            dlg._kind("touch")
            from PySide6.QtCore import QPoint
            from PySide6.QtTest import QTest
            dlg.resize(1000, 700)
            dlg.show()
            QApplication.processEvents()
            dlg.canvas.fit()
            c = dlg.canvas
            QTest.mouseClick(c, Qt.LeftButton, pos=QPoint(int(c.off.x() + 150 * c.scale), int(c.off.y() + 100 * c.scale)))
            self.assertLess(dlg.alpha()[100, 150], 0.05)                 # tocar a la persona la saca entera
            self.assertGreaterEqual(dlg.minimumSizeHint().width(), 0)
            self.assertLessEqual(dlg.sizeHint().width(), 1280)          # cabe en una pantalla de 11"
            dlg._accept()
            self.assertEqual(dlg.result.shape, (200, 300, 4))
        finally:
            GC.detect, GC.alpha = old


class TestBrushPen(unittest.TestCase):
    """El pincel con un lápiz inventado (la tableta de David llega por Windows Ink): falta probarlo con la suya."""

    def setUp(self):
        from tests.test_pen_touch import APP  # noqa: F401
        import cutout_edit as CE
        from cutout_brush_ui import BrushCanvas
        rgb = np.full((300, 400, 3), 60, np.uint8)
        self.ed = CE.MaskEditor(rgb, np.zeros((300, 400), np.float32))
        self.c = BrushCanvas()
        self.c.resize(800, 600)
        self.c.set_back("black")
        self.c.set_editor(self.ed)
        self.c.show()
        self.c.fit()
        self.addCleanup(self.c.close)

    def scr(self, x, y):
        return self.c.off.x() + x * self.c.scale, self.c.off.y() + y * self.c.scale

    def test_pen_adds_rubber_removes(self):
        from tests.test_pen_touch import RUBBER, line
        line(self.c, self.scr(50, 150), self.scr(350, 150))
        a = self.ed.alpha()
        self.assertGreater(a[150, 300], 0.9)
        self.assertLess(a[150, 20], 0.05)
        self.assertGreater((a[:, 300] > 0.5).sum(), (a[:, 60] > 0.5).sum())   # más presión al final = más ancho
        line(self.c, self.scr(200, 100), self.scr(200, 200), dev=RUBBER)
        self.assertLess(self.ed.alpha()[150, 200], 0.05)
        self.assertEqual(len(self.ed._undo), 2)

    def test_fingers_move_and_zoom_never_paint(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest
        from tests.test_pen_touch import SCREEN
        s0 = self.c.scale
        QTest.touchEvent(self.c, SCREEN).press(0, QPoint(300, 300)).commit()
        QTest.touchEvent(self.c, SCREEN).move(0, QPoint(340, 300)).commit()
        QTest.touchEvent(self.c, SCREEN).release(0, QPoint(340, 300)).commit()
        self.assertFalse(self.ed.edited())                              # la mano apoyada no pinta
        QTest.touchEvent(self.c, SCREEN).press(0, QPoint(300, 300)).press(1, QPoint(400, 300)).commit()
        QTest.touchEvent(self.c, SCREEN).move(0, QPoint(250, 300)).move(1, QPoint(450, 300)).commit()
        QTest.touchEvent(self.c, SCREEN).release(0, QPoint(250, 300)).release(1, QPoint(450, 300)).commit()
        self.assertGreater(self.c.scale, s0 * 1.5)
        self.assertFalse(self.ed.edited())
        from PySide6.QtCore import QPointF
        s1, o1 = self.c.scale, self.c.off.x()
        self.assertTrue(self.c.tablet_gesture(QPointF(400, 300), 30, 0, 1.0))   # el puente de la tableta
        self.assertAlmostEqual(self.c.off.x(), o1 + 30)
        self.c.tablet_gesture(QPointF(400, 300), 0, 0, 2.0)
        self.assertAlmostEqual(self.c.scale, s1 * 2)


if __name__ == "__main__":
    unittest.main()
