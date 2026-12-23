"""«Volver a FORMS» en VECTOR: solo con el desplegado que acaba de llegar, y con la puerta de siempre (D-275)."""
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication, QMainWindow

import shell_open as SO
import vector_model as VM
from tests.test_forms_view import wait

APP = QApplication.instance() or QApplication([])


class Shell(QMainWindow):
    """Lo mínimo del Shell: la vista de VECTOR y la puerta."""

    def __init__(self, vector):
        super().__init__()
        self.vector, self.env, self.went = vector, "forms", []
        self.setCentralWidget(vector)

    def switch(self, env, quiet=False):
        self.went.append(env)
        self.env = env
        return True

    def open_in(self, *a, **k):
        return SO.open_in(self, *a, **k)


class Volver(unittest.TestCase):
    def setUp(self):
        from vector import VectorView
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.view = VectorView(self.cfg)
        self.shell = Shell(self.view)
        self.addCleanup(self.shell.hide)
        self.shell.resize(1200, 760)
        self.shell.show()
        wait(60)

    def drawing(self, name):
        doc = VM.new_document(300, 200, name)
        path = os.path.join(self.view.dir, name + VM.EXT)
        VM.save(doc, path)
        return path

    def test_it_shows_only_with_that_drawing_and_goes_back(self):
        note = self.view.vx_back
        self.assertTrue(note.isHidden())
        path, other = self.drawing("Caja · desplegado"), self.drawing("Otro")
        self.assertTrue(self.shell.open_in("vector", path, "forms", True))
        wait(60)
        self.assertFalse(note.isHidden())
        self.assertIn("«Caja»", note.text.text())
        self.assertIn("la pieza no cambia", note.text.text())
        self.assertTrue(self.view.canvas.rect().contains(note.geometry()))
        self.view.open_path(other)
        wait(60)
        self.assertTrue(note.isHidden())
        self.view.open_path(path)
        wait(60)
        self.assertFalse(note.isHidden())
        note.back.click()
        self.assertEqual(self.shell.went[-1], "forms")
        self.assertIsNone(SO.trip(self.shell))
        wait(60)
        self.assertTrue(note.isHidden())

    def test_not_from_other_modules(self):
        self.shell.open_in("vector", self.drawing("Caja"), "graphics", True)
        wait(60)
        self.assertTrue(self.view.vx_back.isHidden())


if __name__ == "__main__":
    unittest.main()
