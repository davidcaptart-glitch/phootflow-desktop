"""MUSIC en la versión gratuita (D-544): cada exportación, hasta 30 segundos. La regla es del motor: vale por cualquier vía."""
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import tempfile
import unittest
import wave
from unittest import mock

import numpy as np

import free_export as FE
import music.export as E
import music.mix as X
import music.model as M
from sound_core import RATE
from tests.test_free_export import EN, ent_of

B = M.BEAT


def song(bars=15, bpm=120.0, room=0.0):
    """Un órgano que no calla, a 2 s por compás; cada compás, una nota más alta."""
    notes = [{"id": f"n{i}", "at": i * 4 * B, "len": 4 * B, "pitch": 48 + i % 24, "vel": 90} for i in range(bars)]
    return M.normalize(dict(M.new_project("Larga", bpm), tracks=[M.new_track(instrument="organ", room=room, parts=[
        {"id": "p", "start": 0, "len": bars * 4 * B, "loop": 0, "notes": notes}])]))


def read(path):
    with wave.open(path) as w:
        wide = w.getsampwidth()
        b = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, wide)
    x = np.zeros((len(b), 4), np.uint8)
    x[:, 4 - wide:] = b
    return x.view("<i4")[:, 0].reshape(-1, 2) / 2 ** 31


class Gratis(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir, self.out = t.name, os.path.join(t.name, "canción.wav")
        self.addCleanup(FE.set_source, None)
        self.use(ent_of("PF-PHO"))

    def use(self, ent):
        FE.set_source(lambda: ent)

    def test_treinta_justos_salen_enteros(self):
        for room in (0.0, 0.5):
            d = song(15, room=room)
            r = E.wav(d, self.out, bits=16)
            x, total = read(self.out), X.Mixer(d).total()
            self.assertEqual((r["length"], r["piece"], len(x)), (30 * RATE, (0, 30 * RATE), total))      # con su final apagándose, que no cuenta
            self.assertGreater(total, 30 * RATE)
            np.testing.assert_allclose(x[29 * RATE:], X.Mixer(d).read(29 * RATE, total - 29 * RATE), atol=1e-4)
            self.assertEqual(FE.finish("music", [self.out]), [])                   # pasar dos veces no la recorta
            self.assertEqual(len(read(self.out)), total)

    def test_un_poco_mas_ya_se_corta(self):
        d = song(15, 119.6)
        r = E.wav(d, self.out)
        self.assertAlmostEqual(r["length"] / RATE, 30.1, delta=0.01)
        x = read(self.out)
        self.assertEqual((r["piece"], len(x)), ((0, 30 * RATE), 30 * RATE))         # de entrada, el principio
        np.testing.assert_allclose(x[:RATE], X.Mixer(d).read(0, RATE), atol=1e-6)
        self.assertLess(np.abs(x[-20:]).max(), 0.001)                               # se apaga, no se corta de golpe
        self.assertGreater(np.abs(x[-RATE:-RATE // 2]).max(), 0.02)
        self.assertEqual(M.length(d), 60 * B)                                       # la canción, entera

    def test_el_trozo_del_medio(self):
        d = song(40)
        r = E.wav(d, self.out, bits=16, piece=(20 * RATE, 35 * RATE))
        self.assertEqual((r["piece"], len(read(self.out))), ((20 * RATE, 35 * RATE), 15 * RATE))
        r = E.wav(d, self.out, bits=16, piece=(20 * RATE, 75 * RATE))               # más largo de lo permitido, desde donde empieza
        x = read(self.out)
        self.assertEqual((r["piece"], len(x)), ((20 * RATE, 50 * RATE), 30 * RATE))
        np.testing.assert_allclose(x[RATE:2 * RATE], X.Mixer(d).read(21 * RATE, RATE), atol=1e-4)
        self.assertLess(np.abs(x[:3]).max(), 0.01)
        r = E.wav(d, self.out, bits=16, piece=(50 * RATE, 80 * RATE))               # el final, con lo que tarda en apagarse
        self.assertEqual(len(read(self.out)), X.Mixer(d).total() - 50 * RATE)
        with self.assertRaisesRegex(M.MusicError, "trozo"):
            E.wav(d, self.out, piece=(90 * RATE, 95 * RATE))

    def test_de_pago_como_antes(self):
        d = song(20)
        free = ent_of("PF-PHO")
        paid = EN.Entitlements({**free.grants, "environment.music.access": None}, free.productos, free.uso)     # cuando se venda, con su derecho
        self.assertTrue(FE.policy("music").limited)
        for ent in (paid, EN.Entitlements(None), ent_of("PF-PHO", uso=False), None):
            self.use(ent)
            self.assertEqual((FE.notice("music"), FE.blocked_path("music", "a.wav")), ("", ""))
            E.wav(d, self.out, bits=16)
            self.assertEqual(len(read(self.out)), X.Mixer(d).total())

    def test_por_otra_via(self):
        """Un sonido que llega sin pasar por `wav`: lo recorta la puerta común, la de Ctrl+K, las recetas y «Exportar lo que ves»."""
        import export_visible as EV
        for wide in (1, 2, 3, 4):
            p = os.path.join(self.dir, f"otra{wide}.wav")
            with wave.open(p, "wb") as w:
                w.setparams((2, wide, 8000, 0, "NONE", ""))
                w.writeframes((b"\x00" * (wide - 1) + (b"\xc0" if wide == 1 else b"\x40")) * 2 * 8000 * 41)
            with mock.patch("library.exports.record_export"):
                EV.note_exports([p], [], "music")
            with wave.open(p) as w:
                self.assertEqual((w.getnframes(), w.getsampwidth()), (30 * 8000, wide))
                b = w.readframes(30 * 8000)
            self.assertEqual(b[29 * 8000 * 2 * wide - 1], 0xC0 if wide == 1 else 0x40)
            self.assertIn(b[-1], (0x80, 0x81) if wide == 1 else (0,))
            self.assertEqual(FE.finish("music", [p]), [])
        mp3 = os.path.join(self.dir, "otra.mp3")
        with open(mp3, "wb") as f:
            f.write(b"ID3")
        with self.assertRaises(FE.LimitError):                                      # lo que no se sabe acortar no sale entero en silencio
            FE.finish("music", [mp3])
        self.assertFalse(os.path.exists(mp3))

    def test_se_avisa_y_los_demas_no_cambian(self):
        import free_export_ui as FEU
        said = []
        with mock.patch.object(FEU, "ask_fn", lambda t, x, b: said.append(x) or 0), mock.patch.object(FEU, "_told", set()):
            self.assertTrue(FEU.ask(None, "music"))
        self.assertIn("30 segundos", said[0])
        self.assertNotIn("imprenta", said[0])
        self.assertEqual(FE.blocked_path("music", "a.wav"), "")
        self.assertIn("WAV", FE.blocked_path("graphics", "a.wav"))                  # donde no hay canciones, como antes
        self.assertEqual((FE.policy("graphics").max_s, FE.policy("video").max_s), (0, 0))

    def test_dentro_de_un_montaje_va_entera(self):
        d = song(20)
        E.inside(d, self.out)
        self.assertEqual(len(read(self.out)), X.Mixer(d).total())


if __name__ == "__main__":
    unittest.main()
