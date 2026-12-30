"""El motor de sonido común: medir como dice la norma, limitar sin pasarse, limpiar a otro archivo y grabar de un micrófono simulado."""
import os
import tempfile
import unittest
import wave

import numpy as np

import sound_core.clean as C
import sound_core.levels as L
import sound_core.record as R
from sound_core import RATE


def sine(hz, level, s=5.0):
    x = np.sin(2 * np.pi * hz * np.arange(int(s * RATE)) / RATE) * level
    return np.repeat(x[:, None], 2, 1).astype(np.float32)


def voice(s, seed=0):
    """Algo que se parece a una voz: armónicos con sílabas y pausas."""
    t = np.arange(int(s * RATE)) / RATE
    ph = 2 * np.pi * np.cumsum(130 + 25 * np.sin(2 * np.pi * .7 * t)) / RATE
    x = sum(np.sin(k * ph) * (np.exp(-((k * 130 - 600) / 900) ** 2) + .25 * np.exp(-((k * 130 - 2500) / 600) ** 2)) for k in range(1, 30))
    x = x * np.clip(np.sin(2 * np.pi * 3.1 * t), 0, 1) ** .6 * (np.sin(2 * np.pi * t / 5) > -.5)
    return (x / np.abs(x).max() * .4).astype(np.float32)


def meter(x):
    m = L.Meter()
    m.feed(x)
    return m.lufs(), m.peak()


def getter(x):
    def get(a, n):
        y = x[a:a + n]
        return np.concatenate([y, np.zeros((n - len(y), 2), np.float32)])
    return get


class Levels(unittest.TestCase):
    def test_the_calibration_tone_of_the_standard(self):
        # EBU Tech 3341, caso 1: 1 kHz a −23 dBFS en los dos lados = −23 LUFS. BS.1770: a 0 dB en un solo lado, −3,01
        lufs, peak = meter(sine(1000, L.lin(-23)))
        self.assertAlmostEqual(lufs, -23, delta=.1)
        self.assertAlmostEqual(peak, -23, delta=.1)
        self.assertAlmostEqual(meter(sine(997, 1) * [1, 0])[0], -3.01, delta=.1)

    def test_the_quiet_parts_do_not_count(self):
        # EBU Tech 3341, caso 3: −36, −23 y −36 dBFS: manda lo fuerte
        x = np.concatenate([sine(1000, L.lin(-36), 4), sine(1000, L.lin(-23), 24), sine(1000, L.lin(-36), 4)])
        self.assertAlmostEqual(meter(x)[0], -23, delta=.1)

    def test_the_peak_between_samples_is_seen(self):
        t = np.arange(RATE)
        x = np.repeat((np.sin(np.pi / 2 * t + np.pi / 4) * .5)[:, None], 2, 1).astype(np.float32)
        self.assertLess(np.abs(x).max(), .36)
        self.assertAlmostEqual(meter(x)[1], -6.02, delta=.2)

    def test_fed_in_pieces_it_measures_the_same(self):
        x = np.random.default_rng(0).normal(0, .1, (RATE * 2, 2)).astype(np.float32)
        m = L.Meter()
        for a in range(0, len(x), 7001):
            m.feed(x[a:a + 7001])
        self.assertAlmostEqual(m.lufs(), meter(x)[0], places=4)
        self.assertAlmostEqual(m.peak(), meter(x)[1], places=4)

    def test_the_final_level_lands_on_target_and_never_goes_over(self):
        g = np.random.default_rng(1)
        x = (g.normal(0, .03, (RATE * 12, 2)) * (1 + 7 * (np.sin(np.arange(RATE * 12) / 9000) > .95))[:, None]).astype(np.float32)
        for target in (-14, -23):
            r = L.settle(getter(x), len(x), target)
            self.assertAlmostEqual(r["after"], target, delta=.6)
            self.assertLessEqual(r["after_peak"], -1 + .05)

    def test_almost_silence_is_not_blown_up(self):
        self.assertEqual(L.settle(getter(sine(1000, L.lin(-60), 1)), RATE, -14)["gain"], 0)

    def test_the_limiter_in_pieces_is_the_same_as_at_once(self):
        x = np.random.default_rng(2).normal(0, .3, (RATE, 2)).astype(np.float32)
        whole, m = L.Master(getter(x), 6).read(0, RATE), L.Master(getter(x), 6)
        parts = np.concatenate([m.read(a, min(1234, RATE - a)) for a in range(0, RATE, 1234)])
        self.assertTrue(np.array_equal(whole, parts))
        self.assertTrue(np.array_equal(whole[5000:6000], L.Master(getter(x), 6).read(5000, 1000)))     # y saltando

    def test_below_the_ceiling_it_changes_nothing(self):
        x = sine(300, .5, 1)
        self.assertTrue(np.allclose(L.Master(getter(x)).read(0, len(x)), x, atol=1e-6))

    def test_balance_and_drawn_volume(self):
        self.assertEqual(L.balance(0), (1, 1))
        self.assertEqual(L.balance(1), (0, 1))
        self.assertEqual(L.balance(-.5), (1, .5))
        self.assertEqual(L.envelope([[1, 0], [3, 1]], np.array([0., 2, 5])).tolist(), [0, .5, 1])


