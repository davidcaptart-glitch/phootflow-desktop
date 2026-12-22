"""ILLUSTRATION fase 3a: definición de pincel, dinámicas, puntas de imagen, grano y biblioteca (sin Qt)."""
import json
import os
import sys
import tempfile
import unittest
import zipfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)

from draw import brush as BR  # noqa: E402
from draw import dabs as DB  # noqa: E402
from draw import grain as GR  # noqa: E402
from draw import library as DL  # noqa: E402
from draw import tips as TP  # noqa: E402
from draw.input import Sample  # noqa: E402
from draw.paint import Stroke  # noqa: E402
from draw.raster import TileSurface  # noqa: E402


def line(x0, y0, x1, y1, n, p0=1.0, p1=1.0, dt=0.01, **kw):
    return [Sample(x0 + (x1 - x0) * i / (n - 1), y0 + (y1 - y0) * i / (n - 1), p0 + (p1 - p0) * i / (n - 1),
                   t=i * dt, **kw) for i in range(n)]


def paint(brush, samples, seed=1, color="#000000"):
    s = TileSurface()
    st = Stroke(s, brush, color, seed=seed)
    st.add(samples)
    st.end()
    return s


class TestDefinition(unittest.TestCase):
    def test_clean_keeps_unknown_and_fixes(self):
        b, warn = BR.clean({"id": "x", "name": "X", "size": -5, "spacing": 99, "mio": {"a": 1},
                            "dynamics": [{"in": "pressure", "out": "size"}, {"in": "nada", "out": "size"}],
                            "tip": {"kind": "rara"}})
        self.assertEqual(b["size"], 0.5)
        self.assertEqual(b["spacing"], 4.0)
        self.assertEqual(b["mio"], {"a": 1})
        self.assertEqual(len(b["dynamics"]), 1)
        self.assertEqual(b["tip"]["kind"], "round")
        self.assertTrue(any("dinámica" in w for w in warn))
        self.assertTrue(any("punta" in w for w in warn))

    def test_curve(self):
        c = [[0, 0], [0.5, 0.8], [1, 1]]
        self.assertAlmostEqual(BR.eval_curve(c, 0.25), 0.4)
        self.assertAlmostEqual(BR.eval_curve(c, 0.75), 0.9)
        self.assertAlmostEqual(BR.eval_curve(None, 0.3), 0.3)

    def test_preset_based_on(self):
        base = {"id": "a", "name": "A", "size": 10, "tip": {"kind": "round", "hardness": 0.5}, "flow": 0.4}
        pre = {"id": "b", "name": "B", "based_on": "a", "over": {"size": 30, "tip": {"hardness": 1.0}}}
        r = BR.resolve(pre, {"a": base}.get)
        self.assertEqual((r["size"], r["flow"], r["tip"]["hardness"], r["tip"]["kind"]), (30, 0.4, 1.0, "round"))
        self.assertEqual(r["id"], "b")

    def test_phase1_brush_same_dabs(self):
        """Un pincel de la fase 1 (min_size, min_flow) da los mismos toques que antes."""
        d = DB.DabPath({"size": 20, "min_size": 0.0}).add(line(0, 0, 200, 0, 100, 0.1, 1.0))
        self.assertLess(d[0].r, d[-1].r)
        self.assertAlmostEqual(d[-1].r, 10.0, delta=0.5)
        e = DB.DabPath({"size": 20, "dynamics": [{"in": "pressure", "out": "size", "min": 0, "max": 1}]}).add(
            line(0, 0, 200, 0, 100, 0.1, 1.0))
        self.assertEqual([round(x.r, 6) for x in d], [round(x.r, 6) for x in e])


class TestDynamics(unittest.TestCase):
    def test_speed_thins(self):
        b = {"size": 20, "spacing": 0.2, "dynamics": [{"in": "speed", "out": "size", "min": 1, "max": 0.3}],
             "speed_max": 2000}
        slow = DB.DabPath(b).add(line(0, 0, 200, 0, 200, dt=0.05))     # 20 px/s
        fast = DB.DabPath(b).add(line(0, 0, 200, 0, 20, dt=0.001))     # 10 000 px/s
        self.assertGreater(np.mean([d.r for d in slow]), 1.8 * np.mean([d.r for d in fast[3:]]))

    def test_direction_angle(self):
        b = {"size": 20, "dynamics": [{"in": "direction", "out": "angle", "min": 0, "max": 360}]}
        d = DB.DabPath(b).add(line(0, 0, 0, 200, 50))   # hacia abajo = 90°
        self.assertAlmostEqual(d[-1].angle % 360, 90.0, delta=1.0)

    def test_tilt_and_fade(self):
        b = {"size": 20, "dynamics": [{"in": "tilt", "out": "size", "min": 1, "max": 2}]}
        flat = DB.DabPath(b).add(line(0, 0, 100, 0, 20, tilt_x=0.0))
        tilted = DB.DabPath(b).add(line(0, 0, 100, 0, 20, tilt_x=60.0))
        self.assertAlmostEqual(tilted[-1].r / flat[-1].r, 2.0, places=2)
        f = DB.DabPath({"size": 20, "fade_len": 100,
                        "dynamics": [{"in": "fade", "out": "flow", "min": 1, "max": 0}]}).add(line(0, 0, 300, 0, 60))
        self.assertGreater(f[0].flow, 0.9)
        self.assertEqual(f[-1:], []) if not f else self.assertLess(f[-1].flow, f[1].flow)

    def test_random_is_seeded(self):
        b = {"size": 20, "scatter": 1.0, "count": 3, "jitter": {"size": 0.5, "angle": 1.0}}
        a = DB.DabPath(b, seed=7).add(line(0, 0, 200, 0, 40))
        c = DB.DabPath(b, seed=7).add(line(0, 0, 200, 0, 40))
        e = DB.DabPath(b, seed=8).add(line(0, 0, 200, 0, 40))
        self.assertEqual([(d.x, d.y, d.r) for d in a], [(d.x, d.y, d.r) for d in c])
        self.assertNotEqual([(d.x, d.y) for d in a], [(d.x, d.y) for d in e])
        self.assertTrue(any(abs(d.y) > 1 for d in a))   # dispersión fuera de la línea


