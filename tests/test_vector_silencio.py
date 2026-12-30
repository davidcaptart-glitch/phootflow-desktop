"""Ninguna orden de VECTOR se queda callada: si no hay nada que cambiar, lo dice y no apunta un paso vacío."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import vector  # noqa: E402
import vector_model as VM  # noqa: E402


class Silencio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.v = vector.VectorView(self.tmp)
        self.v.new_document(ask=False)
        self.addCleanup(self._close)
        self.c = self.v.canvas
        self.said = []
        self.c.message.connect(self.said.append)
        ns = [VM.rect(40 * i, 0, 20, 20) for i in range(3)]
        lay = self.v.doc["root"]["children"][0]
        self.c.do("Añadir", lambda tx: [tx.append(lay["children"], n) for n in ns])
        self.ids = [n["id"] for n in ns]
        self.c.set_selection(self.ids)
        self.said.clear()

    def _close(self):
        self.v.close()
        self.v.deleteLater()
        app.processEvents()

    def quiet(self, fn, words):
        n = len(self.c.history.undo_stack)
        fn()
        self.assertEqual(len(self.c.history.undo_stack), n)
        self.assertTrue(any(words in s for s in self.said), self.said)

    def test_align_already_there(self):
        self.quiet(lambda: self.c.align("top"), "Ya está alineado")

    def test_distribute_already_there(self):
        self.quiet(lambda: self.c.distribute("h"), "mismo hueco")

    def test_reorder_at_the_end(self):
        self.c.set_selection(self.ids[-1:])
        self.quiet(lambda: self.c.reorder("front"), "delante de todo")
        self.quiet(lambda: self.v._reorder_tree("forward"), "delante de todo")

    def test_width_already_uniform(self):
        import vector_width_ui as VWU
        self.c.do("Trazo", lambda tx: [tx.set(n, "style", dict(n["style"], stroke="#000000", stroke_w=2.0)) for n in self.v.doc["root"]["children"][0]["children"]])
        self.said.clear()
        self.quiet(lambda: VWU.apply(self.v, None), "ya es así")

    def test_already_a_path(self):
        self.c.convert_to_path()
        self.quiet(self.c.convert_to_path, "ya es un trazado")

    def test_align_reference(self):
        self.quiet(lambda: self.v._align_ref(1), "a la mesa")
        self.assertEqual(self.c.align_to, "artboard")


if __name__ == "__main__":
    unittest.main()
