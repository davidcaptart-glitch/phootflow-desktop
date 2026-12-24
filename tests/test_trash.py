"""«Eliminar» de lo que crea el usuario va a la Papelera, nunca borrado directo (`trash.remove`)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import trash  # noqa: E402


class TrashTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.sent = []

    def _file(self, name="a.json"):
        p = os.path.join(self.d, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write("{}")
        return p

    def _outside(self):
        """Como si la carpeta no fuera la temporal (la del usuario): se apunta lo que iría a la Papelera."""
        return mock.patch.multiple(trash, _in_temp=lambda p: False,
                                   send_to_trash=lambda ps: self.sent.extend(ps))

    def test_temp_is_removed(self):
        p = self._file()
        trash.remove(p)
        self.assertFalse(os.path.exists(p))

    def test_user_files_go_to_the_bin(self):
        p = self._file()
        with self._outside():
            trash.remove(p)
        self.assertEqual(self.sent, [p])
        self.assertTrue(os.path.exists(p))           # el borrado lo hace la Papelera, no PhootFlow

    def test_missing(self):
        with self.assertRaises(FileNotFoundError):
            trash.remove(os.path.join(self.d, "no.json"))
        trash.remove(os.path.join(self.d, "no.json"), missing_ok=True)

    def test_modules_use_the_bin(self):
        """Los «Eliminar» de presets, perfiles, pinceles, estilos, tutoriales, recetas y diseños pasan por aquí."""
        import draw.library as DL
        import edits_smart as ES
        import session_presets as SP
        import studio_engine as SE
        cfg = self.d
        os.makedirs(os.path.join(cfg, "edits_capas"), exist_ok=True)
        with open(os.path.join(cfg, "edits_capas", "p1.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        SE.save_preset(cfg, "Mío", SE.new_settings(exposure=0.3)) if hasattr(SE, "save_preset") else None
        with self._outside():
            ES.delete_preset(cfg, "p1")
            if hasattr(SE, "save_preset"):
                SE.delete_preset(cfg, "Mío")
        self.assertIn(os.path.join(cfg, "edits_capas", "p1.json"), self.sent)
        if hasattr(SE, "save_preset"):
            self.assertTrue(any(p.endswith(".json") and "presets_studio" in p for p in self.sent), self.sent)
        src = {m.__name__: open(m.__file__, encoding="utf-8").read() for m in (DL, ES, SP, SE)}
        for name, text in src.items():
            self.assertIn("trash.remove(", text, name)


if __name__ == "__main__":
    unittest.main()