class TestTipsAndGrain(unittest.TestCase):
    def test_builtin_tips(self):
        for name in TP.BUILTIN_TIPS:
            a, x0, y0 = TP.image_tip_at(100, 100, 20, "builtin:" + name)
            self.assertAlmostEqual(a.shape[0], 43, delta=2)
            self.assertGreater(a.max(), 0.5)
            self.assertAlmostEqual(x0 + a.shape[1] / 2, 100, delta=1)

    def test_image_tip_rotation_and_ratio(self):
        with tempfile.TemporaryDirectory() as t:
            import cv2
            img = np.zeros((64, 64), np.uint8)
            img[28:36, 4:60] = 255          # barra horizontal
            path = os.path.join(t, "barra.png")
            cv2.imwrite(path, img)
            a, _, _ = TP.image_tip_at(50, 50, 30, path)
            b, _, _ = TP.image_tip_at(50, 50, 30, path, angle=90)
            self.assertGreater(a.sum(1).max(), a.sum(0).max())   # horizontal
            self.assertGreater(b.sum(0).max(), b.sum(1).max())   # girada: vertical
            c, _, _ = TP.image_tip_at(50, 50, 30, path, invert=True)
            self.assertGreater(c.mean(), a.mean())

    def test_grain_tileable_and_factor(self):
        for name in GR.BUILTIN:
            t = GR.texture({"name": name, "scale": 1.0})
            self.assertEqual(t.shape, (GR.N, GR.N))
            seam = np.abs(t[0] - t[-1]).mean()
            inside = np.abs(np.diff(t, axis=0)).mean()
            self.assertLess(seam, 3 * inside + 0.02, name)
        f = GR.factor(GR.texture({"name": "paper"}), 1.0, 0, 0, 300, 300)
        self.assertEqual(f.shape, (300, 300))
        np.testing.assert_allclose(f[:, 256:], f[:, :44], atol=1e-6)   # se repite

    def test_grain_eats_ink(self):
        plain = paint({"size": 30, "flow": 0.5}, line(20, 50, 280, 50, 60))
        grain = paint({"size": 30, "flow": 0.5, "grain": {"name": "rough", "depth": 0.9}},
                      line(20, 50, 280, 50, 60))
        a, g = plain.read(0, 0, 300, 100)[..., 3], grain.read(0, 0, 300, 100)[..., 3]
        self.assertLess(g.mean(), 0.85 * a.mean())
        self.assertGreater(g[44:56, 40:260].std(), 2 * a[44:56, 40:260].std() + 5)

    def test_erase_blend(self):
        s = paint({"size": 40}, line(20, 50, 280, 50, 40))
        before = s.read(0, 0, 300, 100)[..., 3].sum()
        st = Stroke(s, {"size": 20, "blend": "erase"}, "#000000")
        st.add(line(150, 0, 150, 100, 20))
        st.end()
        self.assertLess(s.read(0, 0, 300, 100)[..., 3].sum(), before)


