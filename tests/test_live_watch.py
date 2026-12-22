"""Carpeta en directo: vigilar por sondeo (`live/watch.py`), con un reloj de mentira y el simulador de cámara."""
import tests._qt_env  # noqa: F401
import os
import shutil
import tempfile
import threading
import time
import unittest

from live import integrity as I
from live import watch as W
from tests import live_camera as C


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


class Watch(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.clock = Clock()
        self.w = W.FolderWatch(self.d, settle=1.0, give_up=30.0, clock=self.clock)
        self.cam = C.Camera(self.d, size=(240, 160))

    def tick(self, secs=1.5, n=1):
        out = []
        for _ in range(n):
            self.clock.t += secs
            out += [(e.kind, e.name) for e in self.w.scan()]
        return out

    def test_new_file_waits_until_it_settles(self):
        s = self.cam.shoot(jpg_file=False)
        p = self.cam.paths(s)[0]
        C.write(p, s["raw"][:5000])
        self.assertEqual(self.tick(), [])
        C.write(p, s["raw"][:20000])                       # sigue creciendo
        self.assertEqual(self.tick(), [])
        C.write(p, s["raw"])
        self.assertEqual(self.tick(), [])                  # recién cambiado: aún no
        self.assertEqual(self.tick(), [(W.NEW, "DSC00001.ARW")])
        self.assertEqual(self.tick(n=3), [])               # una sola vez

    def test_half_copied_waits_then_is_set_aside_and_can_come_back(self):
        s = self.cam.shoot(jpg_file=False)
        p = self.cam.paths(s)[0]
        C.write(p, s["raw"], chunks=4, stop_at=0.6)
        ok = self.cam.take(raw_file=False)
        self.assertEqual(self.tick(n=4), [(W.NEW, os.path.basename(ok[0]))])      # no para a los demás
        self.assertEqual(self.tick(n=25), [(W.DAMAGED, "DSC00001.ARW")])
        self.assertEqual(self.w.files["dsc00001.arw"].reason, I.WHY_SHORT)
        self.assertEqual(self.tick(n=5), [])
        C.write(p, s["raw"])                               # la cámara la vuelve a mandar
        self.assertEqual(self.tick(n=3), [(W.NEW, "DSC00001.ARW")])

    def test_preallocated_copy_is_not_taken_for_good(self):
        s = self.cam.shoot(jpg_file=False)
        C.write(self.cam.paths(s)[0], s["raw"], chunks=4, stop_at=0.5, prealloc=True)
        self.assertEqual(self.tick(n=5), [])

    def test_open_file_waits_for_ever(self):
        if os.name != "nt":
            self.skipTest("solo Windows bloquea así")
        s = self.cam.shoot(raw_file=False)
        got = []
        C.write(self.cam.paths(s)[1], s["jpg"], keep_open=lambda: got.extend(self.tick(n=60)))
        self.assertEqual(got, [])
        self.assertEqual(self.tick(10, n=3), [(W.NEW, "DSC00001.JPG")])

    def test_replaced_touched_missing_and_back(self):
        p, = self.cam.take(raw_file=False)
        self.tick(n=3)
        os.utime(p, ns=(1, 1))                             # solo la fecha: la misma foto
        self.assertEqual(self.tick(n=3), [])
        other = self.cam.shoot(raw_file=False)
        C.write(p, other["jpg"])                           # la numeración vuelve a empezar y otro programa la pisa
        self.assertEqual(self.tick(n=3), [(W.REPLACED, "DSC00001.JPG")])
        q = os.path.join(tempfile.mkdtemp(), "x.jpg")
        shutil.move(p, q)
        self.assertEqual(self.tick(), [])
        self.assertEqual(self.tick(), [(W.MISSING, "DSC00001.JPG")])
        shutil.move(q, p)
        self.assertEqual(self.tick(n=2), [(W.BACK, "DSC00001.JPG")])

    def test_folder_disappears_and_returns(self):
        self.cam.take()
        self.tick(n=3)
        away = self.d + "-lejos"
        os.rename(self.d, away)
        self.assertEqual(self.tick(n=4), [(W.FOLDER_LOST, "")])       # ni una foto dada por perdida
        os.rename(away, self.d)
        self.assertEqual(self.tick(n=3), [(W.FOLDER_BACK, "")])

    def test_reopen_does_not_read_again(self):
        self.cam.take()
        self.tick(n=3)
        saved = {f.name: f.saved() for f in self.w.files.values()}
        self.cam.take(raw_file=False)
        self.w = W.FolderWatch(self.d, settle=1.0, clock=self.clock)
        self.w.prime(saved)
        self.assertEqual(self.tick(n=3), [(W.NEW, "DSC00002.JPG")])

    def test_ignores_what_is_not_a_photo(self):
        for n in ("._DSC1.JPG", ".oculto.jpg", "a.xmp", "a.part", "~a.jpg", "foto_editada.jpg", "x.txt"):
            C.write(os.path.join(self.d, n), b"x" * 100)
        os.mkdir(os.path.join(self.d, "carpeta.jpg"))
        self.assertEqual(self.tick(n=4), [])
        self.assertEqual(self.w.files, {})

    def test_burst_written_slowly_in_real_time(self):
        """Ráfaga real: varias a la vez y a trozos; salen todas, una vez y completas."""
        w = W.FolderWatch(self.d, settle=0.15)
        shots = [self.cam.shoot() for _ in range(8)]
        ts = [threading.Thread(target=self.cam.save, args=(s,), kwargs=dict(chunks=5, delay=0.03, prealloc=i % 2 == 0))
              for i, s in enumerate(shots)]
        [t.start() for t in ts]
        got, end = [], time.monotonic() + 20
        while len(got) < 16 and time.monotonic() < end:
            got += [e for e in w.scan()]
            time.sleep(0.03)
        [t.join() for t in ts]
        self.assertEqual(sorted(e.name for e in got if e.kind == W.NEW),
                         sorted(s["name"] + x for s in shots for x in (".ARW", ".JPG")))
        self.assertEqual(len(got), 16)


if __name__ == "__main__":
    unittest.main()
