"""La gráfica (D-453): cuándo se usa, volver al procesador si falla y dar lo mismo. Pasa también en un equipo sin gráfica."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

import cv2
import numpy as np

import camera_look as CL
import dcp
import engine as E
import gpu
import styles
from tests import live_camera as LC


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = os.path.join(tmp.name, "PhootFlow", "grafica.json")
        for p in (mock.patch.object(gpu, "_path", lambda: self.file), mock.patch.dict(gpu._STATE, {"cfg": None, "fails": {}, "why": ""}),
                  mock.patch.dict(gpu._TESTS), mock.patch.dict(os.environ, {"PHOOTFLOW_GPU": "1"})):
            p.start()
            self.addCleanup(p.stop)


class Reparto(Base):
    """Con una gráfica de mentira."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(gpu, "device", lambda: {"name": "Prueba", "driver": "1", "memory": 1000})
        p.start()
        self.addCleanup(p.stop)
        self.cpu_wait = threading.Event()

    def op(self, gpu_out=0.5, cpu_out=0.5, cpu_slow=True):
        def on_cpu():
            if cpu_slow:
                self.cpu_wait.wait(0.02)
            return np.full(1000, cpu_out)
        gpu.register("x", lambda: (lambda: np.full(1000, gpu_out), on_cpu))

    def go(self, on_gpu=lambda: "gráfica", pixels=gpu.MIN_PIXELS):
        return gpu.run("x", on_gpu, lambda: "procesador", pixels)

    def test_mas_rapida_e_igual_va_a_la_grafica_y_se_recuerda(self):
        self.op()
        self.assertEqual(self.go(), "gráfica")
        gpu._STATE["cfg"] = None                                # otro día
        gpu.register("x", lambda: self.fail("ya estaba medido"))
        self.assertEqual(self.go(), "gráfica")

    def test_si_no_da_lo_mismo_no(self):
        self.op(gpu_out=0.51)
        self.assertEqual(self.go(), "procesador")

    def test_si_no_es_mas_rapida_no(self):
        gpu.register("x", lambda: (lambda: self.cpu_wait.wait(0.02) or np.zeros(9), lambda: np.zeros(9)))
        self.assertEqual(self.go(), "procesador")

    def test_lo_pequeno_se_queda(self):
        self.op()
        self.assertEqual(self.go(pixels=1000), "procesador")

    def test_apagada(self):
        self.op()
        gpu.set_enabled(False)
        self.assertEqual(self.go(), "procesador")
        gpu._STATE["cfg"] = None
        self.assertFalse(gpu.enabled())

    def test_si_falla_sigue_el_procesador_y_acaba_dejandola(self):
        self.op()
        calls = []

        def broken():
            calls.append(1)
            raise gpu.Failed("sin memoria")
        for _ in range(gpu.FAILS + 2):
            self.assertEqual(self.go(broken), "procesador")
        self.assertEqual(len(calls), gpu.FAILS)
        self.assertIn("sin memoria", gpu.state()["why"])
        self.assertEqual(gpu.state()["off"], ["x"])
        gpu.set_enabled(True)                                   # volver a encenderla en Ajustes es volver a intentarlo
        self.assertEqual(self.go(), "gráfica")

    def test_una_cuenta_que_falla_no_quita_las_demas(self):
        self.op()
        gpu.register("y", gpu._TESTS["x"])
        gpu._STATE["fails"]["x"] = gpu.FAILS
        self.assertEqual(self.go(), "procesador")
        self.assertEqual(gpu.run("y", lambda: "gráfica", lambda: "procesador"), "gráfica")

    def test_si_la_medida_falla_no_se_guarda_para_siempre(self):
        def test():
            raise cv2.error("controlador roto")
        gpu.register("x", test)
        self.assertEqual(self.go(), "procesador")
        self.assertEqual(gpu.measured(), {})
        self.op()
        self.assertEqual(self.go(), "gráfica")

    def test_otro_controlador_se_vuelve_a_medir(self):
        self.op()
        self.go()
        with mock.patch.object(gpu, "device", lambda: {"name": "Prueba", "driver": "2", "memory": 1000}):
            self.assertEqual(gpu.measured(), {})

    def test_archivo_danado(self):
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w", encoding="utf-8") as f:
            f.write("[1, 2")
        self.op()
        self.assertEqual(self.go(), "gráfica")

    def test_una_cuenta_a_la_vez(self):
        self.op()
        self.go()
        inside, worst = [], []

        def slow():
            inside.append(1)
            worst.append(len(inside))
            self.cpu_wait.wait(0.01)
            inside.pop()
            return "gráfica"
        ts = [threading.Thread(target=self.go, args=(slow,)) for _ in range(5)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(max(worst), 1)


class SinGrafica(Base):
    def test_todo_sigue(self):
        with mock.patch.object(gpu, "device", lambda: None):
            img = gpu.sample(1000, 1100)
            self.assertEqual(E.tone(img, 0.3).shape, img.shape)
            self.assertFalse(os.path.exists(self.file))


def _develop(path):
    """Una foto inventada, revelada entera como en EVENTS."""
    ph, st = E.Photo(path), E.Settings()
    E.analyze(ph, st, False)
    st.style = dict(styles.BASE, warmth=2.0, lut=(100 * np.linspace(0, 1, 64) ** 1.05).tolist())
    return E.develop(ph, st)


def _raw(folder):
    path = os.path.join(folder, "a.dng")
    with open(path, "wb") as f:
        f.write(LC.raw(LC.scene(5, 1500, 1000)))
    return path


class FalloAMitad(Base):
    """La gráfica se cae en mitad de una foto: sale la misma, con el procesador, sin error y sin escribir nada en la consola."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = _raw(tmp.name)
        with mock.patch.dict(os.environ, {"PHOOTFLOW_GPU": "0"}):
            self.cpu = _develop(self.path)

    def same(self):
        out = io.StringIO()
        with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
            got = _develop(self.path)
        self.assertEqual(out.getvalue(), "")
        d = np.abs(got - self.cpu)
        self.assertLess(float(d.max()), 8 / 255)                 # los sueltos que caen entre dos pasos de una tabla
        return float(np.quantile(d, 0.999))

    def test_cada_fallo(self):
        for e in (gpu.Failed("OpenCL -4"), cv2.error("OpenCL error CL_OUT_OF_RESOURCES"), MemoryError(), OSError("access violation")):
            with self.subTest(type(e).__name__), mock.patch.object(gpu, "ready", lambda op: True), \
                    mock.patch.object(gpu.Program, "rows", side_effect=e), mock.patch.object(gpu, "nlm", side_effect=e), \
                    mock.patch.object(E, "_sharpen_gpu", side_effect=e):
                self.assertEqual(self.same(), 0.0)

    @unittest.skipIf(gpu.device() is None, "sin gráfica")
    def test_el_controlador_se_corta_y_vuelve(self):
        for op in gpu._TESTS:
            gpu.ready(op)
        with mock.patch.object(gpu, "ready", lambda op: gpu._STATE["fails"].get(op, 0) < gpu.FAILS):
            for where in ("clEnqueueReadBuffer", "clCreateBuffer", "clEnqueueNDRangeKernel"):
                with self.subTest(where):
                    gpu._STATE["fails"].clear()
                    old, real, n = gpu._cl(), getattr(gpu._cl().dll, where), []

                    def broken(*a):
                        n.append(1)
                        if len(n) == 2:
                            if where == "clCreateBuffer":
                                a[4]._obj.value = -4
                                return None
                            return -5
                        return real(*a)
                    with mock.patch.object(old.dll, where, broken):
                        self.assertLess(self.same(), 1 / 255)
                    self.assertGreaterEqual(len(n), 2)
                    self.assertIsNot(gpu._cl(), old)             # contexto nuevo: la siguiente foto vuelve a la gráfica
                    self.assertLess(self.same(), 1 / 255)
                    self.assertEqual(gpu.state()["off"], [])

    def test_un_pc_sin_opencl(self):
        code = ("import aislar; aislar.activate()\nimport numpy as np, gpu\nfrom tests import test_gpu as T\n"
                "assert gpu.device() is None\nnp.save('OUT', T._develop('PATH'))\n").replace("PATH", self.path.replace("\\", "/"))
        out = self.path.replace("\\", "/") + ".npy"
        r = subprocess.run([sys.executable, "-c", code.replace("OUT", out)], capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, OPENCV_OPENCL_RUNTIME="disabled", OPENCV_OPENCL_DEVICE="disabled"))
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertLess(float(np.abs(np.load(out) - self.cpu).max()), 1e-6)
        self.assertNotIn("penCL", r.stdout + r.stderr)


@unittest.skipIf(gpu.device() is None, "sin gráfica")
class Igual(Base):
    """Las cuentas de verdad: en esta gráfica dan lo mismo que el procesador, también con franjas y tamaños raros."""

    def test_cada_cuenta(self):
        for op, test in gpu._TESTS.items():
            with self.subTest(op):
                a, b = test()
                d = np.abs(a().astype(np.float64) - b())
                self.assertLessEqual((d > gpu.MAX_DIFF).mean(), gpu.STRAY)

    def test_por_franjas(self):
        img = gpu.sample(1001, 1103)
        rows = E._TONE.rows
        a = rows(img, [E._FILMIC, len(E._FILMIC), 1.5], strip=100)
        self.assertTrue(np.array_equal(a, rows(img, [E._FILMIC, len(E._FILMIC), 1.5], strip=5000)))
        u = (gpu.sample(700, 503, 1) * 65535).astype(np.uint16)
        self.assertLessEqual(int(np.abs(gpu.nlm(u, 771.0, 15, strip=128).astype(int) - E._nlm_cpu(u, 3.0, 15)).max()), 4)

    def test_las_tres_salidas_del_perfil(self):
        img, m = gpu.sample(300, 400), np.eye(3, dtype=np.float32)
        for mode, clip in ((0, True), (1, False)):
            a = dcp._on_gpu(img * 1.5, m, None, False, None, False, 1.0, mode)
            self.assertLess(float(np.abs(a - dcp._apply_cpu(img * 1.5, m, None, False, None, False, 1.0, 768, clip)).max()), 1e-4)

    def test_la_camara_sin_nada_aprendido(self):
        from types import SimpleNamespace
        x = np.linspace(0, 1, 32)
        pr = SimpleNamespace(curve=np.stack([x, x * x * (3 - 2 * x)], -1), look=None, look_srgb=False)
        img = gpu.sample(300, 400)
        self.assertLess(float(np.abs(CL._render_gpu(img, pr, None, 0.5, 0.4) - CL._render_cpu(img, pr, None, 0.5, 0.4)).max()), 1 / 255)


if __name__ == "__main__":
    unittest.main()
