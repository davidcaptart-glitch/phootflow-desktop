"""Panel «¿Cómo quieres editar esta sesión?» y la ventana de Events: las ojeras del retoque en lote (E6)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

import engine as E  # noqa: E402


class Undereye(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.A = A
        cls.qa = A.make_app()
        cls.m = A.Main()

    def test_window_keeps_and_passes_it(self):
        m = self.m
        self.assertEqual(m.snapshot()["undereye"], E.UNDEREYE_DEFAULT)
        m.apply_snapshot({"undereye": "Fuerte"})
        self.assertEqual(m.snapshot()["undereye"], "Fuerte")
        self.assertEqual(m.settings().undereye, "Fuerte")
        m.apply_snapshot({"undereye": "no existe"})  # desconocido: se queda como estaba
        self.assertEqual(m.undereye, "Fuerte")
        m.apply_snapshot({"portrait": True})        # sin la clave: no se toca
        self.assertEqual(m.undereye, "Fuerte")
        m.apply_snapshot({"undereye": E.UNDEREYE_DEFAULT})

    def test_setup_panel_chips(self):
        import session_setup_ui as SSU
        m = self.m
        m.apply_snapshot({"portrait": False, "undereye": "Suave"})
        dlg = SSU.SessionSetupDialog(m, tempfile.mkdtemp())
        ch = dlg.choices["undereye"]
        self.assertEqual(list(ch.buttons), list(E.UNDEREYE_LEVELS))
        self.assertTrue(ch.buttons["Suave"].isChecked())
        self.assertFalse(ch.isEnabled())              # sin «Retocar retratos» no se elige
        dlg._set("portrait", True)
        self.assertTrue(ch.isEnabled())
        ch.buttons["No"].click()
        self.assertEqual(dlg.v["undereye"], "No")
        dlg.deleteLater()
        m.apply_snapshot({"portrait": True, "undereye": E.UNDEREYE_DEFAULT})


if __name__ == "__main__":
    unittest.main()
