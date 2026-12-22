"""qt_threads.finish_on_quit: al salir de PhootFlow, un hilo de trabajo para (si sabe) y se espera; nunca se destruye
en marcha. Exportar lo que ves (shell_panes), combinar en HDR/panorama (studio_merge) y ampliar con IA (fx_ui)."""
import contextlib
import os
import subprocess
import sys
import textwrap
import time
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CHILD = textwrap.dedent(r'''
    import os, sys, time
    sys.path.insert(0, ROOT)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QThread, QTimer
    from PySide6.QtWidgets import QApplication, QWidget
    import qt_threads as QT
    app = QApplication([])
    w = QWidget(); w.show()

    class Work(QThread):
        stop = False
        def run(self):
            while not self.stop:
                time.sleep(0.01)

    t = Work()
    t.start()
    if GUARD:
        QT.finish_on_quit(t, lambda: setattr(t, "stop", True))
    QTimer.singleShot(200, w.close)              # se cierra la última ventana con el hilo trabajando
    app.exec()
    print("SALIDA", flush=True)
''')


def run_child(guard: bool) -> subprocess.CompletedProcess:
    code = f"ROOT = {ROOT!r}\nGUARD = {guard!r}\n" + CHILD
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)


class _FakeQuit:
    """Un `aboutToQuit` de prueba: emitir el de verdad pararía también lo que tienen en marcha las demás pruebas del
    proceso (la pantalla de Library, las ventanas sueltas…), como al salir de PhootFlow."""
    def __init__(self):
        self.fns = []

    def connect(self, fn):
        self.fns.append(fn)

    def disconnect(self, fn):
        self.fns.remove(fn)

    def emit(self):
        for fn in list(self.fns):
            fn()


@contextlib.contextmanager
def _fake_quit(QT):
    from unittest import mock
    sig = _FakeQuit()
    app = types.SimpleNamespace(aboutToQuit=sig)
    with mock.patch.object(QT, "QCoreApplication", types.SimpleNamespace(instance=lambda: app)):
        yield sig


class FinishOnQuit(unittest.TestCase):
    def test_stops_and_waits_on_quit(self):
        from PySide6.QtCore import QCoreApplication, QThread
        import qt_threads as QT
        tests._qt_env.app()
        stopped = []

        class Work(QThread):
            stop = False

            def run(self):
                while not self.stop:
                    time.sleep(0.01)

        t = Work()
        t.start()
        with _fake_quit(QT) as quit_:
            QT.finish_on_quit(t, lambda: (stopped.append(1), setattr(t, "stop", True)))
            quit_.emit()
        self.assertEqual(stopped, [1])
        self.assertTrue(t.isFinished())
        QCoreApplication.processEvents()                     # `finished`: se olvida

    def test_thread_that_ends_alone_is_forgotten(self):
        from PySide6.QtCore import QCoreApplication, QThread
        import qt_threads as QT
        tests._qt_env.app()
        called = []

        class Quick(QThread):
            def run(self):
                pass

        t = Quick()
        with _fake_quit(QT) as quit_:
            QT.finish_on_quit(t, lambda: called.append(1))
            t.start()
            t.wait()
            for _ in range(3):
                QCoreApplication.processEvents()
            self.assertEqual(quit_.fns, [])                  # se olvidó al acabar
            quit_.emit()
        self.assertEqual(called, [])

    def test_upscale_dialog_closed_with_x_stops_the_job(self):
        """Ampliar con IA: la X de la ventana (reject) cancela y espera; antes el hilo seguía trabajando solo."""
        from unittest import mock
        import numpy as np
        import fx_ui
        tests._qt_env.app()
        seen = []

        def fake_upscale(img, factor, ai, progress, cancelled):
            while not cancelled():
                time.sleep(0.01)
            seen.append("cancelado")
            raise RuntimeError("Cancelado")

        dlg = fx_ui.UpscaleDialog(None, lambda: np.zeros((8, 8, 3), np.float32), (8, 8))
        dlg.ai.setChecked(False)
        with mock.patch.object(fx_ui.FX, "upscale", fake_upscale):
            dlg._go()
            job = dlg.job
            time.sleep(0.1)
            self.assertTrue(job.isRunning())
            dlg.reject()
        self.assertTrue(job.isFinished())
        self.assertEqual(seen, ["cancelado"])
        dlg.deleteLater()

    def test_process_exits_clean(self):
        r = run_child(guard=True)
        self.assertIn("SALIDA", r.stdout, r.stderr[-1500:])
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        r = run_child(guard=False)                           # sin él, Qt tumba el proceso al salir
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
