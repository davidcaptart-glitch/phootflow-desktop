"""Los temporizadores de las distribuciones (`*_layout.py`) no saltan sobre widgets ya borrados: cada
`QTimer.singleShot(0, …)` lleva como contexto el widget que usa, y si se borra antes, el temporizador no salta.
Antes, en la batería completa, «Internal C++ object (QListWidget) already deleted» en edits_layout `_fit_lib` y
`_fit_layers` (la vista de Edits cerrada con el temporizador aún pendiente)."""
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class LayoutTimers(unittest.TestCase):
    def test_every_zero_timer_has_a_context(self):
        bad = []
        for fn in sorted(os.listdir(ROOT)):
            if not fn.endswith("_layout.py"):
                continue
            with open(os.path.join(ROOT, fn), encoding="utf-8") as f:
                for i, line in enumerate(f, 1):
                    if re.search(r"QTimer\.singleShot\(\s*\d+\s*,\s*(lambda\b|[\w.]+\s*\))", line):
                        bad.append(f"{fn}:{i}")
        self.assertEqual(bad, [], "QTimer.singleShot sin el widget como contexto")

    def test_edits_lists_deleted_before_the_timer(self):
        import app as A
        import entitlements as EN
        errors = []
        old_hook = sys.excepthook
        sys.excepthook = lambda *exc: (errors.append(exc[1]), __import__("traceback").print_exception(*exc))
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        old_cfg, saved = A.CFG_DIR, (A.Main.load_models, A.Main.check_update)
        A.CFG_DIR = os.path.join(tmp.name, "cfg")
        A.Main.load_models = lambda self: None                  # sin red
        A.Main.check_update = lambda self, manual: None
        try:
            A.make_app()
            A.Shell.remember_start = False
            sh = A.Shell()
            sh._ent = EN.Entitlements(None)
            sh.apply_rights()
            v = sh.edits
            v.film.addItem("a.jpg")                             # rowsInserted → temporizador pendiente
            v.layer_list.addItem("Capa")
            v.film.deleteLater()
            v.layer_list.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            for _ in range(5):
                QCoreApplication.processEvents()                 # ahora saltaría el temporizador
            self.assertEqual([str(e) for e in errors], [])
            sh.close()
            sh.deleteLater()
            QCoreApplication.processEvents()
        finally:
            sys.excepthook = old_hook
            A.CFG_DIR = old_cfg
            A.Main.load_models, A.Main.check_update = saved
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
