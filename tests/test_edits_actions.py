"""Edits en el registro común de acciones: teclas de siempre, todo enlazado, ayuda y deshacer de recetas."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402

APP = QApplication.instance() or QApplication([])
R.load_builtin()

# las teclas que EditsView tenía escritas a mano antes del registro (no deben cambiar sin querer)
OLD_KEYS = {"Ctrl+Z", "Ctrl+Y", "Ctrl+Shift+Z", "\\", "Y", "Ctrl+E", "[", "]", "Ctrl+0", "Ctrl+1", "Ctrl++",
            "Ctrl+=", "Ctrl+-", "Z", "Ctrl+A", "Ctrl+D", "Ctrl+Shift+I", "Shift+F6", "Ctrl+J", "Shift+Delete",
            "Shift+Backspace", "Delete", "X", "D", "Ctrl+]", "Ctrl+[", "Ctrl+T", "Ctrl+Alt+G", "Ctrl+N", "Ctrl+G",
            "Ctrl+Shift+G", "Escape"}


def _view():
    import edits
    return edits.EditsView(tempfile.mkdtemp())


class EditsActions(unittest.TestCase):
    def test_registered_without_conflicts(self):
        self.assertGreater(len(R.actions("edits")), 60)
        self.assertEqual(R.conflicts(), [])

    def test_keys_are_the_old_ones(self):
        import edits
        keys = {R.normalize_key(k) for a in R.actions("edits") if a.via == "shortcut" and a.kind not in ("tool", "gesture")
                for k in a.keys}
        self.assertEqual(keys, {R.normalize_key(k) for k in OLD_KEYS})
        import actions.edits as AE
        self.assertEqual([(k, sc) for k, _, _, sc, _ in edits.TOOLS],
                         [(k, keys[0] if keys else "") for k, _, keys, _ in AE.TOOLS])

    def test_all_bound_and_shortcuts_installed(self):
        v = _view()
        self.assertEqual(AB.missing("edits"), [])
        n = sum(len(a.keys) for a in R.actions("edits") if a.via == "shortcut" and a.bindable)
        self.assertEqual(len(v.shortcuts), n)
        AB.run("edits.tool.clone", external=False)
        self.assertEqual(v.tool, "clone")

    def test_help_comes_from_the_registry(self):
        import edits_actions as EA
        txt = EA.help_text()
        self.assertIn("Tampón de clonar", txt)
        self.assertIn("Mayús+Supr", txt)
        self.assertIn("Espacio + arrastrar", txt)

    def test_recipe_rollback_is_one_more_step(self):
        import edits_actions as EA
        import edits_engine as EE
        v = _view()

        class _It:
            path = os.path.join(tempfile.mkdtemp(), "foto.jpg")
            name = "foto"
        v.cur, v.doc = _It(), EE.new_doc()
        v.hist, v.hpos = [("Abrir", EE.snapshot(v.doc))], 0
        hist = EA.RecipeHistory(v)
        tok = hist.token()
        v.add_layer("skin")
        self.assertNotEqual(hist.token(), tok)
        n = len(v.hist)
        self.assertTrue(hist.rollback(tok))
        self.assertEqual(hist.token(), tok)
        self.assertEqual(len(v.hist), n + 1)
        v.undo()
        self.assertNotEqual(hist.token(), tok, "Ctrl+Z rehace lo que la receta deshizo")


if __name__ == "__main__":
    unittest.main()
