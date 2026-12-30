"""Las canciones de MUSIC fuera de MUSIC: en LIBRARY con sus tipos, y en un montaje de VIDEO como copia fija que avisa si la canción cambia."""
import json
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import tempfile
import unittest
import wave

import numpy as np

import tests._qt_env  # noqa: F401

from PySide6.QtWidgets import QApplication

import music
import music.model as M
import music.store as ST
import video.songs as VS
from library import catalog as C
from library import modules as LM
from library import schema as S
from sound_core import RATE
from video.model import VideoError

B = M.BEAT


class Case(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.dir, self.cfg = t.name, os.path.join(t.name, "datos")
        self.wav = os.path.join(t.name, "palmas.wav")
        x = (np.sin(np.arange(RATE) * 0.05) * 9000).astype("<i2")
        with wave.open(self.wav, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(np.repeat(x, 2).tobytes())

    def song(self):
        st = os.stat(self.wav)
        d = M.new_project("Marea alta", 120)
        d["media"]["m1"] = {"id": "m1", "path": self.wav, "name": "palmas.wav", "size": st.st_size, "mtime": st.st_mtime, "duration": 1.0}
        d["media"]["m2"] = dict(d["media"]["m1"], id="m2", path=os.path.join(self.dir, "quitado.wav"))
        d["tracks"] = [M.new_track(instrument="organ", name="Órgano", parts=[{"id": "a", "start": 0, "len": 4 * B, "loop": 0,
                                   "notes": [{"id": "n", "at": 0, "len": B, "pitch": 60, "vel": 90}]}]),
                       M.new_track("audio", parts=[{"id": "b", "start": B, "media": "m1", "in": 0, "dur": RATE, "volume": 1.0, "fade_in": 0, "fade_out": 0}]),
                       M.new_track(name="Callada", mute=True)]
        return M.normalize(d)

    def save(self, d):
        ST.STORE.save(self.cfg, d)
        return ST.STORE.path_of(self.cfg, d["id"])


class EnElMontaje(Case):
    def test_huella_de_lo_que_se_oye(self):
        d = self.song()
        s = VS.sig(d)
        e = M.clone(d)
        e["name"], e["id"], e["modified"] = "Otro nombre", "otra", 1.0
        e["tracks"][0]["name"] = "Teclado"
        e["tracks"][2]["volume"] = 0.3                                          # está callada
        e["chords"] = [{"id": "c", "name": "Do", "start": 0, "len": B}]
        self.assertEqual(VS.sig(e), s)
        for change in (lambda x: x["tracks"][0]["parts"][0]["notes"][0].update(pitch=61), lambda x: x["tracks"][0].update(room=0.4),
                       lambda x: x.update(bpm=121.0), lambda x: x["tracks"][2].update(mute=False, parts=x["tracks"][0]["parts"]),
                       lambda x: x["tracks"][1]["parts"][0].update(volume=0.5), lambda x: x["sections"].append({"id": "s", "name": "Final", "start": 0, "len": 64 * B})):
            e = M.clone(d)
            change(e)
            self.assertNotEqual(VS.sig(e), s)

    def test_copia_fija_que_avisa(self):
        d = self.song()
        path, folder = self.save(d), os.path.join(self.dir, "canciones")
        r = VS.keep(self.cfg, folder, path)
        self.assertEqual((r["kind"], r["song"], r["name"], r["orig"]), ("audio", True, "Marea alta", os.path.abspath(path)))
        self.assertEqual(os.listdir(folder), [r["own"]])
        self.assertAlmostEqual(float(r["duration"]), 2.0, delta=1.5)
        self.assertEqual(VS.state(r), "ok")
        with open(r["path"], "rb") as f:
            was = f.read()
        d["name"] = "Marea baja"
        self.save(d)
        self.assertEqual(VS.state(r), "ok")                                     # se oye igual
        d["tracks"][0]["parts"][0]["notes"][0]["pitch"] = 67
        self.save(d)
        self.assertEqual(VS.state(r), "changed")
        with open(r["path"], "rb") as f:
            self.assertEqual(f.read(), was)                                     # lo del montaje no ha cambiado solo
        n = VS.keep(self.cfg, folder, path)
        self.assertNotEqual(n["own"], r["own"])
        self.assertEqual((VS.state(n), len(os.listdir(folder))), ("ok", 2))     # la de antes sigue: deshacer la necesita
        os.utime(self.wav, (1e9, 1e9))
        self.assertEqual(VS.state(n), "changed")                                # ha cambiado un archivo que usa
        os.remove(path)
        self.assertEqual((VS.state(n), os.path.isfile(n["path"])), ("missing", True))

    def test_lo_que_no_se_puede(self):
        from sound_core.read_qt import Cancelled
        folder = os.path.join(self.dir, "canciones")
        path = self.save(self.song())
        with self.assertRaises(Cancelled):
            VS.keep(self.cfg, folder, path, None, lambda: True)
        self.assertFalse(os.path.isdir(folder) and os.listdir(folder))
        with self.assertRaisesRegex(VideoError, "vacía"):
            VS.keep(self.cfg, folder, self.save(M.new_project("Nada")))
        os.remove(self.wav)
        import sound_core.files as SF
        for n in os.listdir(SF.cache_dir(self.cfg)):
            os.remove(os.path.join(SF.cache_dir(self.cfg), n))
        with self.assertRaisesRegex(VideoError, "palmas"):                      # nunca una copia a la que le falte algo
            VS.keep(self.cfg, folder, path)
        bad = os.path.join(self.dir, "rota.pfmusic")
        with open(bad, "w") as f:
            f.write("{")
        with self.assertRaisesRegex(VideoError, "rota"):
            VS.keep(self.cfg, folder, bad)


class EnLibrary(Case):
    def test_tipos(self):
        s = S.Schema()
        cat = C.Catalog(os.path.join(self.cfg, "biblioteca", "catalogo.db"), s)
        self.addCleanup(cat.db.close)
        self.assertEqual(cat.add_asset(self.wav)["type"], "audio")
        self.assertEqual((s.root("audio.song"), s.root("audio.voice")), ("audio", "audio"))
        self.assertEqual({x["id"] for x in s.entities["event"]["sections"]} & {"videos", "audio"}, {"videos", "audio"})
        # los que estaban apuntados como «otro archivo» pasan a su sitio al volver a leerlos
        aid = C.asset_id(self.wav)
        cat.db.execute("update asset set type='file' where id=?", (aid,))
        self.assertEqual(cat.add_asset(self.wav)["type"], "audio")

    def test_canciones_solo_con_el_interruptor(self):
        d = self.song()
        path = self.save(d)
        self.assertNotIn(LM.MusicAdapter, LM.MODULE_ADAPTERS)
        music.turn(True)
        self.addCleanup(music.turn, False)
        self.assertIn(LM.MusicAdapter, LM.MODULE_ADAPTERS)
        cat = C.Catalog(os.path.join(self.cfg, "biblioteca", "catalogo.db"), S.Schema(), [LM.MusicAdapter(self.cfg)])
        self.addCleanup(cat.db.close)
        cat.refresh()
        a = cat.asset(C.asset_id(path))
        self.assertEqual((a["type"], a["name"], a["module"]), ("audio.song", "Marea alta", "music"))
        self.assertEqual((a["meta"]["bpm"], a["meta"]["tracks"], a["meta"]["duration"]), (120.0, 3, 2.0))
        self.assertEqual([x["name"] for x in cat.find(text="marea")], ["Marea alta"])
        used = [r["subject"] for r in cat.relations(C.asset_ref(a["id"])) if r["predicate"] == "used_in"]
        self.assertEqual(used, [C.asset_ref(C.asset_id(self.wav))])             # lo que se quitó de la canción, no
        music.turn(False)
        self.assertEqual(cat.find(text="marea"), [])
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["name"], "Marea alta")


if __name__ == "__main__":
    unittest.main()
