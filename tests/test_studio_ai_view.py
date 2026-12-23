"""Las herramientas de STUDIO con parámetros en la ventana de verdad: lo mismo por los controles, por la llamada y sin
ventana; un paso de Ctrl+Z por cambio; y «Deshacer lo de la IA» también en las fotos que no están a la vista."""
import copy
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import actions.studio as AST  # noqa: E402
import cropview as CV  # noqa: E402
import ratings as RT  # noqa: E402
import studio  # noqa: E402
import studio_ai_core as A  # noqa: E402
import studio_engine as SE  # noqa: E402
import tests.studio_scenes as S  # noqa: E402
from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402
from ai_system import tools as T  # noqa: E402

TOOLS = [a.id for a in AST.DEVELOP]


def wait(cond, t=30):
    t0 = time.time()
    while not cond() and time.time() - t0 < t:
        APP.processEvents()
        time.sleep(0.01)
    return cond()


def call(aid, **params):
    r = AB.call("studio." + aid, params)
    if not r.ok:
        raise AssertionError(f"{aid}: {r.problems or r.code}")
    return r.value


class Registry(unittest.TestCase):
    def test_declared_like_the_rest(self):
        for a in AST.DEVELOP:
            self.assertEqual(a.ai, AST.DEVELOP_AI, a.id)     # abiertas por la sesión de IA (test_ai_tools_views)
            self.assertFalse(a.palette or a.keys, a.id)      # ni en Ctrl+K ni con teclas
            self.assertTrue(a.ai_doc, a.id)
            self.assertIn((a.effect, a.undo), (("none", "none"), ("document", "history")), a.id)
        self.assertFalse(any("export" in i or "delete" in i for i in TOOLS))

    def test_same_ranges_and_names_as_the_window(self):
        self.assertEqual(list(A.RATIOS), CV.RATIOS)
        self.assertEqual((A.PROXY_PX, A.MARKS), (studio.FULL_PX, RT.MARK_KEYS))
        for n in ("LIGHT", "COLOR", "PRESENCE", "TONE_CURVE", "GRADE", "CALIBRATION", "DETAIL", "EFFECTS", "GEOMETRY"):
            self.assertEqual({k: (*c, -100, 100)[:3] for k, c in getattr(AST, n).items()},
                             {k: A.SLIDERS[k][:3] for k in getattr(A, n)}, n)
        self.assertEqual({k: (*c, -100, 100)[:3] for k, c in AST.MASK_ADJ.items()},
                         {k: c[:3] for k, c in A.MASK_ADJ.items()})
        for n in ("BANDS", "CHANNELS", "RATIOS", "GEO_MODES", "BW_STYLES", "MASK_KINDS"):
            self.assertEqual(getattr(AST, n), tuple(getattr(A, n)), n)
        self.assertEqual(AST.GROUPS_DEFAULT, A.GROUPS_DEFAULT)
        seen = set()
        for a in AST.DEVELOP:
            for k, p in a.params.items():
                if k in A.SLIDERS:
                    self.assertEqual((p["min"], p["max"]), A.SLIDERS[k][1:3] if not a.id.startswith("studio.mask.")
                                     else A.MASK_ADJ[k][1:3], (a.id, k))
                    seen.add(k)
        self.assertGreater(len(seen), 45)

    def test_reading_the_list_does_not_load_the_image_engine(self):
        """El puente de agentes pide la lista nada más conectar: cargar OpenCV ahí lo dejaba ocupado."""
        import subprocess
        code = ("import sys, actions as A; A.load_builtin(); "
                "sys.exit(any(m in sys.modules for m in ('cv2', 'studio_engine', 'PySide6')))")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertEqual(subprocess.run([sys.executable, "-c", code], cwd=root, timeout=60).returncode, 0)


