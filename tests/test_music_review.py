"""La revisión técnica (`tools/revisar_canciones.py`): encuentra cada fallo cuando se le pone a propósito, y calla cuando no lo hay."""
import os
import random
import unittest
from unittest import mock

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np

import music.mix as X
import music.model as M
import music.ops as O
import music.starts as MS
import music.synth as Y
import tools.revisar_canciones as R


def song(style="pop", k=1):
    d = M.new_project()
    MS.begin(d, MS.draw(style, random.Random(k)))
    MS.level(d)
    return d


def kinds(d, pcm=None):
    return {k for k, _w in R.review(d, pcm)[0]}


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = song()

    def spoiled(self, fn, want):
        d = M.clone(self.d)
        fn(d, {t.get("instrument"): t for t in d["tracks"]})
        self.assertIn(want, kinds(d))

    def test_a_good_one_has_nothing(self):
        self.assertEqual(R.review(self.d)[0], [])

    def test_wrong_notes(self):
        def sharp(d, by):
            for p in by["bass"]["parts"]:
                for n in p["notes"]:
                    n["pitch"] += 1
        self.spoiled(sharp, "tono")
        self.spoiled(sharp, "bajo")

        def rub(d, by):
            t = next(t for t in d["tracks"] if t["instrument"] not in ("drums", "bass"))
            for p in t["parts"]:
                for n in list(p["notes"]):
                    p["notes"].append(dict(n, id=n["id"] + "x", pitch=n["pitch"] + 1))
        self.spoiled(rub, "choque")

        def mud(d, by):
            for p in by["bass"]["parts"]:
                p["notes"] += [dict(n, id=n["id"] + "x", pitch=n["pitch"] + 4) for n in p["notes"]]
        self.spoiled(mud, "barro")

    def test_wrong_mix(self):
        self.spoiled(lambda d, by: by["drums"].update(volume=.01), "se_oye")
        self.spoiled(lambda d, by: by["bass"].update(volume=2.0) or by["drums"].update(volume=.1), "bombo")
        self.spoiled(lambda d, by: [t.update(volume=2.0) for t in d["tracks"]], "limitador")

        def deep(d, by):
            t = next(t for t in d["tracks"] if t["instrument"] not in ("drums", "bass"))
            for p in t["parts"]:
                for n in p["notes"]:
                    n["pitch"] -= 24
        self.spoiled(deep, "graves")

        def quiet(d, by):
            s = next(s for s in d["sections"] if s["name"] == "Estribillo")
            for t in d["tracks"]:
                for p in t["parts"]:
                    if s["start"] <= p["start"] < s["start"] + s["len"]:
                        for n in p["notes"]:
                            n["vel"] = 20
        self.spoiled(quiet, "estribillo")
        self.spoiled(quiet, "parte")

    def test_wrong_sound(self):
        d, real = M.clone(self.d), Y.tone

        def broken(how):
            return lambda key, p: how(real(key, p).copy()) if key not in ("drums", "bass") else real(key, p)

        def step(x):
            x[len(x) // 3:len(x) // 3 + 3] += .3
            return x

        def apart(x):
            x[:, 1] = -x[:, 0]
            return x
        for how, want in ((step, "chasquido"), (apart, "mono")):
            with mock.patch.object(Y, "tone", broken(how)):
                self.assertIn(want, kinds(d), want)
        with mock.patch.object(M, "at", lambda doc, s, at=M.at: at(doc, s) + s // 4000):
            self.assertIn("rejilla", {k for k, _w in R.timing(d)})
        with mock.patch.object(X.Mixer, "total", lambda self: M.at(self.doc, 8 * M.bar(self.doc) + 100)):
            self.assertIn("cola", kinds(d))
        late = M.new_project()
        t = O.add_track(late, instrument="strings")
        O.add_part(late, t["id"], 0, M.bar(late), [dict(at=0, len=60, pitch=60, vel=100)])
        self.assertIn("tarde", {k for k, _w in R.timing(late)})


class Sounds(unittest.TestCase):
    def test_no_note_vanishes_on_a_single_speaker(self):
        self.assertEqual(R.instruments(["organ", "flute", "synth", "strings"]), [])

    def test_the_breath_of_the_flute_does_not_rumble(self):
        x = np.concatenate([Y.tone("flute", 72)] * 2)
        self.assertLess(R.db(R.rms(R.low(x)[200:-200]) / R.rms(x)), -35)


class Audio(unittest.TestCase):
    def setUp(self):
        self.d = M.new_project()
        t = O.add_track(self.d, "audio")
        self.p = O.add_audio(self.d, t["id"], 0, {"path": "C:/x.wav", "name": "x.wav", "size": 1, "mtime": 0, "duration": 96000})
        self.pcm = lambda _m: np.full((96000, 2), 16384, np.int16)

    def test_a_cut_does_not_click_and_a_join_does_not_show(self):
        one = X.Mixer(self.d, self.pcm).mix(0, 96000)
        self.assertEqual((one[0, 0], one[48, 0] > .3, one[95999, 0] < .01), (0, True, True))
        q = O.split_part(self.d, self.p["id"], M.BEAT)
        self.assertTrue(np.array_equal(X.Mixer(self.d, self.pcm).mix(0, 96000), one))              # partido y sin mover, lo mismo
        O.remove_part(self.d, q["id"])
        cut = X.Mixer(self.d, self.pcm).mix(0, 96000)
        self.assertLess(cut[self.p["dur"] - 1, 0], .01)
        self.assertNotIn("chasquido", kinds(self.d, self.pcm))
        with mock.patch.object(X, "EDGE", (0, 0)):
            self.assertIn("chasquido", kinds(self.d, self.pcm))

    def test_fades_and_volume_of_a_piece(self):
        O.set_audio(self.d, self.p["id"], fade_in=48000, volume=.5)
        x = X.Mixer(self.d, self.pcm).mix(0, 96000)[:, 0]
        self.assertAlmostEqual(x[24000] / x[60000], .5, 2)
        O.set_audio(self.d, self.p["id"], fade_out=80000)
        self.assertEqual((self.p["fade_in"], self.p["fade_out"]), (16000, 80000))                  # nunca se cruzan
        self.assertRaises(TypeError, O.set_audio, self.d, self.p["id"], pan=1)

    def test_level_without_a_chorus_and_with_nothing(self):
        self.assertFalse(MS.level(M.new_project()))
        O.set_track(self.d, self.d["tracks"][0]["id"], volume=.05)
        tone = (np.sin(np.arange(96000) * .06) * 16384).astype(np.int16)[:, None].repeat(2, 1)
        self.assertTrue(MS.level(self.d, lambda _m: tone))
        self.assertGreater(self.d["tracks"][0]["volume"], .2)


if __name__ == "__main__":
    unittest.main()
