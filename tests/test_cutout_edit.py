"""Retoque a mano del recorte: lo pintado manda sobre la IA, se ajusta al borde y se deshace. Imágenes sintéticas."""
import unittest

import numpy as np

import cutout_edit as CE


def _scene():
    """Un «jugador» claro (rectángulo) sobre fondo oscuro; la IA lo ha recortado mal por la derecha."""
    rgb = np.full((200, 300, 3), 30, np.uint8)
    rgb[40:180, 100:200] = 220
    ai = np.zeros((200, 300), np.float32)
    ai[40:180, 100:170] = 1.0                          # le falta la parte derecha
    ai[10:20, 10:20] = 1.0                             # y ha metido una mota del fondo
    return rgb, ai


class TestCutoutEdit(unittest.TestCase):
    def test_add_remove_undo(self):
        rgb, ai = _scene()
        ed = CE.MaskEditor(rgb, ai)
        ed.begin(CE.ADD)
        ed.line((185, 60), (185, 160), 12, 0.9)
        ed.end()
        self.assertGreater(ed.alpha()[100, 185], 0.95)
        ed.begin(CE.REMOVE)
        ed.dab(15, 15, 10, 1.0)
        ed.end()
        self.assertLess(ed.alpha()[15, 15], 0.05)
        self.assertEqual(len(ed._undo), 2)                 # un paso por trazo
        ed.undo()
        self.assertGreater(ed.alpha()[15, 15], 0.95)
        ed.undo()
        self.assertLess(ed.alpha()[100, 185], 0.05)
        ed.redo()
        self.assertGreater(ed.alpha()[100, 185], 0.95)
        self.assertTrue((ed.ai == ai).all())               # la IA no se toca

    def test_snap_follows_edge(self):
        rgb, ai = _scene()
        ed = CE.MaskEditor(rgb, ai)
        ed.begin(CE.ADD, CE.SNAP)                           # pinta de más: hasta x=215, fuera del jugador
        ed.line((190, 60), (190, 160), 25, 0.9)
        ed.end()
        a = ed.alpha()
        self.assertGreater(a[110, 192], 0.9)               # dentro del jugador
        self.assertLess(a[110, 210], 0.3)                  # fuera, aunque se pintó: se pega al borde

    def test_toggle_lasso_doubtful(self):
        rgb, ai = _scene()
        objs = [("persona", 0.9, 100 / 300, 40 / 200, 200 / 300, 180 / 200)]
        ed = CE.MaskEditor(rgb, ai, objs, candidate=lambda b: np.ones((b[3] - b[1], b[2] - b[0]), np.float32))
        ed.toggle_at(150, 100)                             # está dentro: sale entero
        self.assertLess(ed.alpha()[100, 150], 0.05)
        ed.toggle_at(150, 100)                             # vuelve a entrar con su caja
        self.assertGreater(ed.alpha()[100, 190], 0.95)
        ed.lasso([(250, 20), (290, 20), (290, 60), (250, 60)], CE.ADD)
        self.assertGreater(ed.alpha()[40, 270], 0.95)
        soft = ai.copy()
        soft[60:120, 20:80] = 0.5
        ed2 = CE.MaskEditor(rgb, soft)
        z = ed2.doubtful(min_px=10)
        self.assertTrue(z and 20 <= z[0][0] <= 80 and 60 <= z[0][1] <= 120)


if __name__ == "__main__":
    unittest.main()
