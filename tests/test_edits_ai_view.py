"""Las herramientas de EDITS con parámetros en la ventana de verdad: lo mismo por los controles, por la llamada y sin
ventana; un paso de Ctrl+Z por cambio; un valor malo no cambia nada."""
import copy
import inspect
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._qt_env  # noqa: F401,E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import actions.edits as AE  # noqa: E402
import edits  # noqa: E402
import edits_adjust as A  # noqa: E402
import edits_ai_core as C  # noqa: E402
import edits_engine as EE  # noqa: E402
import tests.studio_scenes as S  # noqa: E402
from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402
from ai_system import tools as T  # noqa: E402

TOOLS = [a.id for a in AE.CALLS]


def wait(cond, t=30):
    t0 = time.time()
    while not cond() and time.time() - t0 < t:
        APP.processEvents()
        time.sleep(0.01)
    return cond()


def call(aid, **params):
    r = AB.call("edits." + aid, params)
    if not r.ok:
        raise AssertionError(f"{aid}: {r.problems or r.code}")
    return r.value


def plain(doc):
    """El documento sin lo que cambia de una vez a otra (los ids)."""
    d = copy.deepcopy({"layers": doc["layers"]})
    for l in d["layers"]:
        l.pop("id")
    return d


class Registry(unittest.TestCase):
    def test_declared_like_the_rest(self):
        self.assertEqual(set(TOOLS), set(C.READ) | set(C.CHANGE))
        for a in AE.CALLS:
            self.assertEqual(a.ai, AE.RETOUCH_AI, a.id)       # abiertas por la sesión de IA (test_ai_tools_views)
            self.assertFalse(a.palette or a.keys, a.id)
            self.assertEqual((a.effect, a.undo), ("none", "none") if a.id in C.READ else ("document", "history"), a.id)
        self.assertFalse([i for i in TOOLS if any(w in i for w in ("export", "delete", "share", "liquify"))])

    def test_schema_is_the_function(self):
        """Mismos parámetros y valores por defecto que la función; las listas y los límites, los del motor."""
        for a in AE.CALLS:
            sig = dict(inspect.signature((C.READ | C.CHANGE)[a.id]).parameters)
            free = any(p.kind is p.VAR_KEYWORD for p in sig.values())
            names = {k: p for k, p in sig.items() if k not in ("doc", "ctx") and p.kind is not p.VAR_KEYWORD}
            self.assertTrue(set(names) <= set(a.params), (a.id, set(names) ^ set(a.params)))
            self.assertTrue(free or set(names) == set(a.params), (a.id, set(names) ^ set(a.params)))
            for k, p in names.items():
                want = a.params[k].get("default")
                if p.default is p.empty:
                    self.assertTrue(a.params[k].get("required"), (a.id, k))
                elif a.id != "edits.fonts.list":
                    self.assertEqual(p.default, want, (a.id, k))
        for n, v in (("CUTS", C.CUTS), ("BLENDS", C.BLENDS), ("ANCHORS", C.ANCHORS), ("ZONES", C.MASK_ZONES),
                     ("ADJUSTS", tuple(C.ADJUST)), ("LOOKS", tuple(A.LOOKS)), ("CHANNELS", tuple(C.CHANNELS)),
                     ("TONES", tuple(C.TONES)), ("LEVELS", (*C.LEVELS, "off")), ("MODES", C.MODES), ("SUBJECTS", C.SUBJECTS),
                     ("BACKDROPS", C.BACKDROPS), ("FACE_CAPS", C.FACE_CAPS), ("SKIN_MAX", C.SKIN_MAX),
                     ("TEXTURE_MIN", C.TEXTURE_MIN)):
            self.assertEqual(getattr(AE, n), v, n)
        lim: dict = {}
        for sp in C.ADJUST.values():
            for k, v in sp.items():
                if v:
                    lo, hi = lim.get(k, v)
                    lim[k] = (min(lo, v[0]), max(hi, v[1]))
        self.assertEqual(AE.ADJ_RANGES, lim)

    def test_reading_the_list_does_not_load_the_image_engine(self):
        code = ("import sys, actions as A; A.load_builtin(); "
                "sys.exit(any(m in sys.modules for m in ('cv2', 'edits_engine', 'PySide6')))")
        self.assertEqual(subprocess.run([sys.executable, "-c", code], cwd=ROOT, timeout=60).returncode, 0)


