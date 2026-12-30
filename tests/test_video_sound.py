"""El sonido de VIDEO: pistas, panorama, solo, volumen dibujado, limpiar, igualar, nivel final y tomas de voz. Sin ventana ni micrófono."""
import os
import shutil
import tempfile
import unittest
from fractions import Fraction as F
from unittest import mock

import numpy as np

import sound_core.clean as SC
import video.model as M
import video.ops as O
import video.sound as S
from tests import video_media as V
from video.store import STORE


def doc(*sounds):
    d = M.new_project()
    d["media"]["f"] = {"id": "f", "kind": "photo", "path": "f.jpg", "name": "f.jpg", "duration": F(0)}
    for n, secs in sounds:
        d["media"][n] = {"id": n, "kind": "audio", "path": n + ".wav", "name": n, "duration": F(secs)}
    O.add_clip(d, "f", dur=F(10))
    return d


def mixer(level=10000):
    return S.Mixer(lambda m: np.full((S.at(m["duration"]), 2), level, np.int16))


class Mix(unittest.TestCase):
    def at(self, d, t, n=1, m=None):
        return (m or mixer()).render(d, S.at(F(t)), n)[0].tolist()

    def test_each_kind_of_sound_has_its_own_track(self):
        d = doc(("a", 4), ("b", 4), ("c", 4))
        O.add_sound(d, "a", 0, "music", F(2))
        O.add_sound(d, "b", 5, "voice", F(2))
        O.add_sound(d, "c", 8, "voice", F(1))
        self.assertEqual([len(t["clips"]) for t in M.tracks(d, "audio")], [1, 2])
        self.assertEqual(set(O.track_names(d).values()), {"Música", "Vídeo", "Voz"})

    def test_pan_mute_and_solo(self):
        d = doc(("a", 4), ("b", 4))
        O.add_sound(d, "a", 0, "ambient")
        O.add_sound(d, "b", 0, "ambient")
        one, two = M.tracks(d, "audio")
        self.assertEqual(self.at(d, 1), [20000, 20000])
        O.set_track(d, one["id"], pan=-1)
        self.assertEqual(self.at(d, 1), [20000, 10000])
        O.set_track(d, two["id"], solo=True)
        self.assertEqual(self.at(d, 1), [10000, 10000])
        self.assertEqual([m["id"] for m in S.needed(d)], ["b"])
        O.set_track(d, two["id"], mute=True)
        self.assertEqual(self.at(d, 1), [0, 0])
        lv = mixer().levels(d, 0, 480)
        self.assertEqual(lv, {"": (0.0, 0.0)})
        back = M.normalize(M.to_json(d))
        self.assertEqual((back["tracks"][-2]["pan"], back["tracks"][-1]["solo"]), (-1, True))

    def test_the_drawn_volume_follows_the_file(self):
        d = doc(("a", 8))
        c = O.add_sound(d, "a", 0, "ambient")
        O.set_point(d, c["id"], F(2), 0.0)
        O.set_point(d, c["id"], F(4), 1.0)
        self.assertEqual([self.at(d, t)[0] for t in (1, 2, 3, 4, 6)], [0, 0, 5000, 10000, 10000])
        _a, b = O.split(d, c["id"], F(3))
        self.assertEqual(self.at(d, 3)[0], 5000)                       # partir no lo cambia
        O.move_to(d, b["id"], F(5))
        self.assertEqual(self.at(d, 6)[0], 10000)
        O.set_point(d, b["id"], F(9), .5, old=F(2))                    # no salta por encima del siguiente
        self.assertEqual(b["points"][0], [F(4) - F(1, 100), .5])
        O.drop_point(d, b["id"], F(4))
        O.clear_points(d, b["id"])
        self.assertNotIn("points", b)
        self.assertEqual(M.normalize(M.to_json(d))["tracks"][-1]["clips"][0]["points"], [[F(2), 0], [F(4), 1]])

    def test_moving_a_sound_to_another_track(self):
        d = doc(("a", 3), ("b", 3))
        a, b = O.add_sound(d, "a", 0, "ambient"), O.add_sound(d, "b", 0, "voice")
        ta, tb = M.tracks(d, "audio")
        with self.assertRaises(M.VideoError):
            O.to_track(d, a["id"], tb["id"])
        O.move_to(d, a["id"], F(5))
        O.to_track(d, a["id"], tb["id"])
        self.assertEqual([x["id"] for x in tb["clips"]], [b["id"], a["id"]])
        self.assertEqual(ta["clips"], [])

    def test_the_final_level(self):
        d = doc(("a", 10))
        O.add_sound(d, "a", 0, "ambient")
        x = np.random.default_rng(0).normal(0, 600, (S.RATE * 10, 2)).astype(np.int16)
        mx = S.Mixer(lambda m: x)
        self.assertIsNone(S.settle(mx, d))
        O.set_final(d, "social")
        r = S.settle(mx, d)
        self.assertAlmostEqual(r["after"], -14, delta=.5)
        whole = mx.render(d, 0, S.RATE, r["gain"])
        parts = np.concatenate([mx.render(d, a, 1600, r["gain"]) for a in range(0, S.RATE, 1600)])
        self.assertTrue(np.array_equal(whole, parts))
        self.assertLessEqual(np.abs(whole.astype(int)).max(), 32768 * 10 ** (-1 / 20) + 1)
        with self.assertRaises(M.VideoError):
            O.set_final(d, "luna")


