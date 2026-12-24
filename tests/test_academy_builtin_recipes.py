"""Recetas incluidas de Academy (`assets/academy/recetas/`, de `tools/crear_recetas_academy.py`): validan, el JSON es
el del generador, salen en su guía y cada una se aplica entera («Hazlo por mí») y se deshace («Deshacer la receta»)
con la vista real de su módulo."""
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import crear_recetas_academy as GEN  # noqa: E402
from academy import recipe as RC  # noqa: E402
from academy import runner as RN  # noqa: E402
from academy.store import Store  # noqa: E402
from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402

R.load_builtin()
STORE = Store(tempfile.mkdtemp())


def _recipe(rid):
    r = STORE.get_recipe(rid)
    assert r is not None, rid
    return r


def run_recipe(test, rid, manual=None):
    """Aplica la receta entera: los pasos manuales con `manual(paso)` (lo que haría la persona) y los demás con
    «Hazlo por mí». Luego la deshace. Devuelve el Runner."""
    r = _recipe(rid)
    env = r["envs"][0]
    h = AB.history(env)
    test.assertIsNotNone(h, f"{env} sin historial para las recetas")
    run = RN.Runner(r, execute=AB.run, history=AB.history)
    run.start()
    first = None
    while run.status == RN.RUNNING:
        i = run.index
        if run.mode(i) is None:
            if manual:
                manual(r["steps"][i])
            run.done()
            continue
        if first is None:
            first = h.token()
        ok, why = run.apply(confirmed=True)
        test.assertTrue(ok, f"{rid} paso {i + 1}: {why}")
    test.assertEqual(run.status, RN.FINISHED, rid)
    test.assertNotEqual(h.token(), first, rid)
    test.assertEqual(run.undo_recipe(), [(env, True)], rid)
    test.assertEqual(h.token(), first, f"{rid}: «Deshacer la receta» no vuelve al principio")
    return run


