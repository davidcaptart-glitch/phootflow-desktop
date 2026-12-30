"""Varias grabaciones de lo mismo: ponerlas a la vez, mezclarlas y reparar una con otra. Sonido inventado."""
import os
import tempfile
import unittest

import numpy as np

import sound_core.many as Y
from sound_core import RATE
from tests.test_sound_core import voice


def pcm(x):
    return np.clip(np.rint(x * 32768), -32768, 32767).astype(np.int16)


def noise(n, seed, level=.001):
    return np.random.default_rng(seed).normal(0, level, n)


class Sync(unittest.TestCase):
    R = 8000

    def talk(self, s, seed=1):
        r = np.random.default_rng(seed)
        x = r.normal(0, 1, int(s * self.R)) * np.interp(np.arange(int(s * self.R)) / self.R, np.arange(0, s + 1, .3), r.random(len(np.arange(0, s + 1, .3))) ** 2)
        return np.convolve(x, np.hanning(9), "same")

    def test_the_delay_whatever_starts_first(self):
        x = self.talk(120)
        for cut in (5 * self.R, 0):
            sig = np.concatenate([noise(3 * self.R, 2, .1), x])[cut:] + noise(len(x) + 3 * self.R - cut, 3, .3)
            s = Y.sync(x, sig, self.R)
            self.assertTrue(s.ok, s)
            self.assertAlmostEqual(s.offset, 3 - cut / self.R, delta=.002)
            self.assertEqual(s.drift, 0)

    def test_two_clocks_that_drift_apart(self):
        x = self.talk(600)
        k = 1 + 100e-6                                                  # 60 ms en diez minutos
        sig = np.interp(np.arange(int(len(x) * k)) / k, np.arange(len(x)), x)
        s = Y.sync(x, np.concatenate([np.zeros(self.R), sig]), self.R)
        self.assertTrue(s.ok, s)
        self.assertAlmostEqual(s.drift * 1e6, 100, delta=8)
        for t in (0, 300, 600):
            self.assertAlmostEqual(s.at(t), t * k + 1, delta=.004)

    def test_different_things_are_told(self):
        self.assertFalse(Y.sync(self.talk(120, 1), self.talk(120, 9), self.R).ok)
        self.assertFalse(Y.sync(self.talk(120, 1), np.zeros(100000), self.R).ok)
        self.assertFalse(Y.sync(np.zeros(0), np.zeros(0), self.R).ok)


class Mixing(unittest.TestCase):
    def go(self, how, *src):
        src = [pcm(x) for x in src]
        keep, out = [x.copy() for x in src], os.path.join(tempfile.mkdtemp(), "o.pcm")
        part = how(src, out)
        for a, b in zip(src, keep):
            self.assertTrue(np.array_equal(a, b))
        y = np.fromfile(out, np.int16).reshape(-1, 2)
        self.assertEqual(len(y), max(len(x) for x in src))
        return y[:, 0] / 32768, part

    def test_the_one_who_talks_is_heard_and_the_other_goes_down(self):
        a, b = voice(24), voice(24, 1) * .5
        a[12 * RATE:] = 0
        b[:12 * RATE] = 0
        far = 96                                                        # 2 ms: lo que tarda en llegar al otro micrófono
        m1 = a + np.roll(b, far) * .2 + noise(len(a), 1)
        m2 = b + np.roll(a, far) * .1 + noise(len(a), 2)
        y, part = self.go(Y.mix, m1, m2)
        self.assertAlmostEqual(sum(part), 1, delta=1e-3)
        for s, src in ((slice(2 * RATE, 9 * RATE), a), (slice(14 * RATE, 22 * RATE), np.roll(b, far))):      # todo, a la hora del primero
            k = float((y[s] * src[s]).sum() / (src[s] ** 2).sum())
            self.assertGreater(10 * np.log10(((k * src[s]) ** 2).sum() / ((y[s] - k * src[s]) ** 2).sum()), 15)
        one, two = y[RATE:11 * RATE].std() / a[RATE:11 * RATE].std(), y[13 * RATE:23 * RATE].std() / b[13 * RATE:23 * RATE].std() / 2
        self.assertLess(abs(20 * np.log10(one / two)), 2.5)              # los dos se oyen igual de fuerte

    def test_two_microphones_of_the_same_voice_do_not_sound_like_a_tin(self):
        v = voice(20)
        y, _ = self.go(Y.mix, v, np.roll(v, 300))
        s = slice(RATE, 9 * RATE)
        self.assertGreater(np.corrcoef(y[s], v[s])[0, 1], .999)

    def test_a_cut_and_a_saturated_piece_come_from_the_other(self):
        v = voice(20) + noise(20 * RATE, 5)
        main, cam = v.copy(), v * .3
        main[6 * RATE:7 * RATE] = 0
        main[11 * RATE:12 * RATE] = np.clip(main[11 * RATE:12 * RATE] * 40, -1, 1)
        y, part = self.go(Y.repair, main, cam)
        self.assertTrue(.02 < part[1] < .15, part)
        k = (y * v).sum() / (v ** 2).sum()
        for a in (6, 11):
            s = slice(int((a + .1) * RATE), int((a + .9) * RATE))
            self.assertGreater(np.corrcoef(y[s], v[s])[0, 1], .98)
        self.assertLess(np.abs(np.diff(y)).max(), np.abs(np.diff(v)).max() * k * 1.6)      # sin clics al cambiar

    def test_nothing_wrong_nothing_changes(self):
        v = voice(12) + noise(12 * RATE, 5)
        _y, part = self.go(Y.repair, v, v)
        self.assertEqual(part[1], 0)
        self.assertEqual(self.go(Y.repair, v)[1], [1.0])

    def test_the_best_of_each_moment(self):
        v = voice(20) + noise(20 * RATE, 5)
        a, b = v.copy(), v.copy()
        a[10 * RATE:] *= .05
        b[:10 * RATE] *= .05
        y, part = self.go(Y.best, a, b)
        self.assertGreater(min(part), .3)
        self.assertGreater(np.corrcoef(y[11 * RATE:19 * RATE], v[11 * RATE:19 * RATE])[0, 1], .97)

    def test_empty_short_and_cancelled(self):
        for x in (np.zeros(0), np.zeros(10), noise(5000, 1)):
            for how in (Y.mix, Y.repair, Y.best):
                self.go(how, x, x)
        out = os.path.join(tempfile.mkdtemp(), "o.pcm")
        with self.assertRaises(Y.Cancelled):
            Y.mix([pcm(voice(12))] * 2, out, cancelled=lambda: True)
        self.assertFalse(os.path.exists(out))


class Pieces(unittest.TestCase):
    def test_comparing_by_pieces_is_the_same_as_at_once(self):
        import sound_core.many as Y
        r = np.random.default_rng(4)
        old = Y.PIECE
        try:
            for a, b in ((1, 40), (300, 9000), (9000, 300), (700, 701)):
                x, y = (r.normal(0, .1, n).astype(np.float32) for n in (a, b))
                Y.PIECE = 1 << 20
                whole, first = Y._lags(x, y)
                Y.PIECE = 1
                parts, again = Y._lags(x, y)
                self.assertEqual((first, len(whole)), (again, len(parts)))
                self.assertEqual(len(whole), a + b - 1)
                self.assertLess(np.abs(whole - parts).max(), 1e-3 * np.abs(whole).max() + 1e-9)
        finally:
            Y.PIECE = old


if __name__ == "__main__":
    unittest.main()
