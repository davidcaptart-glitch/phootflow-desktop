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
        from PIL import Image
        Image.new("RGB", (80, 60), (60, 60, 200)).save(os.path.join(d, "buena.jpg"))
        Image.new("RGB", (80, 60), (200, 60, 60)).save(os.path.join(d, "rota.jpg"))
        e = self.sh.edits
        self.sh.events.src.setText(d)
        self.sh.switch("edits", quiet=True)
        e.open_folder(d)
        self._pump(lambda: len(e.items) == 2 and all(x.thumb for x in e.items))   # miniaturas de cuando se leían
        with open(os.path.join(d, "rota.jpg"), "wb") as f:     # luego se estropea
            f.write(b"no es una foto")
        e.open_photo(os.path.join(d, "rota.jpg"))
        self._pump(lambda: "No se pudo" in (e.canvas.msg or ""))
        self.assertEqual(e.canvas.msg, "No se pudo abrir «rota.jpg»: el archivo está dañado o no es una foto que "
                                       "PhootFlow sepa leer.")
        self.assertNotIn("Error", e.canvas.msg)
        rota = next(x for x in e.items if x.name == "rota")
        self.assertIsNone(e.thumb_pm(rota))                 # la tira ya no enseña la imagen de antes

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

    def test_studio_export_dialog(self):
        """El diálogo de exportar de STUDIO con el estilo común: las mismas opciones y la misma foto que antes."""
        import glob
        import numpy as np
        from PIL import Image
        from PySide6.QtWidgets import QComboBox, QDialog, QLabel, QPushButton, QSpinBox
        import studio_engine as SE
        d = tempfile.mkdtemp()
        Image.fromarray((np.indices((60, 90)).sum(0) % 255).astype(np.uint8)).convert("RGB").save(
            os.path.join(d, "a.jpg"))
        s = self.sh.studio
        self.sh.events.src.setText(d)
        self.sh.switch("studio", quiet=True)
        s.open_folder(d)
        self._pump(lambda: s.cur is not None and not s.cur.needs_auto_ev)
        seen = {}
        old = QDialog.exec

        def fake(dlg):
            seen["combos"] = [[c.itemText(i) for i in range(c.count())] for c in dlg.findChildren(QComboBox)]
            seen["labels"] = [x.text() for x in dlg.findChildren(QLabel)]
            seen["buttons"] = [(b.text(), b.objectName()) for b in dlg.findChildren(QPushButton)]
            seen["quality"] = dlg.findChildren(QSpinBox)[0].value()
            seen["settings"] = __import__("copy").deepcopy(s.cur.settings)
            return QDialog.Accepted
        QDialog.exec = fake
        try:
            s.export_dialog()
        finally:
            QDialog.exec = old
        self.assertEqual(seen["combos"][0], ["Original", "2048 px lado largo", "1080 px lado largo",
                                             "Ampliada ×2 con IA (copias grandes; unos minutos por foto)"])
        self.assertEqual(len(seen["combos"][1]), 2)
        self.assertEqual(seen["quality"], 95)
        for t in ("Exportar 1 foto de Studio", "Tamaño", "Formato", "Calidad JPG"):
            self.assertIn(t, seen["labels"])
        self.assertIn(("Exportar", "primary"), seen["buttons"])
        self.assertIn(("Cancelar", "ghost"), seen["buttons"])
        out = os.path.join(d, "Studio", "a.jpg")
        self._pump(lambda: os.path.exists(out) and "Exportadas" in s.status.text())
        ref = os.path.join(d, "ref.jpg")
        SE.export(s.cur.path, seen["settings"], ref, 95, None, 1.0, None, out_space=__import__("color_prefs").out_space())
        import free_export as FE
        FE.finish("studio", [ref], quiet=True)          # lo de después de exportar (versión gratuita), como la ventana
        A_, B_ = np.asarray(Image.open(out)).astype(int), np.asarray(Image.open(ref)).astype(int)
        self.assertTrue(np.array_equal(A_, B_))
        self.assertEqual(glob.glob(os.path.join(d, "Studio", "*")), [out])


if __name__ == "__main__":
    unittest.main()
