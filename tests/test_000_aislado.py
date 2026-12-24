"""Ninguna prueba toca lo del usuario: ajustes, registro, datos, portapapeles, impresora ni red (ver aislar.py).

Va la primera a propósito: `python -m unittest discover -s tests` no importa el paquete `tests`, y los archivos se cargan por orden
alfabético. Al cargarse este, los demás ya encuentran el equipo aislado. No le quites el 000."""
import os
import socket
import subprocess
import sys
import unittest
import urllib.request

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import aislar  # noqa: E402

aislar.activate(temp=True)
import tests._qt_env  # noqa: E402,F401

KEY = r"Software\PhootFlow"


def registry(key: str = KEY) -> dict:
    """Todo lo que cuelga de la clave de verdad (solo se lee)."""
    import winreg
    out = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            subs, values, _t = winreg.QueryInfoKey(k)
            out[key] = sorted((winreg.EnumValue(k, i) for i in range(values)), key=lambda v: v[0])
            names = [winreg.EnumKey(k, i) for i in range(subs)]
    except OSError:
        return out
    for n in names:
        out.update(registry(key + "\\" + n))
    return out


class Isolated(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "solo en Windows")
    def test_the_real_registry_never_changes(self):
        from PySide6.QtCore import QSettings
        before = registry()
        for a in (("PhootFlow", "PhootFlow"), ("PhootFlow", "Graphics"), ("EventEdits", "EventEdits"),
                  (QSettings.NativeFormat, QSettings.UserScope, "PhootFlow", "PhootFlow"),
                  (r"HKEY_CURRENT_USER\Software\PhootFlow\PhootFlow", QSettings.NativeFormat)):
            s = QSettings(*a)
            self.assertTrue(os.path.abspath(s.fileName()).startswith(os.path.abspath(aislar.ROOT)), a)
            s.setValue("prueba/aislada", "no debe salir de aquí")
            s.sync()
            self.assertEqual(QSettings(*a).value("prueba/aislada"), "no debe salir de aquí")   # se comporta como siempre
            s.clear()
            s.sync()
        import winreg
        for f in (lambda: winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY + r"\prueba"),
                  lambda: winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE)):
            self.assertRaises(PermissionError, f)
        self.assertEqual(registry(), before)

    def test_modules_keep_their_settings_names(self):
        """Quien crea sus ajustes a mano también va a la carpeta temporal, sin saberlo."""
        import fashion_layout
        import vector_layout
        for m in (fashion_layout, vector_layout):
            self.assertIn(os.path.basename(aislar.ROOT), m.QSettings("PhootFlow", "PhootFlow").fileName())

    def test_an_own_ini_stays_where_it_is(self):
        import tempfile
        from PySide6.QtCore import QSettings
        p = os.path.join(tempfile.mkdtemp(), "mio.ini")
        s = QSettings(p, QSettings.IniFormat)
        s.setValue("a", 1)
        s.sync()
        self.assertTrue(os.path.isfile(p))

    def test_data_folder(self):
        cfg = os.path.join(os.environ["APPDATA"], "PhootFlow")
        self.assertNotEqual(os.path.normcase(cfg), os.path.normcase(aislar.REAL))
        if not aislar.REAL:
            self.skipTest("sin %APPDATA%")
        p = os.path.join(aislar.REAL, "prueba-aislada.txt")
        for f in (lambda: open(p, "w"), lambda: open(p), lambda: os.remove(p), lambda: os.rename(__file__, p), lambda: os.mkdir(p)):
            self.assertRaises(PermissionError, f)
        self.assertFalse(os.path.exists(p))

    def test_network_only_here(self):
        for f in (lambda: urllib.request.urlopen("https://example.com", timeout=3),
                  lambda: socket.create_connection(("93.184.215.14", 80), 3)):
            n = len(aislar.BLOCKED)
            self.assertRaises(OSError, f)
            self.assertGreater(len(aislar.BLOCKED), n)
        srv = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(srv.close)
        socket.create_connection(srv.getsockname(), 3).close()

    def test_nothing_opens_nor_prints(self):
        import webbrowser
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        n = len(aislar.OPENED)
        webbrowser.open("https://example.com")
        QDesktopServices.openUrl(QUrl("https://example.com"))
        if hasattr(os, "startfile"):
            os.startfile("nada.txt")
        self.assertEqual(len(aislar.OPENED) - n, 3 if hasattr(os, "startfile") else 2)
        tests._qt_env.app()
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        pr = QPrinter(QPrinter.HighResolution)
        pr.setOutputFormat(QPrinter.NativeFormat)
        self.assertEqual(pr.outputFormat(), QPrinter.PdfFormat)
        self.assertEqual(QPrintDialog(pr).exec(), 0)

    def test_clipboard_is_ours(self):
        app = tests._qt_env.app()
        app.clipboard().setText("hola")
        self.assertEqual(app.clipboard().text(), "hola")

    @unittest.skipUnless(sys.platform == "win32", "solo en Windows")
    def test_text_fields_do_not_reach_the_real_clipboard(self):
        """Con ventanas de verdad, Ctrl+C y Ctrl+V de un campo no pasan por Python: el número de cambios de Windows no se mueve."""
        code = """
import ctypes, os, sys
import aislar
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit
seq = ctypes.windll.user32.GetClipboardSequenceNumber
app = QApplication([]); n = seq()
a, b = QLineEdit("copiado en un campo"), QPlainTextEdit()
a.selectAll(); QTest.keyClick(a, Qt.Key_C, Qt.ControlModifier)
b.setFocus(); QTest.keyClick(b, Qt.Key_V, Qt.ControlModifier)
ok = [b.toPlainText() == a.text(), app.clipboard().text() == a.text()]
im = QImage(9, 7, QImage.Format_ARGB32); im.fill(0xff336699)
app.clipboard().setImage(im); ok.append(app.clipboard().image().size() == im.size())
m = QMimeData(); m.setData("application/x-pf", b"123"); app.clipboard().setMimeData(m)
ok.append(bytes(app.clipboard().mimeData().data("application/x-pf")) == b"123")
app.clipboard().clear(); ok.append(app.clipboard().text() == "")
ok.append(app.platformName() == "windows"); print(ok, seq() - n)
"""
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=90,
                             env={**os.environ, "QT_QPA_PLATFORM": "windows"})
        self.assertEqual(out.stdout.strip(), f"{[True] * 6} 0", out.stderr[-900:])
        self.assertEqual(out.returncode, 0)

    def test_children_too(self):
        code = ("import os, sys, aislar; from PySide6.QtCore import QSettings; "
                "print(aislar.ROOT == os.environ['PHOOTFLOW_AISLADO'], QSettings('PhootFlow', 'PhootFlow').fileName())")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertIn("True", out.stdout, out.stderr)
        self.assertIn(os.path.basename(aislar.ROOT), out.stdout)

    def test_the_normal_program_does_not_load_it(self):
        """Solo `--selftest`: el programa de todos los días lee los ajustes y los datos de siempre."""
        with open(os.path.join(_ROOT, "app.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertEqual(src.count("import aislar"), 1)
        self.assertIn('if "--selftest" in sys.argv:', src[:src.index("import aislar")])
        self.assertLess(src.index("aislar.activate()"), src.index("PySide6"))

    def test_discover_loads_this_first(self):
        names = sorted(n for n in os.listdir(os.path.dirname(os.path.abspath(__file__))) if n.startswith("test") and n.endswith(".py"))
        self.assertEqual(names[0], os.path.basename(__file__))


if __name__ == "__main__":
    unittest.main()
