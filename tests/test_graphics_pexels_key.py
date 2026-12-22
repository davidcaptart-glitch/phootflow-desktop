"""Graphics: la clave de Pexels va cifrada con DPAPI (`storage.secrets`), nunca en claro en ajustes.json."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

import graphics_online as GO  # noqa: E402


def _ajustes(st):
    with open(os.path.join(st.root, "ajustes.json"), encoding="utf-8") as f:
        return json.load(f)


class ClavePexels(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.st = GO.Store(self.cfg)

    def test_set_get_and_never_in_clear(self):
        self.assertEqual(self.st.pexels_key(), "")
        self.st.set_pexels_key("  abc-123  ")
        self.assertEqual(self.st.pexels_key(), "abc-123")
        with open(os.path.join(self.st.root, GO.PEXELS_SECRET), "rb") as f:
            self.assertNotIn(b"abc-123", f.read())
        self.assertNotIn(GO.PEXELS_SETTING, self.st.settings())
        self.st.set_setting(GO.PEXELS_SETTING, "otra")              # el camino de antes también cifra
        self.assertEqual(self.st.pexels_key(), "otra")
        self.assertNotIn(GO.PEXELS_SETTING, self.st.settings())
        self.st.set_pexels_key("")                                   # vacía = quitarla
        self.assertEqual(self.st.pexels_key(), "")
        self.assertFalse(os.path.exists(os.path.join(self.st.root, GO.PEXELS_SECRET)))

    def test_migrates_old_clear_key(self):
        self.st._save_json("ajustes.json", {GO.PEXELS_SETTING: "vieja", "otra": 1})
        self.assertEqual(self.st.pexels_key(), "vieja")
        self.assertEqual(_ajustes(self.st), {"otra": 1})            # borrada de ajustes.json, lo demás igual

    def test_unreadable_secret_is_no_key(self):
        with open(os.path.join(self.st.root, GO.PEXELS_SECRET), "wb") as f:
            f.write(b"de otro equipo")
        self.assertEqual(self.st.pexels_key(), "")

    def test_search_uses_the_secret(self):
        self.st.set_pexels_key("k1")
        seen = {}

        def fake(url, headers=None):
            seen.update(headers or {})
            return {"photos": [], "next_page": None}
        with mock.patch.object(GO, "http_json", fake):
            GO.search_photos(self.st, "boda", source="pexels")
        self.assertEqual(seen.get("Authorization"), "k1")
        self.st.set_pexels_key("")
        with self.assertRaises(ValueError):
            GO.search_photos(self.st, "boda", source="pexels")


class FilaEnAjustes(unittest.TestCase):
    def test_row_and_link(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        import app_settings_ui as ASU
        import settings_link as SL
        cfg = tempfile.mkdtemp()
        scr = ASU.SettingsScreen(cfg)
        scr._refresh_storage()
        self.assertIn("Sin clave", scr.r_pexels.desc.text())
        GO.Store(cfg).set_pexels_key("k2")
        scr._refresh_storage()
        self.assertIn("cifrada", scr.r_pexels.desc.text())
        got = []
        SL.set_opener(lambda sec, key: got.append((sec, key)) or True)
        try:
            SL.link(section="storage", key="pexels").click()
        finally:
            SL.set_opener(None)
        self.assertEqual(got, [("storage", "pexels")])
        scr.deleteLater()


if __name__ == "__main__":
    unittest.main()
