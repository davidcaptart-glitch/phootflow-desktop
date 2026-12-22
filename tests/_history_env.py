"""Ayudas de las pruebas del historial por acciones con la vista real (Graphics, Flow, Fashion)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from actions import bind as AB  # noqa: E402
from history import delta as D  # noqa: E402
from history import live as HL  # noqa: E402
from history import store as HS  # noqa: E402


def _pump(n: int = 5) -> None:
    for _ in range(n):
        APP.processEvents()


def _mouse(w, kind, pos, buttons=Qt.LeftButton, button=Qt.LeftButton):
    p = QPointF(pos)
    ev = QMouseEvent(kind, p, w.mapToGlobal(pos).toPointF(), button, buttons, Qt.NoModifier)
    QApplication.sendEvent(w, ev)


def _drag(w, a, b, steps: int = 6):
    _mouse(w, QEvent.MouseButtonPress, a)
    for i in range(1, steps + 1):
        p = a + (b - a) * (i / steps)
        _mouse(w, QEvent.MouseMove, p.toPoint() if hasattr(p, "toPoint") else p, button=Qt.NoButton)
        _pump(1)
    _mouse(w, QEvent.MouseButtonRelease, b, buttons=Qt.NoButton)
    _pump()


class _Base(unittest.TestCase):
    env = ""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)   # la vista aún escribe al cerrar
        self.root = os.path.join(self.tmp.name, "historial")
        self.st = HS.HistoryStore(self.root)
        HL.install(self.st, background=False)

    def tearDown(self):
        HL.uninstall()
        self.st.close()
        self.tmp.cleanup()

    def tr(self):
        return HL.tracker(self.env)

    def labels(self) -> list[str]:
        self.tr().flush()
        fid, _ = self.tr().current()
        b = self.st.active(fid)
        return [self.st.action(i)["label"] for i in self.st.chain(b["head"])]

    def cursor(self):
        fid, _ = self.tr().current()
        return self.st.action(self.st.active(fid)["cursor"])

    def reopen(self):
        """Cerrar y abrir el historial (otro proceso): el mismo almacén en disco, trackers nuevos."""
        HL.uninstall()
        self.st.close()
        self.st = HS.HistoryStore(self.root)
        HL.install(self.st, background=False)


