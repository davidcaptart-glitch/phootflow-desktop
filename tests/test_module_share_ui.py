"""«Compartir…» en cada módulo (C6, D-256): qué sale de cada uno, el 3D editable solo a propósito, lo que no puede
lo dice, y la acción en Ctrl+K y en Archivo. Drive simulado; nada sale del equipo."""
import os
import shutil
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from tests.test_module_share import FakeDrive  # noqa: E402

APP = QApplication.instance() or QApplication([])


class ShareUiTest(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        import module_share_ui as MSU
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.photo = os.path.join(self.tmp, "DSC1.jpg")
        Image.new("RGB", (900, 600), (180, 120, 90)).save(self.photo)
        self.drive = FakeDrive()
        self.asked = []
        self.answers = []
        MSU.drive_factory = lambda: self.drive
        MSU.ask = self._ask
        MSU.sync = True
        self.MSU = MSU

    def tearDown(self):
        self.MSU.drive_factory = self.MSU.ask = None
        self.MSU.sync = False
        shutil.rmtree(self.tmp, True)

    def _ask(self, title, text, buttons):
        self.asked.append((title, text, buttons))
        return self.answers.pop(0) if self.answers else 0

    def uploaded(self):
        return sorted(f["name"] for f in self.drive.files.values() if not f.get("folder"))

    def test_studio_and_edits_share_the_photo(self):
        import edits_engine as EE
        cur = types.SimpleNamespace(path=self.photo, settings={"exposure": 0.3})
        out = self.MSU.share(types.SimpleNamespace(cur=cur), "studio", self.cfg)
        self.assertEqual(out["uploaded"], 1)
        out = self.MSU.share(types.SimpleNamespace(cur=cur, doc=EE.new_doc(), folder=self.tmp), "edits", self.cfg)
        self.assertEqual(self.uploaded(), ["DSC1.jpg", "DSC1.jpg"])
        import share_core as SC
        self.assertEqual({r["origin"] for r in SC.rows(self.cfg)}, {"studio", "edits"})

    def test_graphics_and_vector(self):
        import graphics_engine as G
        import vector_model as VM
        d = G.ensure_pages(G.design_from_preset("Instagram vertical 4:5"))
        d["name"] = "Cartel"
        v = types.SimpleNamespace(d=d, canvas=types.SimpleNamespace(cache=G.ImageCache()), ddir=self.tmp)
        self.assertEqual(self.MSU.share(v, "graphics", self.cfg)["uploaded"], 1)
        doc = VM.new_document()
        doc["artboards"].append(dict(doc["artboards"][0], id="b2", name="Reverso"))
        self.assertEqual(self.MSU.share(types.SimpleNamespace(doc=doc, path=""), "vector", self.cfg)["uploaded"], 2)
        self.assertIn("Reverso.jpg", self.uploaded())

    def test_3d_image_by_default_editable_only_on_purpose(self):
        model = os.path.join(self.tmp, "pieza.pfforms")
        with open(model, "w", encoding="utf-8") as f:
            f.write("{}")
        viewer = QLabel("vista")
        viewer.resize(320, 200)
        view = types.SimpleNamespace(fresh=False, path=lambda: model, viewer=viewer)
        self.answers = [0]                                   # «La imagen de la vista»
        self.MSU.share(view, "forms", self.cfg)
        self.assertEqual(self.uploaded(), ["pieza.jpg"])
        self.answers = [1, 0]                                # «También el archivo 3D…» + aviso aceptado
        self.MSU.share(view, "forms", self.cfg)
        self.assertIn("pieza.pfforms", self.uploaded())
        self.assertTrue(any("sin marca" in t for _ti, t, _b in self.asked))

    def test_says_why_when_it_cannot(self):
        n = len(self.drive.files)
        self.assertIsNone(self.MSU.share(types.SimpleNamespace(cur=None), "studio", self.cfg))
        self.assertIn("Abre una foto", self.asked[-1][1])
        self.assertIsNone(self.MSU.share(types.SimpleNamespace(fresh=True), "sculpt", self.cfg))
        self.assertIn("Guarda el modelo", self.asked[-1][1])
        self.assertEqual(len(self.drive.files), n)

    def test_unsaved_is_warned_and_cancel_shares_nothing(self):
        cur = types.SimpleNamespace(path=self.photo)
        self.answers = [-1]                                  # «Hay cambios sin guardar» → Cancelar
        out = self.MSU.share(types.SimpleNamespace(cur=cur, settings={}, dirty=True), "studio", self.cfg)
        self.assertIsNone(out)
        self.assertEqual(self.asked[0][0], "Hay cambios sin guardar")
        self.assertEqual(self.uploaded(), [])

    def test_action_and_menu(self):
        import actions.registry as R
        R.load_builtin()
        self.assertTrue(R.get("shell.share"))
        import shell_open_actions as SOA
        self.assertIn("shell.share", SOA.handlers(lambda: None))
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shell_wiring.py"),
                   encoding="utf-8").read()
        self.assertIn('f.addAction("Compartir…"', src)


if __name__ == "__main__":
    unittest.main()
