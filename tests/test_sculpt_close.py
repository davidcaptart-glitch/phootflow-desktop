"""Cerrar SCULPT: con algo en marcha se cancela, se guarda y no queda ningún hilo; y el proceso sale limpio con el visor 3D de verdad."""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from sculpt import ai as A  # noqa: E402
from sculpt import progress as PG  # noqa: E402
from sculpt import store as ST  # noqa: E402
from sculpt_view import SculptView  # noqa: E402
from tests.test_sculpt_view import APP, Base  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = """
import sys, tempfile, time
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
app = QApplication([])
from sculpt_view import SculptView
w = SculptView(tempfile.mkdtemp())
w.setAttribute(Qt.WA_ShowWithoutActivating)
w.setWindowFlag(Qt.Tool)
w.show()
end = time.time() + 1.0
while time.time() < end:
    app.processEvents()
print("GL", w.viewer.r.ok, flush=True)
w.hide()
w.shutdown()
w.deleteLater()                 # y nadie lo atiende: el bucle de eventos ya no corre
"""


class TestCerrar(Base):
    def fresh(self):
        w = SculptView(tempfile.mkdtemp(dir=self.tmp.name))
        self.addCleanup(w.deleteLater)
        w._warn = w._info = self.said.append
        return w

    def slow(self, name, out):
        def f(*_a, **_k):
            try:
                while True:
                    PG.tick(0.2, name)
                    time.sleep(0.005)
            finally:
                time.sleep(0.05)
                out.append(threading.current_thread())
        return f

    def test_con_un_calculo_en_marcha_se_guarda(self):
        w, out = self.fresh(), []
        w.import_drawing(self.path)
        while w.busy:
            APP.processEvents()
        w.model.doc["name"] = "Antes de cerrar"
        w._touched("Nombre")
        self.assertTrue(w.work(self.slow("Remallar", out)))
        w.shutdown()
        self.assertFalse(w.busy)
        out[0].join(2)
        self.assertFalse(out[0].is_alive())
        self.assertEqual(ST.open(w.cfg, w.model.doc["id"])[0].doc["name"], "Antes de cerrar")
        self.assertFalse(w._save.isActive())

    def test_con_la_ia_en_marcha(self):
        import numpy as np
        w, out = self.fresh(), []
        im = np.zeros((100, 100, 4), np.uint8)
        im[20:80, 20:80] = 255
        w.create.pic = A.picture(im)
        with mock.patch.object(A, "model_ready", return_value=True), mock.patch.object(A, "make", self.slow("Imaginar la figura", out)):
            w.create.create()
            time.sleep(0.05)
            t = time.time()
            w.shutdown()
        self.assertLess(time.time() - t, 5)
        self.assertEqual((w.create.job, w.create.got, w.model.doc["parts"]), ("", None, []))
        out[0].join(2)
        self.assertFalse(out[0].is_alive())

    @unittest.skipUnless(sys.platform == "win32", "la caída era con las ventanas de Windows")
    def test_el_proceso_sale_limpio(self):
        env = {**os.environ, "QT_QPA_PLATFORM": "windows", "PYTHONPATH": ROOT}
        try:
            r = subprocess.run([sys.executable, "-c", OUT], cwd=tempfile.gettempdir(), env=env, capture_output=True, text=True,
                               timeout=120)
        except subprocess.TimeoutExpired as e:
            said = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
            if "GL True" in said:
                self.fail("Con el visor 3D abierto, el proceso no termina al salir")
            if "GL" in said:
                self.skipTest("sin OpenGL 3.3")
            self.skipTest("La ventana no llega a abrirse en esta máquina (sin escritorio ni tarjeta): no se puede probar la salida")
        if "GL True" not in r.stdout:
            self.skipTest("sin OpenGL 3.3")
        self.assertEqual(r.returncode, 0, r.stderr[-600:])


if __name__ == "__main__":
    unittest.main()
