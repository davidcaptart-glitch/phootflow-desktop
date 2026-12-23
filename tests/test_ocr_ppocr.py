"""Lector de dorsales local (`ai_core.ocr.ppocr`, D-333). Sin red: la descarga se prueba con un abridor falso. La
lectura de verdad necesita los modelos: `PF_OCR_DIR=<carpeta>` (se descargan con `ppocr.install`)."""
import hashlib
import io
import os
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

import ai_core.ocr as OCR
from ai_core.ocr import ppocr as P


class InstallTest(unittest.TestCase):
    def test_hash_checked_and_nothing_half_done(self):
        good = b"modelo de prueba" * 100
        files = {"det.onnx": ("https://x/det", hashlib.sha256(good).hexdigest(), len(good)),
                 "rec.onnx": ("https://x/rec", hashlib.sha256(b"otro").hexdigest(), 4)}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(P, "FILES", files):
            self.assertFalse(P.installed(d))
            seen = []
            with self.assertRaises(ValueError):          # el segundo no trae lo publicado
                P.install(d, progress=lambda a, b: seen.append(a), opener=lambda u: io.BytesIO(good))
            self.assertTrue(os.path.exists(os.path.join(d, "det.onnx")))
            self.assertFalse(os.path.exists(os.path.join(d, "rec.onnx")), "una huella que no cuadra no se usa")
            self.assertFalse([n for n in os.listdir(d) if n.endswith(".part")], "nada a medias")
            self.assertTrue(seen)
            P.install(d, opener=lambda u: io.BytesIO(good if u.endswith("det") else b"otro"))
            self.assertTrue(P.installed(d))

    def test_official_sources_only(self):
        for url, sha, n in P.FILES.values():
            self.assertTrue(url.startswith("https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/"))
            self.assertEqual(len(sha), 64)
        self.assertEqual(P.SIZE_MB, 13)

    def test_not_available_until_downloaded(self):
        with tempfile.TemporaryDirectory() as d:
            r = P.Reader(d)
            ok, why = r.available()
            self.assertFalse(ok)
            self.assertIn("MB", why)
            self.assertTrue(r.local)


class CutTest(unittest.TestCase):
    def crop(self, occluded: bool):
        c = np.full((48, 120, 3), 0.96, np.float32)
        cv2.putText(c, "23", (30, 38), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0.05, 0.05, 0.05), 3)
        if occluded:
            c[:, 104:] = (0.78, 0.58, 0.45)               # un brazo que tapa el final
        return c

    def test_cut(self):
        self.assertFalse(P.Reader.cut(self.crop(False)))
        self.assertTrue(P.Reader.cut(self.crop(True)))
        pts = np.float32([[-10, 0], [50, 0], [50, 20], [-10, 20]])
        self.assertTrue(P.Reader.cut(self.crop(False), pts, (100, 100)), "se sale del recorte")


@unittest.skipUnless(os.environ.get("PF_OCR_DIR"), "PF_OCR_DIR=<carpeta con los modelos> para leer de verdad")
class ReadTest(unittest.TestCase):
    def test_reads_synthetic_bibs(self):
        from tools import medir_dorsales as M
        res = M.run(os.environ["PF_OCR_DIR"], 40)
        for k in ("limpio", "torcido", "pequeño", "movido"):
            self.assertGreaterEqual(res[k]["aciertos"], 28, k)          # medido con 200: 84–94 %
            self.assertEqual(res[k]["equivocados"], 0, k)
        self.assertLessEqual(res["tapado"]["equivocados"], 12)          # medido con 200: 18 %


if __name__ == "__main__":
    unittest.main()
