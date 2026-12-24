"""Repaso como usuario nuevo de EDITS y STUDIO en el Shell real: lo arreglado, con su prueba."""
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
os.environ["APPDATA"] = tempfile.mkdtemp()

import export_visible as EXV  # noqa: E402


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


class ExportSummaryTest(unittest.TestCase):
    """Al acabar de exportar en Studio y Edits se dice cuántas salieron y cuáles no (antes: «Exportadas 4»)."""

    def test_all(self):
        self.assertEqual(EXV.export_summary(4, [], "Edits"), "Exportadas 4 en «Edits».")

    def test_one_failed(self):
        self.assertEqual(EXV.export_summary(4, ["DSC1"], "Studio"),
                         "Exportadas 3 de 4 en «Studio». No se pudo exportar: DSC1.")

    def test_many_failed(self):
        t = EXV.export_summary(9, ["a", "b", "c", "d", "e"], "Edits")
        self.assertEqual(t, "Exportadas 4 de 9 en «Edits». No se pudieron exportar: a, b, c y 2 más.")



class EditsStudioTest(ShellCase):
    def test_damaged_photo(self):
        import edits
        self.assertEqual(edits.open_error(__file__, ValueError("x")),
                         f"No se pudo abrir «{os.path.basename(__file__)}»: el archivo está dañado o no es una foto "
                         "que PhootFlow sepa leer.")
        self.assertIn("se ha movido o borrado", edits.open_error("C:/no/existe.jpg", OSError("x")))
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "rota.jpg"), "wb") as f:
            f.write(b"no es una foto")
        e = self.sh.edits
        self.sh.events.src.setText(d)
        self.sh.switch("edits", quiet=True)
        e.open_folder(d)
        e.open_photo(os.path.join(d, "rota.jpg"))
        self._pump(lambda: "No se pudo" in (e.canvas.msg or ""))
        self.assertEqual(e.canvas.msg, "No se pudo abrir «rota.jpg»: el archivo está dañado o no es una foto que "
                                       "PhootFlow sepa leer.")
        self.assertNotIn("Error", e.canvas.msg)

    def test_bar_stays_for_next_export(self):
        """El temporizador de una exportación acabada no oculta la barra de la siguiente."""
        for v in (self.sh.edits, self.sh.studio):
            v.pb.show()
            v._on_export_progress(1, 1, "Exportadas 1")
            v._on_export_progress(0, 3, "Exportando…")      # la siguiente empieza antes de 2,5 s
            self._pump(lambda: False, 2.8)
            self.assertFalse(v.pb.isHidden(), type(v).__name__)
            v._on_export_progress(3, 3, "Exportadas 3")
            self._pump(lambda: v.pb.isHidden(), 4)
            self.assertTrue(v.pb.isHidden(), type(v).__name__)


if __name__ == "__main__":
    unittest.main()