class TestLibrary(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.lib = DL.Library(self.t.name)

    def tearDown(self):
        self.t.cleanup()

    def test_builtins_valid_and_paint(self):
        self.assertGreaterEqual(len(self.lib.builtin), 10)
        self.assertEqual(self.lib.warnings, [])
        for b in self.lib.all():
            s = paint(b, line(30, 60, 260, 80, 40, 0.3, 1.0))
            if b.get("blend") == "erase":
                continue
            self.assertGreater(s.read(0, 0, 300, 160)[..., 3].sum(), 0, b["id"])

    def test_phase1_keys_still_there(self):
        for k in ("pf.pencil", "pf.ink", "pf.airbrush", "pf.eraser"):
            self.assertIsNotNone(self.lib.get(k))

    def test_user_overrides_and_restore(self):
        b = dict(self.lib.get("pf.ink"), size=33)
        self.lib.save(b)
        self.assertTrue(self.lib.is_modified("pf.ink"))
        self.assertEqual(DL.Library(self.t.name).get("pf.ink")["size"], 33)
        self.assertTrue(self.lib.delete("pf.ink"))
        self.assertEqual(self.lib.get("pf.ink")["size"], 10)
        self.assertFalse(self.lib.delete("pf.pencil"))   # incluido sin copia: no se borra

    def test_duplicate_preset_favorites(self):
        d = self.lib.duplicate("pf.charcoal")
        self.assertTrue(d["id"].startswith("mio."))
        pr = self.lib.make_preset("pf.charcoal", "Carbón gordo", {"size": 80})
        got = self.lib.get(pr["id"])
        self.assertEqual(got["size"], 80)
        self.assertEqual(got["grain"]["name"], "rough")
        self.assertTrue(self.lib.toggle_favorite(pr["id"]))
        self.lib.used("pf.ink")
        lib2 = DL.Library(self.t.name)
        self.assertEqual([b["id"] for b in lib2.search(favorites=True)], [pr["id"]])
        self.assertEqual(lib2.state["recent"][0], "pf.ink")
        self.assertIn("Lápices", lib2.categories())
        self.assertTrue(any(b["id"] == "pf.graphite" for b in lib2.search("boceto")))

    def test_damaged_json_set_aside(self):
        os.makedirs(self.lib.dir, exist_ok=True)
        with open(os.path.join(self.lib.dir, "malo.json"), "w", encoding="utf-8") as f:
            f.write("{no")
        lib = DL.Library(self.t.name)
        self.assertTrue(os.path.exists(os.path.join(self.lib.dir, "malo.json.dañado")))
        self.assertTrue(lib.warnings)

    def test_pfbrush_round_trip_with_tip(self):
        import cv2
        img = np.zeros((32, 32), np.uint8)
        img[8:24, 8:24] = 255
        src = os.path.join(self.t.name, "punta.png")
        cv2.imwrite(src, img)
        res = self.lib.add_resource(src)
        b = self.lib.save({"name": "Cuadrado", "tip": {"kind": "image", "src": res}, "size": 20})
        out = os.path.join(self.t.name, "x.pfbrush")
        self.assertEqual(self.lib.export([b["id"], "pf.ink"], out), 2)
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
            pk = json.loads(z.read("pack.json"))
        self.assertIn("pack.json", names)
        self.assertTrue(any(n.startswith("recursos/") for n in names))
        self.assertTrue(pk["brushes"][0]["tip"]["src"].startswith("recursos/"))
        other = tempfile.TemporaryDirectory()
        try:
            lib2 = DL.Library(other.name)
            got = lib2.import_file(out)
            self.assertEqual(len(got), 2)
            self.assertTrue(all(g["origin"] == "importado" for g in got))
            self.assertNotEqual(got[1]["id"], "pf.ink")          # no pisa el incluido
            self.assertTrue(os.path.isfile(got[0]["tip"]["src"]))
            s = paint(lib2.get(got[0]["id"]), line(30, 50, 250, 50, 30))
            self.assertGreater(s.read(0, 0, 300, 100)[..., 3].sum(), 0)
        finally:
            other.cleanup()

    def test_import_rejects_traversal(self):
        out = os.path.join(self.t.name, "malo.pfbrush")
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("pack.json", json.dumps({"schema": 1, "brushes": [
                {"id": "m", "name": "Malo", "tip": {"kind": "image", "src": "../../fuera.png"},
                 "grain": {"src": "recursos/x.exe"}}]}))
            z.writestr("recursos/x.exe", b"MZ")
        got = self.lib.import_file(out)
        self.assertEqual(got[0]["tip"]["kind"], "round")
        self.assertIsNone(got[0]["grain"])
        with zipfile.ZipFile(out.replace("malo", "vacio"), "w") as z:
            z.writestr("otra.json", "{}")
        with self.assertRaises(ValueError):
            self.lib.import_file(out.replace("malo", "vacio"))


class TestVectorTool(unittest.TestCase):
    def test_raster_tool_uses_library(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        import vector_paint_tool as VPT

        class Fake:
            cfg_dir = None

            def parent(self):
                return None
        with tempfile.TemporaryDirectory() as t:
            rt = VPT.RasterTool(Fake())
            rt.set_library(DL.Library(t))
            ids = [i for i, _, _ in rt.brush_choices()]
            self.assertIn("pf.charcoal", ids)
            rt.set_brush("ink")                          # clave de la fase 1
            self.assertEqual(rt.brush_key, "ink")
            self.assertEqual(rt.brush["id"], "pf.ink")
            rt.set_brush("pf.eraser_soft")
            self.assertTrue(rt.erase)
            self.assertEqual(rt.brush_key, "pf.eraser_soft")
            rt.set_size(77)
            self.assertEqual(rt.brush["size"], 77)
            rt.reset_brush()
            self.assertEqual(rt.brush["size"], 90)
            self.assertEqual(DL.Library(t).state["recent"][0], "pf.eraser_soft")


if __name__ == "__main__":
    unittest.main()
