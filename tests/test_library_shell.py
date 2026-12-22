"""Library como pantalla del Shell (propuesta C aprobada): pestaña, carril marcado y vuelta al módulo."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen, fuentes y la carpeta temporal que se borra al salir)
os.environ["APPDATA"] = tempfile.mkdtemp()   # catálogo y documentos en una carpeta temporal
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestLibraryInShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import entitlements as EN
        cls.qa = A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()
        cls.A = A

    @classmethod
    def tearDownClass(cls):
        scr = getattr(cls.sh, "library_screen", None)
        if scr is not None:
            scr.shutdown()

    def test_screen_tab_and_rail(self):
        import library_ui as LU
        sh = self.sh
        sh.switch(self.A.ENV_VECTOR, quiet=True)
        sh.rail.b_library.click()
        self.assertIsInstance(sh.stack.currentWidget(), LU.LibraryScreen)
        self.assertTrue(sh.rail.b_library.property("active"))
        self.assertIn("library", sh.tabs.tabs)
        self.assertTrue(sh.tabs.tabs["library"].property("active"))
        self.assertTrue(sh.tabs.tabs["library"].name.text().startswith("Library"))
        self.assertFalse(any(b.isChecked() for b in sh.env_btn.values()))
        # la pestaña del módulo vuelve a él; la de Library, a Library (la misma pantalla)
        scr = sh.stack.currentWidget()
        sh.tabs.activated.emit("vector")
        self.assertIs(sh.stack.currentWidget(), sh.vector)
        self.assertFalse(sh.rail.b_library.property("active"))
        self.assertFalse(sh.tabs.tabs["library"].property("active"))
        sh.tabs.activated.emit("library")
        self.assertIs(sh.stack.currentWidget(), scr)
        scr.titleChanged.emit("Library · CD Ribera")
        self.assertEqual(sh.tabs.tabs["library"].name.text(), "Library · CD Ribera")


if __name__ == "__main__":
    unittest.main()
