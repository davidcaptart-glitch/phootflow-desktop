"""La puerta única del Shell (shell_open.open_in) con un Shell falso: sin ventana."""
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import shell_open as SO  # noqa: E402


class View:
    def __init__(self, name):
        self.name, self.calls, self.folder, self.items = name, [], "", []
        self.film = types.SimpleNamespace(setCurrentRow=lambda r: self.calls.append(("row", r)))

    def open_path(self, p):
        self.calls.append(("open_path", p))
        return True

    def open_folder(self, d):
        self.calls.append(("open_folder", d))
        self.folder = d
        self.items = [types.SimpleNamespace(path=os.path.join(d, f)) for f in sorted(os.listdir(d))]

    def open_photo(self, p):
        self.calls.append(("open_photo", p))
        return any(os.path.normcase(it.path) == os.path.normcase(p) for it in self.items)

    def edit_for_events(self, p, init, on_use, on_back):
        self.calls.append(("edit_for_events", p, init))
        self.on_use, self.on_back = on_use, on_back
        return True


class FakeShell:
    opens_fashion = True

    def __init__(self, allow=None):
        self.env, self.allow, self.switched, self.sessions, self.system = "events", allow, [], [], []
        for n in ("studio", "edits", "graphics", "vector", "flow", "fashion"):
            setattr(self, n, View(n))

    def switch(self, env, quiet=False):
        if self.allow is not None and env not in self.allow:
            return False
        self.switched.append(env)
        self.env = env
        return True

    def open_session_file(self, p):
        self.sessions.append(p)
        self.env = "events"

    def open_workspace_file(self, p):
        self.switched.append(("ws-file", p))
        return True

    def open_system(self, p):
        self.system.append(p)
        return True


def _files(*names):
    d = tempfile.mkdtemp()
    for n in names:
        open(os.path.join(d, n), "wb").close()
    return d