class Cleaned(unittest.TestCase):
    def test_it_is_another_file_and_taking_it_off_gives_back_the_same(self):
        cfg = tempfile.mkdtemp()
        wav = V.tone(os.path.join(cfg, "a.wav"), 2, 40, .4)
        d = doc(("a", 2))
        d["media"]["a"]["path"] = wav
        c = O.add_sound(d, "a", 0, "voice")
        n = 2 * S.RATE
        with open(wav, "rb") as f:
            keep = f.read()
        with open(S.cache_path(cfg, wav), "wb") as f:
            f.write(keep[44:])
        was = S.Mixer.cached(cfg).render(d, 0, n)
        O.set_clean(d, [c["id"]], rumble=80)
        m = S.Mixer.cached(cfg)
        self.assertTrue(np.array_equal(m.render(d, 0, n), was))       # aún sin limpiar: suena como estaba
        (med, how), = S.to_clean(d)
        S.make_clean(cfg, med["path"], how)
        m = S.Mixer.cached(cfg)
        self.assertLess(m.render(d, 24000, 48000).std(), was.std() / 5)
        m.raw = True                                                   # el antes
        self.assertTrue(np.array_equal(m.render(d, 0, n), was))
        O.set_clean(d, [c["id"]], rumble=0)
        self.assertNotIn("clean", c)
        self.assertTrue(np.array_equal(S.Mixer.cached(cfg).render(d, 0, n), was))
        with open(wav, "rb") as f:
            self.assertEqual(f.read(), keep)


class Cache(unittest.TestCase):
    def test_it_does_not_grow_for_ever_and_keeps_this_video(self):
        from video.player import Sounds
        cfg = tempfile.mkdtemp()
        old, now = (V.tone(os.path.join(cfg, n), .2) for n in ("viejo.wav", "ahora.wav"))
        for k, p in enumerate((old, now)):
            with open(S.cache_path(cfg, p), "wb") as f:
                f.write(b"\0" * 600_000)
            os.utime(S.cache_path(cfg, p), (1000 - k,) * 2)       # lo del vídeo abierto, lo más antiguo
        w = Sounds(cfg)
        w.used = [now]
        w._tidy()
        self.assertTrue(os.path.exists(S.cache_path(cfg, old)))       # cabe: no se quita nada
        with mock.patch.object(S.prune, "__defaults__", ((), .7, "")):
            w._tidy()
        self.assertFalse(os.path.exists(S.cache_path(cfg, old)))
        self.assertTrue(os.path.exists(S.cache_path(cfg, now)))
        self.assertTrue(os.path.isfile(old))                          # el archivo de verdad no se toca


class Takes(unittest.TestCase):
    def test_takes_stay_in_place_and_you_keep_one(self):
        d = doc(("a", 4), ("b", 6), ("c", 2))
        c = O.add_take(d, "a", F(3), F(1, 10))                        # el vídeo empezó a oírse una décima después de grabar
        self.assertEqual((c["start"], c["in"], c["role"]), (F(3), F(1, 10), "voice"))
        O.add_take(d, "b", F(3), F(3, 10), clip=c["id"])
        self.assertEqual((c["media"], c["start"], c["in"]), ("b", F(3), F(3, 10)))
        self.assertGreater(c["dur"], 5)
        O.use_take(d, c["id"], "a")
        self.assertEqual((c["start"], c["in"]), (F(3), F(1, 10)))
        self.assertLess(c["dur"], 4)
        O.trim(d, c["id"], "start", F(1))                              # acortada por delante: la otra entra por el mismo instante
        O.trim(d, c["id"], "end", F(-1))
        dur = c["dur"]
        O.use_take(d, c["id"], "b")
        self.assertEqual((c["start"], c["in"], c["dur"]), (F(4), F(13, 10), dur))
        with self.assertRaises(M.VideoError):
            O.drop_take(d, c["id"], "b")
        O.drop_take(d, c["id"], "a")
        back = M.normalize(M.to_json(d))
        self.assertEqual([x["media"] for x in M.find(back, c["id"])[2]["takes"]], ["b"])

    def test_what_is_recorded_travels_with_the_project(self):
        cfg = tempfile.mkdtemp()
        d = doc()
        p = V.tone(os.path.join(V.folder(STORE.voice_dir(cfg, d["id"])), "voz-001.wav"), 1)
        d["media"]["v"] = {"id": "v", "kind": "audio", "path": p, "own": "voz-001.wav", "name": "Toma 1", "duration": F(1)}
        O.add_take(d, "v", F(0))
        STORE.save(cfg, d)
        new = STORE.duplicate(cfg, d)
        self.assertNotEqual(new["media"]["v"]["path"], p)
        STORE.delete(cfg, d["id"])
        self.assertFalse(os.path.exists(p))
        self.assertTrue(os.path.isfile(STORE.load(cfg, new["id"])["media"]["v"]["path"]))
        shutil.rmtree(cfg, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
