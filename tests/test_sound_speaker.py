"""El altavoz común con aparatos simulados: atascado, ocupado, desconectado. No suena nada. Y lo de un canal, a su volumen."""
import os
import tempfile
import threading
import time
import unittest
import wave
from fractions import Fraction as F
from unittest import mock

import numpy as np

import sound_core.files as files
import sound_core.speaker as SP
import tests._qt_env as QE
from sound_core import RATE, read_qt


class Dev:
    size = RATE // 10

    def __init__(self, _ms=0):
        self.got, self.ok, self.closed, self.t = b"", True, False, time.perf_counter()

    def fine(self):
        return self.ok

    def free(self):
        out = int((time.perf_counter() - self.t) * RATE)
        return self.size - max(0, len(self.got) // 4 - out)

    def write(self, b):
        self.got += b
        return len(b) // 4

    def close(self):
        self.closed = True


def until(fn, s=3.0):
    end = time.monotonic() + s
    while time.monotonic() < end and not fn():
        time.sleep(.005)
    return bool(fn())


class Speaker(unittest.TestCase):
    def test_it_plays_what_it_is_given_in_order(self):
        d = Dev()
        sp = SP.Speaker(100, lambda _ms: d)
        self.assertTrue(sp.wait())
        x, a = np.arange(RATE // 2, dtype=np.int16).repeat(2).reshape(-1, 2), 0
        while a < len(x):
            n = sp.free()
            self.assertLessEqual(n, d.size)
            a += sp.write(x[a:a + n]) if n else 0
            time.sleep(.003)
        self.assertTrue(until(lambda: sp.played() == len(x)), sp.played())
        self.assertEqual(d.got, x.tobytes())
        sp.stop()
        self.assertTrue(until(lambda: d.closed))

    def test_stuck_nobody_waits_it_tries_again_and_then_tells(self):
        gate, tries = threading.Event(), []
        self.addCleanup(gate.set)

        def make(_ms):
            tries.append(1)
            gate.wait(20)
            return Dev()
        with mock.patch.object(SP, "PATIENCE", .15):
            t = time.perf_counter()
            sp = SP.Speaker(100, make)
            self.assertEqual((sp.free(), sp.write(b"\0" * 400), sp.state), (0, 0, "opening"))
            self.assertLess(time.perf_counter() - t, .1)
            self.assertTrue(until(lambda: sp.free() < 0))
        self.assertEqual((len(tries), sp.state, sp.why), (2, "off", SP.STUCK))
        with self.assertRaises(SP.SoundError):
            sp.wait()
        gate.set()                                                # se abre tarde: ya nadie lo espera y se suelta
        self.assertTrue(until(lambda: not sp.thread.is_alive()))
        self.assertEqual(sp.state, "off")

    def test_the_second_try_may_work(self):
        n, gate = [], threading.Event()
        self.addCleanup(gate.set)

        def make(_ms):
            n.append(1)
            if len(n) == 1:
                gate.wait(20)
            return Dev()
        with mock.patch.object(SP, "PATIENCE", .15):
            sp = SP.Speaker(100, make)
            self.assertTrue(sp.wait())
        sp.stop()

    def test_none_busy_unplugged_and_stopped_before_opening(self):
        def none(_ms):
            raise SP.SoundError(SP.NONE)
        sp = SP.Speaker(100, none)
        self.assertTrue(until(lambda: sp.free() < 0))
        self.assertEqual(sp.why, SP.NONE)
        d = Dev()
        sp = SP.Speaker(100, lambda _ms: d)
        sp.wait()
        d.ok = False
        self.assertTrue(until(lambda: sp.free() < 0))
        self.assertEqual((sp.why, d.closed or until(lambda: d.closed)), (SP.LOST, True))
        slow = Dev()
        sp = SP.Speaker(100, lambda _ms: (time.sleep(.1), slow)[1])
        sp.stop()
        self.assertFalse(sp.wait())
        self.assertTrue(until(lambda: slow.closed))


class Video(unittest.TestCase):
    def play(self, make, s):
        import video.model as M
        import video.ops as O
        import video.player as VP
        app, doc = QE.app(), M.new_project()
        O.add_title(doc, "Hola", 0, F(9))
        p, told = VP.Player(tempfile.mkdtemp(), lambda: doc), []
        p.silent.connect(told.append)
        with mock.patch.dict(os.environ, QT_QPA_PLATFORM="simulada"), mock.patch.object(VP, "Speaker", lambda ms: SP.Speaker(ms, make)):
            p.play()
        end, at = time.monotonic() + s, []
        while time.monotonic() < end:
            app.processEvents()
            at.append(float(p.now()))
            time.sleep(.004)
        p.stop()
        self.assertEqual(at, sorted(at))
        return at[-1], told

    def test_the_time_is_what_is_heard(self):
        t, told = self.play(Dev, .8)
        self.assertAlmostEqual(t, .8, delta=.15)
        self.assertEqual(told, [])

    def test_without_sound_the_video_goes_on_and_it_is_told_once(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        with mock.patch.object(SP, "PATIENCE", .5):
            t, told = self.play(lambda _ms: gate.wait(20) and Dev(), 1.6)
        self.assertGreater(t, .7)
        self.assertEqual(told, [SP.STUCK])


class OneChannel(unittest.TestCase):
    def test_one_channel_is_as_loud_as_two(self):
        QE.app()
        d, got = tempfile.mkdtemp(), []
        for rate in (44100, RATE):
            for ch in (1, 2):
                p = os.path.join(d, f"{rate}-{ch}.wav")
                x = np.rint(np.sin(2 * np.pi * 440 * np.arange(rate) / rate) * 16000).astype("<i2")
                with wave.open(p, "wb") as w:
                    w.setnchannels(ch)
                    w.setsampwidth(2)
                    w.setframerate(rate)
                    w.writeframes(np.repeat(x[:, None], ch, 1).tobytes())
                y = np.fromfile(read_qt.decode(p, d), "<i2").reshape(-1, 2).astype(float)
                self.assertAlmostEqual(len(y) / RATE, 1, delta=.02)
                self.assertTrue(np.array_equal(y[:, 0], y[:, 1]))
                got.append(20 * np.log10(y[4800:43200].std() / (16000 / 2 ** .5)))
        self.assertLess(np.abs(got).max(), .05, got)

    def test_two_reading_the_same_file_at_once(self):
        d = tempfile.mkdtemp()
        out, tmp, short = (os.path.join(d, n) for n in ("a.pcm", "a.part", "b.part"))
        for p, n in ((out, 400), (tmp, 400), (short, 8)):
            with open(p, "wb") as f:
                f.write(b"\0" * n)
        used = np.memmap(out, np.int16, "r")               # el otro proceso ha acabado antes y ya lo usa
        files.settle(tmp, out)
        self.assertEqual((len(used), os.path.getsize(out)), (200, 400))
        if os.name == "nt":
            with self.assertRaises(PermissionError):       # distinto: no se da por bueno
                files.settle(short, out)

    def test_what_was_read_the_old_way_goes(self):
        d = tempfile.mkdtemp()
        c = files.cache_dir(d)
        for n in ("a" * 32 + ".pcm", f"r{files.READ}-" + "b" * 32 + ".pcm"):
            open(os.path.join(c, n), "wb").write(b"\0" * 8)
        files.prune(d)
        self.assertEqual(os.listdir(c), [f"r{files.READ}-" + "b" * 32 + ".pcm"])


if __name__ == "__main__":
    unittest.main()
