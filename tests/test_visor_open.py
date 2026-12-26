"""PhootFlow Visor, «Abrir en…»: qué módulos, el aviso a PhootFlow abierto, arrancarlo si no, y «Ver en su carpeta»."""
import tests._qt_env  # noqa: F401
import json
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QWidget

import tests.visor_files as VF
from tests.test_visor_read import ROOT
from tests.test_visor_window import Base
from visor import bridge as B
from visor import files as F


class Shell(QWidget):
    """Lo que `bridge` usa del Shell."""

    def __init__(self):
        super().__init__()
        self.got = []

    def open_in(self, dest, ref, *a, **k):
        self.got.append((dest, ref))
        return True


class Open(Base):
    def setUp(self):
        super().setUp()
        self.p = self.at("foto, con coma.jpg", VF.jpeg(VF.picture()))
        self.pipe = f"PhootFlow-prueba-{os.getpid()}-{id(self)}"          # nunca la de verdad
        pt = mock.patch.object(B, "name", return_value=self.pipe)
        pt.start()
        self.addCleanup(pt.stop)
        self.shell = Shell()

    def ask(self, *a, busy=False):
        """El Visor, en otro proceso. `busy` = PhootFlow no atiende mientras tanto."""
        code = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom PySide6.QtCore import QCoreApplication\na = QCoreApplication([])\n"
                "from visor import bridge as B\nprint(B.send(*sys.argv[2:]))\nB.finish()")
        p = subprocess.Popen([sys.executable, "-c", code, ROOT, *a, self.pipe], stdout=subprocess.PIPE, text=True)
        if busy:
            time.sleep(3)
            self.assertEqual(self.shell.got, [])
        self.wait(lambda: p.poll() is not None)
        return p.communicate(timeout=60)[0].strip() == "True"

    def test_modules_by_file(self):
        def of(n):
            return [t[0] for t in B.targets(n)]
        self.assertEqual(of("a.ARW"), ["studio", "edits", "events"])
        self.assertEqual(of("a.heic"), ["studio", "edits", "events"])
        self.assertEqual(of("a.svg"), ["vector", "graphics"])
        self.assertEqual(of("a.glb"), ["sculpt", "render"])
        self.assertEqual(of("a.stl"), ["sculpt"])
        for e in (".step", ".pfpart", ".pfweld", ".pfasm", ".pfform"):
            self.assertEqual(of("a" + e), ["forms"])
        self.assertEqual(of("a.exe"), [])
        import shell_open as SO
        self.assertTrue(all(d in SO.ENVS for ts in B.TARGETS.values() for d, _n, _t in ts))
        self.assertTrue(all(B.targets("x" + e) for e in F.ALL - F.BREP - {".gltf"}))
        self.assertEqual((of("a.brep"), of("a.gltf"), of("a.pfsculpt")), ([], [], ["sculpt"]))   # los dos primeros, solo mirarlos

    def test_open_program_receives_it(self):
        door = B.install(self.shell)
        self.assertTrue(door.ok)
        self.assertTrue(self.ask("edits", self.p))
        self.wait(lambda: self.shell.got)
        self.assertEqual(self.shell.got, [("edits", self.p)])
        with mock.patch("shell_open.place_in") as pl:
            s = VF.svg(self.at("a.svg"))
            self.assertTrue(self.ask("graphics", s))
            self.wait(lambda: pl.called)
            self.assertEqual(pl.call_args.args, (self.shell, "graphics", s))

    def test_a_busy_program_gets_it_later(self):
        door = B.install(self.shell)
        self.assertTrue(self.ask("studio", self.p, busy=True))            # no se arranca otro PhootFlow
        self.assertEqual(self.shell.got, [("studio", self.p)])
        self.assertTrue(door.ok)

    def test_nobody_there(self):
        self.assertFalse(self.ask("studio", self.p))

    def test_only_a_known_module_and_a_real_file(self):
        door = B.install(self.shell)
        for m in ({"dest": "forms", "path": self.p}, {"dest": "ws:tattoo", "path": self.p}, {"dest": "edits", "path": self.at("no.jpg")},
                  {"dest": "edits", "path": "foto.jpg"}, {"dest": ["edits"], "path": self.p}, {"dest": "edits", "path": 5}, [1], "x", None):
            s = QLocalSocket()
            s.connectToServer(self.pipe)
            s.write(json.dumps(m).encode() + b"\n")
            self.wait(lambda: s.bytesAvailable())
            self.assertEqual(bytes(s.readAll()), b"no\n", m)
        s = QLocalSocket()
        s.connectToServer(self.pipe)
        s.write(b"x" * (B.MAX_BYTES + 10))                                # sin fin: se corta
        self.wait(lambda: s.state() == QLocalSocket.UnconnectedState)
        self.assertEqual(self.shell.got, [])
        self.assertTrue(door.ok)

    def test_waits_for_an_open_dialog(self):
        door = B.install(self.shell)
        d = QDialog()
        d.setModal(True)
        d.show()
        door.deliver("studio", self.p)
        QTest.qWait(700)
        self.assertEqual(self.shell.got, [])
        d.close()
        self.wait(lambda: self.shell.got)

    def test_closed_program_is_started_with_it(self):
        with mock.patch.object(B.subprocess, "Popen") as po:
            self.w.open(self.p)
            self.wait(lambda: self.w.shown == "image")
            po.reset_mock()                                               # el lector también usa Popen
            po.return_value.poll.return_value = None
            self.w.open_at("studio")
            cmd = po.call_args.args[0]
            self.assertEqual(cmd[-2:], ["--abrir-en=studio", self.p])
            self.assertTrue(cmd[-3].endswith("app.py"))
            self.assertEqual(self.w.pill.text(), "Abriendo PhootFlow…")
            self.w.open_at("edits")                                       # impaciente: no se arranca dos veces
            self.assertEqual(po.call_count, 1)
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(B.command("studio", self.p), [sys.executable, "--abrir-en=studio", self.p])

    def test_and_on_starting_it_opens(self):
        B.install(self.shell, ["app.py", "--abrir-en=edits", self.p])
        self.wait(lambda: self.shell.got)
        self.assertEqual(self.shell.got, [("edits", self.p)])
        self.assertIsNone(B.argument(["app.py", self.p]))
        self.assertIsNone(B.argument(["app.py", "--abrir-en=forms", self.p]))

    def test_a_document_as_the_only_argument(self):
        """«PhootFlow.exe soporte.pfpart»; lo que ya abre `app.main` no se abre dos veces."""
        want = {".pfpart": "forms", ".pfweld": "forms", ".pfasm": "forms", ".pfform": "forms", ".pfvector": "vector", ".pfflow": "flow",
                ".pffashion": "fashion", ".pfscene": "render", ".pfsculpt": "sculpt"}
        for e, dest in want.items():
            p = self.at("mi pieza" + e.upper(), b"x")
            self.assertEqual(B.document(["app.py", p]), (dest, p))
        part, tattoo, ses = self.at("a.pfpart", b"x"), self.at("b.pftattoo", b"x"), self.at("c.phootflow", b"{}")
        for argv in ([tattoo], [tattoo, part], [ses], [ses, part], [self.d], [self.p], [self.at("no.pfpart")], ["--abrir-en=edits", part], []):
            self.assertIsNone(B.document(["app.py", *argv]), argv)
        B.install(self.shell, ["app.py", part])
        self.wait(lambda: self.shell.got)
        QTest.qWait(50)
        self.assertEqual(self.shell.got, [("forms", part)])

    def test_menu(self):
        self.w.open(self.p)
        self.wait(lambda: self.w.shown == "image")
        with mock.patch.object(self.w, "open_at") as go:
            self.w.open_menu()
            self.w.menu.chosen.disconnect()
            self.w.menu.chosen.connect(go)
            self.assertEqual([r.text() for r in self.w.menu.rows], ["STUDIO", "EDITS", "EVENTS", "Ver en su carpeta"])
            self.w.menu.rows[0].setFocus()
            QTest.keyClick(self.w.menu, Qt.Key_Up)
            QTest.keyClick(self.w.menu, Qt.Key_Return)
        go.assert_called_once()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_free_version_is_said_never_a_padlock(self):
        import derechos as D
        import entitlements as EN
        from visor import opening as O
        dests = ["studio", "edits", "events"]
        some = EN.Entitlements({D.env_grant("studio"): None}, uso={"v": D.USO_VERSION, "entornos": {"edits": "gratuita", "events": "gratuita"}})
        for code, ent, want in (("ok", some, {"edits", "events"}), ("ok", EN.Entitlements(None), set()),
                                ("sin_licencia", EN.Entitlements({}), set(dests)), ("vencida", EN.Entitlements({}), set())):
            with mock.patch("license.evaluate", return_value=mock.Mock(codigo=code)), \
                    mock.patch.object(EN, "from_estado", return_value=ent), mock.patch("free_export._ent", return_value=ent):
                self.assertEqual(set(O.free(dests)), want)
        with mock.patch("license.evaluate", side_effect=OSError):
            self.assertEqual(O.free(dests), {})
        with mock.patch.object(O, "free", return_value={"edits": "x"}):
            m = O.OpenMenu(self.w, B.targets("a.arw"))
        self.assertEqual([r.tag for r in m.rows], ["", "Versión gratuita", "", ""])
        self.assertTrue(all(r.isEnabled() for r in m.rows))
        m.close()

    def test_folder(self):
        with mock.patch.object(B.subprocess, "Popen") as po:
            self.assertTrue(B.show_in_folder(self.p))
            self.assertEqual(po.call_args.args[0], f'explorer.exe /select,"{os.path.normpath(self.p)}"')


del Base
if __name__ == "__main__":
    unittest.main()
