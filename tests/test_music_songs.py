"""COMPOSE: cada canción de partida y cada bucle salen distintos, y las partes se ordenan con su música."""
import json
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import random
import unittest

import music.harmony as H
import music.loops as LP
import music.model as M
import music.ops as O
import music.starts as MS
import music.synth as Y
from sound_core import RATE

B = M.BEAT


def song(style, seed=None):
    d = M.new_project("Una")
    MS.begin(d, MS.draw(style, random.Random(seed)) if seed is not None else style)
    return d


def heard(d):
    """Lo que se oye, sin ids: (pista, instante, nota, largo) en orden."""
    out = []
    for i, t in enumerate(d["tracks"]):
        for p in t["parts"]:
            for r in range(0, p["len"], M.turn(p)):
                out += [(i, p["start"] + r + n["at"], n["pitch"], n["len"]) for n in p["notes"] if n["at"] < M.turn(p) and r + n["at"] < p["len"]]
    return sorted(out)


def shape(d):
    """El dibujo de la canción sin contar tono ni pulsos: lo que queda igual si solo se transporta."""
    root = H.key_of(d["key"]).root
    return tuple((i, a, (p - root) % 12 if d["tracks"][i]["instrument"] != M.DRUMS else p, n) for i, a, p, n in heard(d))


