"""Varios hilos calculando a la vez con numpy no tumban el programa.

numpy 2.4.6 trae una biblioteca de álgebra (OpenBLAS 0.3.31) que reparte cada cuenta entre todos los núcleos. Si dos hilos piden cuentas a la vez, en
Windows cae («access violation») o se queda colgada en segundos: visto en `test_tattoo_client_ui` y repetido con solo `numpy.linalg.pinv` o
`colores @ matriz`. Con un hilo por cuenta no pasa, y las cuentas pequeñas van más deprisa. Se pide con OPENBLAS_NUM_THREADS antes de cargar numpy."""
import os
import re
import subprocess
import sys
import unittest

import tests  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = """
import sys, threading, time
sys.path.insert(0, sys.argv[1])
import aislar
import numpy as np
colors, turn = np.random.default_rng(0).random((400000, 3)), np.eye(3) + .1
near = np.diag(np.full(200, 4.0)) - np.eye(200, k=1) - np.eye(200, k=-1)
end, done = time.time() + 6, []
def work(k):
    while time.time() < end:
        colors @ turn
        np.linalg.pinv(near, hermitian=True)
    done.append(k)
ts = [threading.Thread(target=work, args=(k,), daemon=True) for k in range(4)]
[t.start() for t in ts]
[t.join(40) for t in ts]
print("hechos", len(done))
"""


class OneThreadEach(unittest.TestCase):
    def test_set_before_numpy(self):
        """Lo pone cada arranque, y antes de que nada cargue numpy."""
        for name in ("app.py", "phootflow_visor.py", "aislar.py"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                src = f.read()
            at = src.index('os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")')
            before = set(re.findall(r"^(?:import|from) (\w+)", src[:at], re.M))
            self.assertFalse({"numpy", "cv2", "engine", "scipy"} & before, name)
            self.assertLessEqual({m for m in before if os.path.exists(os.path.join(ROOT, m + ".py")) or os.path.isdir(os.path.join(ROOT, m))}, set(), name)

    def test_four_threads_at_once(self):
        env = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"}
        r = subprocess.run([sys.executable, "-c", CODE, ROOT], capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual((r.returncode, r.stdout.split()[:2]), (0, ["hechos", "4"]), r.stderr[-800:])


if __name__ == "__main__":
    unittest.main()
