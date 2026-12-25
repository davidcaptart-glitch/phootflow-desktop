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


class TestGroupCutoutDialog(unittest.TestCase):
    def test_dialog_strokes(self):
        import tests._qt_env  # noqa: F401
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])  # noqa: F841
        import group_cutout_ui as GU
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
            dlg._stroke({"op": "add", "r": 0.05, "pts": [[0.1, 0.1]]})
            self.assertGreater(dlg.alpha()[20, 30], 0.5)
            dlg._undo()
            self.assertEqual(dlg.alpha()[20, 30], 0)
            dlg._accept()
            self.assertEqual(dlg.result.shape, (200, 300, 4))
        finally:
            GC.detect, GC.alpha = old


if __name__ == "__main__":
    unittest.main()
