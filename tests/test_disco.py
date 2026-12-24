"""Antes de escribir algo grande se mira si cabe, y un disco lleno a mitad no deja archivos a medias."""
import collections
import errno
import os
import tempfile
import unittest
import zipfile
from unittest import mock

import tests._qt_env  # noqa: F401
import app as A
import disco as D
import engine as E
import numpy as np
import stack
from textos import claro
from workspaces import photo_sessions as PS

Usage = collections.namedtuple("usage", "total used free")


def left(n):
    return mock.patch.object(D.shutil, "disk_usage", lambda _p: Usage(10 ** 12, 0, int(n)))


class Disco(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.photos = []
        for i in range(6):
            p = os.path.join(self.d, f"A{i}.ARW")
            with open(p, "wb") as f:
                f.write(os.urandom(300_000))
            self.photos.append(E.Photo(path=p, name=f"A{i}", keep=i != 5))
        self.out = os.path.join(self.d, "Editadas")

    def test_what_goes_to_the_same_disk_is_added_up(self):
        with left(5e9):
            self.assertEqual(D.short([(self.d, 2e9, "una"), (os.path.join(self.d, "aun", "no"), 1e9, "otra")]), [])
            g = D.short([(self.d, 3e9, "las fotos"), (self.d, 1.5e9, "el ZIP")])
        self.assertEqual((len(g), g[0]["need"]), (1, 4_500_000_000))
        self.assertIn("hacen falta unos 4,5 GB (las fotos 3,0 GB, el ZIP 1,5 GB) y quedan 5,0 GB libres", D.text(g))

    def test_the_message_is_shown_as_is(self):
        with left(1e9), self.assertRaises(OSError) as c:
            D.require(self.d, 8e9, "la entrega")
        self.assertTrue(claro(c.exception).startswith("No cabe la entrega: hacen falta unos 8,0 GB"))

    def test_events_counts_only_what_is_left(self):
        st = E.Settings(ratios=[], sizes=["max"], bw=False, export_original_ratio=False)
        needs = D.events_needs(self.photos, st, self.out, self.d)
        self.assertEqual([round(n) for _p, n, _w in needs], [900_000, 1_500_000])            # 5 conservadas: JPG a ojo y ZIP exacto
        self.assertEqual(round(D.events_needs(self.photos, st, self.out, self.d, all_kept=True)[1][1]), 1_800_000)
        cloud = {"kind": 2, "folder": self.d, "originals": True}
        self.assertEqual(round(D.events_needs(self.photos, st, self.out, self.d, cloud)[2][1]), 2_400_000)
        os.makedirs(os.path.dirname(E._done_file(self.out)))
        with open(E._done_file(self.out), "w", encoding="utf-8") as f:
            f.write("A0.ARW\nA1.ARW\nA2.ARW\n")
        self.assertEqual(round(D.events_needs(self.photos, st, self.out, self.d)[0][1]), 360_000)

    def test_the_window_asks(self):
        A.make_app()
        m = A.Main()
        self.addCleanup(m.deleteLater)
        w = A.Worker("export", self.photos, E.Settings(), self.d, self.out)
        Q = A.QMessageBox
        with mock.patch.object(Q, "warning", return_value=Q.No) as ask:
            with left(5e11):
                self.assertTrue(m.enough_disk(w))
            ask.assert_not_called()
            with left(1e6):
                self.assertFalse(m.enough_disk(w))
            self.assertIn("quedan 1 MB libres", ask.call_args[0][2])
            ask.return_value = Q.Yes
            with left(1e6):
                self.assertTrue(m.enough_disk(w))

    def test_zip_full_halfway(self):
        z = E.archive_originals(self.photos[:2], self.out, src_dir=self.d)
        with open(z, "rb") as f:
            before = f.read()
        real, n = zipfile.ZipFile.write, [0]

        def write(self_, *a, **k):
            n[0] += 1
            if n[0] == 3:
                raise OSError(errno.ENOSPC, "lleno")
            return real(self_, *a, **k)
        with mock.patch.object(zipfile.ZipFile, "write", write), self.assertRaises(OSError):
            E.archive_originals(self.photos, self.out, src_dir=self.d)
        with left(1e5), self.assertRaises(D.NoCabe):
            E.archive_originals(self.photos, self.out, src_dir=self.d)
        with open(z, "rb") as f:
            self.assertEqual(f.read(), before)                       # el de antes, intacto
        self.assertEqual([f for f in os.listdir(self.d) if f.endswith(".tmp")], [])

    def test_restore_and_card_leave_no_halves(self):
        E.archive_originals(self.photos, self.out, src_dir=self.d)
        os.remove(self.photos[0].path)
        full = OSError(errno.ENOSPC, "lleno")
        with mock.patch.object(E.shutil, "copyfileobj", side_effect=full), self.assertRaises(OSError):
            E.restore_originals(self.d, self.out)
        card = os.path.join(self.d, "copia")

        def half(_src, dst):
            with open(dst, "wb") as f:
                f.write(b"media")
            raise full
        with mock.patch.object(PS.shutil, "copy2", half):
            r = PS.import_photos([self.photos[1].path], card)
        self.assertIn("el disco está lleno", r["errors"][0])
        with left(1e5), self.assertRaises(D.NoCabe):
            PS.import_photos([self.photos[1].path], card)
        self.assertEqual(os.listdir(card), [])
        self.assertEqual([f for f in os.listdir(self.d) if f.endswith(".part")], [])

    def test_tiff(self):
        p = os.path.join(self.d, "r.tif")
        a = np.zeros((300, 400, 3), np.float32)
        with left(1e5), self.assertRaises(D.NoCabe):
            stack.save_tiff16(a, p)
        self.assertFalse(os.path.exists(p))
        self.assertTrue(os.path.isfile(stack.save_tiff16(a, p)))


if __name__ == "__main__":
    unittest.main()
