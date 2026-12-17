"""Caché del análisis de sesiones grandes: diario incremental durante el análisis y analisis.json completo al acabar."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine as E  # noqa: E402


class SessionCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "fotos")
        self.wd = os.path.join(self.tmp.name, "Editadas", ".phootflow")
        os.makedirs(self.src)
        self.st = E.Settings()
        self.photos = []
        for i in range(6):
            p = os.path.join(self.src, f"IMG_{i:04d}.jpg")
            with open(p, "wb") as f:
                f.write(b"x" * (100 + i))
            self.photos.append(E.Photo(path=p))

    def tearDown(self):
        self.tmp.cleanup()

    def analyse(self, idx):
        for i in idx:
            self.photos[i].thumb, self.photos[i].ev, self.photos[i].sharp = b"jpg%d" % i, 0.1 * i, 10.0 + i

    def fresh(self):
        return [E.Photo(path=p.path) for p in self.photos]

    def journal(self):
        with open(os.path.join(self.wd, E._JOURNAL), encoding="utf-8") as f:
            return [json.loads(line)["n"] for line in f]

    def test_partial_appends_only_new_photos(self):
        self.analyse([0, 1])
        E.save_session(self.photos, self.st, self.wd, partial=True)
        self.analyse([2])
        E.save_session(self.photos, self.st, self.wd, partial=True)
        E.save_session(self.photos, self.st, self.wd, partial=True)  # nada nuevo: no repite
        self.assertEqual(self.journal(), ["IMG_0000.jpg", "IMG_0001.jpg", "IMG_0002.jpg"])
        self.assertFalse(os.path.exists(os.path.join(self.wd, "analisis.json")))
        self.assertTrue(E.has_saved_work(self.wd))
        # un cierre a medias: se recupera desde el diario
        again = self.fresh()
        self.assertEqual(E.load_session(again, self.st, self.wd), 3)
        self.assertEqual(again[2].thumb, b"jpg2")
        self.assertAlmostEqual(again[2].sharp, 12.0)

    def test_full_save_replaces_journal(self):
        self.analyse([0, 1])
        E.save_session(self.photos, self.st, self.wd, partial=True)
        self.analyse([2, 3])
        E.save_session(self.photos, self.st, self.wd)
        self.assertFalse(os.path.exists(os.path.join(self.wd, E._JOURNAL)))
        with open(os.path.join(self.wd, "analisis.json"), encoding="utf-8") as f:
            self.assertEqual(sorted(json.load(f)), [f"IMG_{i:04d}.jpg" for i in range(4)])

    def test_resume_then_partial_writes_only_new(self):
        self.analyse([0, 1, 2])
        E.save_session(self.photos, self.st, self.wd)
        again = self.fresh()
        self.assertEqual(E.load_session(again, self.st, self.wd), 3)
        for i in (4, 5):
            again[i].thumb = b"new%d" % i
        E.save_session(again, self.st, self.wd, partial=True)
        self.assertEqual(self.journal(), ["IMG_0004.jpg", "IMG_0005.jpg"])
        third = self.fresh()
        self.assertEqual(E.load_session(third, self.st, self.wd), 5)  # analisis.json + diario

    def test_journal_overrides_and_skips_broken_line(self):
        self.analyse([0])
        E.save_session(self.photos, self.st, self.wd)
        again = self.fresh()
        E.load_session(again, self.st, self.wd)
        # la foto cambia en disco: se vuelve a analizar y va al diario
        with open(again[0].path, "ab") as f:
            f.write(b"!")
        again[0].sharp = 99.0
        E._journaled[E._wd_key(self.wd)].discard("IMG_0000.jpg")
        E.save_session(again, self.st, self.wd, partial=True)
        with open(os.path.join(self.wd, E._JOURNAL), "a", encoding="utf-8") as f:
            f.write('{"n": "IMG_0001.jpg", "sig": ')  # línea cortada
        third = self.fresh()
        self.assertEqual(E.load_session(third, self.st, self.wd), 1)
        self.assertEqual(third[0].sharp, 99.0)

    def test_changed_file_or_missing_thumb_not_reused(self):
        self.analyse([0, 1])
        E.save_session(self.photos, self.st, self.wd)
        os.remove(os.path.join(self.wd, "IMG_0001.jpg.thumb.jpg"))
        with open(self.photos[0].path, "ab") as f:
            f.write(b"!")
        self.assertEqual(E.load_session(self.fresh(), self.st, self.wd), 0)


if __name__ == "__main__":
    unittest.main()
