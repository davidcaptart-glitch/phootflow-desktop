"""Banco de EVENTS (tools/bench_sesion.py) con una sesión sintética pequeña: analizar con el diario, reanudar,
exportar una muestra, ventana y revisión. Con PHOOTFLOW_SLOW=1, 2000 fotos (≈30 min)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from tools import bench_sesion as B  # noqa: E402

SLOW = os.environ.get("PHOOTFLOW_SLOW") == "1"


class EventsBench(unittest.TestCase):
    def test_session(self):
        folder = tempfile.mkdtemp(prefix="phootflow_bench_test_")
        try:
            n, px = (2000, 3000) if SLOW else (12, 900)
            r = B.run(n, px, folder, workers=2, ui=True, review_steps=5, export_n=2, zip_all=True)
            self.assertTrue(r["ok"], r["problems"])
            names = [row[0] for row in r["rows"]]
            for step in ("Analizar", "Reanudar: leer la caché", "Exportar: muestra", "Revisión: recorrer"):
                self.assertIn(step, names)
            wd = os.path.join(folder, "Editadas", ".phootflow")
            self.assertFalse(os.path.exists(os.path.join(wd, "analisis.parcial.jsonl")))  # el completo lo sustituye
        finally:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
