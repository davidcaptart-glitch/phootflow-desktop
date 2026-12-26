"""PhootFlow Visor en Windows: el registro simulado (y uno de verdad, pero en una clave aparte que se borra)."""
import tests._qt_env  # noqa: F401
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from tests.test_visor_read import ROOT
from visor import assoc as A
from visor import formats as FD

app = QApplication.instance() or QApplication([])


class Fake:
    """Un registro en memoria: {clave: {nombre: valor}}."""

    def __init__(self):
        self.d, self.told = {}, 0

    def get(self, key, name=""):
        return self.d.get(key, {}).get(name)

    def set(self, key, name, value):
        self.d.setdefault(key, {})[name] = value

    def drop(self, key, name):
        self.d.get(key, {}).pop(name, None)

    def empty(self, key):
        return self.d.get(key) == {} and not any(k.startswith(key + "\\") for k in self.d)

    def remove(self, key):
        for k in [k for k in self.d if k == key or k.startswith(key + "\\")]:
            del self.d[k]

    def changed(self):
        self.told += 1


def pick(reg, ext, group):
    """Lo que hace Windows cuando la persona elige."""
    reg.set(rf"{A.CHOICE}\{ext}\UserChoice", "ProgId", A.PROG + group)


class Register(unittest.TestCase):
    def setUp(self):
        self.r = Fake()
        self.r.set(r"Software\Classes\.jpg", "", "OtroPrograma.jpg")
        self.r.set(r"Software\Classes\.jpg\OpenWithProgids", "OtroPrograma.jpg", "")
        self.r.set(A.APPS, "Otro", r"Software\Otro\Capabilities")

    def test_shows_in_open_with_and_nothing_is_taken(self):
        self.assertFalse(A.registered(self.r))
        self.assertTrue(A.register(self.r))
        self.assertTrue(A.registered(self.r) and self.r.told)
        for ext, g in ((".arw", "raw"), (".jpg", "image"), (".svg", "svg"), (".step", "space"), (".heic", "phone")):
            self.assertEqual(self.r.get(rf"Software\Classes\{ext}\OpenWithProgids", A.PROG + g), "")
        self.assertEqual(self.r.get(r"Software\Classes\.jpg"), "OtroPrograma.jpg")        # el suyo sigue siendo el suyo
        self.assertEqual(self.r.get(rf"Software\Classes\{A.PROG}raw\Application", "ApplicationName"), "PhootFlow Visor")
        self.assertFalse(any("UserChoice" in k for k in self.r.d))
        self.assertTrue(all(k.startswith("Software\\") for k in self.r.d))

    def test_forms_files_by_their_name(self):
        A.register(self.r)
        self.assertEqual(self.r.get(r"Software\Classes\.pfweld\OpenWithProgids", A.PROG + "pfweld"), "")
        self.assertEqual(self.r.get(rf"Software\Classes\{A.PROG}pfweld"), "Pieza soldada de PhootFlow")
        self.assertEqual(self.r.get(A.CAPS + r"\FileAssociations", ".pfasm"), A.PROG + "pfasm")
        from forms import kinds as K
        self.assertEqual(A.OWN, {**{k.ext: k.name for k in K.KINDS.values()}, ".pfsculpt": "Figura"})

    def test_common_images_are_not_ticked(self):
        A.register(self.r)
        self.assertEqual(A.chosen(self.r), ["raw", "phone", "svg", "space"])
        self.assertIsNone(self.r.get(A.CAPS + r"\FileAssociations", ".jpg"))
        A.choose(["image"], self.r)
        self.assertEqual(A.chosen(self.r), ["image"])
        A.register(self.r)                                               # actualizar no cambia lo elegido
        self.assertEqual(A.chosen(self.r), ["image"])

    def test_everything_goes_away(self):
        import copy
        before = copy.deepcopy(self.r.d)
        A.register(self.r)
        self.assertTrue(A.unregister(self.r))
        self.assertEqual({k: v for k, v in self.r.d.items() if v}, before)

    def test_outcome_only_reads(self):
        A.register(self.r)
        pick(self.r, ".arw", "raw")
        self.r.set(rf"{A.CHOICE}\.svg\UserChoice", "ProgId", "MSEdgeHTM")
        self.assertEqual(A.outcome(["raw", "svg"], self.r), {"raw": True, "svg": False})

    def test_command_in_both_installs(self):
        c = A.command()
        self.assertTrue(c.endswith('phootflow_visor.py" "%1"'))
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(A.command(), f'"{sys.executable}" --visor "%1"')

    @unittest.skipUnless(os.name == "nt", "solo Windows")
    def test_the_real_one_in_a_key_apart(self):
        base = rf"Software\PhootFlow-prueba-{os.getpid()}"
        r = A.Registry(base)
        r.changed = lambda: None                                         # a Windows no se le avisa de nada
        self.addCleanup(A.Registry().remove, base)
        r.set(r"Software\Classes\.png\OpenWithProgids", "Otro", "")
        self.assertTrue(A.register(r) and A.registered(r))
        self.assertEqual(A.chosen(r), ["raw", "phone", "svg", "space"])
        self.assertTrue(A.unregister(r))
        self.assertFalse(A.registered(r))
        self.assertEqual(r.kids(r"Software\Classes"), [".png"])


