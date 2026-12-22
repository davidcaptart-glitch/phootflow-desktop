"""Cerrar PhootFlow con LIBRARY abierta termina bien: el proceso sale con 0.

Antes, `Shell.closeEvent` paraba los módulos pero no la pantalla de Library: su hilo de miniaturas (y, si coincidía,
ponerse al día o el contenido) seguía en marcha cuando Qt lo destruía y el proceso acababa con «QThread: Destroyed
while thread is still running» (0xC0000409). Se comprueba en un proceso aparte, que es lo único que ve cómo sale."""
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CHILD = textwrap.dedent(r'''
    import os, sys
    sys.path.insert(0, ROOT)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    import app as A
    import entitlements as EN
    import shell_wiring as SW
    from PySide6.QtCore import QCoreApplication
    A.CFG_DIR = CFG                                   # su catálogo, no el del usuario
    A.Main.load_models = lambda self: None            # sin red
    A.Main.check_update = lambda self, manual: None
    A.make_app()
    A.Shell.remember_start = False
    sh = A.Shell()
    sh._ent = EN.Entitlements(None)
    sh.apply_rights()
    sh.show()
    assert SW.show_library(sh)
    for _ in range(5):
        QCoreApplication.processEvents()
    scr = sh.library_screen
    assert scr.loader.isRunning()                     # el hilo que antes quedaba vivo
    if CLOSE:
        sh.close()
        assert not scr.loader.isRunning()
    print("CERRADO", flush=True)
''')


class LibraryExit(unittest.TestCase):
    def run_child(self, close: bool) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            code = f"ROOT = {ROOT!r}\nCFG = {os.path.join(tmp, 'cfg')!r}\nCLOSE = {close!r}\n" + CHILD
            env = dict(os.environ, QT_QPA_FONTDIR=os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
            return subprocess.run([sys.executable, "-c", code], cwd=tmp, env=env, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=240)

    def test_close_with_library_open_exits_clean(self):
        r = self.run_child(close=True)
        self.assertIn("CERRADO", r.stdout, r.stderr[-2000:])
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])

    def test_loose_window_stops_on_quit(self):
        """La ventana suelta de Library (`open_library`, cuando el Shell no la tiene en su zona) también para sus
        hilos al salir de la aplicación: el Shell solo cierra su pantalla."""
        import types
        from unittest import mock
        import tests._qt_env as QE
        from PySide6.QtWidgets import QWidget
        import library_ui as LU
        QE.app()
        quit_fns = []        # sin emitir aboutToQuit de verdad: pararía también lo de las demás pruebas del proceso
        fake_app = types.SimpleNamespace(aboutToQuit=types.SimpleNamespace(connect=quit_fns.append))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            host = QWidget()
            with mock.patch.object(LU, "_cfg_dir", lambda shell: os.path.join(tmp, "cfg")), \
                    mock.patch.object(LU, "_WINDOW", None), \
                    mock.patch.object(LU, "QCoreApplication", types.SimpleNamespace(instance=lambda: fake_app)):
                win = LU.open_library(host)
                self.assertFalse(win.screen._shut)
                self.assertEqual(len(quit_fns), 1)
                quit_fns[0]()                                   # lo que pasa al salir del bucle de eventos
                self.assertTrue(win.screen._shut)
                win.close()
            host.deleteLater()


if __name__ == "__main__":
    unittest.main()
