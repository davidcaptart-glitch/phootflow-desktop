"""El montaje en OTIO: se lee con las reglas del formato y tiene que dar, imagen a imagen, lo mismo que se ve. Archivos dibujados aquí."""
import json
import os
import tempfile
import unittest
import urllib.parse
import urllib.request
from fractions import Fraction as F
from unittest import mock

import tests._qt_env as QE
from tests import video_media as V

APP = QE.app()

import video.export as X  # noqa: E402
import video.interchange as IC  # noqa: E402
import video.media as MD  # noqa: E402
import video.model as M  # noqa: E402
import video.ops as O  # noqa: E402


def n_of(t: dict) -> int:
    assert t["OTIO_SCHEMA"] == "RationalTime.1" and t["value"] == int(t["value"])
    return int(t["value"])


def local(url: str) -> str:
    assert url.startswith("file:///"), url
    return os.path.normcase(urllib.request.url2pathname(urllib.parse.urlsplit(url).path))


def read(track: dict) -> list:
    """Lector mínimo del formato: por imagen, {archivo: imagen suya}; dos a la vez dentro de un paso."""
    kids, out, at = track["children"], [], 0
    size = sum(n_of(k["source_range"]["duration"]) for k in kids if k["OTIO_SCHEMA"] != "Transition.1")
    out = [{} for _ in range(size)]
    for i, k in enumerate(kids):
        if k["OTIO_SCHEMA"] == "Transition.1":
            continue
        n = n_of(k["source_range"]["duration"])
        if k["OTIO_SCHEMA"] == "Clip.2":
            r = k["media_references"][k["active_media_reference_key"]]
            src, whole = n_of(k["source_range"]["start_time"]), n_of(r["available_range"]["duration"])
            before = n_of(kids[i - 1]["in_offset"]) if i and kids[i - 1]["OTIO_SCHEMA"] == "Transition.1" else 0
            after = n_of(kids[i + 1]["out_offset"]) if i + 1 < len(kids) and kids[i + 1]["OTIO_SCHEMA"] == "Transition.1" else 0
            assert src - before >= 0 and (src + n + after <= whole or r["target_url"].endswith(".jpg")), (src, n, before, after, whole)
            for f in range(at - before, at + n + after):
                out[f][(local(r["target_url"]), i)] = src + f - at
        at += n
    return out


def seen(doc: dict, track: dict) -> list:
    """Lo mismo, según el modelo de PhootFlow."""
    out = [{} for _ in range(M.frames(doc))]
    for i, c in enumerate(track["clips"]):
        a = M.frame_at(doc, c["start"])
        for f in range(a, min(len(out), M.frame_at(doc, M.end(c)))):
            out[f][(os.path.normcase(doc["media"][c["media"]]["path"]), i)] = M.frame_at(doc, c["in"]) + f - a
    return out


def flat(frames: list) -> list:
    return [sorted((p, s) for (p, _i), s in x.items()) for x in frames]