class Ask(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.s, self.r = QSettings(os.path.join(t.name, "v.ini"), QSettings.IniFormat), Fake()

    def test_once_and_only_when_installed(self):
        self.assertFalse(FD.should_ask(self.s, self.r))                   # sin registrar no se pregunta nunca
        A.register(self.r)
        self.assertTrue(FD.should_ask(self.s, self.r))
        d = FD.FormatsDialog(None, self.s, self.r)
        self.assertEqual(d.picked(), ["raw", "phone", "svg", "space"])
        d.reject()
        self.assertFalse(FD.should_ask(self.s, self.r))
        self.assertEqual(A.chosen(self.r), ["raw", "phone", "svg", "space"])

    def test_go_on_and_come_back(self):
        d = FD.FormatsDialog(None, self.s, self.r)
        d.groups[1].box.setChecked(False)
        d.go_on()                                                         # desde Ajustes, sin instalador: se registra aquí
        self.assertTrue(A.registered(self.r))
        self.assertEqual(A.chosen(self.r), ["raw", "svg", "space"])
        self.assertEqual(d.pages.currentIndex(), 1)
        pick(self.r, ".nef", "raw")
        d.look()
        self.assertEqual((d.chips["raw"].text(), d.chips["svg"].text()), ("✓ Fotos RAW", "Falta: Dibujos"))
        self.assertTrue(d.chips["phone"].isHidden())
        d.close()

    def test_row_in_settings(self):
        import app_settings_ui as UI
        with mock.patch("subprocess.Popen") as po:
            UI.SettingsScreen._open_visor(mock.Mock())
            self.assertEqual(po.call_args.args[0][1:], [os.path.join(ROOT, "phootflow_visor.py"), "--formatos"])

    def test_entry_of_the_exe(self):
        """`arranque.py`: con una orden del Visor va al Visor; sin ella, al programa."""
        code = ("import sys, types, runpy; sys.path.insert(0, sys.argv[1]); root = sys.argv[1]; opt = sys.argv[2]\n"
                "for n in ('app', 'phootflow_visor'):\n"
                "    sys.modules[n] = types.SimpleNamespace(main=lambda n=n: print(n))\n"
                "sys.argv = ['PhootFlow.exe', opt, 'x']\n"
                "try:\n    runpy.run_path(root + '/arranque.py', run_name='__main__')\nexcept SystemExit:\n    pass")
        for opt, who in (("--visor", "phootflow_visor"), ("--visor-lector", "phootflow_visor"), ("--selftest", "app"),
                         ("--abrir-en=studio", "app")):
            r = subprocess.run([sys.executable, "-c", code, ROOT, opt], capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), who, r.stderr[-300:])


if __name__ == "__main__":
    unittest.main()
