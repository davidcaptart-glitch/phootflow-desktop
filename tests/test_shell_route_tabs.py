"""La ruta de la sesión (shell_route) en las pestañas: chips de lo usado al abrir la carpeta y «Seguir en ›»."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication

import entitlements as EN
import shell_bars as SB
from workspace_context import project as PC

APP = QApplication.instance() or QApplication([])


class Tabs(unittest.TestCase):
    def test_route_and_follow(self):
        t = SB.SessionTabs()
        t.set_route(["events", "studio", "ws:dtf", "graphics"])
        self.assertEqual(list(t.chips), ["events", "studio", "graphics"])   # los espacios no van en chips
        self.assertTrue(t.follow.isHidden())
        got = []
        t.activated.connect(got.append)
        t.set_next([("edits", "Edits"), ("library", "Library")])
        self.assertFalse(t.follow.isHidden())
        acts = t.follow.menu().actions()
        self.assertEqual([a.text() for a in acts], ["Edits", "Library"])
        acts[1].trigger()
        self.assertEqual(got, ["library"])
        t.set_next([])
        self.assertTrue(t.follow.isHidden())


class FakeShell:
    def __init__(self, ent):
        self.tabs = SB.SessionTabs()
        self.env = "studio"
        self.ent = ent

    def _entitlements(self):
        return self.ent


class Wiring(unittest.TestCase):
    def test_folder_route_and_next_steps(self):
        import shell_wiring as SW
        d = tempfile.mkdtemp()
        PC.note_use(d, "events:boda", now="2026-12-01T10:00:00")
        PC.note_use(d, "env:studio", now="2026-12-01T11:00:00")
        sh = FakeShell(EN.Entitlements(None))
        sh.tabs.show_module("studio")
        SW.on_folder(sh, d)
        self.assertEqual(sh.tabs.order, ["events", "studio"])
        self.assertEqual(sh.tabs.current, "studio")
        self.assertEqual(sh.tabs.next_keys[0], "edits")              # lo no usado primero
        self.assertNotIn("studio", sh.tabs.next_keys)
        SW.on_folder(sh, d)                                         # la misma carpeta: nada cambia
        self.assertEqual(sh.tabs.order, ["events", "studio"])
        sh.ent = EN.Entitlements({})                                # sin licencia: solo Library
        SW._next_steps(sh, "events")
        self.assertEqual(sh.tabs.next_keys, ["library"])
        other = tempfile.mkdtemp()
        SW.on_folder(sh, other)                                     # otra sesión sin ruta
        self.assertEqual(sh.tabs.order, ["studio"])
        self.assertTrue(os.path.isdir(other))


if __name__ == "__main__":
    unittest.main()
