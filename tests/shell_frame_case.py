"""La ventana real con el marco nuevo, para `test_shell_frame*.py`."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QCoreApplication, QEvent, QSettings
from PySide6.QtWidgets import QApplication

import entitlements as EN
import shell_frame as F


def pump(n=6):
    for _ in range(n):
        QApplication.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


class FrameCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.cfg = tempfile.mkdtemp()
        os.environ.pop(F.ENV_VAR, None)
        cls.ps = [mock.patch.object(A, "CFG_DIR", cls.cfg), mock.patch.object(A.Main, "load_models", lambda s: None),
                  mock.patch.object(A.Main, "check_update", lambda s, m: None), mock.patch.object(A.Shell, "remember_start", False)]
        for p in cls.ps:
            p.start()
        A.make_app()
        import graphics_fonts
        graphics_fonts.load()   # el Shell las carga al rato, y sin pantalla eso cambia la letra a mitad de una prueba
        QSettings("PhootFlow", "PhootFlow").remove("shell")
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()
        cls.sh.resize(1500, 900)
        cls.sh.show()
        pump(20)
        cls.f = cls.sh.frame_c

    @classmethod
    def tearDownClass(cls):
        cls.f.set_on(False)
        cls.sh.close()
        for p in cls.ps:
            p.stop()
        shutil.rmtree(cls.cfg, True)

    def setUp(self):
        self.f.set_on(False)
        self.sh.s.remove("shell")
        self.sh.resize(1500, 900)
        self.sh.switch("events")
        self.sh.activateWindow()
        pump()

    def on(self):
        self.f.set_on(True)
        pump()
        return self.f

    def shown(self):
        return [k for k, b in self.f.bar.buttons_.items() if not b.isHidden()]
