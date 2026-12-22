"""Historial por acciones en Edits con la vista real: acción del registro, pincelada con el ratón (H2), miniatura
y Ctrl+Z/Ctrl+Y tras reabrir (CO-32/35)."""
import os
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests._history_env import APP, AB, HL, QPoint, _Base, _drag, _pump  # noqa: E402,F401


def _wait(cond, secs: float = 30.0) -> bool:
    t0 = time.time()
    while not cond() and time.time() - t0 < secs:
        APP.processEvents()
        time.sleep(0.01)
    return cond()


class Edits(_Base):
    env = "edits"

    def setUp(self):
        super().setUp()
        import cv2
        import edits
        photos = os.path.join(self.tmp.name, "fotos")
        os.makedirs(photos)
        cv2.imwrite(os.path.join(photos, "a.jpg"),
                    (np.random.default_rng(0).random((200, 300, 3)) * 255).astype(np.uint8))
        self.v = edits.EditsView(os.path.join(self.tmp.name, "cfg"))
        self.v.resize(1400, 900)
        self.v.show()
        self.v.open_folder(photos)
        self.assertTrue(_wait(lambda: self.v.base is not None and self.v.doc is not None and self.v._shown > 0))

    def tearDown(self):
        v = self.v
        v._save_timer.stop()
        v.close()
        v.deleteLater()
        _pump()
        super().tearDown()

    def _idle(self):
        _wait(lambda: self.v._shown >= self.v._req)
        _pump()

    def test_brush_thumbs_and_undo_after_reopen(self):
        v = self.v
        self.assertTrue(AB.run("edits.layer.paint"))                 # con el nombre de la acción
        paint = AB.R.get("edits.layer.paint").name
        self.assertEqual(self.labels()[-1], paint)
        n0 = len(v.doc["layers"])
        v.set_tool("brush")
        _pump()
        r = v.canvas.img_rect
        a = QPoint(int(r.left() + r.width() * 0.3), int(r.top() + r.height() * 0.5))
        b = QPoint(int(r.left() + r.width() * 0.6), int(r.top() + r.height() * 0.5))
        _drag(v.canvas, a, b)                                        # una pincelada con el ratón
        self._idle()
        self.assertEqual(self.labels()[-1], "Pincel")
        strokes = [len(L.get("strokes", [])) for L in v.doc["layers"] if L["kind"] == "paint"]
        self.assertEqual(sum(strokes), 1)
        self.assertTrue(self.cursor()["thumb"])                      # la miniatura, ya con la pincelada
        v.undo()
        self.assertEqual(sum(len(L.get("strokes", [])) for L in v.doc["layers"]), 0)
        self.assertEqual(self.cursor()["label"], paint)
        v.redo()
        self.reopen()
        v.hist, v.hpos = [("Abrir", v.hist[v.hpos][1])], 0          # recién abierta: pila vacía
        v.undo()                                                     # sigue por el historial
        self.assertEqual(sum(len(L.get("strokes", [])) for L in v.doc["layers"]), 0)
        v.undo()
        self.assertEqual(len(v.doc["layers"]), n0 - 1)
        v.redo()
        v.redo()
        self.assertEqual(sum(len(L.get("strokes", [])) for L in v.doc["layers"]), 1)
        self._idle()


if __name__ == "__main__":
    unittest.main()
