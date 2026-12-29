"""VIDEO, el motor: proyecto, guardado, operaciones con deshacer, imagen y sonido (sin Qt)."""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

import cv2
import numpy as np

import video.media as MD
import video.model as M
import video.ops as O
import video.paint as P
import video.sound as S
from tests import video_media as V
from video.store import STORE


def flat(doc):
    return [(c["start"], c["dur"]) for c in M.main_track(doc)["clips"]]


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pf_video_")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.doc = M.new_project("Prueba")

    def p(self, name):
        return os.path.join(self.dir, name)

    def fake(self, kind="video", dur=F(10), name="a"):
        """Una ficha sin archivo: para lo que no abre nada."""
        return O.add_media(self.doc, {"kind": kind, "path": self.p(name), "name": name, "duration": dur, "fps": 25})

    def three(self):
        ids = [O.add_clip(self.doc, self.fake("photo", 0, f"f{i}.jpg"), dur=F(2))["id"] for i in range(3)]
        return ids


class TimesTest(Base):
    def test_no_decimals(self):
        for bad in (0.1, 1.0, True):
            with self.assertRaises(TypeError):
                M.T(bad)
        self.assertEqual(M.T("7/25"), F(7, 25))

    def test_long_ntsc_does_not_drift(self):
        self.doc["fps"] = "30000/1001"
        one = M.frame_dur(self.doc)
        t = sum([one * 100] * 1080, F(0))                       # una hora
        self.assertEqual(M.frame_at(self.doc, t), 108000)
        self.assertEqual(t, F(108000 * 1001, 30000))

    def test_snap_and_fps(self):
        self.assertEqual(M.snap(self.doc, F(1, 26)), F(1, 25))
        self.assertEqual([M.fps_near(x) for x in (29.97, 59.94, 50, 23.976, 0, 30)], ["30000/1001", "30000/1001", "25", "24", "25", "30"])


class ProjectTest(Base):
    def test_unknown_survives(self):
        self.three()
        j = M.to_json(self.doc)
        j["nodes"] = {"a": 1}
        j["tracks"][0]["lut_pro"] = [1]
        j["tracks"][0]["clips"][0]["speed_curve"] = [[0, 1]]
        j["tracks"][0]["clips"][0]["color"]["wheels"] = {"x": 2}
        back = M.to_json(M.normalize(json.loads(json.dumps(j))))
        self.assertEqual(back, j)
        ed = O.Editor(j)
        a = ed.doc["tracks"][0]["clips"][0]["id"]
        ed.do("Color", O.set_color, [a], light=20)
        ed.do("Acortar", O.trim, a, "end", F(-1))
        c = ed.doc["tracks"][0]["clips"][0]
        self.assertEqual((c["speed_curve"], c["color"]["wheels"], ed.doc["nodes"]), ([[0, 1]], {"x": 2}, {"a": 1}))

    def test_unreadable_is_set_aside_not_lost(self):
        self.three()
        j = M.to_json(self.doc)
        j["tracks"][0]["clips"][1]["dur"] = "nada"
        j["tracks"].append({"kind": "nodos", "clips": [1]})
        d = M.normalize(j)
        self.assertEqual(len(M.main_track(d)["clips"]), 2)
        self.assertEqual([x["what"] for x in d["set_aside"]], ["clip", "track"])
        self.assertEqual(len(M.normalize(M.to_json(d))["set_aside"]), 2)

    def test_newer_version_is_not_opened(self):
        with self.assertRaises(ValueError):
            M.normalize({"version": 99})

    def test_save_recover_versions(self):
        cfg = self.dir
        self.three()
        path = STORE.save(cfg, self.doc)
        self.assertEqual(flat(STORE.load(cfg, self.doc["id"])), flat(self.doc))
        self.assertIsNone(STORE.recovery(cfg, self.doc["id"]))
        O.add_title(self.doc, "Más", F(1))
        a = STORE.autosave(cfg, self.doc)                       # se cierra de golpe aquí
        os.utime(a, (os.path.getmtime(path) + 5,) * 2)
        got = STORE.recover(cfg, self.doc["id"], STORE.load(cfg, self.doc["id"]), lambda: True)
        self.assertEqual([c["text"] for c in M.tracks(got, "title")[0]["clips"]], ["Más"])
        self.assertEqual(STORE.list_projects(cfg)[0]["clips"], 3)
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"id": "a med')
        self.assertEqual(len(M.main_track(STORE.repair(cfg, self.doc["id"]))["clips"]), 3)
        dup = STORE.duplicate(cfg, self.doc)
        self.assertNotEqual(dup["id"], self.doc["id"])

    def test_media_by_reference(self):
        src = V.photo(self.p("foto.jpg"))
        before = Path(src).read_bytes()
        mid = O.add_media(self.doc, MD.probe(src))
        self.assertEqual(O.add_media(self.doc, MD.probe(src)), mid)
        O.add_clip(self.doc, mid)
        STORE.save(self.dir, self.doc)
        self.assertEqual(Path(src).read_bytes(), before)
        self.assertFalse([f for r, _d, fs in os.walk(os.path.join(self.dir, "video")) for f in fs if f.endswith(".jpg")])
        self.assertEqual((M.media_state(self.doc["media"][mid]), M.missing(self.doc)), ("ok", []))
        os.rename(src, self.p("otra.jpg"))
        self.assertEqual([m["name"] for m in M.missing(self.doc)], ["foto.jpg"])
        O.relink(self.doc, mid, MD.probe(self.p("otra.jpg")))
        self.assertEqual(M.missing(self.doc), [])