class OpenInTest(unittest.TestCase):
    def test_modules(self):
        sh = FakeShell()
        d = _files("a.jpg", "b.jpg", "logo.pfvector", "album.pfflow", "camiseta.pffashion")
        self.assertTrue(SO.open_in(sh, "studio", os.path.join(d, "b.jpg")))
        self.assertIn(("row", [os.path.basename(it.path) for it in sh.studio.items].index("b.jpg")), sh.studio.calls)
        self.assertTrue(SO.open_in(sh, "vector", os.path.join(d, "logo.pfvector")))
        self.assertEqual(sh.vector.calls[-1][0], "open_path")
        self.assertTrue(SO.open_in(sh, "flow", os.path.join(d, "album.pfflow")))
        self.assertTrue(SO.open_in(sh, "fashion", os.path.join(d, "camiseta.pffashion")))
        self.assertEqual(sh.fashion.calls, [("open_path", os.path.join(d, "camiseta.pffashion"))])
        sh.fashion = types.SimpleNamespace()   # Fashion aún sin open_path: no se abre
        self.assertFalse(SO.open_in(sh, "fashion", os.path.join(d, "camiseta.pffashion")))
        self.assertFalse(SO.open_in(sh, "nada", os.path.join(d, "a.jpg")))

    def test_edits_opens_folder_first(self):
        sh = FakeShell()
        d = _files("x.jpg")
        self.assertTrue(SO.open_in(sh, "edits", os.path.join(d, "x.jpg")))
        self.assertEqual([c[0] for c in sh.edits.calls], ["open_folder", "open_photo"])
        SO.open_in(sh, "edits", os.path.join(d, "x.jpg"))   # la misma carpeta: no se reabre
        self.assertEqual([c[0] for c in sh.edits.calls].count("open_folder"), 1)

    def test_license_gate(self):
        sh = FakeShell(allow={"studio"})
        d = _files("a.pfvector")
        self.assertFalse(SO.open_in(sh, "vector", os.path.join(d, "a.pfvector")))
        self.assertEqual(sh.vector.calls, [])

    def test_events_and_workspaces(self):
        sh = FakeShell()
        d = _files("a.jpg")
        self.assertTrue(SO.open_in(sh, "events", os.path.join(d, "a.jpg")))
        self.assertEqual(sh.sessions, [d])
        self.assertTrue(SO.open_in(sh, "ws:tattoo", None))
        self.assertEqual(sh.switched[-1], "ws:tattoo")

    def test_auto_without_library(self):
        sh = FakeShell()
        d = _files("a.jpg", "b.pfvector", "c.pdf")
        with mock.patch.object(SO, "_catalog", return_value=(None, False)):
            self.assertTrue(SO.open_in(sh, None, os.path.join(d, "a.jpg")))
            self.assertEqual(sh.env, "studio")
            self.assertTrue(SO.open_in(sh, SO.AUTO, os.path.join(d, "b.pfvector")))
            self.assertEqual(sh.env, "vector")
            self.assertTrue(SO.open_in(sh, None, os.path.join(d, "c.pdf")))
            self.assertEqual(sh.system, [os.path.join(d, "c.pdf")])
            self.assertTrue(SO.open_in(sh, None, d))   # una carpeta: su sesión de Events
            self.assertEqual(sh.sessions[-1], d)

    def test_auto_with_library(self):
        from library import link as LK
        sh = FakeShell()
        d = _files("a.jpg")
        path = os.path.join(d, "a.jpg")
        cat = mock.Mock()
        cat.asset.return_value = {"path": path, "type": "photo.raw", "meta": {}}
        cat.close = mock.Mock()
        with mock.patch.object(SO, "_catalog", return_value=(cat, True)), \
                mock.patch.object(LK, "open_target", return_value=LK.Target("env", "edits", path)) as ot, \
                mock.patch.object(LK, "entity_target", return_value=LK.Target("session", "events", d)):
            self.assertTrue(SO.open_in(sh, None, "asset:abc"))
            ot.assert_called_with(cat, "abc")
            self.assertEqual(sh.env, "edits")
            self.assertTrue(SO.open_in(sh, None, "session:xyz"))
            self.assertEqual(sh.sessions[-1], d)
        cat.close.assert_called()
        sh.opens_fashion = False
        with mock.patch.object(SO, "_catalog", return_value=(cat, False)), \
                mock.patch.object(LK, "open_target", return_value=LK.Target("env", "fashion", path)):
            self.assertTrue(SO.open_in(sh, None, "asset:abc"))
            self.assertEqual(sh.system[-1], path)   # sin opens_fashion: con su programa

    def test_library_destination(self):
        sh = FakeShell()
        scr = mock.Mock(cat=None)
        fake = types.SimpleNamespace(show_library=mock.Mock(return_value=True))
        sh.library_screen = scr
        with mock.patch.dict(sys.modules, {"shell_wiring": fake}):
            self.assertTrue(SO.open_in(sh, "library", "lib:boda"))
            fake.show_library.assert_called_with(sh, "lib:boda")

    def test_round_trip(self):
        sh = FakeShell()
        d = _files("a.jpg", "b.pfvector")
        got = []
        self.assertIsNone(SO.trip(sh))
        SO.open_in(sh, "studio", os.path.join(d, "a.jpg"), "events", got.append, init={"exp": 1})
        self.assertEqual(sh.studio.calls[-1], ("edit_for_events", os.path.join(d, "a.jpg"), {"exp": 1}))
        self.assertEqual(SO.trip(sh)["label"], "Volver a la revisión")
        sh.studio.on_use()   # la banda de Studio: «Aprobar y siguiente»
        self.assertEqual(got, [True])
        self.assertIsNone(SO.trip(sh))
        SO.open_in(sh, "graphics", None)
        SO.open_in(sh, "vector", os.path.join(d, "b.pfvector"), volver=True)   # desde Graphics
        self.assertEqual(SO.trip(sh)["desde"], "graphics")
        self.assertTrue(SO.go_back(sh))
        self.assertEqual(sh.env, "graphics")
        self.assertFalse(SO.go_back(sh))
        sh.allow = set()
        SO.open_in(sh, "vector", os.path.join(d, "b.pfvector"), volver=True)   # no entra: no hay viaje
        self.assertIsNone(SO.trip(sh))


