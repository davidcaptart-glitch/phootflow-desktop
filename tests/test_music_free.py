"""Exportar una canción: entera también en la versión gratuita (D-546), o el trozo que se elija."""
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
from tests.test_free_export import ent_of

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


class Salir(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir, self.out = t.name, os.path.join(t.name, "canción.wav")
        self.addCleanup(FE.set_source, None)
        self.use(ent_of("PF-PHO"))

    def use(self, ent):
        FE.set_source(lambda: ent)

    def test_entera_y_sin_avisos(self):
        """La versión gratuita no limita la música (D-546)."""
        import free_export_ui as FEU
        d = song(20)
        for ent in (ent_of("PF-PHO"), ent_of("PF-PHO", uso=False), None):
            self.use(ent)
            self.assertEqual((FE.notice("music"), FE.blocked_path("music", self.out)), ("", ""))
            r = E.wav(d, self.out, bits=16)
            self.assertEqual((r["piece"], len(read(self.out))), ((0, 40 * RATE), X.Mixer(d).total()))
        with mock.patch.object(FEU, "ask_fn", lambda *a: self.fail("no hay nada que avisar")):
            self.assertTrue(FEU.ask(None, "music"))

    def test_un_trozo(self):
        d = song(40)
        r = E.wav(d, self.out, bits=16, piece=(20 * RATE, 35 * RATE))
        x = read(self.out)
        self.assertEqual((r["piece"], len(x)), ((20 * RATE, 35 * RATE), 15 * RATE))
        np.testing.assert_allclose(x[RATE:2 * RATE], X.Mixer(d).read(21 * RATE, RATE), atol=1e-4)
        self.assertLess(np.abs(x[:3]).max(), 0.01)                                  # entra sin chasquido
        self.assertLess(np.abs(x[-20:]).max(), 0.001)                               # y se apaga
        E.wav(d, self.out, bits=16, piece=(50 * RATE, 80 * RATE))                   # el final, con lo que tarda en apagarse
        self.assertEqual(len(read(self.out)), X.Mixer(d).total() - 50 * RATE)
        with self.assertRaisesRegex(M.MusicError, "trozo"):
            E.wav(d, self.out, piece=(90 * RATE, 95 * RATE))

    def test_dentro_de_un_montaje_va_entera(self):
        d = song(20)
        E.inside(d, self.out)
        self.assertEqual(len(read(self.out)), X.Mixer(d).total())


if __name__ == "__main__":
    unittest.main()
