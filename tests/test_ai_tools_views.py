"""Primer lote de herramientas de la IA (A1 · 3) con la vista real: Graphics y Studio se cambian y «Deshacer lo de la
IA» los devuelve al punto de control; Events (sin Ctrl+Z) pregunta y se deshace con su receta. Y la lista exacta del
lote, para que nadie abra una acción a la IA sin que se vea aquí."""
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

import approval as AP  # noqa: E402
from actions import bind as AB  # noqa: E402
from actions import edits as AED  # noqa: E402
from actions import events as AEV  # noqa: E402
from actions import flow as AFL  # noqa: E402
from actions import graphics as AGR  # noqa: E402
from actions import print3d as AP3  # noqa: E402
from actions import registry as R  # noqa: E402
from actions import studio as AST  # noqa: E402
from actions import vector as AVE  # noqa: E402
from ai_system import tools as T  # noqa: E402

R.load_builtin()


def _approve(test, eng, task, tool):
    r = eng.call(task, tool)
    test.assertEqual(r.code, T.NEEDS_APPROVAL, tool)
    test.assertEqual(eng.answer(AP.response(AP.from_dict(r.approval), "approve")), (True, ""))
    return eng.call(task, tool, approval_id=r.approval_id)


def calls() -> set:
    """Las de trabajar con parámetros: diseñar (Graphics), revelar (Studio), retocar (Edits), componer (Flow) y dibujar
    (Vector, D-381)."""
    return {a.id for a in AGR.DESIGN + AST.DEVELOP + AED.CALLS + AFL.AI_ACTIONS + AVE.AI_ACTIONS + AP3.AI_ACTIONS}


class Batch(unittest.TestCase):
    def test_exact_list(self):
        marked = {a.id for a in R.actions() if a.ai}
        lists = set(AEV.AI_TOOLS) | set(AST.AI_TOOLS) | set(AGR.AI_TOOLS) | calls()
        self.assertEqual(marked, lists)                       # cada id existe y no hay otros
        self.assertEqual((len(AEV.AI_TOOLS), len(AST.AI_TOOLS), len(AGR.AI_TOOLS)), (6, 23, 54))   # 54: los efectos de texto «Sombra larga», «Tinta» y «Trama de puntos», como los demás
        self.assertTrue(AGR.DESIGN_AI and AST.DEVELOP_AI and AED.RETOUCH_AI and AFL.FLOW_AI and AVE.VECTOR_AI)
        self.assertEqual(len(AVE.AI_ACTIONS), 33)
        self.assertEqual((len(AGR.DESIGN), len(AST.DEVELOP), len(AED.CALLS), len(AFL.AI_ACTIONS)), (51, 28, 24, 47))   # 51: graphics.page.write, el paso grande del modelo pequeño (29-12)

    def test_only_reading_and_undoable(self):
        for a in R.actions():
            if not a.ai:
                continue
            self.assertIn(a.effect, ("none", "view", "document"), a.id)
            self.assertFalse(a.fixed_rules or a.never or a.external, a.id)
            if a.params:                                             # solo las de llamar con parámetros (D-250)
                self.assertIn(a.id, calls(), a.id)
            self.assertNotEqual(a.kind, "gesture", a.id)
            if a.env != "events" and a.effect == "document" and not a.id.startswith("studio.rate."):
                self.assertEqual(a.undo, "history", a.id)            # se deshace con Ctrl+Z
        self.assertFalse(R.get("graphics.edit.delete").ai)           # borrar: siempre un clic
        self.assertFalse(R.get("graphics.file.export").ai)