class Clean(unittest.TestCase):
    def go(self, x, **how):
        a = np.clip(np.rint(np.repeat(x[:, None], 2, 1) * 32768), -32768, 32767).astype(np.int16)
        keep, out = a.copy(), os.path.join(tempfile.mkdtemp(), "o.pcm")
        C.clean(a, out, how)
        self.assertTrue(np.array_equal(a, keep))
        y = np.fromfile(out, np.int16).reshape(-1, 2)
        self.assertEqual(len(y), len(x))
        return y[:, 0] / 32768

    def test_steady_noise_goes_and_the_voice_stays_in_its_place(self):
        v = voice(18)
        n = np.random.default_rng(3).normal(0, .02, len(v))
        y = self.go(v + n, noise=70)
        hush = np.convolve(np.abs(v), np.ones(4800) / 4800, "same") < 1e-4
        self.assertLess(20 * np.log10(y[hush].std() / n[hush].std()), -14)
        on = ~hush
        before, after = (v[on] ** 2).sum() / (n[on] ** 2).sum(), (v[on] ** 2).sum() / ((y - v)[on] ** 2).sum()
        self.assertGreater(10 * np.log10(after / before), 5)
        k = np.correlate(y[RATE:RATE * 3], v[RATE + 50:RATE * 3 - 50], "valid")
        self.assertEqual(int(k.argmax()), 50)                          # ni una muestra de retraso

    def test_a_clean_voice_is_hardly_touched(self):
        v = voice(10)
        y = self.go(v + np.random.default_rng(4).normal(0, .0004, len(v)), noise=70)
        self.assertGreater(10 * np.log10((v ** 2).sum() / ((y - v) ** 2).sum()), 35)

    def test_rumble(self):
        for hz, lo, hi in ((30, -60, -25), (200, -.3, .3), (1000, -.1, .1)):
            y = self.go(sine(hz, .3, 3)[:, 0], rumble=80)
            d = 20 * np.log10(y[RATE:2 * RATE].std() / (.3 / 2 ** .5))
            self.assertTrue(lo < d < hi, f"{hz} Hz: {d:.1f} dB")

    def test_the_voice_goes_towards_a_natural_one(self):
        def lack(x):                                                   # lo lejos que queda de una voz natural
            p = C._octaves((np.abs(C._frames(np.repeat(x[:, None], 2, 1).astype(np.float32))) ** 2).sum(2))
            v = 10 * np.log10(p[p.sum(1) > np.percentile(p.sum(1), 60)].mean(0) + 1e-12)
            return (v - v[2]) - C.NATURAL - C.BRIGHT
        r = np.random.default_rng(6)
        t = np.arange(20 * RATE) / RATE
        x = np.fft.rfft(r.normal(0, 1, len(t)))
        f = np.maximum(np.fft.rfftfreq(len(t), 1 / RATE), 1)
        far = np.fft.irfft(x * 10 ** (np.interp(np.log2(f), np.log2([60, 125, 500, 1000, 2000, 4000, 8000, 16000]), [-30, -9, 0, -10, -17, -27, -34, -45]) / 20))
        far = far / np.abs(far).max() * .5 * (np.sin(2 * np.pi * t / 4) > -.3)
        y = self.go(far + r.normal(0, 1e-5, len(t)), voice=100)
        self.assertLess(np.abs(lack(y)[1:]).mean(), np.abs(lack(far)[1:]).mean() * .7)
        self.assertGreater((lack(y) - lack(far))[5], 3)
        hiss = self.go(far + r.normal(0, .02, len(t)), voice=100)      # con mucho soplido, lo agudo es ruido: no se sube
        q = np.sin(2 * np.pi * t / 4) < -.5
        self.assertLess(20 * np.log10(hiss[q].std() / .02), 3)

    def test_the_esses_are_held(self):
        v, r = voice(10), np.random.default_rng(7)
        s = np.fft.rfft(r.normal(0, 1, len(v)))
        f = np.fft.rfftfreq(len(v), 1 / RATE)
        s = np.fft.irfft(s * ((f > 5500) & (f < 9000)))
        ess = s / s.std() * .15 * (np.arange(len(v)) % RATE < RATE // 10)
        on = np.abs(ess) > 0
        y = self.go(v * ~on + ess, voice=100)
        plain = C._Ess.gains
        C._Ess.gains = lambda me, p: np.ones(len(p), np.float32)
        self.addCleanup(setattr, C._Ess, "gains", plain)
        z = self.go(v * ~on + ess, voice=100)
        self.assertLess(20 * np.log10(y[on].std() / z[on].std()), -3)
        far = ~(np.convolve(on, np.ones(8192), "same") > .5)
        self.assertLess(np.abs(y - z)[far].max(), .01)

    def test_even_brings_the_soft_part_closer(self):
        v = voice(30)
        v[10 * RATE:20 * RATE] *= .2                                   # 14 dB más flojo
        y = self.go(v, even=100)

        def d(z):
            return 20 * np.log10(z[:10 * RATE].std() / z[10 * RATE:20 * RATE].std())
        self.assertGreater(d(v), 13)
        self.assertLess(d(y), 6)

    def test_nothing_to_do_and_odd_values(self):
        self.assertIsNone(C.tidy({"noise": 0}))
        self.assertIsNone(C.tidy("x"))
        self.assertEqual(C.tidy({"noise": 900, "even": "a", "otro": 1}), {"noise": 100, "rumble": 0, "even": 0, "voice": 0, "otro": 1})
        self.assertNotEqual(C.key(C.FIX), C.key(dict(C.FIX, noise=10)))
        for n in (0, 10, 5000):
            self.go(np.zeros(n), **C.FIX)

    def test_it_can_be_cancelled(self):
        out = os.path.join(tempfile.mkdtemp(), "o.pcm")
        with self.assertRaises(C.Cancelled):
            C.clean(np.zeros((RATE * 3, 2), np.int16), out, C.FIX, cancelled=lambda: True)
        self.assertFalse(os.path.exists(out + ".1"))


class FakeMic:
    rate, channels = RATE, 1

    def __init__(self):
        self.give, self.opens, self.closes = None, 0, 0

    def open(self, give, failed):
        self.give, self.failed, self.opens = give, failed, self.opens + 1

    def close(self):
        self.give, self.closes = None, self.closes + 1


class Record(unittest.TestCase):
    def setUp(self):
        self.dir, self.mic = tempfile.mkdtemp(), FakeMic()
        self.r = R.Recorder(self.mic)

    def chunk(self, v=1000, n=480):
        self.mic.give(np.full((n, 1), v, np.int16))

    def test_the_microphone_opens_only_when_asked_and_is_let_go(self):
        self.assertEqual((self.mic.opens, self.r.state), (0, R.CLOSED))
        self.r.listen()
        self.chunk(16384)
        self.assertAlmostEqual(self.r.meter(), .5, places=3)
        self.assertEqual((self.r.meter(), os.listdir(self.dir)), (0, []))          # escuchar no guarda nada
        self.r.close()
        self.assertEqual((self.mic.opens, self.mic.closes, self.r.state), (1, 1, R.CLOSED))

    def test_a_take_is_a_wav_and_is_valid_halfway(self):
        p = R.next_path(self.dir)
        self.r.start(p)
        for _ in range(101):
            self.chunk()
        with open(p, "rb") as f:                                                   # como si se fuera la luz ahora
            half = os.path.join(self.dir, "a_medias.wav")
            with open(half, "wb") as g:
                g.write(f.read())
        with wave.open(half) as w:
            self.assertGreaterEqual(w.getnframes(), RATE)
        self.assertEqual(self.r.stop(), p)
        with wave.open(p) as w:
            self.assertEqual((w.getnframes(), w.getframerate(), w.getnchannels()), (101 * 480, RATE, 1))
        self.assertEqual(self.r.state, R.OPEN)
        self.assertEqual(os.path.basename(R.next_path(self.dir)), "voz-002.wav")

    def test_nothing_arrived_leaves_no_file_and_never_overwrites(self):
        p = R.next_path(self.dir)
        self.r.start(p)
        self.assertEqual(self.r.close(), "")
        self.assertFalse(os.path.exists(p))
        with open(p, "w"):
            pass
        with self.assertRaises(R.MicError):
            self.r.start(p)

    def test_too_loud_is_told(self):
        self.r.start(R.next_path(self.dir))
        self.chunk(32767)
        self.assertTrue(self.r.over)
        self.r.close()

    def test_the_formats_a_microphone_may_give(self):
        for kind, a in (("int16", np.array([16384], "<i2")), ("int32", np.array([1 << 30], "<i4")), ("float", np.array([.5], "<f4")),
                        ("uint8", np.array([192], "u1"))):
            self.assertAlmostEqual(int(R.to_int16(a.tobytes() + (b"" if kind == "uint8" else b"\1"), kind, 1)[0, 0]), 16384, delta=1)


if __name__ == "__main__":
    unittest.main()
