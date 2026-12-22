"""Carpeta en directo: ¿está completo el archivo? (`live/integrity.py`) y el simulador de cámara."""
import tests._qt_env  # noqa: F401
import io
import os
import tempfile
import unittest

import numpy as np
from PIL import Image

import engine as E
from live import integrity as I
from tests import live_camera as C


class Integrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.img = C.scene(3, 960, 640)
        cls.raw, cls.jpg = C.raw(cls.img), C.jpeg(cls.img)

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def put(self, name, data):
        p = os.path.join(self.d, name)
        C.write(p, data)
        return p

    def test_simulated_raw_is_read_by_libraw_with_its_exif(self):
        p = self.put("DSC00001.ARW", self.raw)
        lin = E.load_linear(p, half=True)
        self.assertEqual(lin.shape, (320, 480, 3))
        self.assertGreater(float(np.corrcoef(lin[..., 1].ravel(), self.img[::2, ::2, 1].ravel() ** 2.2)[0, 1]), 0.9)
        ph = E.Photo(path=p)
        E.read_meta(ph)
        self.assertEqual((ph.when, ph.iso, ph.meta["model"]), (C.T0, 400, "ILCE-6700"))

    def test_complete_files(self):
        for name, data in (("a.ARW", self.raw), ("a.JPG", self.jpg)):
            c = I.check(self.put(name, data))
            self.assertTrue(c.ok, c)
            self.assertEqual((c.size, len(c.sha)), (len(data), 64))
        im = Image.fromarray((self.img * 255).astype(np.uint8))
        for ext, fmt in ((".png", "PNG"), (".webp", "WEBP"), (".bmp", "BMP"), (".tif", "TIFF")):
            b = io.BytesIO()
            im.save(b, fmt)
            self.assertTrue(I.check(self.put("x" + ext, b.getvalue())).ok, ext)
            self.assertEqual(I.check(self.put("y" + ext, b.getvalue()[:-5000])).status, I.PARTIAL, ext)

    def test_any_cut_is_partial_never_good(self):
        for name, data in (("a.ARW", self.raw), ("a.JPG", self.jpg)):
            for k in (0, 1, 10, 200, 1000, len(data) // 4, len(data) // 2, len(data) - 3000, len(data) - 1):
                self.assertEqual(I.check(self.put(name, data[:k])).status, I.PARTIAL, (name, k))

    def test_zeros_after_a_power_cut(self):
        """El tamaño final está, pero parte del contenido son ceros."""
        for name, data in (("a.ARW", self.raw), ("a.JPG", self.jpg)):
            self.assertEqual(I.check(self.put(name, bytes(len(data)))).status, I.PARTIAL)
            for a in (len(data) // 3, len(data) - 70_000):
                c = I.check(self.put(name, data[:a] + bytes(len(data) - a)))
                self.assertEqual(c.status, I.PARTIAL, (name, a))
        hole = 300_000                                   # agujero en medio con el final bueno
        c = I.check(self.put("b.ARW", self.raw[:hole] + bytes(2 * I.ZERO_RUN) + self.raw[hole + 2 * I.ZERO_RUN:]))
        self.assertEqual((c.status, c.reason), (I.PARTIAL, I.WHY_ZEROS))
        self.assertTrue(I.check(self.put("lisa.JPG", C.jpeg(np.zeros((3000, 4000, 3), np.float32)))).ok)

    def test_not_a_photo(self):
        self.assertEqual(I.check(self.put("a.jpg", b"<html>esto no es una foto</html>")).status, I.DAMAGED)

    def test_file_still_open_for_writing_waits(self):
        p, seen = os.path.join(self.d, "a.JPG"), []
        C.write(p, self.jpg, keep_open=lambda: seen.append(I.check(p)))
        if os.name == "nt":
            self.assertEqual((seen[0].status, seen[0].reason), (I.PARTIAL, I.WHY_BUSY))
        self.assertTrue(I.check(p).ok)

    def test_own_jpeg_quick_check(self):
        self.assertTrue(I.good_jpeg(self.put("a.jpg", self.jpg)))
        self.assertFalse(I.good_jpeg(self.put("a.jpg", bytes(5000))))
        self.assertFalse(I.good_jpeg(self.put("a.jpg", self.jpg[:-900])))
        self.assertFalse(I.good_jpeg(os.path.join(self.d, "no.jpg")))


if __name__ == "__main__":
    unittest.main()