class WithParams(unittest.TestCase):
    """Con `actions.bind.call` de verdad (fase 0.2): parámetros comprobados, con su default, y el valor de vuelta."""
    def test_params_reach_the_view(self):
        from actions.registry import Action
        R.register(Action("graphics.zz.zoomto", "graphics", "Zoom a", effect="view", ai=True,
                          params={"pct": {"type": "int", "min": 10, "max": 800, "required": True},
                                  "center": {"type": "bool", "default": True}}))
        got = []
        saved = [(d, dict(d)) for d in (AB._HANDLERS, AB._PREPARE, AB._HISTORY)]
        AB._PREPARE.pop("graphics", None)     # lo que dejó otra prueba (una vista ya cerrada) no cuenta aquí
        AB._HISTORY.pop("graphics", None)
        try:
            AB.bind("graphics", {"graphics.zz.zoomto": lambda pct, center: got.append((pct, center)) or pct})
            eng = T.ToolEngine()
            t = eng.task("autonomous")
            r = eng.call(t, "graphics.zz.zoomto", {"pct": 200})
            self.assertEqual((r.code, r.value), (T.DONE, 200))
            self.assertEqual(eng.call(t, "graphics.zz.zoomto", {"pct": 5}).code, T.INVALID)
            self.assertEqual(got, [(200, True)])
        finally:
            for d, old in saved:
                d.clear()
                d.update(old)
            R._REGISTRY.pop("graphics.zz.zoomto", None)


class WithViews(unittest.TestCase):
    def test_graphics(self):
        import graphics
        v = graphics.GraphicsView(tempfile.mkdtemp())
        v.resize(1200, 800)
        v.show()
        v._show_editor()
        APP.processEvents()
        eng = T.ToolEngine()
        t = eng.task("autonomous")
        n = len(v.d["elements"])
        for tool in ("graphics.text.add_title", "graphics.textfx.shadow", "graphics.view.zoom_in"):
            r = eng.call(t, tool)
            self.assertEqual(r.code, T.DONE, f"{tool}: {r.message}")
        self.assertEqual(len(v.d["elements"]), n + 1)
        self.assertEqual(eng.call(t, "graphics.edit.delete").code, T.NOT_AI)
        self.assertEqual(len(v.d["elements"]), n + 1)
        self.assertEqual(eng.undo(t), [("graphics", True)])
        self.assertEqual(len(v.d["elements"]), n)
        v.save_timer.stop()
        v.close()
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
        h = AB.history("studio")
        before = h.token()
        eng = T.ToolEngine()
        t = eng.task("autonomous")
        self.assertEqual(eng.call(t, "studio.develop.bw").code, T.DONE)
        r = _approve(self, eng, t, "studio.rate.stars_3")            # sin Ctrl+Z propio: se pregunta
        self.assertEqual(r.code, T.DONE, r.message)
        self.assertNotEqual(h.token(), before)
        self.assertEqual(eng.undo(t), [("studio", True)])
        self.assertEqual(h.token(), before)
        v.deleteLater()

    def test_events(self):
        import events_actions as EA

        class _Ph:
            def __init__(self, path):
                self.path, self.keep, self.reason, self.fav, self.error, self.thumb = path, True, "", False, "", 1

        class _Main:
            def __init__(self):
                self.photos = [_Ph("a.jpg"), _Ph("b.jpg")]
                self.cur = self.photos[0]

            def out_dir(self):
                return os.path.join(tempfile.gettempdir(), "Sesion", "Editadas")

            def set_keep(self, on):
                self.cur.keep = on
                self.cur.reason = "" if on else "Descartada a mano"

            def save_review(self):
                pass

        m = _Main()
        saved = {"h": dict(AB._HANDLERS), "y": dict(AB._HISTORY)}     # la ventana real de Events no está aquí
        try:
            AB.bind("events", {"events.photo.reject": lambda: m.set_keep(False)}, history=EA.RecipeHistory(m))
            eng = T.ToolEngine()
            t = eng.task("autonomous")
            r = _approve(self, eng, t, "events.photo.reject")           # sin Ctrl+Z: siempre se pregunta
            self.assertEqual(r.code, T.DONE, r.message)
            self.assertFalse(m.photos[0].keep)
            self.assertEqual(eng.undo(t), [("events", True)])
            self.assertTrue(m.photos[0].keep)
        finally:
            AB._HANDLERS.clear()
            AB._HANDLERS.update(saved["h"])
            AB._HISTORY.clear()
            AB._HISTORY.update(saved["y"])


if __name__ == "__main__":
    unittest.main()