class Otio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="cámara 1 # ")                      # tilde, espacio y almohadilla: la dirección tiene que aguantarlo
        j = lambda n: os.path.join(cls.dir, n)
        cls.files = [V.video(j("uno.mp4"), 100), V.photo(j("dos.jpg")), V.video(j("tres.mp4"), 75, color=(20, 160, 60))]
        cls.song, cls.voice = V.tone(j("canción.wav"), 30), V.tone(j("toma.wav"), 3)

    def doc(self, fps="25"):
        d = M.new_project("Un día", fps=fps)
        for p in self.files:
            O.add_clip(d, O.add_media(d, dict(MD.probe(p), sound=p.endswith("mp4"), fps=float(F(fps)))))
        c = M.main_track(d)["clips"]
        O.trim(d, c[0]["id"], "in", F(1, 2))
        O.set_transition(d, c[1]["id"], "dissolve", F(1, 2))
        O.set_transition(d, c[2]["id"], "dissolve", F(7, 25))
        O.add_sound(d, O.add_media(d, dict(MD.probe(self.song), sound=True, duration=F(30))), F(1))
        M.relayout(d)
        return M.normalize(M.to_json(d))

    def test_every_frame_is_the_same(self):
        for fps in ("25", "30000/1001", "24"):
            d = self.doc(fps)
            t = json.loads(json.dumps(IC.build(d)))
            self.assertEqual((t["OTIO_SCHEMA"], t["name"]), ("Timeline.1", "Un día"))
            v, *a = t["tracks"]["children"]
            self.assertEqual([v["kind"], *(x["kind"] for x in a)], ["Video", "Audio", "Audio"])
            self.assertEqual(flat(read(v)), flat(seen(d, M.main_track(d))), fps)
            self.assertEqual(sum(k["OTIO_SCHEMA"] == "Transition.1" for k in v["children"]), 2)
            self.assertAlmostEqual(v["children"][0]["source_range"]["duration"]["rate"], float(F(fps)), 6)
            song = read(a[1])
            self.assertEqual(len(song), M.frames(d))                                           # la música no alarga el vídeo
            self.assertEqual((song[0], list(song[M.frame_at(d, M.tracks(d, "audio")[0]["clips"][0]["start"])].values())), ({}, [0]))

    def test_the_sound_of_the_videos(self):
        d = self.doc()
        one = read(IC.build(d)["tracks"]["children"][1])
        self.assertEqual({p for x in one for p, _i in x}, {os.path.normcase(self.files[0]), os.path.normcase(self.files[2])})      # la foto no suena
        O.set_track(d, M.main_track(d)["id"], mute=True)
        self.assertEqual([t["kind"] for t in IC.build(d)["tracks"]["children"]], ["Video", "Audio"])
        self.assertIn("Las pistas calladas.", IC.lost(d))

    def test_two_sounds_at_once_go_apart(self):
        d = self.doc()
        t = M.tracks(d, "audio")[0]
        t["clips"].append(dict(t["clips"][0], id="otro", start=F(2)))
        t["clips"][0]["dur"] = F(3)
        self.assertEqual(sum(x["kind"] == "Audio" for x in IC.build(d)["tracks"]["children"]), 3)

    def test_what_does_not_go_is_said(self):
        d = self.doc()
        O.set_fades(d, M.tracks(d, "audio")[0]["clips"][0]["id"], fade_in=F(0), fade_out=F(0))      # la música entra ya con su bajada
        self.assertEqual(IC.lost(d), [])
        c = M.main_track(d)["clips"]
        O.add_title(d, "Hola\nmundo", F(1))
        O.set_color(d, [c[0]["id"]], light=20)
        O.set_volume(d, c[0]["id"], .5)
        O.set_fades(d, c[0]["id"], fade_in=F(1))
        O.set_transition(d, c[2]["id"], "black", F(1, 2))
        said = " ".join(IC.lost(d))
        for word in ("textos", "color", "volumen", "suaves", "negro"):
            self.assertIn(word, said)
        (mark,) = IC.build(d)["tracks"]["markers"]
        self.assertEqual((mark["name"], mark["comment"], n_of(mark["marked_range"]["start_time"])), ("Hola mundo", "Hola\nmundo", 25))

    def with_voice(self):
        d = self.doc()
        O.add_sound(d, O.add_media(d, dict(MD.probe(self.voice), sound=True, duration=F(3), own="toma.wav", name="Voz: 1")), F(0), "voice")
        return d

    def test_saved_with_its_own_sound_and_never_over(self):
        d, out = self.with_voice(), tempfile.mkdtemp()
        for name in ("Boda", "Boda (2)"):
            e = IC.Export(d, os.path.join(out, "Boda")).start()
            self.assertEqual((e.wait(30), e.error), (X.DONE, ""))
            self.assertEqual(os.path.basename(e.path), name + ".otio")
            urls = [local(r["target_url"]) for t in json.load(open(e.path, encoding="utf-8"))["tracks"]["children"] for k in t["children"] if k["OTIO_SCHEMA"] == "Clip.2"
                    for r in k["media_references"].values()]
            self.assertTrue(all(os.path.isfile(u) for u in urls), urls)
            self.assertEqual(len([u for u in urls if os.path.normcase(os.path.join(out, name + IC.SIDE)) in u]), 1)
            self.assertIn(os.path.normcase(self.files[0]), urls)                              # lo de la persona, en su sitio
        self.assertEqual(len(os.listdir(out)), 4)

    def test_cancel_and_error_leave_nothing(self):
        d, out = self.with_voice(), tempfile.mkdtemp()
        e = IC.Export(d, os.path.join(out, "a.otio"))
        e.cancel()
        e.start()
        self.assertEqual((e.wait(30), os.listdir(out)), (X.CANCELLED, []))
        with mock.patch.object(IC, "build", side_effect=OSError(28, "No queda espacio")):
            e = IC.Export(d, os.path.join(out, "a.otio")).start()
            self.assertEqual((e.wait(30), os.listdir(out)), (X.FAILED, []))
        self.assertIn("No queda espacio", e.error)
        next(m for m in d["media"].values() if m.get("own"))["path"] = os.path.join(out, "no.wav")
        e = IC.Export(d, os.path.join(out, "a.otio")).start()
        self.assertEqual((e.wait(30), os.listdir(out)), (X.FAILED, []))
        self.assertIn("«no.wav»", e.error)

    def test_from_the_window(self):
        import video.view as VV
        v = VV.VideoView(tempfile.mkdtemp(), self.doc())
        self.addCleanup(v.close)
        v.show()
        out = os.path.join(tempfile.mkdtemp(), "x.otio")
        with mock.patch.object(VV.QMessageBox, "information", return_value=VV.QMessageBox.Cancel), mock.patch.object(VV.QFileDialog, "getSaveFileName") as ask:
            v.export_edit()
            self.assertFalse(ask.called)
        with mock.patch.object(VV.QMessageBox, "information", return_value=VV.QMessageBox.Ok), mock.patch.object(VV.QFileDialog, "getSaveFileName", return_value=(out, "")):
            v.export_edit()
        from PySide6.QtTest import QTest
        for _ in range(200):
            if v.job is None:
                break
            QTest.qWait(20)
        self.assertTrue(os.path.isfile(out))
        self.assertIn("Guardado: x.otio", v.l_notice.text())


if __name__ == "__main__":
    unittest.main()
