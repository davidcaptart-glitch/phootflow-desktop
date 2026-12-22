"""Carpeta en directo: traer fotos de una tarjeta comprobando la copia (`live/ingest.py`)."""
import tests._qt_env  # noqa: F401
import os
import shutil
import tempfile
import unittest
from collections import namedtuple
from unittest import mock

import engine as E
from live import ingest as G
from live import store as S
from live import watch as W
from tests import live_camera as C


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


class Ingest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.card = os.path.join(self.root, "tarjeta", "DCIM", "100MSDCF")
        self.dest = os.path.join(self.root, "sesion")
        os.makedirs(self.card)
        os.makedirs(self.dest)
        self.store = S.Store(os.path.join(self.root, "trabajo")).open()
        self.addCleanup(self.store.close)
        self.clock = Clock()
        self.src = self.source()
        self.cam = C.Camera(self.card, size=(240, 160))

    def source(self, folder="tarjeta"):
        return G.Source(os.path.join(self.root, folder), self.dest, self.store, settle=1.0, clock=self.clock)

    def run_all(self, src=None):
        src, out = src or self.src, []
        for _ in range(4):
            self.clock.t += 1.5
            src.scan()
            while True:
                r = src.copy_next()
                if r is None:
                    break
                out.append(r)
        return out

    def files(self, d=None):
        return sorted(os.listdir(d or self.dest))

    def test_copies_are_identical_and_the_card_is_untouched(self):
        ps = self.cam.take() + self.cam.take()
        with open(os.path.join(self.card, "DSC00001.xmp"), "w") as f:
            f.write("<x/>")
        before = {p: (G.sha_file(p), os.stat(p).st_mtime_ns) for p in ps}
        self.assertEqual(sum(r["copied"] for r in self.run_all()), 4)
        self.assertEqual(self.files(), ["DSC00001.ARW", "DSC00001.JPG", "DSC00001.xmp", "DSC00002.ARW", "DSC00002.JPG"])
        for p, was in before.items():
            q = os.path.join(self.dest, os.path.basename(p))
            self.assertEqual((G.sha_file(q), os.stat(q).st_mtime_ns), was)
            self.assertEqual((G.sha_file(p), os.stat(p).st_mtime_ns), was)
        self.assertEqual(self.run_all(self.source()), [])                 # al reabrir no repite nada

    def test_numbering_starts_again(self):
        """Tarjeta formateada: vuelve DSC00001 con otras fotos, y el RAW y el JPG siguen juntos aunque lleguen separados."""
        self.cam.take()
        self.run_all()
        first = G.sha_file(os.path.join(self.dest, "DSC00001.ARW"))
        for f in os.listdir(self.card):
            os.remove(os.path.join(self.card, f))
        self.cam.n = 1
        s = self.cam.shoot()
        C.write(self.cam.paths(s)[1], s["jpg"])
        self.assertEqual([r["name"] for r in self.run_all()], ["DSC00001-2.JPG"])
        C.write(self.cam.paths(s)[0], s["raw"])
        self.assertEqual([r["name"] for r in self.run_all()], ["DSC00001-2.ARW"])
        self.assertEqual(G.sha_file(os.path.join(self.dest, "DSC00001.ARW")), first)
        ps = E.list_photos(self.dest)
        self.assertEqual([(p.name, len(p.extras)) for p in ps], [("DSC00001-2", 1), ("DSC00001", 1)])

    def test_two_cameras_at_once(self):
        other = os.path.join(self.root, "otra")
        os.makedirs(other)
        nikon = C.Camera(other, "NIKON", "Z 6", ".NEF", size=(240, 160), seed=40, clock=C.T0.replace(hour=20))
        src2 = self.source("otra")
        self.cam.take()
        nikon.take()
        self.run_all()
        self.run_all(src2)
        self.assertEqual([f for f in self.files()], ["DSC00001-2.JPG", "DSC00001-2.NEF", "DSC00001.ARW", "DSC00001.JPG"])
        self.assertEqual(sorted((p.name, len(p.extras)) for p in E.list_photos(self.dest)),
                         [("DSC00001", 1), ("DSC00001-2", 1)])

    def test_same_content_twice_is_not_copied_again(self):
        p = self.cam.take(jpg_file=False)[0]
        self.run_all()
        shutil.copy2(p, os.path.join(self.card, "copia.ARW"))
        r, = self.run_all()
        self.assertEqual((r["copied"], r["name"]), (False, "DSC00001.ARW"))

    def test_bad_copy_is_never_left(self):
        p = self.cam.take(jpg_file=False)[0]
        self.clock.t += 5
        self.src.scan()
        self.clock.t += 5
        self.src.scan()
        real = G.sha_file
        with mock.patch.object(G, "sha_file", side_effect=lambda q: "0" * 64 if q.endswith(G.PART) else real(q)):
            with self.assertRaises(G.BadCopy):
                self.src.copy_next()
        self.assertEqual(self.files(), [])
        self.assertTrue(os.path.exists(p))
        self.assertTrue(self.src.copy_next()["copied"])                   # se queda en la cola

    def test_no_space(self):
        self.cam.take(jpg_file=False)
        self.clock.t += 5
        self.src.scan()
        self.clock.t += 5
        self.src.scan()
        with mock.patch.object(G.shutil, "disk_usage", return_value=namedtuple("U", "total used free")(1, 1, 10)):
            with self.assertRaises(G.NoSpace):
                self.src.copy_next()
        self.assertEqual(self.files(), [])
        self.assertTrue(self.src.copy_next()["copied"])

    def test_never_overwrites_a_file_that_appears_meanwhile(self):
        p = self.cam.take(jpg_file=False)[0]
        q = os.path.join(self.dest, "DSC00001.ARW")
        C.write(q, b"otra cosa")
        with self.assertRaises(FileExistsError):
            G.copy_verified(p, q)
        with open(q, "rb") as f:
            self.assertEqual(f.read(), b"otra cosa")
        self.assertEqual(self.files(), ["DSC00001.ARW"])                  # sin restos

    def test_half_copies_of_a_crash_are_removed_and_nothing_else(self):
        for n in (".DSC1.ARW.pf-part", "DSC1.ARW", "nota.pf-part"):
            C.write(os.path.join(self.dest, n), b"x")
        self.assertEqual(G.clean_parts(self.dest), 1)
        self.assertEqual(self.files(), ["DSC1.ARW", "nota.pf-part"])

    def test_card_pulled_out_and_another_one_in(self):
        self.cam.take(jpg_file=False)
        self.run_all()
        card = os.path.join(self.root, "tarjeta")
        shutil.rmtree(card)
        self.assertEqual([e.kind for e in self.src.scan()], [W.FOLDER_LOST])
        self.assertEqual(self.src.scan(), [])
        os.makedirs(self.card)
        self.cam.n = 1
        self.cam.take(jpg_file=False)
        self.assertEqual([r["name"] for r in self.run_all()], ["DSC00001-2.ARW"])

    def test_source_cannot_contain_the_session(self):
        with self.assertRaises(ValueError):
            G.Source(self.root, self.dest, self.store)


if __name__ == "__main__":
    unittest.main()
