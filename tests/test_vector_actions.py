"""VECTOR: acciones en el registro común (actions/vector.py) y su enlace con la ventana (vector_actions)."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtGui import QKeySequence, QShortcut  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_ops as VO  # noqa: E402


def _seq(k):
    return QKeySequence(k).toString(QKeySequence.PortableText)


class RegistryTest(unittest.TestCase):
    def test_valid_and_no_conflicts(self):
        acts = R.actions("vector")
        self.assertGreater(len(acts), 60)
        self.assertEqual(R.conflicts(), [])
        self.assertTrue(all(a.id.startswith("vector.") for a in acts))

    def test_tools_match_canvas(self):
        import vector_canvas as VC
        for a in R.actions("vector"):
            if a.kind == "tool":
                key = a.id.split(".")[-1]
                self.assertIn(key, VC.TOOLS)
                self.assertEqual(a.keys, (VC.TOOLS[key][1],), a.id)
        self.assertEqual({a.id.split(".")[-1] for a in R.actions("vector") if a.kind == "tool"}, set(VC.TOOLS))


class ViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import vector as V
        import vector_actions as VA
        cls.v = V.VectorView(tempfile.mkdtemp())
        VA.attach(cls.v)

    def test_every_action_bound(self):
        self.assertEqual(AB.missing("vector"), [])

    def test_keys_are_the_windows(self):
        """Las teclas del registro son las que instala hoy la ventana (sin cambiar ninguna)."""
        have = {_seq(s.key().toString(QKeySequence.PortableText)) for s in self.v.findChildren(QShortcut)}
        for a in R.actions("vector"):
            if a.kind in ("tool", "gesture") or not a.keys or a.id in ("vector.edit.delete",):
                continue
            for k in a.keys:
                self.assertIn(_seq(k), have, f"{a.id}: {k}")

    def test_run_and_recipe_rollback(self):
        c = self.v.canvas
        a, b = VM.rect(0, 0, 50, 50), VM.ellipse(40, 40, 30, 30)
        c.do("formas", lambda tx: [VO.add_node(tx, c.doc, n, c.active_layer) for n in (a, b)])
        h = AB.history("vector")
        before = h.token()
        c.set_selection([a["id"], b["id"]])
        self.assertTrue(AB.run("vector.bool.unite"))
        self.assertNotEqual(h.token(), before)
        steps = len(self.v.history.undo_stack)
        self.assertTrue(h.rollback(before))
        self.assertEqual(h.token(), before)
        self.assertEqual(len(self.v.history.undo_stack), steps + 1)  # un paso más
        self.v.history.undo()
        self.assertNotEqual(h.token(), before)
        self.assertIn("documento", h.describe())
        self.assertFalse(h.rollback((0, "{}")))

    def test_palette_lists_vector(self):
        labels = [e[1] for e in AB.palette_entries(envs=["vector"])]
        self.assertTrue(any("Vector › Texto en trazado" in x for x in labels))


if __name__ == "__main__":
    unittest.main()