class Distinct(unittest.TestCase):
    def test_two_people_never_get_the_same_song(self):
        for style in MS.STYLES:
            got = [shape(song(style, k)) for k in range(150)]
            self.assertEqual(len(set(got)), 150, style)                      # ni cambiadas de tono son la misma
            self.assertNotEqual(heard(song(style)), heard(song(style)))      # y sin semilla, tampoco
            self.assertEqual(heard(song(style, 7)), heard(song(style, 7)))

    def test_every_song_is_a_good_one(self):
        """Las 400: compases enteros, sin solapes, dentro del registro de cada instrumento, con los golpes de su aire y acabada en su tono."""
        for style, (_n, _w, (slow, fast), *_r) in MS.STYLES.items():
            for k in range(80):
                d = song(style, k)
                b = M.bar(d)
                self.assertTrue(slow <= d["bpm"] <= fast)
                self.assertEqual(M.normalize(json.loads(json.dumps(d)))["tracks"], d["tracks"])
                self.assertEqual(H.parse(d["chords"][-1]["name"]).root, H.key_of(d["key"]).root)
                self.assertEqual(sum(c["len"] for c in d["chords"]), M.length(d))
                self.assertEqual(M.length(d), d["sections"][-1]["start"] + d["sections"][-1]["len"])
                names = [t["instrument"] for t in d["tracks"]]
                self.assertEqual(len(names), len(set(names)))
                for t in d["tracks"]:
                    for p in t["parts"]:
                        self.assertEqual((p["start"] % b, p["len"] % b), (0, 0))
                        self.assertTrue(all(0 <= n["at"] < M.turn(p) and n["at"] + n["len"] <= p["len"] for n in p["notes"]))
                        ps = {n["pitch"] for n in p["notes"]}
                        self.assertTrue(ps <= set(Y.KIT) if t["instrument"] == M.DRUMS else min(ps) >= (28 if t["instrument"] == "bass" else 40) and max(ps) <= 96, (style, k, t["instrument"], ps))
                    if t["instrument"] == M.DRUMS:
                        ones = {n["at"] % b for n in t["parts"][0]["notes"] if n["pitch"] == 36}
                        self.assertIn(0, ones)

    def test_loops_vary_and_follow_the_chords(self):
        d = song("pop", 1)
        for lid in [*LP.DRUMS, *LP.TUNES]:
            kinds = set()
            for k in range(60):
                made = LP.vary(lid, random.Random(k))
                ns = LP.drums(d, lid, made) if lid in LP.DRUMS else LP.write(d, lid, 0, 8 * M.bar(d), made)
                if lid in LP.TUNES and lid != "offbeat":                  # ningún compás se queda sin su primer golpe
                    self.assertEqual({n["at"] for n in ns if n["at"] % M.bar(d) == 0}, set(range(0, 8 * M.bar(d), M.bar(d))), (lid, k))
                kinds.add(tuple((n["at"], n["pitch"], n["len"]) for n in ns))
                if lid in LP.TUNES:
                    for n in ns:
                        c = next(c for c in d["chords"] if c["start"] <= n["at"] < c["start"] + c["len"])
                        self.assertIn((n["pitch"] - H.parse(c["name"]).root) % 12, H.parse(c["name"]).tones)
                else:
                    first = {(n["pitch"], n["at"] // LP.STEP) for n in ns if n["at"] < M.bar(d)}
                    self.assertTrue({(p, i) for p in (36, 38) for i, x in enumerate(LP.DRUMS[lid][1].get(p, "")) if x == "X"} <= first, lid)
            self.assertGreater(len(kinds), 5 if lid in ("pad", "beats", "offbeat", "bass_root") else 30, lid)

    def test_other_bars(self):
        for beats, unit in ((3, 4), (2, 4), (6, 8)):
            d = M.new_project()
            O.set_song(d, beats=beats, unit=unit, key="Do")
            O.put_progression(d, 0, ["Do", "Fa", "Sol", "Do"])
            t, u = O.add_track(d, instrument="drums"), O.add_track(d, instrument="piano")
            p = O.add_loop(d, t["id"], 0, 4 * M.bar(d), "pop", made=LP.vary("pop", random.Random(2)))
            q = O.add_loop(d, u["id"], 0, 4 * M.bar(d), "arp_up", made=LP.vary("arp_up", random.Random(2)))
            self.assertEqual(p["loop"], 4 * M.bar(d))
            self.assertTrue(all(n["at"] < 4 * M.bar(d) for n in p["notes"] + q["notes"]))


class Follow(unittest.TestCase):
    """Cambiar un acorde y volver a poner el acompañamiento."""

    def setUp(self):
        self.d = song("pop", 3)

    def fits(self, d, skip=()):
        for t in d["tracks"]:
            if t["instrument"] != M.DRUMS:
                for p in t["parts"]:
                    if p["id"] not in skip:
                        for n in p["notes"]:
                            c = next(c for c in d["chords"] if c["start"] <= p["start"] + n["at"] < c["start"] + c["len"])
                            self.assertIn((n["pitch"] - H.parse(c["name"]).root) % 12, H.parse(c["name"]).tones)

    def test_only_what_is_behind_and_never_what_is_yours(self):
        d, b = self.d, M.bar(self.d)
        self.assertEqual(O.behind(d), [])
        at = d["sections"][1]["start"]
        O.set_chord(d, at, b, "Re m7")
        old = O.behind(d)
        self.assertTrue(old and all(p["start"] <= at < p["start"] + p["len"] for p in (M.find_part(d, i)[1] for i in old)))
        mine = old[0]
        O.move_notes(d, mine, [M.find_part(d, mine)[1]["notes"][-1]["id"]], tones=1)
        was, others = M.clone(M.find_part(d, mine)[1]), {p["id"]: M.clone(p) for t in d["tracks"] for p in t["parts"] if p["id"] not in old}
        self.assertEqual(O.behind(d), old[1:])
        self.assertEqual(O.follow_chords(d), len(old) - 1)
        self.assertEqual((O.behind(d), M.find_part(d, mine)[1]), ([], was))
        self.assertTrue(all(M.find_part(d, i)[1] == p for i, p in others.items()))
        self.fits(d, {mine})

    def test_back_to_the_same_chord_gives_the_same_notes(self):
        d, b = self.d, M.bar(self.d)
        was, c = heard(d), next(c for c in d["chords"] if c["start"] == d["sections"][1]["start"])
        O.set_chord(d, c["start"], b, "Mi")
        O.follow_chords(d)
        self.assertNotEqual(heard(d), was)
        O.set_chord(d, c["start"], b, c["name"])
        O.follow_chords(d)
        self.assertEqual(heard(d), was)

    def test_moving_splitting_transposing_and_reopening(self):
        d, b = self.d, M.bar(self.d)
        O.move_section(d, d["sections"][1]["id"], 1)
        O.repeat_section(d, d["sections"][2]["id"])
        O.transpose(d, 2)
        p = next(t for t in d["tracks"] if t["instrument"] == "bass")["parts"][0]
        O.split_part(d, p["id"], p["start"] + 3 * b)
        d = M.normalize(json.loads(json.dumps(d)))
        self.assertEqual(O.behind(d), [])                                    # nada de eso cambia los acordes que lleva debajo
        was = heard(d)
        for c in list(d["chords"]):
            O.set_chord(d, c["start"], c["len"], "Sol")
        self.assertGreater(O.follow_chords(d), 5)
        self.fits(d)
        self.assertEqual([x[:2] for x in heard(d) if d["tracks"][x[0]]["instrument"] == "bass"], [x[:2] for x in was if d["tracks"][x[0]]["instrument"] == "bass"])      # el mismo dibujo
        O.clear_chords(d, 0, M.length(d))
        self.assertEqual(O.behind(d), [])                                    # sin acordes no hay nada que seguir

    def test_longer_part_is_filled(self):
        d = M.new_project()
        b = M.bar(d)
        t = O.add_track(d, instrument="piano")
        O.put_progression(d, 0, ["Do", "Fa", "Sol", "Do"])
        p = O.add_loop(d, t["id"], 0, 2 * b, "beats")
        O.set_length(d, p["id"], b)
        self.assertEqual(O.behind(d), [])
        O.set_length(d, p["id"], 4 * b)
        self.assertEqual(O.follow_chords(d), 1)
        self.assertEqual({n["at"] // b for n in p["notes"]}, {0, 1, 2, 3})


class Loud(unittest.TestCase):
    def test_all_styles_start_at_about_the_same_level_and_end_well(self):
        import numpy as np
        import music.mix as X
        from sound_core.levels import measure
        got = []
        for style in MS.STYLES:
            d = song(style, 5)
            MS.level(d)
            m = X.Mixer(d)
            n = m.total()
            lufs, peak = measure(m.read, n)
            got.append(lufs)
            self.assertLessEqual(peak, -.9, style)
            self.assertLess(np.abs(m.read(n - 2400, 2400)).max(), .004, style)      # se apaga sola, sin corte
            self.assertGreater(n, M.at(d, M.length(d)) - 1)
        self.assertLess(max(got) - min(got), 3, got)


class Where(unittest.TestCase):
    def test_the_first_sample_of_a_bar_is_of_that_bar(self):
        for bpm in (62, 73, 104, 107.35, 119, 128):
            d = dict(M.new_project(), bpm=float(bpm))
            for s in [*range(0, 200 * M.bar(d), M.bar(d)), *range(3000)]:
                self.assertEqual(M.step_at(d, M.at(d, s)), s)
                self.assertEqual(M.step_at(d, max(0, M.at(d, s) - 1)), max(0, s - 1))


class Order(unittest.TestCase):
    def setUp(self):
        d = song("pop", 3)
        d["bpm"] = 107.0
        self.d = d

    def names(self, d):
        return [(s["name"], s["start"] // M.bar(d)) for s in sorted(d["sections"], key=lambda s: s["start"])]

    def piece(self, d, a, n):
        return [(i, at - a, p, ln) for i, at, p, ln in heard(d) if a <= at < a + n], [(c["name"], c["start"] - a) for c in d["chords"] if a <= c["start"] < a + n]

    def test_swap_repeat_and_cut(self):
        d = M.clone(self.d)
        s = d["sections"]
        one, two = s[1], s[2]
        was = [self.piece(d, x["start"], x["len"]) for x in s]
        n = M.length(d)
        O.move_section(d, one["id"], 1)
        e = sorted(d["sections"], key=lambda x: x["start"])
        self.assertEqual((e[1]["id"], e[2]["id"], M.length(d)), (two["id"], one["id"], n))
        self.assertEqual([self.piece(d, x["start"], x["len"]) for x in e], [was[0], was[2], was[1], *was[3:]])
        O.move_section(d, one["id"], -1)
        self.assertEqual(heard(d), heard(self.d))                             # ida y vuelta: suena igual
        new = O.repeat_section(d, two["id"])
        self.assertEqual(M.length(d), n + new["len"])
        self.assertEqual(self.piece(d, new["start"], new["len"]), was[2])
        ids = [x["id"] for t in d["tracks"] for p in t["parts"] for x in (p, *p["notes"])] + [x["id"] for x in d["chords"] + d["sections"]]
        self.assertEqual(len(ids), len(set(ids)))
        O.cut_section(d, new["id"])
        self.assertEqual((heard(d), M.length(d)), (heard(self.d), n))
        self.assertEqual(M.normalize(M.clone(d))["tracks"], d["tracks"])
        with self.assertRaisesRegex(M.MusicError, "por ese lado"):
            O.move_section(d, sorted(d["sections"], key=lambda x: x["start"])[0]["id"], -1)

    def test_a_long_recording_goes_with_its_part(self):
        d = M.clone(self.d)
        t = O.add_track(d, "audio")
        d["media"]["m"] = {"id": "m", "path": "x.wav", "name": "x", "size": 1, "mtime": 1, "duration": 90 * RATE}
        t = M.find_track(d, t["id"])
        t["parts"] = [{"id": "g", "start": 0, "media": "m", "in": 0, "dur": 45 * RATE, "volume": 1.0, "fade_in": 0, "fade_out": 0}]
        ids = [s["id"] for s in d["sections"]]
        for sid, by in ((ids[1], 1), (ids[0], 1), (ids[2], 1), (ids[1], -1)):
            O.move_section(d, sid, by)
            ps = t["parts"] = M.find_track(d, t["id"])["parts"]
            for a, b in zip(ps, ps[1:]):
                self.assertLessEqual(M.part_end(d, a), b["start"])
        self.assertAlmostEqual(sum(p["dur"] for p in ps), 45 * RATE, delta=40)
        O.cut_section(d, ids[0])
        self.assertIn("m", d["media"])

    def test_parts_with_a_gap_and_music_outside_any(self):
        d = M.new_project()
        b = M.bar(d)
        t = O.add_track(d, instrument="piano")
        O.add_part(d, t["id"], 0, 12 * b, [dict(at=i * b, len=b, pitch=60 + i, vel=90) for i in range(12)])
        x, y = O.set_section(d, 2 * b, 2 * b, "A"), O.set_section(d, 6 * b, 4 * b, "B")
        O.move_section(d, x["id"], 1)
        self.assertEqual([p for _i, _a, p, _n in heard(d)], [60, 61, 66, 67, 68, 69, 64, 65, 62, 63, 70, 71])
        self.assertEqual(self.names(d), [("B", 2), ("A", 8)])
        O.cut_section(d, y["id"])
        self.assertEqual([p for _i, _a, p, _n in heard(d)], [60, 61, 64, 65, 62, 63, 70, 71])

    def test_whole_song_up(self):
        d = M.clone(self.d)
        O.transpose(d, 1)
        self.assertEqual(shape(d), shape(self.d))
        self.assertNotEqual(d["key"], self.d["key"])
        for _ in range(11):
            O.transpose(d, 1)
        self.assertEqual(([c["name"] for c in d["chords"]], d["key"]), ([c["name"] for c in self.d["chords"]], self.d["key"]))


if __name__ == "__main__":
    unittest.main()
