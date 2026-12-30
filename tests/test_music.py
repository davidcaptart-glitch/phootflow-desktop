"""El motor de MUSIC: la canción, deshacer, guardar, la mezcla, el WAV y tocar (con un altavoz simulado). Sin sonar y sin red."""
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import threading
import time
import unittest
import wave
from unittest import mock

import numpy as np

import music
import music.export as E
import music.mix as X
import music.model as M
import music.ops as O
import music.player as P
import music.synth as Y
from music.store import STORE
from sound_core import RATE

B = M.BEAT


def song(bpm=120.0):
    """Dos compases: batería, bajo, piano y sinte."""
    ed = O.Editor(M.new_project("Prueba", bpm))
    parts = {"drums": [(i * B, 1, 36 if i % 2 == 0 else 38) for i in range(8)], "bass": [(i * B * 2, B, 36 + i) for i in range(4)],
             "piano": [(0, 4 * B, p) for p in (57, 60, 64)], "synth": [(4 * B, 3 * B, 69)]}
    for k, notes in parts.items():
        t = ed.do("Añadir pista", O.add_track, instrument=k, name=k)
        ed.do("Añadir trozo", O.add_part, t["id"], 0, 8 * B, [dict(at=a, len=n, pitch=p, vel=100) for a, n, p in notes])
    return ed


