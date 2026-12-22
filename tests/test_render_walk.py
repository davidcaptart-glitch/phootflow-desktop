"""Lo que falló en el recorrido de RENDER por la app de verdad: el suelo cortado, la prenda simulada dos veces a la vez."""
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import _qt_env  # noqa: E402,F401
import fashion_garments as FG  # noqa: E402
import fashion_sim as FS  # noqa: E402
from render3d import lights as LT  # noqa: E402
from render3d import shots as SH  # noqa: E402


class SueloTest(unittest.TestCase):
    def test_el_suelo_del_fondo_no_se_corta_delante(self):
        """Todo lo del fondo infinito que cae dentro del encuadre está más allá del plano cercano."""
        r = 14.0
        p = LT.backdrop_prim(r)["pos"] - [0, r, 0]
        x, z = np.meshgrid(np.linspace(p[:, 0].min(), p[:, 0].max(), 80), np.linspace(-r, p[:, 2].max(), 200))
        floor = np.column_stack([x.ravel(), np.full(x.size, -r), z.ravel(), np.ones(x.size)])
        for focal in (35, 85, 100, 200):
            cam = SH.camera(SH.clean({"view": {"view": "persp", "yaw": 20, "pitch": 20, "dist": r * focal / 7, "target": [0, 0, 0], "radius": r},
                                      "focal": focal, "size": [1600, 2000]}))
            proj, view = cam.matrices(0.8)
            q = floor @ (np.asarray(proj) @ np.asarray(view)).T
            seen = (q[:, 3] > cam.dist * 0.02) & (np.abs(q[:, 0]) < q[:, 3]) & (np.abs(q[:, 1]) < q[:, 3])
            self.assertTrue(seen.any())
            self.assertTrue(np.all(q[seen, 2] >= -q[seen, 3]), focal)


class CaidaTest(unittest.TestCase):
    def test_la_misma_prenda_no_se_simula_dos_veces_a_la_vez(self):
        d = FG.catalog(tempfile.gettempdir())["tee-classic"]
        now, most, guard = [0], [0], threading.Lock()

        def slow(*_a):
            with guard:
                now[0] += 1
                most[0] = max(most[0], now[0])
            time.sleep(0.05)
            with guard:
                now[0] -= 1
            return {}

        def run(sizes):
            most[0] = 0
            ts = [threading.Thread(target=FS.drape, args=(d, s), kwargs={"cache_dir": "x"}) for s in sizes]
            [t.start() for t in ts]
            [t.join() for t in ts]
            return most[0]
        with mock.patch.object(FS, "_drape", slow):
            self.assertEqual(run(["M", None, "M"]), 1)                       # sin talla es la de partida: la misma
            self.assertGreater(run(["M", "L", "S"]), 1)                      # otras no se esperan


if __name__ == "__main__":
    unittest.main()
