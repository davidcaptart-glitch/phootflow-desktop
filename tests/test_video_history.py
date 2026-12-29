"""VIDEO en el historial de abajo (cada paso, su miniatura, volver, seguir tras cerrar) y sus acciones en el registro común."""
import os
import shutil
import tempfile
import time
import unittest

from tests._history_env import APP, AB, HL, _Base

import video.model as M
import video.ops as O
import video_shell as VS
from actions import registry as R
from fractions import Fraction as F
from tests import video_media as V
from video.store import STORE


class Case(_Base):
    env = "video"

    def setUp(self):
        VS.turn(True)
        self.addCleanup(VS.turn, False)
        super().setUp()
        import video.view as VV
        self.cfg, self.d = os.path.join(self.tmp.name, "cfg"), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.v = VV.VideoView(self.cfg)
        self.v.resize(1200, 760)
        self.v.show()

    def tearDown(self):
        self.v.shutdown()
        self.v.deleteLater()
        APP.processEvents()
        super().tearDown()

    def seen(self, s=10):
        """Hasta que se ve la imagen de ahora."""
        end = time.time() + s
        while time.time() < end and (self.v.im is None or self.v.im_of is not self.v.doc or self.v.want_thumb):
            APP.processEvents()
            time.sleep(.005)
        self.tr().flush()


class Strip(Case):
    def test_steps_thumbs_back_and_after_closing(self):
        v = self.v
        self.assertIsNone(self.tr().current()[0])                                     # vacío: nada que apuntar
        v.add_files([V.photo(os.path.join(self.d, "a.jpg")), V.photo(os.path.join(self.d, "b.jpg"), color=(30, 200, 30))])
        self.assertEqual(self.labels(), ["Abrir", "Añadir"])
        self.seen()
        self.assertIsNotNone(self.st.thumb(self.cursor()["id"]))
        first = self.cursor()["id"]
        v.act("Añadir título", O.add_title, "Hola", F(1), F(2))
        self.assertTrue(AB.run("video.format.tall"))                                  # Ctrl+K o receta: una vez, con su nombre
        self.assertEqual(self.labels(), ["Abrir", "Añadir", "Añadir título", "Formato: vertical 9:16"])
        self.assertTrue(v.save())                                                     # guardar no es un paso
        self.tr().sync()
        self.assertEqual(len(self.labels()), 4)
        v.undo()
        self.assertEqual((v.doc["format"], self.cursor()["label"]), ("16:9", "Añadir título"))
        self.assertTrue(self.tr().goto(first))                                        # «Volver aquí»
        self.assertEqual([len(t["clips"]) for t in M.tracks(v.doc, "title")], [0] * len(M.tracks(v.doc, "title")))
        self.assertTrue(v.ed.history.dirty())
        v.act("Quitar", O.remove, [M.main_track(v.doc)["clips"][0]["id"]])
        self.assertTrue(v.save())
        self.reopen()
        v.open_doc(STORE.load(self.cfg, v.doc["id"]))
        self.assertFalse(v.ed.history.can_undo())
        v.undo()                                                                      # sigue por el historial
        self.assertEqual(len(M.main_track(v.doc)["clips"]), 2)
        v.redo()
        self.assertEqual(len(M.main_track(v.doc)["clips"]), 1)

    def test_drag_is_one_step(self):
        v = self.v
        v.add_files([V.photo(os.path.join(self.d, "a.jpg"))])
        cid = M.main_track(v.doc)["clips"][0]["id"]
        for x in (10, 20, 30):
            v.ed.preview(O.set_color, [cid], light=x)
        v.ed.settle("Luz")
        self.assertEqual(self.labels(), ["Abrir", "Añadir", "Luz"])

    def test_recipe_undone_as_one_more_step(self):
        v = self.v
        v.add_files([V.photo(os.path.join(self.d, "a.jpg"))])
        h = AB.history("video")
        tok = h.token()
        AB.run("video.format.square")
        AB.run("video.text.add")
        self.assertTrue(h.rollback(tok))
        self.assertEqual((h.token(), v.doc["format"]), (tok, "16:9"))
        v.undo()
        self.assertEqual(v.doc["format"], "1:1")


class Actions(Case):
    def test_all_bound_and_say_what_is_missing(self):
        ids = [a.id for a in R.actions("video")]
        self.assertGreater(len(ids), 25)
        self.assertEqual([i for i in ids if i not in AB._HANDLERS], [])
        self.assertEqual([c for c in R.conflicts() if c[1] == "video"], [])
        names = [e[1] for e in AB.palette_entries(envs=["video"])]
        self.assertIn("Video › Partir por el cursor    S", names)
        AB.run("video.edit.split")
        self.assertIn("Aún no hay vídeo", self.v.l_notice.text())
        self.v.add_files([V.photo(os.path.join(self.d, "a.jpg"))])
        self.v.tl.choose("")
        AB.run("video.edit.remove")
        self.assertIn("Elige antes", self.v.l_notice.text())
        AB.run("video.edit.split")
        self.assertIn("cursor dentro", self.v.l_notice.text())
        self.v.player.seek(F(1))
        AB.run("video.edit.split")
        self.assertEqual(len(M.main_track(self.v.doc)["clips"]), 2)
        AB.run("video.step.dissolve")
        self.assertEqual(M.main_track(self.v.doc)["clips"][1]["trans"]["kind"], "dissolve")
        AB.run("video.panel.color")
        self.assertEqual(self.v.open_page, "color")

    def test_keys_are_the_ones_of_the_window(self):
        from PySide6.QtGui import QShortcut
        have = {s.key().toString() for s in self.v.findChildren(QShortcut)}
        want = {R.normalize_key(k) for a in R.actions("video") for k in a.keys}
        self.assertLessEqual({k.replace("Delete", "Del") for k in want}, {R.normalize_key(k) for k in have} | have)

    def test_off_nobody_knows_them(self):
        import history_ui as HU
        VS.turn(False)
        self.assertEqual(R.actions("video"), [])
        self.assertNotIn("video", HU.TRACKED + HL.ENVS)
        self.assertFalse([e for e in AB.palette_entries() if e[1].startswith("Video")])
        VS.turn(True)
        self.assertTrue(R.actions("video"))


if __name__ == "__main__":
    unittest.main()