class OpsTest(Base):
    def test_add_closes_gaps_and_music_ends_with_the_video(self):
        a, b, c = self.three()
        self.assertEqual(flat(self.doc), [(0, 2), (2, 2), (4, 2)])
        O.remove(self.doc, [b])
        self.assertEqual(flat(self.doc), [(0, 2), (2, 2)])
        s = O.add_sound(self.doc, self.fake("audio", F(100), "m.mp3"))
        self.assertEqual((s["dur"], M.duration(self.doc)), (4, 4))

    def test_first_video_sets_rate_and_never_passes_its_end(self):
        mid = O.add_media(self.doc, {"kind": "video", "path": "v", "name": "v", "duration": F(1001, 100), "fps": 29.97})
        c = O.add_clip(self.doc, mid)
        self.assertEqual(self.doc["fps"], "30000/1001")
        self.assertLessEqual(c["in"] + c["dur"], F(1001, 100))
        self.assertEqual(M.frames(self.doc), 300)

    def test_trim_stops_at_the_file(self):
        c = O.add_clip(self.doc, self.fake(dur=F(10)), dur=F(4), pos=F(3))
        self.assertEqual(O.trim(self.doc, c["id"], "end", F(100)), 3)
        self.assertEqual(O.trim(self.doc, c["id"], "start", F(-100)), -3)
        self.assertEqual((c["in"], c["dur"], c["start"]), (0, 10, 0))
        O.trim(self.doc, c["id"], "end", F(-100))
        self.assertEqual(c["dur"], F(1, 25))

    def test_split_and_join_give_back_the_same(self):
        c = O.add_clip(self.doc, self.fake())
        O.set_fades(self.doc, c["id"], F(1), F(1))
        was = copy.deepcopy(c)
        a, b = O.split(self.doc, c["id"], F(4))
        self.assertEqual((a["dur"], b["in"], b["start"], b["dur"], a["fade_out"], b["fade_in"]), (4, 4, 4, 6, 0, 0))
        O.join(self.doc, a["id"], b["id"])
        self.assertEqual(M.main_track(self.doc)["clips"], [was])

    def test_split_edges_and_join_refuses_to_lose(self):
        c = O.add_clip(self.doc, self.fake())
        for t in (F(0), F(10), F(11)):
            with self.assertRaises(M.VideoError):
                O.split(self.doc, c["id"], t)
        a, b = O.split(self.doc, c["id"], F(4))
        O.set_color(self.doc, [b["id"]], sat=30)
        self.assertFalse(O.can_join(self.doc, a["id"], b["id"]))
        O.set_color(self.doc, [b["id"]], sat=0)
        O.trim(self.doc, b["id"], "start", F(1))
        with self.assertRaises(M.VideoError):
            O.join(self.doc, a["id"], b["id"])

    def test_transition_overlaps_and_is_never_longer_than_the_clips(self):
        a, b, c = self.three()
        self.assertEqual(O.set_transition(self.doc, b, "dissolve", F(1)), 1)
        self.assertEqual(flat(self.doc), [(0, 2), (1, 2), (3, 2)])
        O.set_transition(self.doc, c, "black", F(50))
        self.assertEqual(M.transitions(M.main_track(self.doc)), [0, 1, 1])
        with self.assertRaises(M.VideoError):
            O.split(self.doc, b, F(3, 2))                       # dentro del paso
        with self.assertRaises(M.VideoError):
            O.set_transition(self.doc, a)
        O.set_transition(self.doc, b, "")
        O.set_transition(self.doc, c, "")
        self.assertEqual(flat(self.doc), [(0, 2), (2, 2), (4, 2)])

    def test_titles_follow_their_clip_and_music_does_not(self):
        a, b, c = self.three()
        t = O.add_title(self.doc, "Hola", F(22, 5), F(1))          # sobre c, 0,4 s dentro
        voice = O.add_sound(self.doc, self.fake("audio", F(1), "v.wav"), F(4), role="voice")
        music = O.add_sound(self.doc, self.fake("audio", F(3), "m.mp3"), F(1))
        O.move(self.doc, c, 0)
        self.assertEqual((t["start"], voice["start"], music["start"]), (F(2, 5), 0, 1))
        O.remove(self.doc, [c])
        self.assertLess(t["start"], M.duration(self.doc))

    def test_title_keeps_its_picture_when_the_start_is_cut(self):
        self.three()
        c = O.add_clip(self.doc, self.fake())
        t = O.add_title(self.doc, "Gol", c["start"] + 5)
        O.trim(self.doc, c["id"], "start", F(2))
        self.assertEqual(t["start"], c["start"] + 3)

    def test_overlapping_titles_go_to_another_track(self):
        O.add_title(self.doc, "Uno", F(0))
        b = O.add_title(self.doc, "Dos", F(1))
        self.assertEqual(len(M.tracks(self.doc, "title")), 2)
        O.move_to(self.doc, b["id"], F(5))
        O.trim(self.doc, b["id"], "start", F(-22, 5))
        self.assertEqual((b["start"], b["dur"], len(M.tracks(self.doc, "title"))), (F(3, 5), F(37, 5), 2))

    def test_order_and_place(self):
        a, b, c = self.three()
        O.move(self.doc, c, 0)
        ids = [x["id"] for x in M.main_track(self.doc)["clips"]]
        self.assertEqual(ids, [c, a, b])
        O.sort(self.doc, "name")
        self.assertEqual([x["id"] for x in M.main_track(self.doc)["clips"]], [a, b, c])
        self.assertEqual([O.index_at(self.doc, t, skip=a) for t in (F(0), F(7, 2), F(9))], [0, 1, 2])

    def test_undo_redo_and_failure_changes_nothing(self):
        ed = O.Editor(self.doc)
        mid = ed.do("Añadir", O.add_media, {"kind": "photo", "path": "x", "name": "x"})
        c = ed.do("Añadir", O.add_clip, mid)
        start = M.to_json(ed.doc)
        for d in range(5):
            ed.do("Alargar", O.trim, c["id"], "end", F(1, 25), key="tirar")
        self.assertEqual(M.main_track(ed.doc)["clips"][0]["dur"], F(4) + F(5, 25))
        after = M.to_json(ed.doc)
        self.assertTrue(ed.undo())                                 # el arrastre es un solo paso
        self.assertEqual(M.to_json(ed.doc), start)
        self.assertTrue(ed.redo())
        self.assertEqual(M.to_json(ed.doc), after)
        with self.assertRaises(M.VideoError):
            ed.do("Partir", O.split, c["id"], F(99))
        self.assertEqual(M.to_json(ed.doc), after)


