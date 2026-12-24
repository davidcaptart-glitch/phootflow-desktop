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

    def _render_view(self, answer):
        """Una vista de Render de mentira: `answer(done)` decide cuándo y qué contesta el vídeo."""
        import cv2
        import numpy as np
        mp4 = os.path.join(self.tmp, "giro.mp4")
        w = cv2.VideoWriter(mp4, cv2.VideoWriter_fourcc(*"mp4v"), 30, (640, 360))
        for k in range(6):
            w.write(np.full((360, 640, 3), 50 + 20 * k, np.uint8))
        w.release()
        model = os.path.join(self.tmp, "escena.pfrender")
        with open(model, "w", encoding="utf-8") as f:
            f.write("{}")
        viewer = QLabel("vista")
        viewer.resize(320, 200)
        self.addCleanup(viewer.deleteLater)
        return types.SimpleNamespace(fresh=False, path=lambda: model, viewer=viewer,
                                     video_to_share=lambda done: answer(done, mp4))

    def test_render_video_with_the_view(self):
        view = self._render_view(lambda done, mp4: (done(mp4, ""), "")[1])
        self.answers = [1]                                   # «La vista y un vídeo de la escena»
        out = self.MSU.share(view, "render", self.cfg)
        self.assertEqual(self.asked[0][2][1], "La vista y un vídeo de la escena")
        self.assertEqual(out["uploaded"], 2)
        self.assertEqual(self.uploaded(), ["escena.jpg", "escena.mp4"])
        self.assertTrue(any("cada fotograma" in t for _ti, t, _b in self.asked))

    def test_render_video_waits_for_the_queue_and_says_why(self):
        later = []
        view = self._render_view(lambda done, mp4: (later.append((done, mp4)), "job1")[1])
        self.answers = [1]
        self.assertIsNone(self.MSU.share(view, "render", self.cfg))
        self.assertEqual(self.uploaded(), [])                # aún no hay vídeo: nada sube
        done, mp4 = later[0]
        done(mp4, "")                                        # acaba en la cola: sigue Compartir
        self.assertEqual(self.uploaded(), ["escena.jpg", "escena.mp4"])
        view = self._render_view(lambda done, mp4: (done("", "Se ha cancelado."), "")[1])
        self.answers = [1]
        self.MSU.share(view, "render", self.cfg)
        self.assertIn("Se ha cancelado", self.asked[-1][1])
        self.assertEqual(len(self.uploaded()), 2)            # sin vídeo no se sube nada más

    def test_forms_has_no_video_option(self):
        model = os.path.join(self.tmp, "pieza.pfforms")
        with open(model, "w", encoding="utf-8") as f:
            f.write("{}")
        viewer = QLabel("vista")
        viewer.resize(320, 200)
        self.answers = [0]
        self.MSU.share(types.SimpleNamespace(fresh=False, path=lambda: model, viewer=viewer), "forms", self.cfg)
        self.assertNotIn("La vista y un vídeo de la escena", self.asked[0][2])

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

    def test_a_no_after_sharing_leaves_the_link_and_is_said(self):
        from library import catalog as C
        view = types.SimpleNamespace(cur=types.SimpleNamespace(path=self.photo), settings={}, dirty=False)
        out = self.MSU.share(view, "studio", self.cfg)
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        try:
            kid = cat.create_entity("person", "Niño", data={"minor": True})
            cat.relate((cat.by_path(self.photo) or cat.add_asset(self.photo))["ref"], "depicts", kid["ref"])
        finally:
            cat.close()
        self.assertIsNone(self.MSU.share(view, "studio", self.cfg))
        self.assertEqual(self.asked[-1][0], "No queda nada que compartir")
        self.assertIn("se ha sacado", self.asked[-1][1])
        self.assertEqual(self.drive.visible(out["folder_id"]), [])

    def test_mark_off_really_removes_the_mark(self):
        """La ventana de verdad (no la respuesta de las pruebas): sin marca sube limpia, y «siempre» cambia el perfil."""
        from unittest import mock
        from PySide6.QtWidgets import QDialog
        import share_ui as SU
        from collab.transport import module_share as MS
        from collab.transport import protection_prefs as PPF
        view = types.SimpleNamespace(cur=types.SimpleNamespace(path=self.photo), settings={}, dirty=False)
        said, sent = [], []
        real = MS.publish

        def publish(*a, **k):
            sent.append(k["profile"])
            return real(*a, **k)

        def accept(scope):
            def ex(dlg):
                if scope:
                    dlg.mark_scope, dlg.profile = scope, PPF.NO_MARK      # lo que deja `ask_mark_off`
                dlg.go(1)
                dlg._next()
                return QDialog.Accepted
            return ex
        self.MSU.ask = None
        for scope, want in (("", "medium"), ("once", "clean"), ("always", "clean")):
            with mock.patch.object(SU.ShareDialog, "exec", accept(scope)), \
                    mock.patch.object(self.MSU, "_ask", lambda _p, _t, text, _b: said.append(text) or 0), \
                    mock.patch.object(MS, "publish", publish):
                self.MSU.share(view, "studio", self.cfg)
            self.assertEqual(sent[-1], want)
            self.assertEqual(PPF.defaults(self.cfg)["review"], "clean" if scope == "always" else "medium")
            text = next(t for t in reversed(said) if "Sale:" in t)
            self.assertEqual("sin marca" in text, bool(scope))
            self.assertEqual(self._flat(self._last_upload()), bool(scope))   # lo que sube, píxel a píxel

    def _last_upload(self):
        import io
        from PIL import Image
        f = [f for f in self.drive.files.values() if not f.get("folder")][-1]
        return Image.open(io.BytesIO(f["data"])).convert("RGB")

    @staticmethod
    def _flat(im):
        """La foto de prueba es de un solo color: sin marca, la copia sigue lisa (solo el ruido del JPEG)."""
        import numpy as np
        a = np.asarray(im, np.int16)
        return int(np.abs(a - a.reshape(-1, 3).mean(0)).max()) <= 6

    def test_share_in_a_space_goes_to_its_gallery(self):
        from PySide6.QtWidgets import QLabel as L
        from workspaces import view_kit as VK
        frames = {}
        for ws, pages in (("celebration", ("panel", "photos", "gallery")), ("portrait", ("panel", "delivery")),
                          ("brand", ("panel", "portal")), ("dtf", ("panel", "export"))):
            f = VK.WorkspaceFrame(ws)
            for k in pages:
                f.add_page(k, k, "info", L(k))
            f.go("panel")
            frames["ws:" + ws] = f
            self.addCleanup(f.deleteLater)
        views = {k: types.SimpleNamespace(frame=f) for k, f in frames.items()}
        for env, want in (("ws:celebration", "gallery"), ("ws:portrait", "delivery"), ("ws:brand", "portal")):
            self.MSU.share_current(types.SimpleNamespace(env=env, _ws_views=lambda: views))
            self.assertEqual(frames[env].current(), want)
        self.asked.clear()
        self.MSU.share_current(types.SimpleNamespace(env="ws:dtf", _ws_views=lambda: views))
        self.assertEqual(frames["ws:dtf"].current(), "panel")            # sin página para compartir: se dice
        self.assertIn("aún no se comparte", self.asked[-1][1])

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
