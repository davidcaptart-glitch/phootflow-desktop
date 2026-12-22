"""Academy D2 en todos los módulos: «Hazlo por mí» (`Runner.apply`) y «Deshacer la receta» (`undo_recipe` a los
`checkpoints`) con la vista real de Studio, Edits, Vector, Fashion y Flow, y con Events (marcas de las fotos)."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from academy import recipe as RC  # noqa: E402
from academy import runner as RN  # noqa: E402
from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402

R.load_builtin()


def _do(test, action_id):
    """Receta de un paso automático con la acción: se aplica y se deshace. Devuelve (antes, después de aplicar)."""
    env = R.get(action_id).env
    h = AB.history(env)
    test.assertIsNotNone(h, f"{env} sin historial para las recetas")
    before = h.token()
    r = RN.Runner(RC.new_recipe("Prueba", steps=[RC.new_step("automated", action=action_id)]),
                  execute=AB.run, history=AB.history)
    r.start()
    test.assertIsNotNone(r.mode(), f"{action_id}: «Hazlo por mí» no se ofrece")
    test.assertTrue(r.target(), f"{env}: no dice qué documento toca")
    ok, why = r.apply(confirmed=True)
    test.assertTrue(ok, f"{action_id}: {why}")
    after = h.token()
    test.assertNotEqual(after, before)
    test.assertIn(env, r.checkpoints)
    test.assertEqual(r.undo_recipe(), [(env, True)])
    test.assertEqual(h.token(), before, f"{env}: «Deshacer la receta» no vuelve al principio")
    test.assertEqual(r.states[0], RN.PENDING)
    return before, after


class HazloPorMi(unittest.TestCase):
    def test_flow(self):
        import flow
        import flow_model as FM
        import flow_store as FS
        cfg = tempfile.mkdtemp()
        v = flow.FlowView(cfg)
        doc = FM.new_document("Receta", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=1)
        v.load_doc(doc, FS.doc_path(cfg, doc["id"]))
        self.assertEqual(RN.Runner(RC.new_recipe("x", steps=[RC.new_step("automated", action="flow.add.title")]),
                                   execute=AB.run, history=AB.history).mode(0), RN.AUTO)
        _do(self, "flow.add.title")
        v.undo()                                                     # Ctrl+Z rehace lo que hizo la receta
        self.assertEqual(len(v.doc["pages"][0]["elements"]), 1)
        v.shutdown()
        v.deleteLater()

    def test_vector(self):
        import vector as V
        import vector_model as VM
        import vector_ops as VO
        v = V.VectorView(tempfile.mkdtemp())
        c = v.canvas
        a, b = VM.rect(0, 0, 50, 50), VM.ellipse(40, 40, 30, 30)
        c.do("formas", lambda tx: [VO.add_node(tx, c.doc, n, c.active_layer) for n in (a, b)])
        c.set_selection([a["id"], b["id"]])
        _do(self, "vector.bool.unite")
        v.deleteLater()

    def test_fashion(self):
        import fashion
        import fashion_doc as FD
        import fashion_garments as FG
        cfg = tempfile.mkdtemp()
        v = fashion.FashionView(cfg)
        v.set_doc(FD.new_project("Club"), new=True)
        FD.add_garment(v.doc, FG.catalog(cfg)["tee-classic"])
        v.commit("Añadir prenda", what="all")
        _do(self, "fashion.art.shape")
        self.assertEqual(v.doc["garments"][-1].get("layers", []), [])
        v.shutdown()
        v.deleteLater()

    def test_edits(self):
        import edits
        import edits_engine as EE
        v = edits.EditsView(tempfile.mkdtemp())

        class _It:
            path = os.path.join(tempfile.mkdtemp(), "foto.jpg")
            name = "foto"
        v.cur, v.doc = _It(), EE.new_doc()
        v.hist, v.hpos = [("Abrir", EE.snapshot(v.doc))], 0
        _do(self, "edits.layer.paint")
        self.assertEqual(v.doc["layers"], [])
        v.deleteLater()

    def test_studio(self):
        import studio
        tmp = tempfile.mkdtemp()
        photos = os.path.join(tmp, "fotos")
        os.makedirs(photos)
        cv2.imwrite(os.path.join(photos, "a.jpg"),
                    (np.random.default_rng(0).random((120, 180, 3)) * 255).astype(np.uint8))
        v = studio.StudioView(os.path.join(tmp, "cfg"))
        v.open_folder(photos)
        t0 = time.time()
        while (v.cur is None or v.cur.path not in v._proxy) and time.time() - t0 < 30:
            APP.processEvents()
            time.sleep(0.01)
        _do(self, "studio.develop.bw")
        v.deleteLater()

    def test_events(self):
        """Events no tiene Ctrl+Z: el paso se pregunta y «Deshacer la receta» devuelve las marcas de las fotos."""
        import events_actions as EA

        class _Ph:
            def __init__(self, path):
                self.path, self.keep, self.reason, self.fav, self.error, self.thumb = path, True, "", False, "", 1

        class _Main:
            def __init__(self):
                self.photos = [_Ph("a.jpg"), _Ph("b.jpg")]
                self.cur = self.photos[0]
                self.saved = 0

            def out_dir(self):
                return os.path.join(tempfile.gettempdir(), "Sesion", "Editadas")

            def set_keep(self, on):
                self.cur.keep = on
                self.cur.reason = "" if on else "Descartada a mano"

            def set_fav(self, on):
                self.cur.fav = on

            def save_review(self):
                self.saved += 1

        m = _Main()
        saved = {"h": dict(AB._HANDLERS), "y": dict(AB._HISTORY)}     # la ventana real de Events no está aquí
        try:
            AB.bind("events", {"events.photo.reject": lambda: m.set_keep(False)}, history=EA.RecipeHistory(m))
            r = RN.Runner(RC.new_recipe("x", steps=[RC.new_step("automated", action="events.photo.reject")]),
                          execute=AB.run, history=AB.history)
            r.start()
            self.assertEqual(r.mode(), RN.CONFIRM)                   # sin Ctrl+Z en Events: se pregunta
            _do(self, "events.photo.reject")
            self.assertTrue(m.photos[0].keep)
            self.assertEqual(m.photos[0].reason, "")
            self.assertGreater(m.saved, 0)
            h = AB.history("events")
            tok = h.token()
            m.photos.pop()
            self.assertFalse(h.rollback(tok))                         # otras fotos: no
        finally:
            AB._HANDLERS.clear()
            AB._HANDLERS.update(saved["h"])
            AB._HISTORY.clear()
            AB._HISTORY.update(saved["y"])

if __name__ == "__main__":
    unittest.main()