class Cancion(unittest.TestCase):
    def test_apagado_de_fabrica(self):
        with mock.patch.dict(os.environ):
            os.environ.pop(music.ENV_VAR, None)
            self.assertFalse(music.wanted())
            os.environ[music.ENV_VAR] = "1"
            self.assertTrue(music.wanted())

    def test_tiempos_exactos(self):
        d = M.new_project(bpm=120)
        self.assertEqual(M.at(d, B), RATE // 2)
        d["bpm"] = 93.57
        for k in (1, 777, 960 * 4 * 400):
            self.assertAlmostEqual(M.at(d, k), k * 60 * RATE / 93.57 / B, delta=0.51)
            self.assertLessEqual(abs(M.step_at(d, M.at(d, k)) - k), 1)
        self.assertEqual(M.snap(250, 240), 240)
        self.assertEqual(M.snap(250.4, 0), 250)
        d.update(beats=6, unit=8)
        self.assertEqual(M.bar(d), 3 * B)

    def test_deshacer_y_fallos_sin_cambios(self):
        ed = song()
        before = M.clone(ed.doc)
        pid, tid = ed.doc["tracks"][2]["parts"][0]["id"], ed.doc["tracks"][2]["id"]
        for fn, args in ((O.add_part, (tid, 4 * B, B)), (O.move_part, (pid, -1)), (O.move_notes, (pid, [n["id"] for n in ed.doc["tracks"][2]["parts"][0]["notes"]], 0, 70)),
                         (O.add_notes, (pid, [{"at": 0, "len": 0, "pitch": 60}])), (O.split_part, (pid, 8 * B)), (O.set_track, ("no", ))):
            with self.assertRaises(M.MusicError):
                ed.do("mal", fn, *args)
            self.assertEqual(ed.doc, before)
        ed.do("Pulsos", O.set_song, bpm=90)
        self.assertEqual(ed.doc["bpm"], 90)
        ed.undo()
        self.assertEqual(ed.doc, before)
        ed.redo()
        self.assertEqual(ed.doc["bpm"], 90)

    def test_partir_una_nota_larga(self):
        ed = song()
        p = ed.doc["tracks"][2]["parts"][0]
        q = ed.do("Partir", O.split_part, p["id"], B)
        a, b = ed.doc["tracks"][2]["parts"]
        self.assertEqual((a["len"], b["start"], b["len"], q["id"]), (B, B, 7 * B, b["id"]))
        self.assertEqual({n["len"] for n in a["notes"]}, {B})
        self.assertEqual({(n["at"], n["len"]) for n in b["notes"]}, {(0, 3 * B)})

    def test_acortar_no_pierde_notas(self):
        ed = song()
        p = ed.doc["tracks"][0]["parts"][0]
        ed.do("Acortar", O.set_length, p["id"], 2 * B)
        self.assertEqual(len(ed.doc["tracks"][0]["parts"][0]["notes"]), 8)
        self.assertEqual(len(X.Mixer(ed.doc).on[0][1].start), 2)

    def test_guardar_abrir_y_lo_desconocido(self):
        ed = song()
        ed.doc["futuro"] = {"a": 1}
        ed.doc["tracks"][0]["raro"] = 7
        with tempfile.TemporaryDirectory() as cfg:
            STORE.save(cfg, ed.doc)
            self.assertEqual(STORE.load(cfg, ed.doc["id"]), ed.doc)
            self.assertEqual(STORE.list_projects(cfg)[0]["tracks"], 4)
        bad = M.clone(ed.doc)
        bad["tracks"].append({"kind": "holograma"})
        bad["tracks"][0]["parts"][0]["notes"].append({"at": "x"})
        got = M.normalize(bad)
        self.assertEqual(len(got["tracks"]), 4)
        self.assertEqual(len(got["set_aside"]), 2)
        with self.assertRaises(M.MusicError):
            M.normalize({"version": M.VERSION + 1})


class Mezcla(unittest.TestCase):
    def test_a_trozos_da_lo_mismo(self):
        d = song(97.3).doc
        one, n = X.Mixer(d).read(0, 5 * RATE), 5 * RATE
        many, a, sizes, i = X.Mixer(d), 0, (480, 2400, 97, 9601), 0
        got = []
        while a < n:
            k = min(sizes[i % 4], n - a)
            got.append(many.read(a, k))
            a, i = a + k, i + 1
        self.assertLess(np.abs(np.concatenate(got) - one).max(), 1e-4)
        self.assertGreater(np.abs(one).max(), 0.05)

    def test_cada_nota_en_su_muestra(self):
        d = song(93.57).doc
        x = X.Mixer(dict(d, tracks=d["tracks"][:1])).mix(0, 4 * RATE)
        for i in range(1, 5):
            s = M.at(d, i * B)
            self.assertGreater(np.abs(x[s:s + 200]).max(), 4 * np.abs(x[s - 200:s]).max())

    def test_mudo_solo_volumen_y_lados(self):
        ed = song()
        ids = [t["id"] for t in ed.doc["tracks"]]
        ed.do("Mudo", O.set_track, ids[0], mute=True)
        self.assertEqual({t["id"] for t in X.heard(ed.doc)}, set(ids[1:]))
        ed.do("Solo", O.set_track, ids[2], solo=True, pan=-1, volume=0.5)
        self.assertEqual([t["id"] for t in X.heard(ed.doc)], [ids[2]])
        x = X.Mixer(ed.doc).mix(0, RATE)
        self.assertEqual(np.abs(x[:, 1]).max(), 0)
        ed.do("Volumen", O.set_track, ids[2], volume=1.0)
        np.testing.assert_allclose(X.Mixer(ed.doc).mix(0, RATE), x * 2, atol=1e-6)

    def test_nunca_se_pasa(self):
        ed = song()
        for t in ed.doc["tracks"]:
            ed.do("Volumen", O.set_track, t["id"], volume=2.0)
        m = X.Mixer(ed.doc)
        self.assertGreater(np.abs(m.mix(0, 4 * RATE)).max(), 1)
        self.assertLess(np.abs(m.read(0, 4 * RATE)).max(), 0.9)

    def test_instrumentos(self):
        for k, ins in Y.INSTRUMENTS.items():
            for p in (0, 24, 36, 60, 96, 127):
                x = ins.make(p)
                self.assertTrue(np.isfinite(x).all() and x.shape[1] == 2 and x.dtype == np.float32, (k, p))
                self.assertLessEqual(np.abs(x).max(), 1.0, (k, p))
                self.assertGreater(np.abs(x).max(), 0.005, (k, p))
                if ins.way != "loop":
                    self.assertLess(np.abs(x[-1]).max(), 1e-3, (k, p))
                    self.assertLessEqual(len(x), ins.life(p) * RATE + 1, (k, p))

    def test_el_sinte_casa_y_afina(self):
        x = Y.tone("synth", 69)[:, 0]
        step = np.abs(np.diff(x)).max()
        self.assertLessEqual(abs(x[0] - x[-1]), step)
        for k in ("piano", "synth"):
            y = Y.tone(k, 69)[:RATE, 0]
            f = np.abs(np.fft.rfft(y * np.hanning(len(y)), RATE * 4))
            self.assertAlmostEqual(np.argmax(f[1700:1820]) / 4 + 425, 440, delta=1.6)

    def test_metronomo(self):
        d = M.new_project(bpm=120)
        x = X.clicks(d, 0, 3 * RATE)
        for i in range(6):
            self.assertGreater(np.abs(x[i * RATE // 2:i * RATE // 2 + 400]).max(), 0.1)
        np.testing.assert_array_equal(np.concatenate([X.clicks(d, 0, 24100), X.clicks(d, 24100, 9000)]), x[:33100])


class Wav(unittest.TestCase):
    def test_wav_y_sonido_de_un_archivo(self):
        ed = O.Editor(M.new_project(bpm=120))
        t = ed.do("Pista", O.add_track, "audio")
        pcm = np.full((RATE, 2), 8000, np.int16)
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "voz.wav"), os.path.join(d, "salida.wav")
            open(src, "wb").close()
            p = ed.do("Sonido", O.add_audio, t["id"], B, O.record_of(src, 1.0))
            ed.do("Partir", O.split_part, p["id"], 2 * B)
            self.assertEqual([q["dur"] for q in ed.doc["tracks"][0]["parts"]], [RATE // 2] * 2)
            for bits in (16, 24):
                r = E.wav(ed.doc, out, lambda m: pcm, bits)
                with wave.open(out) as w:
                    self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth() * 8, w.getnframes()), (RATE, 2, bits, 2 * RATE))
                    b = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, 2, bits // 8)
                y = (b[:, 0, -1].view(np.int8).astype(int) * 256 + b[:, 0, -2]) / 32768
                aim = 8000 / 32768 * X.HEADROOM
                self.assertAlmostEqual(y[RATE], aim, delta=0.001)
                self.assertAlmostEqual(r["peak"], aim, delta=0.002)
                self.assertEqual(np.abs(y[:RATE // 2 - 5]).max(), 0)
                self.assertEqual(y[RATE * 3 // 2 + 5], 0)
            with open(out, "rb") as f:
                before = f.read()
            with self.assertRaises(M.MusicError):
                E.wav(ed.doc, out)                              # falta el sonido
            with self.assertRaises(E.Cancelled):
                E.wav(ed.doc, out, lambda m: pcm, cancelled=lambda: True)
            with open(out, "rb") as f:
                self.assertEqual(f.read(), before)
            self.assertEqual(sorted(os.listdir(d)), ["salida.wav", "voz.wav"])
        with self.assertRaises(M.MusicError):
            E.wav(M.new_project(), "nada.wav")

    def test_pasa_por_la_version_gratuita(self):
        """Entera y antes de ocupar su sitio: si la gratuita dice que no, no sale nada y no se pisa lo que había."""
        import free_export as FE
        seen = []

        def gate(env, paths, quiet=False, tail=0):
            seen.append(env)
            with wave.open(paths[0]) as w:
                self.assertEqual(w.getnframes(), X.Mixer(d).total())
            raise FE.LimitError(paths, "no")
        d = song(300).doc
        with tempfile.TemporaryDirectory() as t, mock.patch.object(FE, "finish", gate):
            out = os.path.join(t, "a.wav")
            with open(out, "wb") as f:
                f.write(b"antes")
            with self.assertRaises(FE.LimitError):
                E.wav(d, out)
            with open(out, "rb") as f:
                self.assertEqual(f.read(), b"antes")
            self.assertEqual((seen, os.listdir(t)), (["music"], ["a.wav"]))


class Fake:
    """Un altavoz que toca a su hora y se queda con lo que le llega."""
    all: list = []
    broken = False

    def __init__(self):
        if self.broken:
            raise M.MusicError("No hay altavoz.")
        self.size, self.got, self.sent, self.t, self.quieted = RATE * 4 // 10, [], 0, None, False
        Fake.all.append(self)

    def free(self):
        played = 0 if self.t is None else int((time.perf_counter() - self.t) * RATE)
        return self.size - max(0, self.sent - played)

    def write(self, x):
        self.t = self.t or time.perf_counter()
        self.got.append(x.copy())
        self.sent += len(x)
        return len(x)

    def wait(self, _gone):
        return True

    def quiet(self):
        self.quieted = True


class Tocar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        Fake.all, Fake.broken = [], False
        self.p = P.Player(speaker=Fake)
        self.said, self.bad = [], []
        self.p.playing.connect(self.said.append)
        self.p.failed.connect(self.bad.append)
        self.addCleanup(self.p.finish)

    def until(self, ok, secs=8.0):
        t = time.perf_counter()
        while not ok() and time.perf_counter() - t < secs:
            self.app.processEvents()
            time.sleep(0.005)
        self.app.processEvents()
        self.assertTrue(ok())

    def test_hasta_el_final_es_lo_mismo_que_el_wav(self):
        d = song(300).doc
        self.p.play(d)
        self.until(lambda: self.said == [True, False])
        x = np.concatenate(Fake.all[0].got)
        want = np.rint(X.Mixer(d).read(0, len(x)) * 32767)
        self.assertLessEqual(np.abs(x - want).max(), 4)
        self.assertEqual(self.p.position(), 0)
        self.assertTrue(Fake.all[0].quieted)

    def test_parar_saltar_y_cambiar_sonando(self):
        ed = song()
        self.p.play(ed.doc, RATE)
        self.until(lambda: self.p.position() > RATE + 4800)
        ed.do("Mudo", O.set_track, ed.doc["tracks"][0]["id"], mute=True)
        self.p.set_doc(ed.doc)
        self.p.seek(2 * RATE)
        self.until(lambda: self.p.position() > 2 * RATE + 4800)
        self.p.stop()
        where = self.p.position()
        self.assertGreater(where, 2 * RATE)
        self.until(lambda: self.said[-1] is False and all(s.quieted for s in Fake.all))
        self.assertEqual(self.p.position(), where)

    def test_un_cambio_lento_no_corta_y_entra(self):
        """Preparar el cambio tarda más que la reserva: sigue sonando lo de antes. Y el contador ve un corte de verdad."""
        ed = song()
        self.p.play(ed.doc)
        self.until(lambda: self.p.position() > 4800)
        real = X.Mixer.prepare

        def slow(*a, **k):
            time.sleep(0.6)
            return real(*a, **k)
        for t in ed.doc["tracks"]:
            ed.do("Mudo", O.set_track, t["id"], mute=True)
        with mock.patch.object(X.Mixer, "prepare", slow):
            self.p.set_doc(ed.doc)
            self.until(lambda: self.p.mixer.doc is ed.doc)
        self.assertEqual(self.p.cuts, 0)
        n = Fake.all[0].sent
        self.until(lambda: Fake.all[0].sent > n + 9600)
        self.assertEqual(np.abs(np.concatenate(Fake.all[0].got)[n + 2400:]).max(), 0)
        with mock.patch.object(self.p.mixer, "read", lambda a, k: (time.sleep(0.7), np.zeros((k, 2), np.float32))[1]):
            self.until(lambda: self.p.cuts)

    def test_bucle(self):
        d, a, b = song().doc, RATE // 2, RATE
        self.p.play(d, 0, (a, b))
        self.until(lambda: Fake.all and Fake.all[0].sent > 2 * RATE)
        self.assertLess(self.p.position(), b)
        self.p.stop()
        x = np.concatenate(Fake.all[0].got).astype(int)
        np.testing.assert_allclose(x[b + 100:b + 20000], x[b + (b - a) + 100:b + (b - a) + 20000], atol=2)
        self.assertEqual([P.where(v, 0, (a, b)) for v in (0, b - 1, b, b + 1, 2 * b)], [0, b - 1, a, a + 1, a])

    def test_sin_altavoz_lo_dice(self):
        Fake.broken = True
        self.p.play(song().doc)
        self.until(lambda: self.bad)
        self.assertEqual(self.bad, ["No hay altavoz."])
        self.assertFalse(self.p.on)
        Fake.broken = False                                      # y se puede volver a intentar
        self.p.play(song().doc)
        self.until(lambda: Fake.all and Fake.all[0].sent > 4800)


class Altavoz(unittest.TestCase):
    def test_atascado_no_para_la_ventana(self):
        """Windows deja a veces el sonido esperando para siempre: tocar y parar no esperan, y si no se abre, se dice."""
        from unittest import mock

        from PySide6.QtWidgets import QApplication

        import sound_core.speaker as SS
        app = QApplication.instance() or QApplication([])
        free = threading.Event()
        self.addCleanup(free.set)
        with mock.patch.object(SS, "PATIENCE", 0.3):
            p, bad = P.Player(speaker=lambda: SS.Speaker(400, lambda _ms: free.wait() and None)), []
            p.failed.connect(bad.append)
            d = song().doc
            t = time.perf_counter()
            p.play(d)
            p.stop()
            p.play(d)
            self.assertLess(time.perf_counter() - t, 0.5)
            while not bad and time.perf_counter() - t < 15:
                app.processEvents()
                time.sleep(0.005)
            self.assertEqual((bad, p.on), ([SS.STUCK], False))
            t = time.perf_counter()
            p.finish()
            self.assertLess(time.perf_counter() - t, 1)


if __name__ == "__main__":
    unittest.main()
