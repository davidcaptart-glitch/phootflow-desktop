"""STUDIO: lo hecho se deshace, se rehace y sigue ahí al cerrar y volver a abrir la carpeta."""
import os
import shutil
import tempfile
import time
import unittest

import cv2
import numpy as np

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

import studio


class Reopen(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.mkdtemp()
        self.photos = os.path.join(self.tmp, "fotos")
        os.makedirs(self.photos)
        for i in range(2):
            im = np.full((400, 600, 3), 90 + 50 * i, np.uint8)
            cv2.circle(im, (300, 200), 80, (40, 90, 200), -1)
            cv2.imwrite(os.path.join(self.photos, f"dibujo{i}.png"), im)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def open(self):
        v = studio.StudioView(os.path.join(self.tmp, "cfg"))
        v.open_folder(self.photos)
        self.until(lambda: v.cur is not None and v.cur.path in v._proxy and not v.cur.needs_auto_ev)
        return v

    def until(self, fn):
        t = time.time()
        while not fn() and time.time() - t < 30:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(fn())

    def shut(self, v):
        v.close()
        v.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_close_and_open_again(self):
        v = self.open()
        v.rows["contrast"].set_value(35, emit=True)
        self.app.processEvents()
        v.rows["shadows"].set_value(20, emit=True)
        self.app.processEvents()
        self.assertEqual((v.cur.settings["contrast"], v.cur.settings["shadows"]), (35, 20))
        v.undo()
        self.assertEqual(v.cur.settings["shadows"], 0)
        self.assertEqual(v.rows["shadows"].value(), 0)
        v.redo()
        self.assertEqual(v.cur.settings["shadows"], 20)
        v.film.setCurrentRow(1)                                             # la otra foto no lo hereda
        self.until(lambda: v.cur.path.endswith("dibujo1.png"))
        self.assertEqual(v.cur.settings["contrast"], 0)
        v.film.setCurrentRow(0)
        self.app.processEvents()
        v.rows["contrast"].set_value(40, emit=True)                         # y se cierra sin esperar al guardado
        self.shut(v)
        v = self.open()
        self.assertTrue(v.cur.path.endswith("dibujo0.png"))
        self.assertEqual((v.cur.settings["contrast"], v.cur.settings["shadows"]), (40, 20))
        self.assertEqual(v.rows["contrast"].value(), 40)
        self.shut(v)


if __name__ == "__main__":
    unittest.main()
