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


class CameraLook(unittest.TestCase):
    """«Como la cámara»: las sesiones nuevas lo llevan; las ya editadas, no, salvo que se pulse."""

    @classmethod
    def setUpClass(cls):
        import app as A
        cls.A = A
        cls.qa = A.make_app()
        cls.m = A.Main()

    def folder(self, saved=False, values=None):
        import session_presets as SP
        d = tempfile.mkdtemp()
        wd = os.path.join(d, "Editadas", ".phootflow")
        if saved:
            os.makedirs(wd)
            with open(os.path.join(wd, "analisis.json"), "w", encoding="utf-8") as f:
                f.write("{}")
        if values is not None:
            SP.save_for_session(wd, values)
        return d

    def on_open(self, d, preset=None):
        from unittest import mock
        with mock.patch.object(self.m, "start_analyze"):
            self.m.open_session(d, preset=preset)
        return self.m.settings()

    def test_new_and_old_sessions(self):
        import session_presets as SP
        self.assertTrue(self.on_open(self.folder()).camera_match)
        self.assertFalse(self.on_open(self.folder(saved=True)).camera_match)
        self.assertFalse(self.on_open(self.folder(True, {"quality": 90})).camera_match)
        self.assertTrue(self.on_open(self.folder(True, {"cam_match": True}), SP.KEEP).feature_sharp)
        self.assertTrue(self.on_open(self.folder()).camera_match)

    def test_button_redoes_the_session(self):
        from unittest import mock
        d = self.folder(True, {"quality": 90})
        self.on_open(d)
        with open(os.path.join(d, "Editadas", ".phootflow", "exportadas.txt"), "w", encoding="utf-8") as f:
            f.write("A.ARW\n")
        self.m.photos = [E.Photo("A.ARW", name="A", thumb=b"x")]
        with mock.patch.object(self.m, "run") as run:
            self.m.c_match.setChecked(True)
        self.assertEqual(run.call_args[0][0].mode, "look")
        self.assertTrue(run.call_args[0][0].st.camera_match)
        self.assertEqual(E.exported_names(os.path.join(d, "Editadas")), set())
        self.assertTrue(self.m.snapshot()["cam_match"])
        self.m.photos = []


if __name__ == "__main__":
    unittest.main()
