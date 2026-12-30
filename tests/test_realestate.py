"""REAL ESTATE STUDIO fase 1 y sus motores compartidos (perspective.py, stack.py). Solo imágenes sintéticas."""
import hashlib
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import derechos as D  # noqa: E402
import perspective as PV  # noqa: E402
import realestate.model as RM  # noqa: E402
import realestate.process as RP  # noqa: E402
import scene_light as SL  # noqa: E402
import realestate.qc as QC  # noqa: E402
import realestate.store as RS  # noqa: E402
import stack as ST  # noqa: E402
import workspaces.registry as R  # noqa: E402


def _room(w=640, h=480) -> np.ndarray:
    """Interior sintético lineal: paredes con textura, marcos verticales y una ventana clara."""
    rng = np.random.default_rng(3)
    img = np.full((h, w, 3), 0.18, np.float32)
    img += (rng.random((h, w, 1)) * 0.04).astype(np.float32)
    for x in range(60, w, 90):
        img[:, x:x + 6] = 0.03
    img[h // 4: h // 2, w // 3: w // 2] = 0.95
    for y in range(40, h, 70):
        img[y:y + 3, :] *= 0.5
    return np.clip(img, 0, 1)


def _srgb8(lin: np.ndarray) -> np.ndarray:
    return (np.clip(lin, 0, 1) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)


def _md5(p):
    with open(p, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


class TestModel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.paths = []
        for i in range(3):
            p = os.path.join(self.tmp, f"foto{i}.png")
            cv2.imwrite(p, np.full((40, 60, 3), 60 * i, np.uint8))
            self.paths.append(p)
        self.doc = RM.new_property("Ático centro", "piso")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_new_and_normalize(self):
        d = RM.normalize({"type": "nave-rara", "status": "x", "facts": {"bedrooms": "tres", "built_m2": 90},
                          "items": [{"kind": "zzz"}, "basura"]})
        self.assertIn(d["type"], RM.TYPES)
        self.assertIn(d["status"], RM.STATUSES)
        self.assertNotIn("bedrooms", d["facts"])       # lo ilegible no se convierte en 0
        self.assertEqual(d["facts"]["built_m2"], 90)
        self.assertEqual(d["items"], [])
        self.assertTrue(self.doc["history"])

    def test_add_by_reference_and_no_duplicates(self):
        added, warns = RM.add_files(self.doc, self.paths + [self.paths[0], os.path.join(self.tmp, "no.png")])
        self.assertEqual(len(added), 3)
        self.assertEqual(len(warns), 1)
        self.assertEqual(RM.item_path(self.doc, added[0]), os.path.abspath(self.paths[0]))
        self.assertEqual(set(RM.links(self.doc).values()), {"ok"})

    def test_derived_contagion_and_origins(self):
        a, b, _ = RM.add_files(self.doc, self.paths)[0]
        RM.set_item(self.doc, a["id"], room="salon")
        out = os.path.join(self.tmp, "hdr.tif")
        shutil.copy(self.paths[0], out)
        h = RM.add_derived(self.doc, out, [a["id"], b["id"]], "photo", {"op": "hdr"})
        self.assertEqual(h["room"], "salon")
        self.assertEqual(h["edit"], "photo")
        self.assertEqual(RM.disclosure(h), "")
        # un resultado nunca vuelve a «original»
        RM.set_item(self.doc, h["id"], edit="original")
        self.assertEqual(RM.item(self.doc, h["id"])["edit"], "photo")
        with self.assertRaises(ValueError):
            RM.add_derived(self.doc, out, [a["id"]], "original", {})
        # staging contagia a lo que sale de él
        st = os.path.join(self.tmp, "staging.png")
        shutil.copy(self.paths[1], st)
        s = RM.add_derived(self.doc, st, [h["id"]], "composite", {"op": "staging"})
        self.assertEqual(RM.disclosure(s), RM.STAGING_DISCLOSURE)
        p2 = os.path.join(self.tmp, "persp.png")
        shutil.copy(self.paths[2], p2)
        p = RM.add_derived(self.doc, p2, [s["id"]], "photo", {"op": "perspective"})
        self.assertEqual(p["edit"], "composite")
        self.assertEqual({o["id"] for o in RM.originals(self.doc, p["id"])}, {a["id"], b["id"]})

    def test_remove_keeps_file_and_records_lost_source(self):
        a, b, _ = RM.add_files(self.doc, self.paths)[0]
        out = os.path.join(self.tmp, "r.png")
        shutil.copy(self.paths[0], out)
        h = RM.add_derived(self.doc, out, [a["id"], b["id"]], "photo", {"op": "hdr"})
        self.assertTrue(RM.remove_item(self.doc, a["id"]))
        self.assertTrue(os.path.isfile(self.paths[0]))
        self.assertEqual(h["derived_from"], [b["id"]])
        self.assertEqual(h["process"]["lost_sources"], ["foto0"])

    def test_links_missing_and_relink(self):
        x = RM.add_files(self.doc, self.paths[:1])[0][0]
        moved = os.path.join(self.tmp, "movida.png")
        os.replace(self.paths[0], moved)
        self.assertEqual(RM.links(self.doc)[x["id"]], "missing")
        RM.relink(self.doc, x["id"], moved)
        self.assertEqual(RM.links(self.doc)[x["id"]], "ok")

    def test_facts_only_verified(self):
        RM.set_fact(self.doc, "bedrooms", "3")
        RM.set_fact(self.doc, "built_m2", "85.5")
        RM.set_fact(self.doc, "price", "no sé")
        self.assertEqual(self.doc["facts"], {"bedrooms": 3, "built_m2": 85.5})
        RM.set_fact(self.doc, "bedrooms", "")
        self.assertNotIn("bedrooms", self.doc["facts"])
        self.assertEqual(len(RM.fact_lines(self.doc)), 1)
        with self.assertRaises(KeyError):
            RM.set_fact(self.doc, "inventado", 1)

    def test_pipeline_and_summary(self):
        steps = RM.pipeline(self.doc)
        self.assertEqual(steps[0]["key"], "property")
        self.assertTrue(any(s["state"] == "unavailable" for s in steps))
        RM.add_files(self.doc, self.paths)
        self.assertEqual(RM.summary(self.doc)["by_kind"]["photo"], 3)


class TestStore(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_save_list_duplicate(self):
        doc = RM.new_property("Casa", "casa")
        res = RS.results_dir(self.cfg, doc["id"])
        p = os.path.join(res, "x.png")
        cv2.imwrite(p, np.zeros((8, 8, 3), np.uint8))
        RM.add_file(doc, p)
        RS.STORE.save(self.cfg, doc)
        rows = RS.STORE.list_projects(self.cfg)
        self.assertEqual(rows[0]["photos"], 1)
        dup = RS.duplicate(self.cfg, doc, "Casa (copia)")
        self.assertNotEqual(dup["id"], doc["id"])
        path = RM.item_path(dup, dup["items"][0])
        self.assertTrue(path.startswith(RS.STORE.project_dir(self.cfg, dup["id"])))
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(len(RS.STORE.list_projects(self.cfg)), 2)

    def test_unique_path_never_overwrites(self):
        a = RS.unique_path(self.cfg, "Salón HDR", ".tif")
        open(a, "wb").close()
        b = RS.unique_path(self.cfg, "Salón HDR", ".tif")
        self.assertNotEqual(a, b)
        self.assertFalse(os.path.exists(b))


class TestPerspective(unittest.TestCase):
    def test_identity(self):
        self.assertTrue(PV.is_identity(PV.params()))
        img = _room()
        out = PV.apply(img, PV.params())
        self.assertEqual(out.shape, img.shape)
        self.assertLess(float(np.abs(out - img).mean()), 1e-3)

    def test_crop_inside_and_report(self):
        p = PV.params({"vertical": 12})
        x0, y0, x1, y1 = PV.crop_rect(640, 480, p)       # en el plano corregido
        self.assertTrue(x1 - x0 > 300 and y1 - y0 > 300)
        rep = PV.proportion_report(640, 480, p)
        self.assertGreater(rep["stretch"], 1.0)
        self.assertEqual(rep["warning"], "")
        self.assertTrue(PV.proportion_report(640, 480, PV.params({"vertical": 30}))["warning"])
        # sin bordes: el recorte no tiene píxeles vacíos
        out = PV.apply(_room() + 0.05, p)
        self.assertGreater(float(out.min()), 0.0)

    def test_auto_level_recovers_roll(self):
        img = _room()
        bad = PV.apply(img, PV.params({"rotate": 3.0, "crop": "none"}))
        r = PV.auto(bad, "level")
        self.assertTrue(r["ok"])
        self.assertAlmostEqual(-r["rotate"], 3.0, delta=0.4)

    def test_auto_vertical_and_guided(self):
        img = _room(800, 600)
        bad = PV.apply(img, PV.params({"vertical": -10.0, "crop": "none"}))
        r = PV.auto(bad, "vertical")
        self.assertTrue(r["ok"])
        self.assertAlmostEqual(r["vertical"], 10.0, delta=1.5)
        g = PV.auto(bad, "vertical", guides=[{"axis": "v", "p": [0.1, 0.1, 0.12, 0.9]}])
        self.assertIn("ok", g)


class TestStack(unittest.TestCase):
    def setUp(self):
        self.scene = _room(480, 360) * 1.5

    def _frames(self, gains):
        def q(x):  # como un JPEG de 8 bits leído en lineal
            return ((_srgb8(x).astype(np.float32) / 255) ** 2.2).astype(np.float32)
        return [q(self.scene * g) for g in gains]

    def test_merge_with_and_without_exif(self):
        fr = self._frames((0.25, 1.0, 4.0))
        for evs in ([-2.0, 0.0, 2.0], None):
            out, rep = ST.hdr([lambda f=f: f for f in fr], evs, {"align": False})
            self.assertEqual(rep["ref"], 1)
            self.assertAlmostEqual(rep["gains"][0], 4.0, delta=0.4)
            self.assertAlmostEqual(rep["gains"][2], 0.25, delta=0.03)
            self.assertLess(rep["ghost"], 0.05)
            self.assertEqual(out.shape, fr[0].shape)
            self.assertLessEqual(float(out.max()), 1.0)
            self.assertLess(float((out >= 0.999).mean()), 0.01)    # la ventana ya no se quema

    def test_align_recovers_shift(self):
        ref = self.scene
        m = np.float32([[1, 0, 6.0], [0, 1, -4.0]])
        moved = cv2.warpAffine(ref, m, (ref.shape[1], ref.shape[0]), borderMode=cv2.BORDER_REFLECT)
        out, h, ok = ST.align(moved, ref)
        self.assertTrue(ok)
        self.assertAlmostEqual(abs(h[0, 2]), 6.0, delta=0.6)
        self.assertLess(float(np.abs(out - ref)[20:-20, 20:-20].mean()), 0.01)

    def test_group_brackets(self):
        shots = [{"path": f"{i}", "time": 100 + i * 0.5, "ev": ev} for i, ev in enumerate((10, 12, 8))]
        shots += [{"path": "suelta", "time": 300, "ev": 10}, {"path": "sin_hora", "time": None, "ev": 9}]
        g = ST.group_brackets(shots)
        self.assertEqual(len(g), 1)
        self.assertEqual(len(g[0]), 3)

    def test_focus_stack(self):
        sharp = _room(320, 240)
        near = sharp.copy()
        far = sharp.copy()
        near[:, 160:] = cv2.GaussianBlur(sharp, (0, 0), 4)[:, 160:]
        far[:, :160] = cv2.GaussianBlur(sharp, (0, 0), 4)[:, :160]
        out, _ = ST.focus_stack([lambda f=f: f for f in (near, far)], {"align": False})
        err = float(np.abs(out - sharp)[10:-10, 10:-10].mean())
        self.assertLess(err, float(np.abs(near - sharp).mean()) * 0.6)

    def test_save_tiff16_never_overwrites(self):
        d = tempfile.mkdtemp()
        try:
            p = ST.save_tiff16(self.scene.clip(0, 1), os.path.join(d, "a.tif"))
            back = cv2.imread(p, cv2.IMREAD_UNCHANGED)
            self.assertEqual(back.dtype, np.uint16)
            with self.assertRaises(FileExistsError):
                ST.save_tiff16(self.scene.clip(0, 1), p)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestProcess(unittest.TestCase):
    """HDR y perspectiva sobre una propiedad: resultados nuevos, originales intactos."""

    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.src = tempfile.mkdtemp()
        scene = _room(400, 300) * 1.5
        self.paths = []
        for i, g in enumerate((0.25, 1.0, 4.0)):
            p = os.path.join(self.src, f"IMG_{i}.png")
            cv2.imwrite(p, cv2.cvtColor(_srgb8(scene * g), cv2.COLOR_RGB2BGR))
            self.paths.append(p)
        self.sums = [_md5(p) for p in self.paths]
        self.doc = RM.new_property("Piso", "piso")
        RS.STORE.save(self.cfg, self.doc)
        self.ids = [x["id"] for x in RM.add_files(self.doc, self.paths)[0]]

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)
        shutil.rmtree(self.src, ignore_errors=True)

    def test_hdr_and_perspective_results(self):
        x = RP.run_hdr(self.cfg, self.doc, self.ids, {"align": False})
        self.assertEqual(x["edit"], "photo")
        self.assertEqual(x["process"]["op"], "hdr")
        self.assertEqual(sorted(x["derived_from"]), sorted(self.ids))
        hp = RM.item_path(self.doc, x)
        self.assertTrue(hp.startswith(RS.results_dir(self.cfg, self.doc["id"])))
        self.assertEqual(cv2.imread(hp, cv2.IMREAD_UNCHANGED).dtype, np.uint16)
        y = RP.run_perspective(self.cfg, self.doc, x["id"], {"vertical": 5})
        self.assertEqual(y["process"]["op"], "perspective")
        self.assertIn("stretch", y["process"]["report"])
        self.assertEqual({o["id"] for o in RM.originals(self.doc, y["id"])}, set(self.ids))
        self.assertEqual([_md5(p) for p in self.paths], self.sums)
        rgb, rep = RP.perspective_preview(RP.load_linear(self.paths[1], 200), PV.params({"vertical": 5}))
        self.assertEqual(rgb.dtype, np.uint8)
        self.assertIn("warning", rep)

    def test_hdr_needs_two(self):
        with self.assertRaises(ValueError):
            RP.run_hdr(self.cfg, self.doc, self.ids[:1])


class TestLighting(unittest.TestCase):
    """Fase 3: ventanas, paredes y cielo (scene_light) y su paso por la propiedad."""

    def _window_scene(self, h=300, w=450):
        rng = np.random.default_rng(3)
        room = np.zeros((h, w, 3), np.float32)
        room[:] = [0.12, 0.10, 0.07]
        room[int(h * 0.7):] = [0.08, 0.06, 0.05]
        room += rng.normal(0, 0.003, room.shape).astype(np.float32)
        view = np.zeros((h, w, 3), np.float32)
        view[:] = [0.3, 0.5, 0.9]
        view[int(h * 0.42):] = [0.2, 0.4, 0.1]
        ys, xs = slice(int(h * 0.2), int(h * 0.6)), slice(int(w * 0.55), int(w * 0.83))
        dark = room * 0.0625
        dark[ys, xs] = view[ys, xs] * 0.6
        bright = room.copy()
        bright[ys, xs] = np.minimum(view[ys, xs] * 9.6, 1)
        return np.clip(bright, 0, 1), np.clip(dark, 0, 1), (ys, xs)

    def test_window_from_dark_frame(self):
        bright, dark, (ys, xs) = self._window_scene()
        m, boxes = SL.window_mask(bright)
        self.assertEqual(len(boxes), 1)
        self.assertGreater(m[ys, xs].mean(), 0.9)
        self.assertLess(m[:40, :100].max(), 0.05)          # la pared no es ventana
        out, rep = SL.window_pull(bright, m, dark, 60)
        self.assertEqual(rep["source"], "dark")
        cy, cx = (ys.start + ys.stop) // 2 + 20, (xs.start + xs.stop) // 2
        self.assertLess(out[cy, cx].max(), 0.9)              # ya no está quemada
        self.assertGreater(out[cy, cx, 1], out[cy, cx, 0])   # se ve lo verde de fuera
        np.testing.assert_allclose(out[20, 20], bright[20, 20], atol=1e-3)   # la sala no cambia
        soft, r2 = SL.window_pull(bright, m, None, 60)
        self.assertEqual(r2["source"], "soften")
        self.assertIn("note", r2)

    def _burnt_room(self):
        """Una pared clara con la ventana: en la toma clara se quema también la pared; en la oscura, nada. (tomas, ventana)."""
        h, w = 400, 600
        rng = np.random.default_rng(5)
        room = np.full((h, w, 3), 0.045, np.float32) * np.array([1.05, 1.0, 0.92], np.float32)
        room[:260, 60:540] = np.array([0.28, 0.265, 0.24], np.float32)
        ys, xs = slice(90, 190), slice(220, 380)
        room[ys, xs] = np.linspace([0.45, 0.85, 1.4], [1.0, 1.05, 1.0], 100, dtype=np.float32)[:, None]
        room[160:190, 250:290] = [0.4, 0.36, 0.33]                   # un edificio oscuro que toca el marco
        return [np.clip(room * k + rng.normal(0, 0.001, room.shape), 0, 1).astype(np.float32) for k in (0.25, 1, 4)], (ys, xs)

    def test_burnt_wall_is_not_window(self):
        (dark, mid, bright), (ys, xs) = self._burnt_room()
        tone = lambda im, y, x: im[y - 5:y + 5, x - 5:x + 5].mean((0, 1)) / im[y - 5:y + 5, x - 5:x + 5].mean()   # noqa: E731
        m0, _ = SL.window_mask(bright)
        self.assertGreater((m0 > 0.5).mean(), 0.3)                   # sin la toma oscura no se puede saber
        for lin in (mid, bright):
            m, boxes = SL.window_mask(lin, dark=dark)
            self.assertEqual(len(boxes), 1)
            self.assertAlmostEqual(float((m > 0.5).mean()), 100 * 160 / 240000, delta=0.008)
            out, _ = SL.interior(lin, {"windows": True, "walls": 60}, dark)
            near, far = out[130, 195:205].mean(0), out[130, 80:90].mean(0)            # la pared, a 20 y a 140 px de la ventana
            self.assertLess(np.abs(near - far).max(), 0.03)                          # sin cerco
            self.assertLess(abs(SL.luma(out)[130, 195:205].mean() / SL.luma(lin)[130, 195:205].mean() - 1), 0.02)
            np.testing.assert_allclose(tone(out, 115, 340), tone(dark, 115, 340), atol=0.02)     # el cielo, con el tono de fuera
            y = SL.luma(out)[110:155, 300:370].mean(1)
            self.assertTrue((np.diff(y[::10]) > 0).all(), "lo más claro de fuera sigue siendo lo más claro")

    def test_walls_never_touch_the_view(self):
        (dark, mid, _), (ys, xs) = self._burnt_room()
        a, _ = SL.interior(mid, {"windows": True, "walls": 0}, dark)
        b, _ = SL.interior(mid, {"windows": True, "walls": 100}, dark)
        np.testing.assert_allclose(b[110:150, 240:360], a[110:150, 240:360], atol=0.01)
        self.assertGreater(np.abs(b[230, 300] - a[230, 300]).max(), 0.005)

    def test_no_window_no_change(self):
        room = np.full((200, 300, 3), 0.2, np.float32)
        m, boxes = SL.window_mask(room)
        self.assertEqual(boxes, [])
        out, rep = SL.window_pull(room, m, None)
        np.testing.assert_allclose(out, room)

    def test_walls_neutral_by_zones(self):
        h, w = 300, 450
        t = np.linspace(0, 1, w, dtype=np.float32)[None, :, None]
        light = np.array([1.25, 1.0, 0.65], np.float32) * (1 - t) + np.array([0.9, 1.0, 1.2], np.float32) * t
        img = np.clip(np.full((h, w, 3), 0.2, np.float32) * light, 0, 1)
        out, rep = SL.wall_neutral(img, 100)
        self.assertGreater(rep["measured"], 0.5)
        for x in (20, w - 20):                               # cálida a un lado, fría al otro: las dos se arreglan
            before = abs(np.log(img[50, x, 2] / img[50, x, 0]))
            after = abs(np.log(out[50, x, 2] / out[50, x, 0]))
            self.assertLess(after, before * 0.5)
        self.assertAlmostEqual(float(SL.luma(out).mean()), float(SL.luma(img).mean()), places=3)
        same, r0 = SL.wall_neutral(img, 0)
        np.testing.assert_allclose(same, img)

    def test_sky_replace(self):
        img = np.full((200, 300, 3), 0.15, np.float32)
        img[:70] = [0.85, 0.87, 0.9]
        m = SL.sky_mask(img)
        self.assertGreater(m[:60].mean(), 0.8)
        self.assertLess(m[120:].max(), 0.05)
        out, rep = SL.replace_sky(img, m, "clear")
        self.assertGreater(out[20, 150, 2], out[20, 150, 0] * 2)    # azul
        np.testing.assert_allclose(out[150], img[150], atol=1e-4)    # el suelo no cambia
        none, r = SL.replace_sky(np.full((100, 100, 3), 0.15, np.float32), np.zeros((100, 100), np.float32), "clear")
        self.assertIn("note", r)

    def test_results_in_property(self):
        cfg, src = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        self.addCleanup(shutil.rmtree, src, True)
        bright, dark, _ = self._window_scene()
        bright[:40], dark[:40] = [0.85, 0.87, 0.9], [0.85, 0.87, 0.9]      # una franja de cielo arriba
        paths = []
        for n, a in (("oscura", dark), ("clara", bright)):
            p = os.path.join(src, n + ".png")
            cv2.imwrite(p, cv2.cvtColor(_srgb8(a), cv2.COLOR_RGB2BGR))
            paths.append(p)
        sums = [_md5(p) for p in paths]
        doc = RM.new_property("Piso", "piso")
        ids = [x["id"] for x in RM.add_files(doc, paths)[0]]
        self.assertEqual(RP.dark_candidates(doc, ids[1]), [])       # sin EXIF no hay serie: nada se mezcla
        h = RP.run_hdr(cfg, doc, ids[::-1], {"align": False})
        self.assertEqual(RP.dark_candidates(doc, h["id"]), ids)     # la más oscura primero
        x = RP.run_lighting(cfg, doc, ids[1], {"dark": ids[0], "walls": 50})
        self.assertEqual(x["edit"], "photo")
        self.assertEqual(x["process"]["op"], "lighting")
        self.assertEqual(x["derived_from"], [ids[1], ids[0]])
        self.assertEqual(x["process"]["report"]["windows"]["source"], "dark")
        y = RP.run_lighting(cfg, doc, x["id"], {"windows": False, "walls": 0, "sky": "clear"})
        self.assertEqual(y["edit"], "composite")                    # otro cielo = composición, con su aviso
        self.assertEqual(RM.disclosure(y), RM.DISCLOSURE["composite"])
        z = RP.run_lighting(cfg, doc, h["id"], {"windows": False, "sky": "clear", "sky_amount": 0})
        self.assertEqual(z["edit"], "photo")                        # sin cielo cambiado no es composición
        with self.assertRaises(FileNotFoundError):
            RP.run_lighting(cfg, doc, ids[1], {"sky": "image", "sky_path": os.path.join(src, "no.jpg")})
        self.assertEqual([_md5(p) for p in paths], sums)
        self.assertEqual(next(s for s in RM.pipeline(doc) if s["key"] == "process")["state"], "done")
        rgb, rep = RP.lighting_preview(doc, RP.load_linear(paths[1], 200), {"dark": ids[0]})
        self.assertEqual(rgb.dtype, np.uint8)
        self.assertIn("windows", rep)


def _wait(v):
    while v.jobs:
        jobs = list(v.jobs)
        if jobs:
            jobs[0].wait(50)
        app.processEvents()
    app.processEvents()


class TestLightingView(unittest.TestCase):
    def test_page(self):
        from realestate.view import RealEstateView
        cfg, src = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        self.addCleanup(shutil.rmtree, src, True)
        bright, dark, _ = TestLighting()._window_scene()
        bright, dark = bright.copy(), dark.copy()
        bright[:40], dark[:40] = [0.85, 0.87, 0.9], [0.85, 0.87, 0.9]      # una franja de cielo arriba
        paths = []
        for n, a in (("oscura", dark), ("clara", bright)):
            p = os.path.join(src, n + ".png")
            cv2.imwrite(p, cv2.cvtColor(_srgb8(a), cv2.COLOR_RGB2BGR))
            paths.append(p)
        doc = RM.new_property("Luz", "piso")
        ids = [x["id"] for x in RM.add_files(doc, paths)[0]]
        h = RP.run_hdr(cfg, doc, ids, {"align": False})
        RS.STORE.save(cfg, doc)
        v = RealEstateView(cfg, None)
        v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
        msgs = []
        v._info = msgs.append
        v._set_doc(doc)
        v.show_section("lighting")
        _wait(v)
        i = v.lt_photo.findData(h["id"])
        v.lt_photo.setCurrentIndex(i)
        v._light_load()
        _wait(v)
        self.assertEqual(v.lt_dark.currentData(), ids[0])        # la toma oscura de la serie, propuesta
        v.lt_sky.setCurrentIndex(v.lt_sky.findData("clear"))
        v._light_render()
        _wait(v)
        self.assertIn(RM.DISCLOSURE["composite"], v.lt_warn.text())
        n0 = len(v.doc["items"])
        v.run_lighting()
        _wait(v)
        self.assertEqual(msgs, [])
        self.assertEqual(len(v.doc["items"]), n0 + 1)
        self.assertEqual(v.doc["items"][-1]["edit"], "composite")
        v.undo()
        self.assertEqual(len(v.doc["items"]), n0)
        v.shutdown()
        v.deleteLater()


class TestWorkspace(unittest.TestCase):
    def test_registered_and_functional(self):
        R.load_builtin()
        self.assertNotIn("realestate.workspace", R.load_errors())
        w = R.get("real-estate")
        self.assertIsNotNone(w)
        self.assertTrue(w.functional)
        self.assertEqual(w.product, "WS-REAL-ESTATE")
        self.assertEqual(w.grant, D.WS_REAL_ESTATE_ACCESS)
        self.assertIn(D.WS_REAL_ESTATE_ACCESS, [g[0] for g in D.GRANTS])

    def test_view_smoke(self):
        from realestate.view import RealEstateView
        cfg = tempfile.mkdtemp()
        try:
            v = RealEstateView(cfg, None)
            v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)   # nunca los del equipo
            msgs = []
            v._info = msgs.append
            v._ask = lambda t: True
            doc = RM.new_property("Prueba", "casa")
            RS.STORE.save(cfg, doc)
            v._set_doc(doc)
            for key in ("panel", "property", "photos", "selection", "hdr", "perspective"):
                v.show_section(key)
                app.processEvents()
                self.assertEqual(v.frame.current(), key)
            v.f_facts["bedrooms"].setText("4")
            v._set_fact("bedrooms")
            self.assertEqual(v.doc["facts"], {"bedrooms": 4})
            v.f_facts["bedrooms"].setText("muchos")
            v._set_fact("bedrooms")
            self.assertEqual(v.doc["facts"], {"bedrooms": 4})   # lo ilegible no borra el dato
            self.assertTrue(msgs)
            v.hist.merge_s = 0      # cambios seguidos del mismo dato se funden en un paso; aquí no
            v.f_facts["bedrooms"].setText("")
            v._set_fact("bedrooms")
            self.assertEqual(v.doc["facts"], {})
            v.undo()
            self.assertEqual(v.doc["facts"], {"bedrooms": 4})
            v.save_now()
            self.assertEqual(RS.STORE.load(cfg, doc["id"])["facts"], {"bedrooms": 4})
            v.shutdown()
            v.deleteLater()
        finally:
            shutil.rmtree(cfg, ignore_errors=True)


class TestSelection(unittest.TestCase):
    """Fase 2: control de calidad, propuesta de selección y lista de tomas."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        base = _room(900, 600)
        imgs = {"buena": base, "gemela": base * 1.01,
                "torcida": PV.apply(base, PV.params({"rotate": 3.0})),
                "blanda": cv2.GaussianBlur(base, (0, 0), 4),
                "quemada": np.clip(base * 3.5, 0, 1)}
        self.doc = RM.new_property("Selección", "piso")
        self.ids = {}
        for name, lin in imgs.items():
            p = os.path.join(self.tmp, name + ".png")
            cv2.imwrite(p, cv2.cvtColor(_srgb8(lin), cv2.COLOR_RGB2BGR))
            self.ids[name] = RM.add_file(self.doc, p)["id"]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_measure_cached_and_issues(self):
        self.assertEqual(QC.measure_all(self.doc), 5)
        self.assertEqual(QC.measure_all(self.doc), 0)                   # caché por firma del archivo
        iss = QC.issues(self.doc)
        self.assertEqual(iss[self.ids["buena"]], ["small", "twin"])
        self.assertIn("tilt", iss[self.ids["torcida"]])
        self.assertIn("soft", iss[self.ids["blanda"]])
        self.assertIn("burnt", iss[self.ids["quemada"]])
        self.assertEqual(QC.twins(self.doc), [[self.ids["buena"], self.ids["gemela"]]])
        self.assertEqual(QC.FIX["tilt"], "perspective")

    def test_hdr_sources_are_not_judged_by_exposure_or_twins(self):
        QC.measure_all(self.doc)
        out = os.path.join(self.tmp, "hdr.png")
        shutil.copy(RM.item_path(self.doc, RM.item(self.doc, self.ids["buena"])), out)
        RM.add_derived(self.doc, out, [self.ids["buena"], self.ids["gemela"], self.ids["quemada"]], "photo",
                       {"op": "hdr"})
        iss = QC.issues(self.doc)
        self.assertNotIn("burnt", iss[self.ids["quemada"]])
        self.assertEqual(QC.twins(self.doc), [])

    def test_suggest_respects_manual_choice(self):
        QC.measure_all(self.doc)
        RM.set_item(self.doc, self.ids["blanda"], pick="yes")            # la quiere aunque esté blanda
        sug = QC.suggest_picks(self.doc)
        self.assertNotIn(self.ids["blanda"], sug)
        self.assertEqual({sug[self.ids["buena"]], sug[self.ids["gemela"]]}, {"yes", "no"})
        n = QC.apply_picks(self.doc, sug)
        self.assertEqual(n, len(sug))
        self.assertTrue(all(x["pick"] for x in RM.items(self.doc, "photo")))
        steps = {s["key"]: s["state"] for s in RM.pipeline(self.doc)}
        self.assertEqual(steps["selection"], "done")
        # nada se ha movido ni borrado
        self.assertEqual(sum(os.path.isfile(RM.item_path(self.doc, x)) for x in self.doc["items"]), 5)

    def test_pick_compat_and_set_item(self):
        x = RM._item({"asset": "a", "selected": True})             # guardada antes de la fase 2
        self.assertEqual((x["pick"], x["selected"]), ("yes", True))
        RM.set_item(self.doc, self.ids["buena"], selected=False)
        self.assertEqual(RM.item(self.doc, self.ids["buena"])["pick"], "")

    def test_coverage_uses_verified_facts(self):
        shots = QC.load_shots()
        self.assertIn("piso", shots)
        for k in ("buena", "gemela"):
            RM.set_item(self.doc, self.ids[k], room="dormitorio")
        RM.set_item(self.doc, self.ids["torcida"], room="salon")
        dorm = next(r for r in QC.coverage(self.doc, shots) if r["room"] == "dormitorio")
        self.assertEqual((dorm["need"], dorm["have"], dorm["from_fact"]), (1, 2, False))
        RM.set_fact(self.doc, "bedrooms", 3)
        dorm = next(r for r in QC.coverage(self.doc, shots) if r["room"] == "dormitorio")
        self.assertEqual((dorm["need"], dorm["ok"], dorm["from_fact"]), (3, False, True))
        RM.set_item(self.doc, self.ids["gemela"], pick="no")             # las descartadas no cuentan
        RM.set_item(self.doc, self.ids["buena"], pick="yes")
        dorm = next(r for r in QC.coverage(self.doc, shots) if r["room"] == "dormitorio")
        self.assertEqual(dorm["have"], 1)
        self.assertTrue(any(r["room"] == "cocina" for r in QC.missing(self.doc, shots)))

    def test_propose_rooms_never_overwrites(self):
        RM.set_item(self.doc, self.ids["buena"], room="cocina")

        class FakeAI:
            def scores(self, rgb):
                return {"salon": 0.8, "cocina": 0.2}
        n = QC.propose_rooms(self.doc, FakeAI())
        self.assertEqual(n, 4)
        self.assertEqual(RM.item(self.doc, self.ids["buena"])["room"], "cocina")
        x = RM.item(self.doc, self.ids["blanda"])
        self.assertEqual((x["room"], x["room_auto"]), ("salon", True))

    def test_room_texts_shipped(self):
        import json
        self.assertTrue(QC.rooms_available())
        with open(os.path.splitext(QC.ROOM_EMB)[0] + ".json", encoding="utf-8") as fh:
            keys = json.load(fh)["keys"]
        emb = np.load(QC.ROOM_EMB)
        self.assertEqual(emb.shape, (len(keys), 512))
        self.assertTrue(set(keys) <= set(RM.ROOMS) - {""})
        self.assertTrue(np.allclose(np.linalg.norm(emb, axis=1), 1, atol=1e-3))

    def test_view_selection(self):
        from realestate.view import RealEstateView
        cfg = tempfile.mkdtemp()
        try:
            v = RealEstateView(cfg, None)
            v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
            v._info = lambda t: None
            RS.STORE.save(cfg, self.doc)
            v._set_doc(self.doc)
            v.show_section("selection")
            v.run_qc()
            while v.jobs:
                jobs = list(v.jobs)
                if jobs:
                    jobs[0].wait(50)
                app.processEvents()
            app.processEvents()
            self.assertTrue(all(x["qc"].get("sig") for x in v.doc["items"]))
            self.assertEqual(v.sel_list.count(), 5)
            v.sel_list.item(0).setSelected(True)
            v.set_pick("no")
            self.assertEqual(RM.item(v.doc, v.sel_list.item(0).data(Qt.UserRole))["pick"], "no")
            v.apply_suggestion()
            self.assertTrue(all(x["pick"] for x in v.doc["items"]))
            self.assertGreater(v.cov_list.count(), 3)
            v.undo()
            v.shutdown()
            v.deleteLater()
        finally:
            shutil.rmtree(cfg, ignore_errors=True)


class TestSpacePanel(unittest.TestCase):
    """Barra izquierda, la foto en el centro y el panel del espacio a la derecha (docs/estilo_comun.md §6)."""

    def test_panel(self):
        from realestate.view import RealEstateView
        cfg = tempfile.mkdtemp()
        v = RealEstateView(cfg, None)
        try:
            v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
            v._info = lambda _t: None
            v._set_doc(RM.new_property("Piso A", "piso"))
            v.show_section("property")
            v._refresh_side()
            self.assertEqual(v.props.b_next.text(), "")             # aquí mismo se rellena la ficha
            files = []
            for i in range(3):
                files.append(os.path.join(cfg, f"f{i}.jpg"))
                cv2.imwrite(files[-1], np.full((60, 90, 3), 90 + 40 * i, np.uint8))
            RM.add_files(v.doc, files)
            for x, room in zip(v.doc["items"], ("salon", "salon", "cocina")):
                x["room"] = room
            v.show_section("photos")
            v._refresh_side()
            self.assertFalse(v.props.pages["photos"].isHidden())
            self.assertTrue(v.props.pages["hdr"].isHidden())        # cada página, sus ajustes
            self.assertIn("Analizar las fotos", v.props.b_next.text())
            self.assertEqual(v.rooms.count(), 2)
            v.ph_list.item(0).setSelected(True)
            v._refresh_side()
            self.assertEqual(v.props.facts["room"].text(), "Salón · 2 fotos")
            kitchen = next(v.rooms.item(i) for i in range(2) if v.rooms.item(i).data(Qt.UserRole) == "cocina")
            v._room_clicked(kitchen)                                # solo las de la cocina; otra vez, todas
            self.assertEqual(v.ph_list.count(), 1)
            v._refresh_side()
            v._room_clicked(next(v.rooms.item(i) for i in range(2) if v.rooms.item(i).data(Qt.UserRole) == "cocina"))
            self.assertEqual(v.ph_list.count(), 3)
            for x in v.doc["items"]:
                x["pick"], x["qc"] = "yes", {"sig": [1], "vertical": 0.2, "sharp": 5, "burnt": 0, "dark": 0}
            crooked = v.doc["items"][1]
            crooked["qc"]["vertical"] = -3.0
            v._refresh_side()
            self.assertIn("Enderezar verticales", v.props.b_next.text())
            v.props._run_next()                                     # abre Perspectiva con la foto torcida
            self.assertEqual((v.frame.current(), v._persp_src), ("perspective", crooked["id"]))
            v._refresh_side()
            self.assertEqual(v.props.facts["verticals"].text(), "Caen 3,0°")
            v._set_doc(None)
            v._refresh_side()
            self.assertEqual(v.props.b_next.text(), "")
            v.shutdown()
            v.deleteLater()
        finally:
            shutil.rmtree(cfg, ignore_errors=True)


class TestAsNewUser(unittest.TestCase):
    """Repaso como usuario nuevo: botones sin nada elegido, resultados que llegan con otra propiedad abierta."""

    def test_buttons_and_late_results(self):
        from PySide6.QtWidgets import QPushButton

        from realestate.view import RealEstateView
        cfg = tempfile.mkdtemp()
        v = RealEstateView(cfg, None)
        try:
            v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
            msgs = []
            v._info = msgs.append

            def btn(page, text):
                places = [v.frame.page(page)] + ([v.sides[page]] if page in v.sides else [])   # página o panel
                return next(b for w in places for b in w.findChildren(QPushButton) if b.text().strip() == text)
            a, b = RM.new_property("Piso A", "piso"), RM.new_property("Piso B", "piso")
            for d in (a, b):
                RS.STORE.save(cfg, d)
            v._set_doc(a)
            v.show_section("perspective")
            self.assertFalse(v.b_persp.isEnabled())                 # sin fotos no hay nada que corregir
            self.assertIn("Añade antes fotos", v.pp_why.text())
            self.assertFalse(v.b_hdr.isEnabled())
            v.run_qc()
            self.assertIn("Añade antes fotos", msgs[-1])
            p = os.path.join(cfg, "sala.jpg")
            cv2.imwrite(p, np.full((60, 90, 3), 120, np.uint8))
            RM.add_files(a, [p])
            v._after_add(a["items"], [])
            v.show_section("photos")
            self.assertFalse(btn("photos", "Abrir en Studio").isEnabled())
            v.ph_list.item(0).setSelected(True)
            self.assertTrue(btn("photos", "Abrir en Studio").isEnabled())
            self.assertFalse(btn("photos", "HDR con las elegidas").isEnabled())
            v.save_now()
            # termina un HDR de A con B abierta: queda en A y se dice; B no cambia
            x = dict(a["items"][0], id="hdr1", name="sala HDR")
            v._set_doc(b)
            a["items"].append(x)
            v._hdr_done(x, a)
            self.assertIn("Piso A", msgs[-1])
            self.assertEqual(v.doc["items"], [])
            self.assertEqual(len(RS.STORE.load(cfg, a["id"])["items"]), 2)
            # la vista previa que llega tarde no tapa a la última pedida
            v._hdr_gen = 5
            v._hdr_shown((np.zeros((4, 4, 3), np.uint8), {"ref": 0, "aligned": []}), 4)
            self.assertIsNone(v.hdr_view.img)
        finally:
            v.shutdown()
            v.deleteLater()
            shutil.rmtree(cfg, ignore_errors=True)


class TestViewKit(unittest.TestCase):
    """La vista sigue docs/estilo_comun.md: el kit común, sin QSS ni colores de interfaz propios."""

    def test_no_stylesheets_or_hex(self):
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "realestate", "view.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("setStyleSheet", src)
        self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}", src))
        self.assertNotRegex(src, r"\bre(Bar|Nav|Name|Title|Warn|Empty|Step)\b")

    def test_built_with_kit(self):
        import workspaces.view_kit as VK
        from realestate.view import RealEstateView
        cfg = tempfile.mkdtemp()
        try:
            v = RealEstateView(cfg, None)
            v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
            self.assertIsInstance(v.frame, VK.WorkspaceFrame)
            self.assertEqual(v.frame.keys()[:7], ["panel", "property", "photos", "selection", "hdr", "perspective",
                                                  "lighting"])
            self.assertTrue(v.frame.is_locked("staging"))           # del catálogo: se ve, no se pulsa
            self.assertEqual(v.frame.current(), "panel")
            self.assertFalse(v.nav.item(1).flags() & Qt.ItemIsEnabled)   # sin propiedad, la ficha apagada
            v.show_section("staging")
            self.assertEqual(v.frame.current(), "panel")
            doc = RM.new_property("Kit", "piso")
            RS.STORE.save(cfg, doc)
            v._set_doc(doc)
            self.assertTrue(v.nav.item(1).flags() & Qt.ItemIsEnabled)
            v.shutdown()
            v.deleteLater()
        finally:
            shutil.rmtree(cfg, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
