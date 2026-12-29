"""VIDEO, sacar el MP4 de verdad, en su proceso: entero, con sonido a la vez, sin pisar nada y sin dejar restos.
Vídeos dibujados, cortos y pequeños."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from fractions import Fraction as F
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

import free_export as FE
import video.export as X
import video.media as MD
import video.model as M
import video.ops as O
import video.paint as P
import video.sound as S
from tests import video_media as V

try:
    from PySide6 import QtMultimedia  # noqa: F401
    QTMM = True
except ImportError:
    QTMM = False


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pf_video_")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.cfg, self.out = V.folder(self.dir, "cfg"), V.folder(self.dir, "Mis vídeos ñ")
        self.doc = M.new_project("Prueba")

    def p(self, name):
        return os.path.join(self.dir, name)

    def add(self, path, **kw):
        return O.add_clip(self.doc, O.add_media(self.doc, MD.probe(path)), **kw)

    def left(self):
        """Lo que queda en la carpeta y lo provisional."""
        return sorted(os.listdir(self.out)), os.listdir(X.jobs_dir(self.cfg))


@unittest.skipUnless(QTMM, "sin PySide6-Addons (QtMultimedia)")
class ExportTest(Base):
    def test_all_frames_sound_together_and_same_picture(self):
        a = self.add(V.video(self.p("a.mp4"), 60))
        O.trim(self.doc, a["id"], "end", F(-10, 25))
        b = self.add(V.photo(self.p("b.jpg")), dur=F(2))
        O.set_transition(self.doc, b["id"], "dissolve", F(12, 25))
        O.add_title(self.doc, "Hola", F(1), F(1))
        # un pitido que empieza justo en 1 s
        V.tone(self.p("s.wav"), 0.5, 1000, 0.6)
        music = O.add_media(self.doc, dict(MD.probe(self.p("s.wav")), duration=F(1, 2)))
        O.add_sound(self.doc, music, F(1), role="voice")
        seen = []
        e = X.Export(self.doc, os.path.join(self.out, "Boda"), self.cfg, short=360, on_change=lambda e: seen.append(e.progress)).start()
        self.assertEqual(e.wait(120), X.DONE, e.error)
        self.assertEqual(self.left(), (["Boda.mp4"], []))
        n = M.frames(self.doc)
        self.assertEqual(seen, sorted(seen))
        cap, p = cv2.VideoCapture(e.path), P.Painter()
        got = []
        while True:
            ok, im = cap.read()
            if not ok:
                break
            got.append(im)
        cap.release()
        self.assertEqual((len(got), got[0].shape), (n, (360, 640, 3)))
        for k in (0, 7, 20, 37):                                    # en su orden, por el número pintado
            self.assertEqual(V.number(got[k]), k)
        p.close()
        # el pitido, a su hora (a 48 kHz: 3 ms de margen)
        from PySide6.QtCore import QCoreApplication
        app = QCoreApplication.instance() or QCoreApplication([])
        self.assertIsNotNone(app)
        from video import sound_qt as SQ
        y = np.fromfile(SQ.decode(e.path, self.cfg), np.int16).reshape(-1, 2)[:, 0]
        self.assertAlmostEqual(len(y) / S.RATE, n / 25, delta=0.06)
        on = np.flatnonzero(np.abs(y.astype(int)) > 6000)[0] / S.RATE
        self.assertAlmostEqual(on, 1.0, delta=0.003)

    def test_cleaned_and_at_its_final_level(self):
        import sound_core.levels as SL
        from PySide6.QtCore import QCoreApplication
        app = QCoreApplication.instance() or QCoreApplication([])
        self.assertIsNotNone(app)
        from video import sound_qt as SQ
        self.add(V.photo(self.p("b.jpg")), dur=F(5))
        for name, hz, level in (("grave", 40, .3), ("tono", 1000, .05)):
            p = V.tone(self.p(name + ".wav"), 5, hz, level)
            c = O.add_sound(self.doc, O.add_media(self.doc, dict(MD.probe(p), duration=F(5))), F(0), "ambient")
            if name == "grave":
                O.set_clean(self.doc, [c["id"]], rumble=80)
        O.set_final(self.doc, "social")
        e = X.Export(self.doc, os.path.join(self.out, "Nivel"), self.cfg, short=360).start()
        self.assertEqual(e.wait(120), X.DONE, e.error)
        y = np.fromfile(SQ.decode(e.path, self.cfg), np.int16).reshape(-1, 2)
        m = SL.Meter()
        m.feed(y[:S.RATE * 5].astype(np.float32) / 32768)
        self.assertAlmostEqual(m.lufs(), -14, delta=.7)                # ya comprimido
        self.assertLess(m.peak(), -.3)
        f = np.abs(np.fft.rfft(y[S.RATE:2 * S.RATE, 0]))
        self.assertGreater(f[1000], f[40] * 2)                         # sin limpiar, 0,17: el zumbido era seis veces más fuerte; el filtro le quita 24 dB

    def test_never_overwrites(self):
        self.add(V.photo(self.p("b.jpg")), dur=F(1, 5))
        with open(os.path.join(self.out, "Boda.mp4"), "w") as f:
            f.write("de antes")
        e = X.Export(self.doc, os.path.join(self.out, "Boda.mp4"), self.cfg, short=180).start()
        self.assertEqual(e.wait(60), X.DONE, e.error)
        self.assertEqual(os.path.basename(e.path), "Boda (2).mp4")
        with open(os.path.join(self.out, "Boda.mp4")) as f:
            self.assertEqual(f.read(), "de antes")

    def test_cancel_leaves_nothing(self):
        self.add(V.photo(self.p("b.jpg")), dur=F(600))
        e = X.Export(self.doc, os.path.join(self.out, "Largo.mp4"), self.cfg, short=180).start()
        end = time.time() + 60
        while e.progress <= 0 and e.state == X.RUNNING and time.time() < end:
            time.sleep(0.05)
        self.assertGreater(e.progress, 0)
        e.cancel()
        self.assertEqual(e.wait(20), X.CANCELLED)
        self.assertEqual((self.left(), e.path), (([], []), ""))

    def test_broken_file_in_the_middle_fails_clearly(self):
        self.add(V.photo(self.p("b.jpg")), dur=F(1, 5))
        self.add(V.photo(self.p("c.jpg")), dur=F(1, 5))
        with open(self.p("c.jpg"), "wb") as f:
            f.write(b"nada")
        e = X.Export(self.doc, os.path.join(self.out, "x.mp4"), self.cfg, short=180).start()
        self.assertEqual(e.wait(60), X.FAILED)
        self.assertIn("c.jpg", e.error)
        self.assertEqual(self.left(), ([], []))

    def test_dies_with_its_parent(self):
        self.add(V.photo(self.p("b.jpg")), dur=F(3600))
        d = os.path.join(X.jobs_dir(self.cfg), "deadbeef")
        os.makedirs(d)
        part = os.path.join(self.out, "x.deadbeef.part.mp4")
        boss = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(100)"])      # hace de PhootFlow
        self.addCleanup(boss.wait)
        self.addCleanup(boss.kill)
        with open(os.path.join(d, "job.json"), "w", encoding="utf-8") as f:
            json.dump({"pid": boss.pid, "part": part, "cfg": self.cfg, "size": M.size_for("16:9", 180), "vbps": X.VIDEO_BPS,
                       "abps": X.AUDIO_BPS, "doc": M.to_json(self.doc)}, f)
        cmd, cwd = X.command(os.path.join(d, "job.json"))
        p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.kill)
        news, end = Path(d, X.NEWS), time.time() + 60
        while not (news.exists() and "Sacando" in news.read_text(encoding="utf-8")) and time.time() < end:
            time.sleep(0.05)
        self.assertEqual(X.clean_leftovers(self.cfg), 0)            # en marcha: no se toca
        boss.kill()
        boss.wait()
        self.assertEqual(p.wait(20), 3)
        self.assertEqual(X.clean_leftovers(self.cfg), 1)
        self.assertEqual(self.left(), ([], []))

    def test_free_version_comes_out_smaller_and_whole(self):
        self.add(V.photo(self.p("b.jpg")), dur=F(1))
        with mock.patch.object(FE, "policy", lambda env: FE.Policy(env, env == "video", 300)):
            e = X.Export(self.doc, os.path.join(self.out, "a"), self.cfg).start()
            self.assertEqual(e.wait(120), X.DONE, e.error)
        self.assertEqual(e.size, (300, 168))
        self.assertEqual(X.verify(e.path, 25, (300, 168), F(25)), "")

    def test_never_full_size_if_it_cannot_be_reduced(self):
        self.add(V.photo(self.p("b.jpg")), dur=F(1))
        with mock.patch.object(FE, "policy", lambda env: FE.Policy(env, True, 300)), \
                mock.patch.object(X, "allowed", lambda size: size), \
                mock.patch.object(FE, "_limit_video", side_effect=OSError("no")):
            e = X.Export(self.doc, os.path.join(self.out, "a"), self.cfg, short=360).start()
            self.assertEqual(e.wait(120), X.FAILED)
        self.assertIn("versión gratuita", e.error)
        self.assertEqual(self.left(), ([], []))

    def test_silent_video(self):
        from PySide6.QtCore import QCoreApplication
        app = QCoreApplication.instance() or QCoreApplication([])
        self.assertIsNotNone(app)
        from video import sound_qt as SQ
        self.assertEqual(os.path.getsize(SQ.decode(V.video(self.p("mudo.mp4"), 10), self.cfg)), 0)


class GuardTest(Base):
    def test_free_size(self):
        with mock.patch.object(FE, "policy", lambda env: FE.Policy(env, True, 2048)):           # la medida de hoy: cabe el 1080p
            self.assertEqual([X.allowed(s) for s in ((1920, 1080), (1080, 1920))], [(1920, 1080), (1080, 1920)])
        with mock.patch.object(FE, "policy", lambda env: FE.Policy(env, True, 1280)):
            self.assertEqual([X.allowed(s) for s in ((1920, 1080), (1080, 1920))], [(1280, 720), (720, 1280)])

    def child(self, code):
        """Otro proceso en lugar del que saca el vídeo."""
        return mock.patch.object(X, "command", lambda job: ([sys.executable, "-c", code, job], self.dir))

    def go(self):
        self.add(V.photo(self.p("b.jpg")), dur=F(1))
        e = X.Export(self.doc, os.path.join(self.out, "x.mp4"), self.cfg, short=180).start()
        e.wait(60)
        return e

    def test_lost_frames_are_noticed_and_nothing_is_kept(self):
        code = ("import sys,json,cv2,numpy as np;j=json.load(open(sys.argv[1],encoding='utf-8'));"
                "w=cv2.VideoWriter(j['part'],cv2.VideoWriter_fourcc(*'mp4v'),25,tuple(j['size']));"
                "[w.write(np.zeros((j['size'][1],j['size'][0],3),np.uint8)) for _ in range(20)];w.release();"
                "import os;open(os.path.join(os.path.dirname(sys.argv[1]),'estado.jsonl'),'w').write(json.dumps({'done':True})+chr(10))")
        with self.child(code):
            e = self.go()
        self.assertEqual(e.state, X.FAILED)
        self.assertIn("20 imágenes de 25", e.error)
        self.assertEqual(self.left(), ([], []))

    def test_sudden_death(self):
        with self.child("import os,sys,json;open(json.load(open(sys.argv[1],encoding='utf-8'))['part'],'w').close();os.abort()"):
            e = self.go()
        self.assertEqual((e.state, self.left()), (X.FAILED, ([], [])))
        self.assertIn("se ha cerrado sola", e.error)

    def test_the_installed_program_knows_the_order(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(X.__file__)))
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(X.command("j")[0][1:], [X.FLAG, "j"])
        self.assertIn(f'"{X.FLAG}"', Path(root, "arranque.py").read_text(encoding="utf-8"))
        r = subprocess.run([sys.executable, os.path.join(root, "arranque.py"), X.FLAG, self.p("no_esta/job.json")],
                           capture_output=True, text=True, errors="replace", timeout=60)
        self.assertIn("estado.jsonl", r.stderr)                     # ha ido al que saca el vídeo, no a abrir la ventana

    def test_not_started_when_it_cannot_end_well(self):
        e = X.Export(self.doc, os.path.join(self.out, "x.mp4"), self.cfg).start()
        self.assertEqual(e.wait(10), X.FAILED)
        self.assertIn("vacío", e.error)
        self.add(V.photo(self.p("se_va.jpg")))
        os.remove(self.p("se_va.jpg"))
        self.assertEqual(X.check(self.doc), ["No se encuentra «se_va.jpg»."])

    def test_leftovers_of_a_live_export_are_not_touched(self):
        d = V.folder(X.jobs_dir(self.cfg), "aaaaaaaa")
        part = os.path.join(self.out, "x.aaaaaaaa.part.mp4")
        open(part, "w").close()
        with open(os.path.join(d, "job.json"), "w") as f:
            json.dump({"pid": os.getppid(), "part": part}, f)
        self.assertEqual(X.clean_leftovers(self.cfg), 0)
        self.assertTrue(os.path.exists(part))


if __name__ == "__main__":
    unittest.main()
