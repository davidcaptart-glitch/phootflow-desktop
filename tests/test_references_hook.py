"""Panel de Referencias en Graphics, Vector, Flow y Fashion (`references_hook`): a la derecha, plegado, con el
tablero de la sesión del Shell, el calco en Vector y Graphics, y al cambiar de sesión todos pasan a su tablero."""
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

os.environ["APPDATA"] = tempfile.mkdtemp()   # ni los documentos ni las referencias de verdad

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, tempfile.mkdtemp())


class TestReferencesHook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])
        import references_hook as RH
        cls.RH = RH
        cls.session = tempfile.mkdtemp()
        cls.shell = SimpleNamespace(folder=cls.session)
        import graphics
        import graphics_layout as GRL
        import vector
        import vector_layout as VXL
        import flow
        import flow_layout as FLL
        import fashion
        import fashion_layout as FAL
        cls.views = {}
        g = graphics.GraphicsView(tempfile.mkdtemp())
        GRL.install(g, cls.shell)
        cls.views["graphics"] = g
        v = vector.VectorView(tempfile.mkdtemp())
        VXL.install(v, cls.shell)
        cls.views["vector"] = v
        f = flow.FlowView(tempfile.mkdtemp())
        FLL.install(f, cls.shell)
        cls.views["flow"] = f
        fa = fashion.FashionView(tempfile.mkdtemp())
        FAL.install(fa, cls.shell)
        cls.views["fashion"] = fa
        for w in cls.views.values():
            w.resize(1440, 860)
            w.show()
        cls.qa.processEvents()
        for env, w in cls.views.items():
            setattr(cls.shell, env, w)

    def test_panel_right_folded_with_session_board(self):
        for env, v in self.views.items():
            with self.subTest(env):
                self.assertIsNotNone(v.refs)
                self.assertEqual(v.refs.module, env)
                self.assertFalse(v.refs_fold.is_open())       # plegado por defecto
                self.assertEqual(os.path.normcase(v.refs.board.project or ""),
                                 os.path.normcase(os.path.abspath(self.session)))

    def test_calco_reaches_vector_and_graphics(self):
        calls = []
        for env in ("graphics", "vector"):
            v = self.views[env]
            v.set_calco = lambda p, r, env=env: calls.append((env, p, r))
        # la conexión llama a v.set_calco en el momento: vale la sustitución de arriba
        for env in ("graphics", "vector"):
            self.views[env].refs.calcoRequested.emit("C:/x.png", "r1")
        self.assertEqual(sorted(c[0] for c in calls), ["graphics", "vector"])

    def test_vector_tab_folds_references_too(self):
        self.assertIn(self.views["vector"].refs_fold, self.views["vector"].fold_panels)

    def test_new_session_moves_every_board(self):
        other = tempfile.mkdtemp()
        self.shell.folder = other
        try:
            self.RH.sync_all(self.shell)
            for env in ("vector", "flow", "fashion"):
                with self.subTest(env):
                    self.assertEqual(os.path.normcase(self.views[env].refs.board.project or ""),
                                     os.path.normcase(os.path.abspath(other)))
        finally:
            self.shell.folder = self.session
            self.RH.sync_all(self.shell)


if __name__ == "__main__":
    unittest.main()
