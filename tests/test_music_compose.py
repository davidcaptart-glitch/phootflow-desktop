"""El motor de Compose: acordes, bucles, instrumentos, sala, tocar en directo y un archivo de sonido de verdad. Sin sonar y sin red."""
import gc
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import threading
import time
import unittest
import wave
from collections import deque

import numpy as np

import music.export as E
import music.harmony as H
import music.live_child as LC
import music.loops as LP
import music.mix as X
import music.model as M
import music.ops as O
import music.sounds as SO
import music.synth as Y
import sound_core.files as SF
from sound_core import RATE

B = M.BEAT


class Acordes(unittest.TestCase):
    def test_nombres(self):
        for text, want in (("La m", "La m"), ("lam", "La m"), ("Am7", "La m7"), ("Do", "Do"), ("dom", "Do m"), ("Sib", "Sib"), ("F#", "Fa#"), ("Sol sus4", "Sol sus4"),
                           ("Cmaj7", "Do maj7"), ("DoM7", "Do maj7"), ("Si dis", "Si dis"), ("Bdim", "Si dis"), ("Re7", "Re7"), ("Mi b", "Mib")):
            self.assertEqual(H.name_of(H.parse(text)), want, text)
        for k in H.KINDS:
            for r in range(12):
                c = H.Chord(r, k)
                self.assertEqual(H.parse(H.name_of(c)), c)
        for bad in ("", "Ho", "La x", "7", None):
            self.assertIsNone(H.parse(bad), bad)
        self.assertEqual((H.note_name(69), H.note_name(60), H.note_name(70, True)), ("La4", "Do4", "Sib4"))

    def test_tonos(self):
        self.assertEqual([H.name_of(c) for c in H.chords_in(H.key_of("La m"))], ["La m", "Si dis", "Do", "Re m", "Mi m", "Fa", "Sol"])
        self.assertEqual([H.name_of(c) for c in H.chords_in(H.key_of("Fa"))][3], "Sib")
        self.assertEqual([H.name_of(c) for c in H.progression(H.key_of("La m"), (1, 7, 6, -5))], ["La m", "Sol", "Fa", "Mi"])
        self.assertIsNone(H.key_of("Do7"))
        self.assertEqual(H.fit(61, H.key_of("Do")), 60)
        for key, ps in H.PROGRESSIONS.items():
            for _n, degrees in ps:
                self.assertEqual(len(H.progression(H.key_of("La m" if key == "minor" else "Do"), degrees)), 4)

    def test_posturas_y_reconocer(self):
        for k, t in H.KINDS.items():
            for r in range(12):
                v = H.voicing(H.Chord(r, k))
                self.assertEqual({p % 12 for p in v}, {(r + x) % 12 for x in t})
                self.assertTrue(48 <= min(v) and max(v) <= 84, (r, k, v))
        a = H.voicing(H.parse("Do"))
        b = H.voicing(H.parse("La m"), a)
        self.assertEqual(len(set(a) & set(b)), 2)                       # comparten Do y Mi: la mano casi no se mueve
        self.assertEqual(H.name_of(H.guess([57, 60, 64])), "La m")
        self.assertEqual(H.name_of(H.guess([55, 59, 62, 65])), "Sol7")
        self.assertIsNone(H.guess([60, 64]))

    def test_ponerlos_en_la_cancion(self):
        ed = O.Editor(M.new_project())
        ed.do("Acordes", O.put_progression, 0, ["Am", "Fa", "Do", "Sol"])
        ed.do("Acorde", O.set_chord, 3 * B, 2 * B, "Mi7")
        self.assertEqual([(c["name"], c["start"] // B, c["len"] // B) for c in ed.doc["chords"]],
                         [("La m", 0, 3), ("Mi7", 3, 2), ("Fa", 5, 3), ("Do", 8, 4), ("Sol", 12, 4)])
        with self.assertRaises(M.MusicError):
            ed.do("mal", O.set_chord, 0, B, "Xx")
        ed.do("Parte", O.set_section, 0, 16 * B, "Verso")
        ed.do("Parte", O.set_section, 8 * B, 8 * B, "Estribillo")
        self.assertEqual([(s["name"], s["len"] // B) for s in ed.doc["sections"]], [("Verso", 8), ("Estribillo", 8)])
        self.assertEqual(M.normalize(ed.doc)["chords"], ed.doc["chords"])


class Bucles(unittest.TestCase):
    def setUp(self):
        self.ed = O.Editor(M.new_project())
        self.t = {k: self.ed.do("Pista", O.add_track, instrument=k)["id"] for k in ("drums", "bass", "piano")}

    def test_repetir_desenrollar_y_partir_suenan_igual(self):
        ed = self.ed
        p = ed.do("Bucle", O.add_loop, self.t["drums"], 0, 10 * B, "rock")["id"]
        self.assertEqual(ed.doc["tracks"][0]["parts"][0]["loop"], 4 * B)
        want = X.Mixer(ed.doc).mix(0, 6 * RATE)
        self.assertGreater(np.abs(want[4 * RATE:5 * RATE - 100]).max(), 0.1)      # sigue sonando en la tercera vuelta, a medias
        for step in (4 * B, 5 * B):
            other = O.Editor(ed.doc)
            other.do("Partir", O.split_part, p, step)
            np.testing.assert_allclose(X.Mixer(other.doc).mix(0, 6 * RATE), want, atol=1e-6)
            ids = [n["id"] for q in other.doc["tracks"][0]["parts"] for n in q["notes"]]
            self.assertEqual(len(ids), len(set(ids)))
        ed.do("Soltar", O.unroll, p)
        np.testing.assert_allclose(X.Mixer(ed.doc).mix(0, 6 * RATE), want, atol=1e-6)

    def test_siguen_los_acordes(self):
        ed = self.ed
        with self.assertRaises(M.MusicError):
            ed.do("Sin acordes", O.add_loop, self.t["bass"], 0, 8 * B, "bass_root")
        ed.do("Acordes", O.put_progression, 0, ["La m", "Fa7"])
        for lid, (_n, kind, _s) in LP.TUNES.items():
            notes = LP.write(ed.doc, lid, 0, 8 * B)
            for n in notes:
                c = H.parse("La m" if n["at"] < 4 * B else "Fa7")
                self.assertIn((n["pitch"] - c.root) % 12, c.tones, lid)
                self.assertLessEqual(n["at"] + n["len"], 4 * B if n["at"] < 4 * B else 8 * B)
        for tid, lid in (("drums", "pad"), ("piano", "rock"), ("piano", "nada")):
            with self.assertRaises(M.MusicError):
                ed.do("mal", O.add_loop, self.t[tid], 0, 4 * B, lid)

    def test_todos_los_ritmos_en_cualquier_compas(self):
        for beats, unit in ((4, 4), (3, 4), (6, 8), (5, 4), (7, 8)):
            d = M.new_project()
            O.set_song(d, beats=beats, unit=unit)
            for lid in LP.DRUMS:
                got = LP.drums(d, lid)
                self.assertTrue(got and all(0 <= n["at"] < M.bar(d) for n in got))
                self.assertTrue(all(len(line) == 16 and p in Y.KIT for p, line in LP.DRUMS[lid][1].items()))

    def test_los_propios(self):
        with tempfile.TemporaryDirectory() as cfg:
            self.assertEqual(LP.own(cfg), [])
            d = LP.save(cfg, "Mi ritmo", "piano", 2 * B, [dict(at=0, len=B, pitch=60, vel=90), dict(at=3 * B, len=B, pitch=60, vel=90)])
            with open(os.path.join(cfg, "music", "bucles", "roto.json"), "w") as f:
                f.write("{")
            self.assertEqual([(x["name"], len(x["notes"])) for x in LP.own(cfg)], [("Mi ritmo", 1)])
            p = self.ed.do("Bucle", O.add_loop, self.t["piano"], 0, 8 * B, d["id"], cfg)
            self.assertEqual((p["loop"], len(p["notes"])), (2 * B, 1))
            LP.discard(cfg, d["id"])
            self.assertEqual(LP.own(cfg), [])
            self.assertTrue(os.path.exists(os.path.join(cfg, "music", "bucles", "papelera", d["id"] + ".json")))


class Sala(unittest.TestCase):
    def song(self, room):
        d = M.new_project()
        t = O.add_track(d, instrument="drums", room=room)
        O.add_part(d, t["id"], 0, 4 * B, [dict(at=0, len=1, pitch=38, vel=110)])
        return d

    def test_suena_despues_y_a_trozos_igual(self):
        dry, m = X.Mixer(self.song(0)), X.Mixer(self.song(0.5))
        x, y = dry.mix(0, 2 * RATE), m.mix(0, 2 * RATE)
        self.assertEqual(np.abs(x[RATE // 2:RATE]).max(), 0)
        late = [np.sqrt((y[a:a + 4800] ** 2).mean()) for a in (RATE // 2, RATE, RATE * 3 // 2)]
        self.assertTrue(late[0] > 1e-4 and late[0] > 2 * late[1] > 4 * late[2], late)
        self.assertEqual(m.total() - dry.total(), int(X.ROOM_S * RATE))
        self.assertLess(np.abs(m.mix(m.total(), 2000)).max(), 1e-4)
        z = X.Mixer(self.song(0.5))
        got = np.concatenate([z.mix(a, min(777, 2 * RATE - a)) for a in range(0, 2 * RATE, 777)])
        np.testing.assert_allclose(got, y, atol=1e-6)
        np.testing.assert_allclose(X.Mixer(self.song(0.5)).mix(30000, 5000), y[30000:35000], atol=1e-6)      # empezar por en medio trae su cola

    def test_es_la_convolucion_de_verdad(self):
        d = self.song(1.0)
        h = np.fft.irfft(X._room(), axis=1)[:, :X.BLOCK].reshape(-1, 2)
        x, y = X.Mixer(self.song(0)).mix(0, RATE), X.Mixer(d).mix(0, RATE)
        size = len(x) + len(h)
        want = x + np.fft.irfft(np.fft.rfft(x, size, axis=0) * np.fft.rfft(h, size, axis=0), size, axis=0)[:len(x)]
        np.testing.assert_allclose(y, want, atol=1e-4)

    def test_medidores(self):
        m = X.Mixer(self.song(0.5))
        self.assertEqual(m.levels(0), {})
        m.mix(0, 9000)
        self.assertGreater(max(m.levels(100)[m.doc["tracks"][0]["id"]]), 0.2)


class Fake:
    def __init__(self):
        self.size, self.got, self.sent, self.t = 1920, [], 0, time.perf_counter()

    def free(self):
        return self.size - max(0, self.sent - int((time.perf_counter() - self.t) * RATE))

    def write(self, x):
        self.got.append(x.copy())
        self.sent += len(x)
        return len(x)


class Directo(unittest.TestCase):
    def test_manos(self):
        h = LC.Hands()
        self.assertFalse(h.on(1, 100) and not Y.ready("piano", 1))
        h.key = "organ"
        Y.tone("organ", 60)
        self.assertTrue(h.on(60, 100))
        a = h.read(4800)
        self.assertGreater(np.abs(a[1000:]).max(), 0.02)
        self.assertGreater(np.abs(np.concatenate([h.read(240) for _ in range(400)])[-240:]).max(), 0.02)      # se mantiene
        h.off(60)
        h.read(4800)
        self.assertEqual((np.abs(h.read(240)).max(), h.voices), (0, []))

    def test_ordenes(self):
        sp, orders, over, said = Fake(), deque(), threading.Event(), []
        was, LC.say = LC.say, lambda **kw: said.append(kw)
        self.addCleanup(setattr, LC, "say", was)
        cook = LC.Cook()
        cook.start()
        th = threading.Thread(target=LC.loop, args=(sp, orders, over, cook))
        th.start()
        now = time.perf_counter
        orders.append(({"instrument": "marimba"}, now()))
        orders.append(({"on": 72, "vel": 110}, now()))                  # aún sin calcular: suena en cuanto está
        t = now()
        while not any("heard" in s for s in said) and now() - t < 5:
            time.sleep(0.01)
        orders.append(({"off": 72}, now()))
        time.sleep(0.1)
        over.set()
        th.join()
        self.assertEqual([s["heard"] for s in said if "heard" in s], [72])
        self.assertGreater(np.abs(np.concatenate(sp.got)).max(), 500)

    def test_atascado_no_para_la_ventana(self):
        """Windows deja a veces el sonido esperando para siempre: las teclas no esperan, se prueba otra vez y, si no, se dice."""
        import sys

        from PySide6.QtCore import QCoreApplication

        import music.live as LV
        app = QCoreApplication.instance() or QCoreApplication([])
        for name in ("command", "PATIENCE"):
            self.addCleanup(setattr, LV, name, getattr(LV, name))
        stuck = "import time; time.sleep(60)"
        fine = """import json, sys
print('{"open": 1}', flush=True)
for l in sys.stdin:
    d = json.loads(l)
    if "instrument" in d: print(json.dumps({"ready": d["instrument"]}), flush=True)"""

        def run(codes, until):
            made, bad, ready = [], [], []
            LV.command = lambda: made.append(1) or [sys.executable, "-c", codes[len(made) - 1]]
            v = LV.Live()
            self.addCleanup(v.stop)
            v.failed.connect(bad.append)
            v.ready.connect(ready.append)
            self.assertTrue(v.start("organ"))
            t = time.perf_counter()                                     # lo que tarde Windows en abrir el proceso no cuenta
            for _ in range(3000):                                       # mucho más de lo que cabe sin que nadie lea
                v.on(60)
                v.off(60)
            self.assertLess(time.perf_counter() - t, 2)
            while not until(bad, ready) and time.perf_counter() - t < 20:
                app.processEvents()
                time.sleep(0.005)
            return v, made, bad, ready
        LV.PATIENCE = 0.4
        v, made, bad, _r = run([stuck, stuck], lambda bad, _ready: bad)
        self.assertEqual((len(made), len(bad), v.proc), (2, 1, None))
        self.assertIn("no responde", bad[0])
        LV.PATIENCE = 4
        v, made, bad, ready = run([stuck, fine], lambda _bad, ready: ready)
        self.assertEqual((len(made), bad, ready), (2, [], ["organ"]))    # a la segunda, con su instrumento

    def test_lo_tocado_son_notas(self):
        from music.live import Live
        v = Live()
        v.on(60, 90, 1000)
        v.on(64, 80, RATE // 2 + 700)
        v.off(60, RATE // 2 - 300)
        d = M.new_project(bpm=120)
        got = O.played(d, v.take(RATE), B // 4)
        self.assertEqual(got, [dict(at=0, len=B, pitch=60, vel=90), dict(at=B, len=B, pitch=64, vel=80)])
        self.assertEqual(v.take(0), [])


class SonidoReal(unittest.TestCase):
    def tocar(self, app, cfg, d):
        import music.player as P
        from sound_core.read_qt import ready
        sp = Fake()
        sp.quiet = lambda: None
        ready()
        p = P.Player(pcm=X.files(cfg), speaker=lambda: sp)
        bad = []
        p.failed.connect(bad.append)
        try:
            p.play(d, RATE)
            t = time.perf_counter()
            while sum(map(len, sp.got)) < RATE * 3 // 2 and time.perf_counter() - t < 15:
                app.processEvents()
                time.sleep(0.005)
        finally:
            p.finish()
        self.assertEqual(bad, [])
        self.assertGreater(np.abs(np.concatenate(sp.got)).max(), 3000)
        p.pcm = p.mixer = None
        gc.collect()

    def test_un_wav_de_otra_medida_entra_y_sale(self):
        """Un WAV de 44,1 kHz y un canal, creado aquí: se lee con el lector del programa, se coloca y se exporta."""
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as cfg:
            src, out = os.path.join(cfg, "guitarra ñ.wav"), os.path.join(cfg, "canción.wav")
            t = np.arange(2 * 44100) / 44100
            tune = np.sin(2 * np.pi * 440 * t) * np.exp(-((t - 1) / 0.25) ** 2) * 0.5
            with wave.open(src, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(44100)
                w.writeframes((tune * 32767).astype("<i2").tobytes())
            before = open_bytes(src)
            rec = SO.take_in(cfg, src)
            self.assertAlmostEqual(rec["duration"], 2 * RATE, delta=RATE // 50)
            d = M.new_project(bpm=120)
            O.add_audio(d, O.add_track(d, "audio")["id"], 2 * B, rec)
            pcm = X.files(cfg)
            E.wav(d, out, pcm, 16)
            cache = SF.cache_path(cfg, src)
            del pcm
            gc.collect()
            os.remove(cache)                                    # Video la ha recortado
            stop = []
            with self.assertRaises(E.Cancelled):                # leer de nuevo también se puede dejar
                E.wav(d, out, X.files(cfg), 16, None, lambda: stop.append(1) or True)
            self.assertFalse(os.path.exists(cache))
            pcm = X.files(cfg)
            E.wav(d, out, pcm, 16)                              # se vuelve a leer sola
            del pcm
            gc.collect()
            os.remove(cache)
            self.tocar(app, cfg, d)                             # y al tocar, igual
            self.assertTrue(os.path.exists(cache))
            gc.collect()                                        # suelta la caché, para poder borrarla
            with wave.open(out) as w:
                x = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2) / 32768
            # el lector de Qt reparte un solo canal entre los dos lados con 3 dB menos en cada uno (también en Video)
            self.assertAlmostEqual(np.abs(x).max(), 0.5 * X.HEADROOM / 2 ** 0.5, delta=0.01)
            k = np.arange(len(x))
            self.assertAlmostEqual((k * x[:, 0] ** 2).sum() / (x[:, 0] ** 2).sum() / RATE, 2.0, delta=0.01)      # el centro, a 1 + 1 s
            f = np.abs(np.fft.rfft(x[:, 0]))
            self.assertAlmostEqual(np.argmax(f) * RATE / len(x), 440, delta=1)
            self.assertEqual(open_bytes(src), before)
            bad = os.path.join(cfg, "roto.mp3")
            with open(bad, "wb") as g:
                g.write(b"esto no es un sonido" * 50)
            with self.assertRaises(M.MusicError):
                SO.take_in(cfg, bad)
            with self.assertRaises(M.MusicError):
                SO.take_in(cfg, os.path.join(cfg, "no está.wav"))
        del app


def open_bytes(p):
    with open(p, "rb") as f:
        return f.read()


if __name__ == "__main__":
    unittest.main()
