"""Repaso como usuario nuevo de GRAPHICS en el Shell real: lo arreglado, con su prueba."""
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
os.environ["APPDATA"] = tempfile.mkdtemp()


class ShellCase(unittest.TestCase):
    """El Shell real, con todo abierto (sin licencia), para el repaso como usuario nuevo."""

    @classmethod
    def setUpClass(cls):
        import app as A
        import entitlements as EN
        cls.qa = A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()

    @classmethod
    def tearDownClass(cls):
        cls.sh.close()
        cls.sh.deleteLater()

    def _pump(self, cond, timeout=60):
        t = time.time()
        while not cond() and time.time() - t < timeout:
            self.qa.processEvents()
            time.sleep(0.02)


class GraphicsTest(ShellCase):
    def test_graphics_tab_follows_design(self):
        """La pestaña del Shell dice el diseño abierto también al crear otro o renombrarlo (antes, el de al entrar)."""
        from PySide6.QtWidgets import QMessageBox
        g = self.sh.graphics
        self.sh.switch("graphics", quiet=True)
        g.new_design("Story / Reel")
        self.assertEqual(self.sh.tabs.tabs["graphics"].name.text(), "Story / Reel")
        g.name.setText("Cartel Ana")
        g._rename()
        self.assertEqual(self.sh.tabs.tabs["graphics"].name.text(), "Cartel Ana")
        said = []
        old = QMessageBox.warning
        QMessageBox.warning = staticmethod(lambda *a, **k: said.append(a[2]))
        try:
            bad = os.path.join(tempfile.mkdtemp(), "foto.jpg")
            with open(bad, "wb") as f:
                f.write(b"\xff\xd8 no es un dise\xf1o")
            g.open_path(bad)
        finally:
            QMessageBox.warning = old
        self.assertEqual(said, ["«foto.jpg» no es un diseño de GRAPHICS o está dañado: no se ha abierto."])
        self.assertEqual(g.d["name"], "Cartel Ana")


if __name__ == "__main__":
    unittest.main()
