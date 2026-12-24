"""Repaso como usuario nuevo de FLOW en el Shell real: lo arreglado, con su prueba."""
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


class FlowTest(ShellCase):
    def test_flow_missing_and_damaged(self):
        """Abrir en FLOW un documento que ya no está (antes: AttributeError sin aviso) o uno dañado lo dice claro,
        y la pestaña dice el nombre del documento, no el del archivo."""
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        import flow_model as FM
        f = self.sh.flow
        self.sh.switch("flow", quiet=True)
        said = []
        old, old_item = QMessageBox.warning, QInputDialog.getItem
        QMessageBox.warning = staticmethod(lambda *a, **k: said.append(a[2]))
        QInputDialog.getItem = staticmethod(lambda *a, **k: (a[3][0], True))
        try:
            d = tempfile.mkdtemp()
            f.open_path(os.path.join(d, "no_existe.pfflow"))
            bad = os.path.join(d, "roto.pfflow")
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write("{roto")
            f.open_path(bad)
            f.new_document(FM.MULTIPAGE)
        finally:
            QMessageBox.warning, QInputDialog.getItem = old, old_item
        self.assertEqual(said, ["No se encuentra «no_existe.pfflow»: se ha movido o borrado.",
                                "«roto.pfflow» está dañado o no es un documento de FLOW: no se ha abierto."])
        self.assertEqual(self.sh.tabs.tabs["flow"].name.text(), f.doc["name"])
        f.name_edit.setText("Álbum de Ana")
        f._rename()
        self.assertEqual(self.sh.tabs.tabs["flow"].name.text(), "Álbum de Ana")
        self.sh.switch("events", quiet=True)
        self.sh.switch("flow", quiet=True)      # al volver, el Shell pone el nombre, no el código del archivo
        self.assertEqual(self.sh.tabs.tabs["flow"].name.text(), "Álbum de Ana")

    def test_flow_without_document_says_what_is_missing(self):
        """Desde el inicio de FLOW, Ctrl+Z, Exportar o añadir dicen que falta un documento (antes, nada)."""
        import actions.bind as AB
        f = self.sh.flow
        self.sh.switch("flow", quiet=True)
        f.go_home()
        f.export_dialog()
        self.assertFalse(f.home_hint.isHidden())
        self.assertIn("«Exportar» necesita un documento abierto", f.home_hint.text())
        f.home_hint.hide()
        import flow_actions
        flow_actions.handlers(f)["flow.edit.undo"]()
        self.assertFalse(f.home_hint.isHidden())
        self.assertIn("necesita un documento abierto", f.home_hint.text())
        self.assertIsNotNone(AB)


if __name__ == "__main__":
    unittest.main()
