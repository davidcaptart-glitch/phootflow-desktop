"""Batería del vectorizador (sección 14): las 10 imágenes sintéticas pasan por el proveedor Clásico con su perfil y
cada resultado se puede editar en VECTOR. Los umbrales son los del Clásico de hoy con un margen: si una mejora los
sube, se suben aquí; si un cambio los baja, la prueba lo dice."""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import masks  # noqa: E402
from ai_core.vectorize import battery as B  # noqa: E402
from ai_core.vectorize import engine as VE  # noqa: E402

# SSIM mínimo por imagen (medido el 16-12-2026 menos ~0,04)
MIN_SSIM = {"logo_simple": 0.94, "logo_complex": 0.93, "icon": 0.95, "drawing": 0.94, "illustration": 0.89,
            "text": 0.94, "transparency": 0.90, "cartoon": 0.87, "silhouette": 0.6, "detailed": 0.83}


class TestBattery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls._model_dir = masks._CFG.get("model_dir")
        masks._CFG["model_dir"] = cls.tmp.name          # sin modelo de personas: silueta por GrabCut, siempre igual
        cls.eng = VE.VectorizeEngine(os.path.join(cls.tmp.name, "ia", "vectorizar"))
        cls.rows = {r["sample"]: r for r in B.run(cls.eng)}

    @classmethod
    def tearDownClass(cls):
        cls.eng.shutdown()
        masks._CFG["model_dir"] = cls._model_dir
        cls.tmp.cleanup()

    def test_ten_distinct_images(self):
        imgs = B.images()
        self.assertEqual(len(imgs), 10)
        self.assertEqual(set(imgs), set(MIN_SSIM))
        again = B.images()
        for k, v in imgs.items():
            self.assertTrue(np.array_equal(v, again[k]), k)        # siempre iguales
        self.assertEqual(imgs["transparency"].shape[2], 4)

    def test_all_convert_and_are_editable(self):
        for name, r in self.rows.items():
            with self.subTest(name):
                self.assertEqual(r["status"], "done")
                self.assertGreaterEqual(r["ssim"], MIN_SSIM[name])
                self.assertTrue(r["editable"], r)
                self.assertGreater(r["vector_nodes"], 0)
                self.assertGreater(r["bytes"], 0)

    def test_transparent_logo_keeps_its_colors(self):
        # con el fondo transparente no hay fondo que quitar: antes «Logo o icono» se llevaba el naranja
        self.assertEqual(self.rows["transparency"]["colors"], 2)

    def test_ssim(self):
        a = B.images()["illustration"]
        self.assertEqual(B.ssim(a, a), 1.0)
        rng = np.random.default_rng(1)
        noisy = lambda sd: (a + rng.normal(0, sd, a.shape)).clip(0, 255).astype(np.uint8)  # noqa: E731
        weak, strong = B.ssim(a, noisy(8)), B.ssim(a, noisy(60))
        self.assertGreater(1.0, weak)
        self.assertGreater(weak, strong)

    def test_report(self):
        rows = list(self.rows.values())
        md = B.report_md(rows)
        self.assertIn("10/10 convertidas", md)
        self.assertEqual(len(B.report_csv(rows).strip().splitlines()), 11)

    def test_user_folder(self):
        import cv2
        d = os.path.join(self.tmp.name, "fotos")
        os.makedirs(d)
        cv2.imwrite(os.path.join(d, "a.png"), cv2.cvtColor(B.images()["icon"], cv2.COLOR_RGB2BGR))
        open(os.path.join(d, "nota.txt"), "w").close()
        rows = B.run(self.eng, folder=d)
        self.assertEqual([(r["sample"], r["profile"], r["status"]) for r in rows], [("a.png", "faithful", "done")])


if __name__ == "__main__":
    unittest.main()