class Files(unittest.TestCase):
    def test_validate_and_match_generator(self):
        ids = {r["id"] for r in GEN.all_recipes()}
        self.assertEqual(ids, {r["id"] for r in STORE.recipes() if STORE.is_builtin_recipe(r["id"])})
        for r in GEN.all_recipes():
            with open(os.path.join(GEN.OUT, r["id"] + ".json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f), r, f"{r['id']}: vuelve a ejecutar tools/crear_recetas_academy.py")
            self.assertEqual(STORE.recipe_problems(STORE.get_recipe(r["id"])), [], r["id"])
            for p in RC.plan(r):
                self.assertNotEqual(p["kind"] == "manual" and p["step"]["action"], True)
                if p["step"]["action"]:
                    self.assertFalse(R.get(p["step"]["action"]).name.endswith("…"), "abre un diálogo")

    def test_every_module_has_one(self):
        envs = {e for r in GEN.all_recipes() for e in r["envs"]}
        self.assertEqual(envs, {"events", "studio", "edits", "graphics", "vector", "fashion", "flow",
                                "ws:celebration", "ws:nightlife", "ws:sports", "ws:product", "ws:portrait"})

    def test_spaces_recipes_are_guided(self):
        """Las de los espacios son guiadas: cada paso lo da la persona y sus botones existen."""
        import re
        for r in GEN.all_recipes():
            if not r["envs"][0].startswith("ws:"):
                continue
            folder = os.path.join(os.path.dirname(GEN.OUT), "..", "..", r["envs"][0][3:])
            src = ""
            for name in os.listdir(folder):
                if name.endswith(".py"):
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        src += f.read()
            run = RN.Runner(_recipe(r["id"]), execute=AB.run, history=AB.history)
            run.start()
            for s in r["steps"]:
                for label in re.findall(r"\*\*([^*]+)\*\*", s["text_md"]):
                    self.assertIn(label, src, f"{r['id']}: {label}")
                self.assertIsNone(run.mode(run.index), r["id"])
                run.done()
            self.assertEqual(run.status, RN.FINISHED, r["id"])

    def test_linked_from_their_guide(self):
        for r in GEN.all_recipes():
            for tid in r["tutorials"]:
                self.assertIn(r["id"], [x["id"] for x in STORE.recipes_for(tid)])


class WithRealViews(unittest.TestCase):
    def test_flow(self):
        import flow
        import flow_model as FM
        import flow_store as FS
        cfg = tempfile.mkdtemp()
        v = flow.FlowView(cfg)
        doc = FM.new_document("Receta", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=1)
        v.load_doc(doc, FS.doc_path(cfg, doc["id"]))
        run_recipe(self, "flow-pagina-de-capitulo")
        self.assertEqual(len(v.doc["pages"]), 1)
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
        run_recipe(self, "vector-unir-y-sombra", manual=lambda s: c.set_selection([a["id"], b["id"]]))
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
        run_recipe(self, "fashion-rayas-delante-y-detras")
        self.assertEqual(v.doc["garments"][-1].get("layers", []), [])
        v.shutdown()
        v.deleteLater()

    def test_edits(self):
        import edits
        import edits_engine as EE
        for rid in ("edits-retoque-por-capas", "edits-montaje-texto"):
            v = edits.EditsView(tempfile.mkdtemp())

            class _It:
                path = os.path.join(tempfile.mkdtemp(), "foto.jpg")
                name = "foto"
            v.cur, v.doc = _It(), EE.new_doc()
            v.hist, v.hpos = [("Abrir", EE.snapshot(v.doc))], 0
            run_recipe(self, rid)
            self.assertEqual(v.doc["layers"], [])
            v.deleteLater()

    def test_graphics(self):
        import graphics
        v = graphics.GraphicsView(tempfile.mkdtemp())
        v.resize(1200, 800)
        v.show()
        v._show_editor()                                         # el editor a la vista (como al abrir un diseño)
        APP.processEvents()
        n = len(v.d["elements"])
        run_recipe(self, "graphics-titulo-con-sombra")
        self.assertEqual(len(v.d["elements"]), n)
        v.save_timer.stop()
        v.close()
        v.deleteLater()

    def test_studio(self):
        import studio
        tmp = tempfile.mkdtemp()
        photos = os.path.join(tmp, "fotos")
        os.makedirs(photos)
        img = (np.random.default_rng(0).random((120, 180, 3)) * 160 + 40).astype(np.uint8)
        cv2.imwrite(os.path.join(photos, "a.jpg"), img)
        v = studio.StudioView(os.path.join(tmp, "cfg"))
        v.open_folder(photos)
        t0 = time.time()
        while (v.cur is None or v.cur.path not in v._proxy) and time.time() - t0 < 30:
            APP.processEvents()
            time.sleep(0.01)
        run_recipe(self, "studio-blanco-y-negro-elegida")
        v.deleteLater()

    def test_events(self):
        """Events no tiene Ctrl+Z: sus pasos se preguntan y «Deshacer la receta» devuelve las marcas."""
        import events_actions as EA

        class _Ph:
            def __init__(self, path):
                self.path, self.keep, self.reason, self.fav, self.error, self.thumb = path, False, "Movida", False, "", 1

        class _Main:
            def __init__(self):
                self.photos = [_Ph("a.jpg"), _Ph("b.jpg")]
                self.cur = self.photos[0]

            def out_dir(self):
                return os.path.join(tempfile.gettempdir(), "Sesion", "Editadas")

            def set_keep(self, on):
                self.cur.keep = on
                self.cur.reason = "" if on else "Descartada a mano"

            def set_fav(self, on):
                self.cur.fav = on

            def save_review(self):
                pass

        m = _Main()
        saved = {"h": dict(AB._HANDLERS), "y": dict(AB._HISTORY)}     # la ventana real de Events no está aquí
        try:
            AB.bind("events", {"events.photo.keep": lambda: m.set_keep(True),
                               "events.photo.fav": lambda: m.set_fav(not m.cur.fav)},
                    history=EA.RecipeHistory(m))
            run = RN.Runner(_recipe("events-mejor-de-la-rafaga"), execute=AB.run, history=AB.history)
            run.start()
            run.done()
            self.assertEqual(run.mode(), RN.CONFIRM)                 # sin Ctrl+Z en Events: se pregunta
            run_recipe(self, "events-mejor-de-la-rafaga")
            self.assertEqual((m.photos[0].keep, m.photos[0].fav), (False, False))
        finally:
            AB._HANDLERS.clear()
            AB._HANDLERS.update(saved["h"])
            AB._HISTORY.clear()
            AB._HISTORY.update(saved["y"])


if __name__ == "__main__":
    unittest.main()