class Window(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.photos = os.path.join(self.dir, "fotos")
        os.makedirs(self.photos)
        self.path = S.save(self.photos, "sala.jpg", S.room())
        cv2.imencode(".png", np.full((120, 200, 3), (60, 60, 200), np.uint8))[1].tofile(os.path.join(self.photos, "rojo.png"))
        self.v = edits.EditsView(os.path.join(self.dir, "cfg"))
        self.v.open_folder(self.photos)
        self.v.open_photo(self.path)
        self.assertTrue(wait(lambda: self.v.cur and self.v.cur.path == self.path and self.v.base is not None))

    def tearDown(self):
        self.v._save_timer.stop()
        self.v._prop_timer.stop()
        self.v.stop_threads()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_all_bound(self):
        self.assertEqual(AB.missing("edits"), [])

    def test_same_by_controls_by_calls_and_without_window(self):
        v = self.v
        # 1. con los controles de la ventana
        v.add_image(os.path.join(self.photos, "rojo.png"), (0.7, 0.4))
        v._set_prop("width", 25.0)
        v._set_prop("harmonize", 30.0)
        v._set_prop("opacity", 80)
        v.add_adjust("exposure", params={"exposure": 0.4})
        v.set_selection({"shapes": [{"type": "rect", "op": "add", "box": [0.1, 0.1, 0.6, 0.6]}], "feather": 0.0})
        v.add_adjust("vibrance", params={"vibrance": 35.0})
        v.move_layer(-1)
        v.add_layer("text")
        for k, x in (("text", "Hola"), ("font", "Arial"), ("size", 8.0), ("color", "#ffdd00"), ("x", 0.5), ("y", 0.2),
                     ("anchor", "mm")):
            v._set_prop(k, x)
        v._prop_timer.stop()
        by_view = plain(v.doc)
        # 2. con llamadas en la ventana y 3. con las mismas sin ventana
        v.doc["layers"] = []
        v._commit("Vaciar")
        h = C.Host(self.path, v.cfg_dir)

        def both(aid, **kw):
            r = call(aid, **kw)
            o = h.call("edits." + aid, **{k: (ids.get(x, x) if k == "id" else x) for k, x in kw.items()})
            if "layer" in r:
                ids[r["layer"]["id"]] = o["layer"]["id"]
                return r["layer"]["id"]
        ids: dict = {}
        i = both("image.add", source="carpeta:rojo.png", x=0.7, y=0.4, width=25)
        both("image.set", id=i, harmonize=30)
        both("layer.set", id=i, opacity=80)
        both("adjust.add", adjust="exposure", exposure=0.4)
        a = both("adjust.add", adjust="vibrance", vibrance=35, zone="rect", box="0.1,0.1,0.6,0.6")
        both("layer.order", id=a, to="down")
        t = both("text.add", text="Hola", size=8, color="#FFDD00", y=0.2)
        both("text.set", id=t, shadow=True)
        self.maxDiff = None
        self.assertEqual(plain(v.doc), plain(h.doc))
        self.assertEqual(plain(v.doc), by_view)
        one = EE.compose(v.base, {"layers": by_view["layers"] and [dict(l, id=str(n)) for n, l in enumerate(by_view["layers"])]},
                         v.box)[0]
        self.assertTrue(np.array_equal(one, EE.compose(h.ctx.base, h.doc, h.ctx.box)[0]))
        self.assertGreater(float(np.abs(one - EE.compose(v.base, EE.new_doc(), v.box)[0]).max()), 0.2)

    def test_one_step_each_and_undo(self):
        v, n = self.v, len(self.v.hist)
        i = call("text.add", text="Uno")["layer"]["id"]
        self.assertEqual((v.layer_id, len(v.hist), v.hist[-1][0]), (i, n + 1, "Nueva capa: texto"))
        self.assertFalse(call("text.set", id=i, text="Uno")["changed"])
        self.assertEqual(len(v.hist), n + 1)
        call("layer.place", id=i, x=0.3)
        v.undo()
        self.assertEqual(v.doc["layers"][0]["x"], 0.5)
        v.undo()
        self.assertEqual(v.doc["layers"], [])

    def test_a_bad_call_changes_nothing(self):
        call("text.add", text="Uno")
        was, n = copy.deepcopy(self.v.doc), len(self.v.hist)
        for aid, kw in (("image.add", dict(source="carpeta:no.png")), ("image.add", dict(source="C:/x.png")),
                        ("text.add", dict(text=" ")), ("layer.set", dict(id="zz", opacity=5)),
                        ("adjust.add", dict(adjust="exposure", hue=4)), ("mask.set", dict(id=was["layers"][0]["id"], zone="all"))):
            with self.assertRaises(C.ToolError, msg=aid) as e:
                call(aid, **kw)
            self.assertNotIn(self.dir, str(e.exception))
        for aid, kw in (("text.add", {}), ("layer.set", dict(id="a", opacity=500)), ("adjust.add", dict(adjust="licuar"))):
            self.assertEqual(AB.call("edits." + aid, kw).code, "invalid_params")
        self.assertEqual((self.v.doc, len(self.v.hist)), (was, n))

    def test_reading_does_not_change(self):
        was, n = copy.deepcopy(self.v.doc), len(self.v.hist)
        self.assertEqual(call("photo.read")["photo"], "sala.jpg")
        self.assertTrue(call("photo.measure")["zones"])
        self.assertTrue(call("photo.check")["ok"])
        self.assertIn("Arial", call("fonts.list", search="arial")["fonts"])
        self.assertEqual(call("images.list")["images"], ["carpeta:rojo.png"])
        self.assertEqual((self.v.doc, len(self.v.hist)), (was, n))

    def test_engine_undo(self):
        real = R.get
        eng = T.ToolEngine(lookup=lambda i: replace(real(i), ai=True) if i in TOOLS else real(i))
        call("text.add", text="De antes")
        was = copy.deepcopy(self.v.doc)
        task = eng.task("autonomous")
        r = eng.call(task, "edits.adjust.add", dict(adjust="look", look="golden", amount=50))
        self.assertEqual(r.code, T.DONE, r.message)
        i = r.value["layer"]["id"]
        self.assertEqual(eng.call(task, "edits.adjust.set", dict(id=i, amount=50)).code, T.NO_CHANGE)
        self.assertEqual(eng.call(task, "edits.text.add", dict(text="Más")).code, T.DONE)
        self.assertEqual(eng.undo(task), [("edits", True)])
        self.assertEqual(self.v.doc, was)

    def test_original_untouched(self):
        def raw():
            with open(self.path, "rb") as f:
                return f.read()
        was = raw()
        call("image.add", source="carpeta:rojo.png")
        call("adjust.add", adjust="invert")
        self.v._save_doc()
        self.assertEqual(raw(), was)


if __name__ == "__main__":
    unittest.main()
