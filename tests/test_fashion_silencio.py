"""Ninguna orden de FASHION se queda callada: si no hay nada que cambiar, lo dice y no apunta un paso vacío."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import fashion  # noqa: E402
import fashion_doc as FD  # noqa: E402
import fashion_garments as FG  # noqa: E402
import fashion_kit_ui as KU  # noqa: E402
import flow_history as FH  # noqa: E402,F401


class Silencio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.v = v = fashion.FashionView(self.tmp.name)
        self.addCleanup(v.deleteLater)
        v.doc = FD.new_project("Prueba")
        self.g = FD.add_garment(v.doc, FG.catalog(self.tmp.name)["tee-classic"])
        v.hist = fashion.GroupedHistory(v.doc)
        v.commit = lambda label, key=None, what="look": v.hist.commit(v.doc, label, key)      # sin malla ni 3D

    def quiet(self, fn, words):
        n = len(self.v.hist.undo_stack)
        fn()
        self.assertEqual(len(self.v.hist.undo_stack), n)
        self.assertIn(words, self.v.saved_lbl.text())

    def test_already_there(self):
        self.quiet(lambda: self.v._move(-1), "ya es la primera")
        self.quiet(self.v._reset_visual, "como viene")
        cid = FD.add_colorway(self.g, "Una")["id"]
        self.v.commit("Guardar")
        self.quiet(lambda: self.v._colorway("apply", cid), "ya lleva esos colores")
        self.quiet(lambda: self.v._colorway("update", cid), "ya tenía")

    def test_colorway_buttons_need_one(self):
        box = KU.ColorwaysBox()
        self.addCleanup(box.deleteLater)
        FD.add_colorway(self.g, "Una")
        box.fill(self.g)
        box.list.setCurrentRow(-1)
        self.assertFalse(any(b.isEnabled() for b in box.need))
        box.list.setCurrentRow(0)
        self.assertTrue(all(b.isEnabled() for b in box.need))


if __name__ == "__main__":
    unittest.main()