class ShellAliasesTest(unittest.TestCase):
    """Las puertas de hoy del Shell real delegan en open_in (sin crear la ventana)."""

    def test_aliases(self):
        import app
        calls = []
        d = tempfile.mkdtemp()                       # la foto está apartada en «Descartadas»: vuelve antes de abrirla
        os.makedirs(os.path.join(d, "Descartadas"))
        photo, apart = os.path.join(d, "a.jpg"), os.path.join(d, "Descartadas", "a.jpg")
        with open(apart, "wb") as f:
            f.write(b"foto")
        fake = types.SimpleNamespace(events=types.SimpleNamespace(src=types.SimpleNamespace(text=lambda: d + " ")),
                                     open_in=lambda *a, **k: calls.append((a, k)) or True,
                                     studio=types.SimpleNamespace(_save_cur=lambda: calls.append("save")),
                                     events_settings=lambda ph: {"init": 1},
                                     back_to_review=lambda ph, use: calls.append(("back", use)))
        ph = types.SimpleNamespace(path=apart, extras=[], keep=False)
        app.Shell.open_from_flow(fake, "vector", "C:/x/l.pfvector")
        app.Shell.studio_to_edits(fake, "C:/x/a.jpg")
        app.Shell.edit_in_edits(fake, ph)
        self.assertEqual(calls[0], (("vector", "C:/x/l.pfvector"), {}))
        self.assertEqual(calls[1], "save")
        self.assertEqual(calls[2], (("edits", "C:/x/a.jpg", "studio"), {}))
        a, k = calls[3]
        self.assertEqual(a[:3], ("edits", photo, "events"))
        self.assertTrue(os.path.exists(photo) and not os.path.exists(apart))
        self.assertEqual(k, {"init": {"init": 1}})
        a[3](True)
        self.assertEqual(calls[-1], ("back", True))
        self.assertTrue(app.Shell.opens_fashion)


class LinkActionsTest(unittest.TestCase):
    """P7: shell.open_in.*, shell.send.* y shell.back en el registro, enlazadas sobre open_in."""

    def test_registered_and_bound(self):
        import tests._qt_env  # noqa: F401
        from actions import bind as AB
        from actions import registry as R
        import actions.shell_links as SL
        import shell_open_actions as SOA
        R.load_builtin()
        ids = [f"shell.open_in.{k}" for k, _ in SL.ENVS] + [f"shell.send.{k}" for k, _ in SL.SEND] + ["shell.back"]
        for aid in ids:
            a = R.get(aid)
            self.assertIsNotNone(a, aid)
            self.assertEqual((a.env, a.via, a.keys), ("shell", "menu", ()))
        self.assertEqual(R.conflicts(), [])
        sh = FakeShell()
        d = _files("a.jpg", "b.pfvector")
        sh.studio.open_folder(d)
        sh.studio.cur = types.SimpleNamespace(path=os.path.join(d, "a.jpg"))
        sh.env = "studio"
        SOA.attach(sh)
        self.assertEqual([aid for aid in ids if AB.handler(aid) is None], [])
        self.assertEqual(SO.current_ref(sh), os.path.join(d, "a.jpg"))
        AB.run("shell.send.edits")                       # la foto de Studio a Edits, con vuelta
        self.assertEqual(sh.env, "edits")
        self.assertEqual(SO.trip(sh)["desde"], "studio")
        AB.run("shell.back")
        self.assertEqual(sh.env, "studio")
        sh.vector.path = os.path.join(d, "b.pfvector")
        sh.env = "vector"
        AB.run("shell.open_in.flow")                     # un .pfvector en Flow: Flow lo abre (open_path)
        self.assertEqual(sh.flow.calls[-1], ("open_path", os.path.join(d, "b.pfvector")))
        self.assertIsNone(SO.trip(sh))
        sh.vector.path = ""
        sh.env = "vector"
        AB.run("shell.open_in.graphics")                 # sin nada a la vista: solo cambia de módulo
        self.assertEqual(sh.env, "graphics")


if __name__ == "__main__":
    unittest.main()
