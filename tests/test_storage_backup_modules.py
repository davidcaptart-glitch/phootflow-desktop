"""Copias de seguridad (D-428/D-429), trozo c: los módulos avisan a `storage.hooks.after_save` al guardar su
documento, con la vista real. Lo que hace la copia (cuándo sube, adónde) se prueba en test_storage_backup."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import aislar  # noqa: E402
aislar.activate()
from PySide6.QtWidgets import QApplication  # noqa: E402

import storage.hooks as SH  # noqa: E402

APP = QApplication.instance() or QApplication([])


class Calls(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._orig = SH.after_save
        SH.after_save = lambda files, module, **kw: self.calls.append((list(files), module, kw))
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        SH.after_save = self._orig
        self.tmp.cleanup()


class GraphicsTest(Calls):
    def test_saving_a_design_asks_for_its_copy(self):
        import graphics
        v = graphics.GraphicsView(os.path.join(self.tmp.name, "cfg"))
        try:
            v.d["elements"] = [{"id": "a", "type": "rect", "x": 0, "y": 0, "w": 10, "h": 10, "fill": "#F00"}]
            v.undo_st.append(None)
            v.save_now()
            self.assertEqual(len(self.calls), 1, self.calls)
            path, module = self.calls[0][0][0], self.calls[0][1]
            self.assertEqual(module, "graphics")
            self.assertTrue(os.path.isfile(path) and path.endswith(".json"))
        finally:
            v.save_timer.stop()
            v.close()
            v.deleteLater()


class VectorTest(Calls):
    def test_saving_a_drawing_asks_for_its_copy(self):
        import vector as V
        v = V.VectorView(os.path.join(self.tmp.name, "cfg"))
        try:
            v.path = os.path.join(self.tmp.name, "dibujo.pfvector")
            v.save()
            self.assertEqual([(c[0], c[1]) for c in self.calls], [([v.path], "vector")])
            v.save_now()                                              # sin cambios no se guarda ni se copia
            self.assertEqual(len(self.calls), 1)
        finally:
            v.close()
            v.deleteLater()

    def test_a_failing_copy_never_breaks_saving(self):
        import vector as V

        def boom(*a, **k):
            raise RuntimeError("sin red")
        SH.after_save = boom
        v = V.VectorView(os.path.join(self.tmp.name, "cfg"))
        try:
            v.path = os.path.join(self.tmp.name, "dibujo.pfvector")
            v.save()
            self.assertTrue(os.path.isfile(v.path))
            self.assertEqual(v.st_msg.text(), "Guardado")
        finally:
            v.close()
            v.deleteLater()


if __name__ == "__main__":
    unittest.main()
