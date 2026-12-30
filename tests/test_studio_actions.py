"""STUDIO (S11): acciones en el registro común (actions/studio.py) y su enlace con la ventana (studio_actions)."""
import os
import shutil
import sys
import tempfile
import time
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtGui import QKeySequence, QShortcut  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402

# las teclas que StudioView tenía escritas a mano antes de S11 (no deben cambiar)
OLD_KEYS = {"Ctrl+Z", "Ctrl+Y", "Ctrl+Shift+C", "Ctrl+Shift+V", "Ctrl+'", "\\", "P", "X", "U", "Ctrl+E", "Y", "R",
            "V", "C", "Z", "0", "1", "2", "3", "4", "5", "O", "H"} | {"N"}  # N: encuesta (S6)


def _seq(k):
    return QKeySequence(k).toString(QKeySequence.PortableText)


class Registro(unittest.TestCase):
    def test_valido_y_sin_choques(self):
        acts = R.actions("studio")
        self.assertGreater(len(acts), 25)
        self.assertEqual(R.conflicts(), [])
        keys = {k for a in acts for k in a.keys}
        self.assertEqual(keys, OLD_KEYS)


class Ventana(unittest.TestCase):
    def test_enlazadas_teclas_y_receta(self):
        import studio
        import studio_engine as SE
        tmp = tempfile.mkdtemp()
        try:
            photos = os.path.join(tmp, "fotos")
            os.makedirs(photos)
            cv2.imwrite(os.path.join(photos, "a.jpg"), (np.random.default_rng(0).random((120, 180, 3)) * 255)
                        .astype(np.uint8))
            v = studio.StudioView(os.path.join(tmp, "cfg"))
            self.assertEqual(AB.missing("studio"), [])
            got = sorted(s.key().toString(QKeySequence.PortableText) for s in v.findChildren(QShortcut)
                         if s.key().toString())
            want = sorted(_seq(k) for k in OLD_KEYS | {"Return", "Enter", "Escape"})
            self.assertEqual(got, want)                                  # ni repetidas ni perdidas
            v.open_folder(photos)
            t0 = time.time()
            while (v.cur is None or v.cur.path not in v._proxy) and time.time() - t0 < 30:
                APP.processEvents()
                time.sleep(0.01)
            # Prueba de color por Ctrl+K: lo mismo que el botón «Prueba»
            v._proof_prefs = lambda: {"icc": __file__, "intent": 0, "bpc": True, "paper": False, "gamut": False}
            v._proofed = lambda img, proof: img
            self.assertTrue(AB.run("studio.view.softproof"))
            self.assertTrue(v.b_proof.isChecked())
            self.assertEqual(v._proof["icc"], __file__)
            AB.run("studio.view.softproof")
            self.assertFalse(v.b_proof.isChecked())
            self.assertIsNone(v._proof)
            AB.run("studio.edit.sync_selected")
            self.assertIn("Elige antes en la tira", v.status.text())     # solo está ella: lo dice
            AB.run("studio.rate.unflag")
            self.assertIn("No tenía bandera", v.status.text())
            h = AB.history("studio")
            tok = h.token()
            self.assertTrue(AB.run("studio.develop.bw"))
            self.assertTrue(v.cur.settings["bw"])
            AB.run("studio.rate.stars_4")
            self.assertEqual(v.cur.settings["rating"], 4)
            self.assertTrue(h.rollback(tok))
            self.assertFalse(v.cur.settings["bw"])
            v.undo()                                                     # el rollback es un paso más
            self.assertTrue(v.cur.settings["bw"])
            self.assertIn("a", h.describe())
            AB.run("studio.photo.virtual_copy")
            self.assertEqual(v.cur.copy, 1)
            self.assertFalse(h.rollback(tok))                             # otra foto (la copia): no
            self.assertEqual(SE.list_copies(photos, v.cur.path), [1])
            t0 = time.time()
            while time.time() - t0 < 1.5:
                APP.processEvents()
                time.sleep(0.02)
            v.close()
            v.deleteLater()
            QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
