"""Acciones de LIBRARY en Ctrl+K (`actions/library.py` + `library_actions`): registradas, enlazadas y cada una
lleva a la pantalla de Library y hace lo suyo. Sin ventana: la pantalla es un doble."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import library_actions as LA  # noqa: E402
from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402


class FakeScreen:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *a: self.calls.append((name, *a))


class Shell:
    pass


class LibraryActionsTest(unittest.TestCase):
    def test_registered_and_bound(self):
        ids = [a.id for a in R.actions(R.SHELL) if a.id.startswith("library.")]
        self.assertIn("library.open", ids)
        self.assertEqual(R.conflicts({}), [])
        scr, sh = FakeScreen(), Shell()
        old = LA.screen
        LA.screen = lambda shell: scr if shell is sh else None
        try:
            LA.attach(sh)
            labels = [e[1] for e in AB.palette_entries()]
            self.assertTrue(any("Library: abrir" in x for x in labels))
            self.assertTrue(AB.run("library.explore"))
            self.assertTrue(AB.run("library.add_folder"))
            self.assertTrue(AB.run("library.refresh"))
            self.assertEqual(scr.calls, [("go", "explore"), ("go", "explore"), ("add_folder",),
                                         ("reload_workspaces",)])
            del sh                                        # el Shell se cierra: la acción no hace nada
            self.assertTrue(AB.run("library.pending"))
            self.assertEqual(len(scr.calls), 4)
        finally:
            LA.screen = old


if __name__ == "__main__":
    unittest.main()
