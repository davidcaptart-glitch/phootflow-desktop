"""Copias de seguridad (D-428/D-429), pieza 3: los originales (`storage.originals`). A la nube, apagados de fábrica
y con el cálculo antes; nunca se mueven ni se tocan. Sin red: el Drive falso de S3."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import config as SC  # noqa: E402
from storage import originals as ORIG  # noqa: E402
from storage import sync as SY  # noqa: E402
from tests.test_storage_status import Base, read, write  # noqa: E402


class OriginalsTest(Base):
    def setUp(self):
        super().setUp()
        self.raw = write(os.path.join(self.sess, "DSC0001.ARW"), b"r" * 3000)
        self.jpg = write(os.path.join(self.sess, "DSC0002.JPG"), b"j" * 1000)
        self.zip = write(os.path.join(self.sess, "Originales.zip"), b"z" * 500)
        self.edit = write(os.path.join(self.sess, "Editadas", "Entrega", "Color", "DSC0001.jpg"), b"e")
        write(os.path.join(self.sess, "Descartadas", "DSC0009.ARW"), b"d" * 99)
        write(os.path.join(self.sess, ".phootflow", "analisis.json"), b"{}")

    def test_what_counts_as_an_original(self):
        self.assertTrue(SY.is_original(self.raw))
        self.assertTrue(SY.is_original(self.zip))
        self.assertFalse(SY.is_original(self.edit))
        self.assertFalse(SY.is_original(os.path.join(self.sess, "Editadas", "DSC0001.jpg")))

    def test_estimate_before_anything(self):
        e = ORIG.estimate([self.sess])
        self.assertEqual((e.count, e.bytes, e.zips), (3, 4500, 1))
        self.assertIn("3 archivos", e.text())
        self.assertIn("ZIP", e.text())
        self.assertEqual(ORIG.estimate([]).text(), "No hay originales en esas carpetas")

    def test_off_by_default_everywhere(self):
        self.assertFalse(ORIG.enabled(self.cfg))
        with self.assertRaises(ORIG.Off):
            ORIG.upload(self.cfg_dir, [self.sess], storage=self.st)
        self.st.sync_folder(self.sess)                               # el híbrido sube la sesión, sin originales
        self.q.run_all()
        names = [f["name"] for f in self.fake.files.values()]
        self.assertNotIn("DSC0001.ARW", names)
        self.assertNotIn("Originales.zip", names)
        self.assertIn("DSC0001.jpg", names)

    def test_turned_on_they_go_and_stay_untouched(self):
        ORIG.set_cloud(self.cfg, True, "drive")
        self.assertIsNotNone(ORIG.upload(self.cfg_dir, [self.sess], storage=self.st))
        self.q.run_all()
        self.assertEqual(self.drive_file("PhootFlow/Originales/Boda/DSC0001.ARW")[1], read(self.raw))
        self.assertEqual(self.drive_file("PhootFlow/Originales/Boda/Originales.zip")[1], read(self.zip))
        self.assertTrue(os.path.exists(self.raw) and os.path.exists(self.zip))     # nunca se mueven
        self.assertIsNone(ORIG.upload(self.cfg_dir, [self.sess], storage=self.st))  # ya están: nada que subir
        names = [f["name"] for f in self.fake.files.values()]
        self.assertNotIn("DSC0009.ARW", names)                       # lo descartado, nunca

    def test_turning_on_needs_an_account(self):
        cfg = SC.default_config()
        ORIG.set_cloud(cfg, True)
        self.st._config = cfg
        with self.assertRaises(ORIG.Off):
            ORIG.upload(self.cfg_dir, [self.sess], storage=self.st)


if __name__ == "__main__":
    unittest.main()
