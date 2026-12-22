"""Historial por acciones puesto en marcha (history_shell): instalar, límites de Ajustes, espacio y avisos."""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import app_settings as AS
import history_shell as HSH
import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)


class Limites(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)

    def test_por_defecto_y_ajustes(self):
        self.assertEqual(HSH.limits(self.cfg), (250 * 1024 ** 2, 5 * 1024 ** 3))
        AS.set_pref(self.cfg, "history", "per_file_mb", 100)
        AS.set_pref(self.cfg, "history", "total_gb", 1)
        self.assertEqual(HSH.limits(self.cfg), (100 * 1024 ** 2, 1024 ** 3))

    def test_sin_historial_no_crea_nada(self):
        b = HSH.budget(self.cfg)
        self.assertEqual(b["used"], 0)
        self.assertFalse(b["warn"])
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "historial")))

    def test_aviso_al_90(self):
        AS.set_pref(self.cfg, "history", "total_gb", 1)
        with mock.patch.object(HSH, "usage", return_value=int(0.95 * 1024 ** 3)):
            b = HSH.budget(self.cfg)
            self.assertTrue(b["warn"])
            self.assertFalse(b["full"])
            import settings_link as SL
            ids = [n.id for n in SL.notices(self.cfg)]
            self.assertIn("history.full", ids)
        with mock.patch.object(HSH, "usage", return_value=int(0.5 * 1024 ** 3)):
            import settings_link as SL
            self.assertNotIn("history.full", [n.id for n in SL.notices(self.cfg)])


class Instalar(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.addCleanup(HSH.stop)

    def test_start_instala_trackers_y_cuenta_el_espacio(self):
        from history import live as HL
        st = HSH.start(self.cfg, background=False, clean=False)
        self.assertIsNotNone(st)
        self.assertIs(HSH.start(self.cfg, background=False, clean=False), st)      # una vez
        for env in ("graphics", "studio", "edits", "vector", "fashion", "flow"):
            self.assertIsNotNone(HL.tracker(env))
        fid = st.file_for(key="prueba:1", module="graphics", name="Prueba")
        st.open(fid, {"a": 1}, module="graphics")
        st.record(fid, {"a": 2}, label="Mover", module="graphics")
        self.assertGreater(HSH.history_bytes(self.cfg), 0)
        self.assertEqual(HSH.usage(self.cfg), HSH.budget(self.cfg)["used"])
        self.assertIsNotNone(HSH.cleanup(self.cfg))
        HSH.stop()
        self.assertIsNone(HSH.store())
        self.assertIsNone(HL.tracker("graphics"))
        self.assertGreater(HSH.history_bytes(self.cfg), 0)                     # cerrado: se mide en disco


class AvisarAntes(unittest.TestCase):
    def test_dias_de_ajustes(self):
        import settings_link as SL
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        self.assertEqual(SL.warn_days(cfg), 7)
        AS.set_pref(cfg, "share", "warn_days", 14)
        self.assertEqual(SL.warn_days(cfg), 14)
        os.makedirs(os.path.join(cfg, "colaboracion"))
        open(os.path.join(cfg, "colaboracion", "colab.db"), "w").close()
        seen = []

        class FakeLinks:
            @classmethod
            def for_cfg(cls, _c):
                return cls()

            def expiring(self, within_days=7, now=None):
                seen.append(within_days)
                return [{"id": "x"}]

            def close(self):
                pass
        with mock.patch("collab.transport.drive.Links", FakeLinks):
            ns = [n for n in SL.notices(cfg) if n.id.startswith("links.expiring")]
        self.assertEqual(seen, [14])
        self.assertIn("14 días", ns[0].text)


class Ajustes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_fila_dice_lo_ocupado(self):
        import app_settings_ui as ASU
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        AS.set_pref(cfg, "history", "total_gb", 1)
        with mock.patch.object(HSH, "usage", return_value=int(0.95 * 1024 ** 3)):
            s = ASU.SettingsScreen(cfg)
            s._refresh_history()
            self.assertIn("de 1", s.r_htot.desc.text())
            self.assertIn("casi lleno", s.r_htot.desc.text())
        s.deleteLater()


if __name__ == "__main__":
    unittest.main()
