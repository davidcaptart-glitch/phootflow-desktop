"""PODCAST sin ventana: poner a la vez, quién habla, planos propuestos, silencios y pasarlo a la línea de tiempo. Dos personas y tres cámaras inventadas."""
import json
import os
import tempfile
import unittest
import wave
from fractions import Fraction as F

import numpy as np

import video.model as M
import video.podcast as P
from sound_core import RATE

TURNS = [(1, 9, "Ana"), (10, 18, "Leo"), (22, 30, "Ana"), (31, 58, "Leo")]          # de 18 a 22 no habla nadie
OFFSET = {"ana": 2.0, "leo": -1.5, "todos": 0.0, "mic1": 5.0, "mic2": .7}


def talk(seed, turns, n):
    r = np.random.default_rng(seed)
    k = np.interp(np.arange(n) / RATE, np.arange(0, n / RATE + 1, .15), .3 + .7 * r.random(len(np.arange(0, n / RATE + 1, .15))))
    x, on = np.convolve(r.normal(0, 1, n), np.hanning(25) / 12, "same") * k, np.zeros(n)
    for a, b in turns:
        on[int(a * RATE):int(b * RATE)] = 1
    return x * on * .15


def scene(s=60):
    n = s * RATE
    v = {w: talk(i, [(a, b) for a, b, p in TURNS if p == w], n) for i, w in enumerate(("Ana", "Leo"))}
    near = {"ana": (.6, .3), "leo": (.3, .6), "todos": (.4, .4), "mic1": (1, .08), "mic2": (.08, 1)}
    doc, pcm = M.new_project("Charla"), {}
    for i, (k, (a, b)) in enumerate(near.items()):
        x = v["Ana"] * a + v["Leo"] * b
        o = int(OFFSET[k] * RATE)
        x = np.concatenate([np.zeros(o), x]) if o > 0 else x[-o:]
        x = x + np.random.default_rng(20 + i).normal(0, .002, len(x))
        pcm[k] = np.repeat(np.clip(np.rint(x * 32768), -32768, 32767).astype(np.int16)[:, None], 2, 1)
        doc["media"][k] = {"id": k, "kind": "audio" if k.startswith("mic") else "video", "path": k, "name": k, "duration": F(len(x), RATE), "fps": 25, "w": 1920, "h": 1080,
                           "sound": True, "size": 1, "mtime": 1}
    return doc, lambda m: pcm.get(m["id"])


CAMS = [("ana", "Ana"), ("leo", "Leo"), ("todos", "")]
MICS = [("mic1", "Ana"), ("mic2", "Leo")]