class Window(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.photos = os.path.join(self.dir, "fotos")
        self.cfg = os.path.join(self.dir, "cfg")
        os.makedirs(self.photos)
        os.makedirs(os.path.join(self.cfg, "luts"))
        S.save(self.photos, "a.jpg", S.crooked(2.0))
        S.save(self.photos, "b.jpg", S.dark(-1.5), 1.0)
        S.save(self.photos, "c.jpg", S.tinted())
        self.v = studio.StudioView(self.cfg)
        self.v.open_folder(self.photos)
        self.assertTrue(wait(lambda: self.v.cur and self.v.cur.path in self.v._proxy and not self.v.cur.needs_auto_ev))

    def tearDown(self):
        self.v._save_timer.stop()
        self.v.close()
        wait(lambda: False, 0.3)
        shutil.rmtree(self.dir, ignore_errors=True)

    @property
    def s(self):
        return self.v.cur.settings

    def test_all_bound(self):
        self.assertEqual(AB.missing("studio"), [])

    def test_same_by_controls_by_calls_and_without_window(self):
        v, start = self.v, copy.deepcopy(self.s)
        li = next(i for i in range(1, v.lut_cb.count()) if v.lut_cb.itemData(i))
        lut = v.lut_cb.itemText(li)
        # 1. con los controles de la ventana
        v.rows["exposure"].set_value(0.35, emit=True)
        v.rows["shadows"].set_value(25, emit=True)
        v.rows["temp"].set_value(-12, emit=True)
        v.rows["hsl_blue_s"].set_value(-30, emit=True)
        v.rows["grade_sh_hue"].set_value(210, emit=True)
        v.rows["grade_sh_sat"].set_value(8, emit=True)
        v.rows["nr_luma"].set_value(20, emit=True)
        v._set("curve_pts", [[0.0, 0.0], [0.25, 0.22], [1.0, 1.0]], True)
        v.preset_cb.setCurrentIndex(v.preset_cb.findText("LightCraft · Soft Pastel"))
        v.apply_preset(v.preset_cb.currentIndex())
        v.lut_cb.setCurrentIndex(li)
        v.lut_cb.activated.emit(li)
        v.rows["lut_strength"].set_value(45, emit=True)
        v._auto_straighten()
        v.upright("level")
        v.toggle_crop(True)
        v.ratio_cb.setCurrentText("4:5")
        v._ratio_changed()
        v._crop_reset()
        v.toggle_crop(False)
        by_view = copy.deepcopy(self.s)
        # 2. con llamadas, en la ventana; 3. con las mismas, sin ventana
        v.cur.settings = copy.deepcopy(start)
        v._load_controls()
        h = A.Host(self.photos, self.cfg, "a.jpg")
        h.active().settings = copy.deepcopy(start)
        fns = A.handlers(h)
        steps = (("light.set", dict(exposure=0.35, shadows=25)), ("color.set", dict(temp=-12)),
                 ("color.hsl", dict(band="blue", saturation=-30)),
                 ("color.grade", dict(grade_sh_hue=210, grade_sh_sat=8)), ("detail.set", dict(nr_luma=20)),
                 ("curve.set", dict(points="0:0, 25:22, 100:100")), ("preset.apply", dict(name="Soft Pastel")),
                 ("lut.set", dict(name=lut)), ("lut.set", dict(strength=45)),
                 ("geometry.auto", dict(mode="straighten")), ("geometry.auto", dict(mode="level")),
                 ("crop.set", dict(ratio="4:5", orientation="vertical")))
        for aid, kw in steps:
            call(aid, **kw)
            fns["studio." + aid](**kw)
        by_call, alone = self.s, h.active().settings
        self.assertEqual({k: (by_view[k], by_call[k]) for k in by_view if by_view[k] != by_call[k]}, {})
        self.assertEqual(by_call, alone)
        c = A.Ctx(v.cur.path)
        self.assertTrue(np.array_equal(c.render(by_view), A.Ctx(v.cur.path).render(alone)))
        self.assertFalse(np.array_equal(c.render(by_view), c.render(start)))

    def test_every_change_is_one_step_and_the_controls_follow(self):
        n = len(self.v.cur.history)
        start = copy.deepcopy(self.s)
        call("light.set", contrast=30)
        self.assertEqual((len(self.v.cur.history), self.v.rows["contrast"].value()), (n + 1, 30))
        self.assertFalse(call("light.set", contrast=30)["changed"])
        call("bw.set", style="Noir")
        self.assertTrue(self.v.bw_cb.isChecked())
        self.assertEqual(self.v.bw_style.currentText(), "Noir")
        call("crop.set", ratio="1:1")
        self.assertEqual(len(self.v.cur.history), n + 3)
        for _ in range(3):
            self.v.undo()
        self.assertEqual(self.s, start)

    def test_a_bad_call_changes_nothing(self):
        before, n = copy.deepcopy(self.s), len(self.v.cur.history)
        for aid, kw in (("preset.apply", dict(name="no existe")), ("curve.set", dict(points="1:2:3")),
                        ("light.set", {}), ("light.set", dict(photo="zz.jpg", exposure=1)),
                        ("mask.set", dict(index=0, amount=5)), ("photos.apply", dict(photos="b.jpg; zz.jpg")),
                        ("crop.set", dict(ratio="Libre"))):
            with self.assertRaises(A.ToolError, msg=aid):
                call(aid, **kw)
        for aid, kw in (("light.set", dict(exposure=9)), ("light.set", dict(brillo=1)), ("bw.set", dict(style="x")),
                        ("geometry.auto", {})):
            self.assertEqual(AB.call("studio." + aid, kw).code, "invalid_params")
        self.assertEqual((self.s, len(self.v.cur.history)), (before, n))
        self.assertIsNone(self.v.items[1].settings)
        self.assertEqual(self.v.items[1].history, [])

    def test_not_while_the_crop_is_open(self):
        self.v.toggle_crop(True)
        with self.assertRaises(A.ToolError):
            call("crop.set", ratio="1:1")
        self.assertTrue(call("light.set", contrast=5)["changed"])
        self.v.toggle_crop(False)
        self.assertTrue(call("crop.set", ratio="1:1")["changed"])

    def test_read_measure_and_check_do_not_change(self):
        before = json.dumps(self.s, sort_keys=True)
        ids = [p["id"] for p in call("photos.list")["photos"]]
        self.assertEqual(ids, ["a.jpg", "b.jpg", "c.jpg"])
        self.assertAlmostEqual(call("photo.measure")["measures"]["tilt"]["degrees"], -2.0, delta=0.3)
        self.assertGreater(call("photo.read", photo="b.jpg")["settings"]["sliders"]["exposure"], 0.5)
        self.assertIsNone(self.v.items[1].settings)                       # mirarla no la da por abierta
        self.assertIn("issues", call("photo.check"))
        self.assertIn("LightCraft · Moody", call("presets.list", search="moody")["presets"])
        self.assertTrue(call("luts.list")["luts"])
        self.assertEqual(json.dumps(self.s, sort_keys=True), before)

    def test_engine_undoes_the_photos_out_of_sight(self):
        """Con el motor de herramientas: cambiar otra foto cuenta como hecho y «Deshacer lo de la IA» las devuelve."""
        from dataclasses import replace
        real = R.get
        eng = T.ToolEngine(lookup=lambda i: replace(real(i), ai=True) if i in TOOLS else real(i))
        task = eng.task("autonomous")
        call("light.set", photo="b.jpg", contrast=7)                       # algo de antes: se queda
        b, c = self.v.items[1], self.v.items[2]
        mine, start = copy.deepcopy(b.settings), copy.deepcopy(self.s)
        for tool, kw in (("light.set", dict(photo="b.jpg", exposure=1)), ("light.set", dict(contrast=22)),
                         ("photos.apply", dict(photos="b.jpg; c.jpg", groups="light"))):
            r = eng.call(task, "studio." + tool, kw)
            self.assertEqual(r.code, T.DONE, (tool, r.message))
        self.assertEqual(eng.call(task, "studio.light.set", dict(photo="b.jpg", contrast=22)).code, T.NO_CHANGE)
        self.assertEqual((b.settings["contrast"], c.settings["contrast"]), (22, 22))
        self.assertEqual(SE.load(self.photos, c.path)["contrast"], 22)
        self.assertEqual(eng.undo(task), [("studio", True)])
        self.assertEqual((self.s, b.settings), (start, mine))
        self.assertEqual(c.settings["contrast"], 0)
        self.assertEqual(SE.load(self.photos, b.path)["contrast"], 7)
        self.assertEqual(b.history[-1]["contrast"], 22)                    # deshacer es un paso más de su Ctrl+Z

    def test_originals_untouched(self):
        def raw():
            out = []
            for i in self.v.items:
                with open(i.path, "rb") as f:
                    out.append(f.read())
            return out
        was = raw()
        call("photos.match", photos="all")
        call("photos.apply", photos="all", groups="light, geometry")
        self.assertEqual(raw(), was)


if __name__ == "__main__":
    unittest.main()