class PictureTest(Base):
    def setUp(self):
        super().setUp()
        self.vid = V.video(self.p("v.mp4"), 60, 25)
        self.painter = P.Painter()
        self.addCleanup(self.painter.close)

    def seen(self, t, w=320, h=180):
        return V.number(self.painter.frame(self.doc, t, w, h))

    def test_exact_frame_everywhere(self):
        mid = O.add_media(self.doc, MD.probe(self.vid))
        self.assertEqual(self.doc["media"][mid]["duration"], F(60, 25))
        O.add_clip(self.doc, mid)
        for k in (0, 1, 2, 30, 3, 59, 58, 10, 11, 0):
            self.assertEqual(self.seen(F(k, 25)), k)

    def test_after_cut_split_and_reorder(self):
        mid = O.add_media(self.doc, MD.probe(self.vid))
        c = O.add_clip(self.doc, mid)
        a, b = O.split(self.doc, c["id"], F(20, 25))
        O.trim(self.doc, b["id"], "start", F(10, 25))
        O.move(self.doc, b["id"], 0)
        self.assertEqual([self.seen(F(k, 25)) for k in range(M.frames(self.doc))], list(range(30, 60)) + list(range(20)))

    def test_other_rate(self):
        self.doc["fps"] = "30"
        O.add_clip(self.doc, self.fake("photo", 0, "f"), dur=F(1))     # ya hay algo: el vídeo no cambia las imágenes por segundo
        O.add_clip(self.doc, O.add_media(self.doc, MD.probe(self.vid)))
        got = [self.seen(1 + F(k, 30)) for k in range(12)]
        self.assertEqual(got, [k * 25 // 30 for k in range(12)])

    def test_transitions_fades_and_formats(self):
        for i, col in enumerate(((255, 0, 0), (0, 0, 255))):
            O.add_clip(self.doc, O.add_media(self.doc, MD.probe(V.photo(self.p(f"{i}.png"), color=col))), dur=F(2))
        b = M.main_track(self.doc)["clips"][1]
        O.set_transition(self.doc, b["id"], "dissolve", F(1))
        mid = self.painter.frame(self.doc, F(3, 2), 160, 90)[45, 80]
        self.assertTrue(abs(int(mid[0]) - 128) < 3 and abs(int(mid[2]) - 128) < 3, mid)
        O.set_transition(self.doc, b["id"], "black", F(1))
        self.assertLess(self.painter.frame(self.doc, F(3, 2), 160, 90).max(), 12)
        O.set_fades(self.doc, b["id"], F(0), F(1))
        self.assertLess(self.painter.frame(self.doc, M.duration(self.doc) - F(1, 25), 160, 90).max(), 15)
        for f, (w, h) in M.FORMATS.items():
            O.set_format(self.doc, f)
            self.assertEqual(self.painter.frame(self.doc, F(0), w // 4, h // 4).shape, (h // 4, w // 4, 3))

    def test_each_format_remembers_its_framing(self):
        c = O.add_clip(self.doc, self.fake("photo", 0, "f.jpg"))
        O.set_format(self.doc, "9:16")
        O.set_frame(self.doc, c["id"], x=0.1, zoom=2)
        O.set_format(self.doc, "1:1")
        self.assertNotIn("1:1", c["frame"])
        self.assertEqual(c["frame"]["9:16"]["x"], 0.1)
        self.assertEqual(P.crop_box(1000, 500, 100, 100, M.clean_frame({"x": 1})), (500, 0, 500, 500))

    def test_quick_colour(self):
        g = np.repeat(np.arange(256, dtype=np.uint8)[None, :, None], 3, 2)
        O.add_clip(self.doc, O.add_media(self.doc, MD.probe(V.photo(self.p("g.png"), 64, 64, (120, 120, 120)))))
        c = M.main_track(self.doc)["clips"][0]
        px = lambda: self.painter.frame(self.doc, F(0), 64, 64)[32, 32].astype(int)       # noqa: E731
        base = px()
        O.set_color(self.doc, [c["id"]], light=50)
        self.assertGreater(px()[0], base[0] + 20)
        O.set_color(self.doc, [c["id"]], light=0, temp=60)
        self.assertGreater(px()[2], px()[0] + 15)
        O.set_color(self.doc, [c["id"]], temp=0, sat=80)
        self.assertLessEqual(abs(px() - base).max(), 1)                                    # un gris sigue gris
        for kw in ({"light": 100}, {"light": -100}, {"contrast": 100}, {"contrast": -100}, {"temp": 100}):
            lut, _m = P.color_tables(kw)
            self.assertTrue((np.diff(cv2.LUT(g, lut)[0].astype(int), axis=0) >= 0).all(), kw)   # sin inversiones

    def test_look_is_the_one_of_the_library(self):
        import luts
        path = luts.builtin()[5][1]
        a = np.random.default_rng(1).integers(0, 256, (90, 160, 3), np.uint8)
        want = luts._trilinear(a[..., ::-1].astype(np.float32) / 255, path, 1.0)[..., ::-1] * 255
        self.assertLess(np.abs(P.Look(path)(a, 1.0) - want).mean(), 1.0)

    def test_title_fits_in_every_format(self):
        O.add_clip(self.doc, O.add_media(self.doc, MD.probe(V.photo(self.p("n.png"), color=(0, 0, 0)))))
        O.add_title(self.doc, "Un título bastante largo para que baje de línea", F(1), F(2))
        for f in M.FORMATS:
            O.set_format(self.doc, f)
            w, h = M.size_for(f, 360)
            a = self.painter.frame(self.doc, F(2), w, h).max(-1) > 200
            xs = np.flatnonzero(a.any(0))
            self.assertTrue(len(xs) and xs[0] > 0 and xs[-1] < w - 1, f)
            self.assertFalse((self.painter.frame(self.doc, F(1, 2), w, h) > 200).any())

    def test_missing_file_says_so_and_strict_fails(self):
        mid = O.add_media(self.doc, MD.probe(V.photo(self.p("se_va.jpg"))))
        O.add_clip(self.doc, mid)
        os.remove(self.p("se_va.jpg"))
        self.assertGreater(self.painter.frame(self.doc, F(0), 320, 180).std(), 1)
        st = P.Painter(strict=True)
        with self.assertRaises(M.VideoError):
            st.frame(self.doc, F(0), 320, 180)

    def test_broken_files(self):
        with open(self.p("roto.mp4"), "wb") as f:
            f.write(b"\0" * 5000)
        with open(self.p("nota.txt"), "w") as f:
            f.write("x")
        for n in ("roto.mp4", "nota.txt", "no_esta.mp4"):
            with self.assertRaises(M.VideoError):
                MD.probe(self.p(n))

    def test_hd_colour_matrix(self):
        self.assertEqual((MD.matrix_of(self.vid, 180), MD.matrix_of(self.vid, 1080)), (601, 709))
        self.assertEqual([MD.matrix_of(V.with_colr(self.vid, m), 1080) for m in (6, 1, 9, 2)], [601, 709, 2020, 709])
        # un rojo 208,40,40 escrito en 709 y leído como 601 (medido con un vídeo de verdad): 190,17,37
        got = cv2.transform(np.array([[[37, 17, 190]]], np.uint8), MD._to_rgb_fix(709))[0, 0]
        self.assertLessEqual(np.abs(got.astype(int) - (40, 40, 208)).max(), 6)


class SoundTest(Base):
    def setUp(self):
        super().setUp()
        one = np.full((S.RATE * 4, 2), 8000, np.int16)
        self.mix = S.Mixer(lambda m: one if m["kind"] != "photo" else None)

    def at(self, t):
        return int(self.mix.render(self.doc, S.at(t), 1)[0, 0])

    def test_blocks_are_the_same_as_the_whole(self):
        a = O.add_clip(self.doc, self.fake(dur=F(4)), dur=F(3))
        b = O.add_clip(self.doc, self.fake(dur=F(4)), dur=F(2))
        O.set_transition(self.doc, b["id"], "dissolve", F(1))
        O.set_fades(self.doc, a["id"], F(1), F(1, 2))
        O.add_sound(self.doc, self.fake("audio", F(4), "m"), F(1, 2))
        n = S.at(M.duration(self.doc))
        whole = self.mix.render(self.doc, 0, n)
        cut = np.concatenate([self.mix.render(self.doc, i, min(1920, n - i)) for i in range(0, n, 1920)])
        self.assertTrue(np.array_equal(whole, cut))

    def test_volume_fades_and_mute(self):
        c = O.add_clip(self.doc, self.fake(dur=F(4)))
        self.assertEqual(self.at(F(1)), 8000)
        O.set_volume(self.doc, c["id"], 0.5)
        O.set_fades(self.doc, c["id"], F(2), F(1))
        self.assertAlmostEqual(self.at(F(1)), 2000, delta=2)
        self.assertAlmostEqual(self.at(F(7, 2)), 2000, delta=2)
        M.main_track(self.doc)["mute"] = True
        self.assertEqual((self.at(F(1)), S.needed(self.doc)), (0, []))

    def test_loud_sum_does_not_wrap(self):
        y = S.limit(np.array([[60000.0, -60000.0], [100.0, -100.0]]))
        self.assertTrue(30000 < y[0, 0] <= 32767 and -32768 <= y[0, 1] < -30000)
        self.assertEqual(list(y[1]), [100, -100])

    def test_cache_name_changes_with_the_file(self):
        p = V.tone(self.p("t.wav"), 0.1)
        a = S.cache_path(self.dir, p)
        V.tone(p, 0.2)
        self.assertNotEqual(a, S.cache_path(self.dir, p))


class PureTest(unittest.TestCase):
    def test_engine_does_not_load_qt(self):
        import subprocess
        code = "import sys, video.ops, video.paint, video.sound, video.store, video.export; print('PySide6' in sys.modules)"
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(r.stdout.strip()[-5:], "False", r.stderr)



class Lines(unittest.TestCase):
    def test_lines_alike(self):
        self.assertEqual(P.wrap("Tres días junto al mar", len, 18), ["Tres días", "junto al mar"])
        self.assertEqual(P.wrap("Hola mar", len, 18), ["Hola mar"])
        for room in range(6, 30):
            got = P.wrap("uno dos tres cuatro cinco seis", len, room)
            self.assertEqual(" ".join(got), "uno dos tres cuatro cinco seis")
            self.assertLessEqual(max(map(len, got)), room)


class Talking(unittest.TestCase):
    """La onda y la música que baja cuando se habla."""

    def test_music_goes_down_while_someone_talks(self):
        doc = M.new_project()
        v = O.add_media(doc, {"kind": "video", "path": "v.mp4", "duration": F(9), "fps": 25})
        s = O.add_media(doc, {"kind": "audio", "path": "s.wav", "duration": F(9)})
        O.add_clip(doc, v)
        c = O.add_sound(doc, s, F(0))
        O.set_fades(doc, c["id"], fade_out=F(0))
        mix = S.Mixer(lambda m: np.full((9 * S.RATE, 2), 8000 if m["kind"] == "audio" else 0, np.int16))
        O.split(doc, M.main_track(doc)["clips"][0]["id"], F(3))
        mid = O.split(doc, M.main_track(doc)["clips"][1]["id"], F(6))[0]
        O.set_voice(doc, mid["id"], True)
        n = 9 * S.RATE
        a = mix.render(doc, 0, n)
        at = lambda t: int(a[S.at(M.near(t)), 0])        # noqa: E731
        self.assertEqual([at(1), at(3.01), at(4.5), at(5.99), at(8)], [8000, 2000, 2000, 2000, 8000])
        self.assertTrue(2000 < at(2.8) < 8000)                      # baja en rampa, sin golpe
        parts = np.concatenate([mix.render(doc, i, min(4801, n - i)) for i in range(0, n, 4801)])
        self.assertTrue((parts == a).all())
        O.set_voice(doc, mid["id"], False)
        self.assertTrue((mix.render(doc, 0, n) == 8000).all())
        O.set_voice(doc, mid["id"], True)
        self.assertTrue(M.find(M.normalize(json.loads(json.dumps(M.to_json(doc)))), mid["id"])[2]["voice"])

    def test_wave(self):
        p = os.path.join(tempfile.mkdtemp(), "a.pcm")
        a = np.zeros((S.RATE * 130 + 77, 2), np.int16)
        a[S.RATE * 100:S.RATE * 101, 1] = -16384
        a.tofile(p)
        w = S.peaks(p)
        self.assertEqual(len(w), 130 * S.PEAKS + 1)
        self.assertEqual((w[9999], w[10000], w[10099], w[10100]), (0, .5, .5, 0))


if __name__ == "__main__":
    unittest.main()