class Podcast(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base, pcm = scene()
        cls.pcm = staticmethod(pcm)
        P.new(cls.base, CAMS, MICS)
        cls.bad = P.line_up(cls.base, cls.pcm)
        cls.heard = P.listen(cls.base, cls.pcm)
        P.propose(cls.base)

    def setUp(self):
        self.doc = M.clone(self.base)
        self.pod = self.doc["podcast"]

    def cam(self, t):
        return self.pod["shots"][P.shot_at(self.doc, int(t * 25))]["cam"]

    def test_everything_is_put_at_the_same_time(self):
        self.assertEqual(self.bad, [])
        self.assertEqual(self.pod["ref"], "todos")
        for s in self.pod["cams"] + self.pod["mics"]:
            self.assertAlmostEqual(s["offset"], OFFSET[s["media"]], delta=.002)

    def test_who_talks(self):
        self.assertEqual(self.heard["deaf"], [])
        self.assertLess(self.heard["doubt"], .1)
        got = [(a / 25, b / 25, P.name_of(self.doc, p)) for a, b, p in self.pod["talk"]]
        self.assertEqual([p for _a, _b, p in got], ["Ana", "Leo", "Ana", "Leo"])
        for (a, b, _), (x, y, _p) in zip(got, TURNS):
            self.assertTrue(abs(a - x) < .3 and abs(b - y) < .3, got)

    def test_shots_follow_who_talks_and_cover_it_all(self):
        self.assertEqual((self.cam(5), self.cam(14), self.cam(26)), ("ana", "leo", "ana"))
        self.assertEqual(self.cam(20), "todos")                          # callan los dos
        s = self.pod["shots"]
        self.assertEqual((s[0]["a"], s[-1]["b"]), (0, 1500))
        self.assertTrue(all(a["b"] == b["a"] for a, b in zip(s, s[1:])))
        self.assertGreaterEqual(min(x["b"] - x["a"] for x in s), 25)          # uno de 1 s, donde su cámara aún no grababa; los demás, 2 s

    def test_a_camera_that_was_not_recording_is_not_used(self):
        self.assertFalse(P.covers(self.doc, P._cam(self.doc, "leo"), 0, 50))            # empezó segundo y medio tarde
        with self.assertRaises(M.VideoError):
            P.show(self.doc, 0, 50, "leo")
        self.doc["media"]["leo"]["duration"] = F(30)
        P.propose(self.doc)
        self.assertEqual((self.cam(14), self.cam(40)), ("leo", "todos"))

    def test_what_is_decided_stays(self):
        P.show(self.doc, 100, 200, "todos")
        i = P.shot_at(self.doc, 14 * 25)
        P.accept(self.doc, i)
        keep = [dict(s) for s in self.pod["shots"] if s["state"] != P.PROPOSED]
        self.assertEqual({s["state"] for s in keep}, {P.HAND, P.ACCEPTED})
        P.propose(self.doc)
        for s in keep:
            self.assertIn(s, self.pod["shots"])
        self.assertEqual(sum(s["b"] - s["a"] for s in self.pod["shots"]), 1500)
        P.accept(self.doc)
        self.assertEqual(P.propose(self.doc), 0)

    def test_moving_a_cut(self):
        i = P.shot_at(self.doc, 26 * 25)
        a = self.pod["shots"][i]["a"]
        self.assertEqual(P.move_cut(self.doc, i, 700), 700)
        self.assertEqual((self.pod["shots"][i]["b"], self.pod["shots"][i + 1]["a"]), (700, 700))
        with self.assertRaises(M.VideoError):
            P.move_cut(self.doc, 0, 0)                                   # Leo aún no estaba grabando
        self.assertEqual(P.move_cut(self.doc, i, -50), a + 12)

    def test_the_silence_can_go_and_come_back(self):
        q = self.pod["quiet"]
        self.assertEqual(len(q), 2)                                      # el de en medio y el del final
        self.assertTrue(18 * 25 < q[0]["a"] < q[0]["b"] < 22 * 25)
        P.strike(self.doc)
        P.build(self.doc)
        self.assertEqual(M.duration(self.doc), F(1500 - sum(x["b"] - x["a"] for x in q), 25))
        P.listen(self.doc, self.pcm)
        self.assertTrue(self.doc["podcast"]["quiet"][0]["off"])          # al volver a escuchar sigue tachado
        P.strike(self.doc, off=False)
        P.build(self.doc)
        self.assertEqual(M.duration(self.doc), 60)

    def test_to_the_timeline_as_normal_pieces(self):
        out = os.path.join(tempfile.mkdtemp(), "m.wav")
        self.assertEqual(P.mix(self.doc, self.pcm, out), ["mic1", "mic2"])
        self.assertEqual(os.listdir(os.path.dirname(out)), ["m.wav"])
        with wave.open(out) as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getnframes()), (RATE, 2, 60 * RATE))
        self.doc["media"]["mix"] = {"id": "mix", "kind": "audio", "path": out, "name": "m", "duration": F(60), "sound": True, "size": 1, "mtime": 1}
        P.strike(self.doc)
        n = P.build(self.doc, "mix")
        main = M.main_track(self.doc)
        self.assertEqual(len(main["clips"]), n)
        self.assertTrue(main["mute"])
        voice = [c for t in M.tracks(self.doc, "audio") for c in t["clips"]]
        gone = self.pod["quiet"][0]
        for c in main["clips"]:                                          # imagen y sonido, del mismo instante
            v = next(x for x in voice if x["start"] <= c["start"] < M.end(x))
            t = float(v["in"] + c["start"] - v["start"])
            self.assertAlmostEqual(float(c["in"]) - OFFSET[c["media"]], t, delta=.003)
            self.assertFalse(gone["a"] <= t * 25 < gone["b"] - .01)
        self.assertFalse(P.touched(self.doc))
        P.build(self.doc)
        self.assertEqual(len(main["clips"]), n)                          # otra vez: sustituye, no añade
        again = M.normalize(json.loads(json.dumps(M.to_json(self.doc))))
        self.assertEqual(again["podcast"]["shots"], self.pod["shots"])
        self.assertFalse(P.touched(again))
        again["tracks"][0]["clips"].pop()
        self.assertTrue(P.touched(again))

    def test_one_camera_nobody_named_and_no_sound(self):
        doc, pcm = M.clone(self.base), self.pcm
        P.new(doc, [("todos", "")])
        P.line_up(doc, pcm)
        P.listen(doc, pcm)
        P.propose(doc)
        self.assertEqual([(s["a"], s["b"], s["cam"]) for s in doc["podcast"]["shots"]], [(0, 1500, "todos")])
        self.assertTrue(doc["podcast"]["quiet"])
        with self.assertRaises(M.VideoError):
            P.line_up(doc, lambda m: None)
        with self.assertRaises(M.VideoError):
            P.new(doc, [])
        with self.assertRaises(M.VideoError):
            P.new(doc, [("mic1", "Ana")])


if __name__ == "__main__":
    unittest.main()
