"""COMIDA (FOOD STUDIO, D-360): el motor con un plato sintético (nunca fotos reales). La ventana, en test_food_view."""
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402

import food_synth as S  # noqa: E402

import food.crops as FC  # noqa: E402
import food.deliver as FD  # noqa: E402
import food.enhance as FE  # noqa: E402
import food.model as FM  # noqa: E402


class _Base(unittest.TestCase):
    def setUp(self):
        QApplication.instance() or QApplication([])
        self.tmp = tempfile.mkdtemp(prefix="pf_food_")
        FE.forget()
        self._fn = FE.subject_fn
        FE.subject_fn = S.plate_alpha
        self.photo = S.make(os.path.join(self.tmp, "Hamburguesa.jpg"))

    def tearDown(self):
        FE.subject_fn = self._fn
        FE.forget()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestEngine(_Base):
    def test_finds_crumbs_and_stain_and_keeps_what_touches_food(self):
        an = FE.analyze(self.photo)
        self.assertTrue(an["plate"])
        spots = an["spots"]
        far = [s for s in spots if not s["near_food"]]
        self.assertEqual(sum(1 for s in far if s["kind"] == "crumb"), len(S.CRUMBS))
        self.assertEqual(sum(1 for s in far if s["kind"] == "stain"), 1)
        near = [s for s in spots if s["near_food"]]
        self.assertEqual(len(near), 1)
        self.assertTrue(near[0]["keep"], "lo pegado a la comida se deja: lo quitas tú")
        u, v = S.CRUMB_NEAR[0] / S.W, S.CRUMB_NEAR[1] / S.H
        self.assertLess(abs(near[0]["u"] - u) + abs(near[0]["v"] - v), 0.02)

    def test_proposals_say_what_was_seen(self):
        an = FE.analyze(self.photo)
        plan = FE.propose(FM.empty_plan(), an)
        self.assertTrue(plan["on"]["clean"] and plan["on"]["light"] and plan["on"]["color"])
        self.assertTrue(plan["on"]["texture"] and plan["on"]["background"])
        self.assertFalse(plan["on"]["straighten"])
        tx = FE.texts(an, plan)
        self.assertEqual(tx["clean"], f"{len(S.CRUMBS)} migas y una mancha")
        self.assertEqual(tx["light"], "Estaba oscura")
        self.assertEqual(tx["color"], "Tenía un tono verdoso")
        self.assertEqual(tx["texture"], "Solo en la comida")
        again = FE.propose(dict(plan, on=dict(plan["on"], light=False)), an)
        self.assertFalse(again["on"]["light"], "lo que tú cambias manda: no se vuelve a proponer")

    def test_clean_removes_spots_but_never_touches_food(self):
        an = FE.analyze(self.photo)
        plan = FE.propose(FM.empty_plan(), an)
        only = FM.clean_plan(dict(plan, on={k: k == "clean" for k in FM.STEPS}))
        before = FE.render(self.photo, FM.empty_plan(), 800)
        after = FE.render(self.photo, only, 800)
        f = 800 / S.W
        x, y = round(S.STAIN[0] * f), round(S.STAIN[1] * f)
        self.assertGreater(after[y, x, 1], before[y, x, 1] + 0.3, "la mancha roja ya no está")
        cx, cy = round(S.CRUMBS[0][0] * f), round(S.CRUMBS[0][1] * f)
        self.assertGreater(after[cy, cx].mean(), before[cy, cx].mean() + 0.15)
        nx, ny = round(S.CRUMB_NEAR[0] * f), round(S.CRUMB_NEAR[1] * f)
        self.assertLess(np.abs(after[ny, nx] - before[ny, nx]).max(), 0.02, "la que parece de la comida se queda")
        food = FE.masks(self.photo)["food"]
        import cv2
        fm = cv2.resize(food, (after.shape[1], after.shape[0])) > 0.5
        self.assertLess(np.abs(after - before)[fm].max(), 0.02, "la comida no se toca")

    def test_levels_and_strong_warning(self):
        an = FE.analyze(self.photo)
        plan = FE.propose(FM.empty_plan(), an)
        imgs = {lv: FE.render(self.photo, plan, 400, lv) for lv in FM.LEVELS}
        import cv2
        fm = cv2.resize(FE.masks(self.photo)["food"], (400, 300)) > 0.5
        sat = {k: float(np.std(v, axis=2)[fm].mean()) for k, v in imgs.items()}
        self.assertLess(sat["recommended"], sat["strong"])
        self.assertTrue(FE.warnings(dict(plan, level="strong")))
        self.assertEqual(FE.warnings(dict(plan, level="recommended")), [])

    def test_problems_blurry_and_small(self):
        sharp = FE.problems(FE.analyze(self.photo))
        self.assertEqual([p["kind"] for p in sharp], ["small"])
        self.assertIn("1600 px", sharp[0]["text"])
        blurry = S.make(os.path.join(self.tmp, "movida.jpg"), blur=4)
        self.assertIn("blurry", [p["kind"] for p in FE.problems(FE.analyze(blurry))])

    def test_new_background_is_a_montage(self):
        plan = FM.empty_plan()
        self.assertFalse(FM.is_montage(plan))
        for k, (_n, montage) in FM.BACKGROUNDS.items():
            p = FM.clean_plan(dict(plan, on=dict(plan["on"], background=True), bg=dict(plan["bg"], kind=k,
                                                                                        photo=self.photo)))
            self.assertEqual(FM.is_montage(p), montage, k)
            out = FE.render(self.photo, p, 300)
            self.assertEqual(out.shape[2], 3)
        self.assertIn("montaje", FE.warnings(FM.clean_plan(dict(plan, on=dict(plan["on"], background=True),
                                                                 bg=dict(plan["bg"], kind="slate"))))[0])

    def test_straighten_moves_the_spots_with_the_photo(self):
        plan = FM.empty_plan()
        plan["angle"] = 3.0
        plan["on"]["straighten"] = True
        plan["spots"] = [{"id": "a", "u": 0.5, "v": 0.5, "r": 0.01, "kind": "crumb", "near_food": False,
                          "keep": False}]
        rot = FE._rotate_spots(plan["spots"], 3.0, (1000, 800), (900, 700))
        self.assertAlmostEqual(rot[0]["u"], 0.5, places=3)
        out = FE.render(self.photo, plan, 400)
        self.assertLess(out.shape[1], 400)


class TestCrops(unittest.TestCase):
    def test_plate_fits_or_is_reported(self):
        subj = (0.15, 0.25, 0.85, 0.8)          # un plato ancho
        res = {}
        for d in FC.DESTS:
            b, cut = FC.box(1600, 1200, subj, d)
            x0, y0, x1, y1 = b
            rw, rh = FC.DESTS[d][1]
            self.assertAlmostEqual((x1 - x0) / (y1 - y0), rw / rh, delta=0.02)
            self.assertTrue(0 <= x0 < x1 <= 1600 and 0 <= y0 < y1 <= 1200)
            res[d] = {"box": b, "cut": cut}
        self.assertFalse(res["menu"]["cut"])
        self.assertFalse(res["web"]["cut"])
        self.assertTrue(res["story"]["cut"])
        notes = FC.notes(res)
        self.assertIn("«Historia»", notes[0]["title"])
        self.assertEqual(notes[0]["action"], "options")

    def test_print_size(self):
        big = FC.notes({"menu": {"box": (0, 0, 3000, 3000), "cut": False}})
        self.assertEqual(big[0]["kind"], "ok")
        self.assertIn("25 cm", big[0]["title"])
        small = FC.notes({"menu": {"box": (0, 0, 900, 900), "cut": False}})
        self.assertEqual(small[0]["kind"], "warn")
        self.assertIn("7,6 cm", small[0]["text"])

    def test_text_room_puts_plate_low(self):
        subj = (0.35, 0.35, 0.65, 0.6)
        (x0, y0, x1, y1), _ = FC.box(1600, 1200, subj, "social", {"text": True})
        self.assertGreater((subj[1] * 1200 - y0) / (y1 - y0), 0.3)


class TestModelAndDelivery(_Base):
    def _doc(self):
        doc = FM.new_project("Carta de otoño")
        FM.add_photos(doc, [self.photo, self.photo])
        self.assertEqual(len(doc["photos"]), 1, "la misma foto no se añade dos veces")
        p2 = S.make(os.path.join(self.tmp, "Patatas.jpg"), dark=1.0, cast=(0, 0, 0))
        FM.add_photos(doc, [p2])
        an = FE.analyze(self.photo)
        doc["photos"][0]["plan"] = FE.propose(FM.empty_plan(), an)
        return doc

    def test_write_four_sizes_without_overwriting_others(self):
        doc = self._doc()
        ph = doc["photos"][0]
        ph["path"] = S.make(os.path.join(self.tmp, "grande.jpg"), size=(3200, 2400))
        folder = FD.dest_root(doc, ph)
        os.makedirs(folder)
        foreign = os.path.join(folder, "Hamburguesa - Redes.jpg")
        with open(foreign, "wb") as f:
            f.write(b"de otro")
        res = FD.write(doc, ph)
        self.assertEqual(len(res["files"]), 4)
        with open(foreign, "rb") as f:
            self.assertEqual(f.read(), b"de otro")
        from PIL import Image
        by = {f["dest"]: f for f in res["files"]}
        with Image.open(by["menu"]["path"]) as im:
            self.assertEqual(im.format, "TIFF")
            self.assertEqual(round(im.info["dpi"][0]), 300)
            self.assertEqual(im.size[0], im.size[1])
        with Image.open(by["social"]["path"]) as im:
            self.assertEqual(im.size, (1080, 1350))
            self.assertFalse(im.getexif(), "sin datos de la cámara ni del sitio")
        self.assertEqual(res["notes"], [])
        small = FD.write(doc, doc["photos"][1])
        self.assertTrue(small["notes"], "una foto de 1600 px no da 1080 × 1920: se dice, no se amplía")
        self.assertEqual(ph["state"], "ready")
        again = FD.write(doc, ph)
        self.assertEqual([f["path"] for f in again["files"]], [f["path"] for f in res["files"]],
                         "lo suyo se rehace en el mismo sitio")

    def test_montage_written_in_file(self):
        from realestate.handover import read_notice
        doc = self._doc()
        ph = doc["photos"][0]
        ph["plan"]["on"]["background"] = True
        ph["plan"]["bg"]["kind"] = "cream"
        res = FD.write(doc, ph)
        by = {f["dest"]: f for f in res["files"]}
        self.assertEqual(read_notice(by["web"]["path"]), FM.MONTAGE_NOTE)
        from PIL import Image
        with Image.open(by["menu"]["path"]) as im:
            self.assertEqual(im.tag_v2.get(270), FM.MONTAGE_NOTE)
        ph["plan"]["bg"]["kind"] = "dark"
        res = FD.write(doc, ph)
        self.assertEqual(read_notice({f["dest"]: f for f in res["files"]}["web"]["path"]), "")

    def test_same_on_others_keeps_their_own_spots(self):
        doc = self._doc()
        a, b = doc["photos"]
        b["plan"]["spots"] = [{"id": "x", "u": 0.1, "v": 0.1, "r": 0.01, "kind": "crumb", "near_food": False,
                               "keep": False}]
        a["plan"]["level"] = "soft"
        self.assertEqual(FM.copy_plan_to(doc, a["id"], [b["id"]]), 1)
        self.assertEqual(b["plan"]["level"], "soft")
        self.assertEqual(b["plan"]["spots"][0]["id"], "x")
        self.assertEqual(b["state"], "review")

    def test_done_text(self):
        doc = self._doc()
        t = FM.done_text(doc["photos"][0]["plan"])
        self.assertTrue(t.startswith("Plato limpio (7 manchas)"), t)
        self.assertIn("fondo más oscuro", t)
        self.assertEqual(FM.done_text(FM.empty_plan()), "Nada: sale como la hiciste.")

    def test_templates_in_graphics(self):
        import graphics_engine as G
        doc = self._doc()
        cfg = os.path.join(self.tmp, "cfg")
        paths = FD.make_templates(cfg, doc, doc["photos"][0])
        self.assertEqual(len(paths), 2)
        d = G.load(paths[0]) if hasattr(G, "load") else None
        if d:
            texts = [e.get("text", "") for e in d["elements"]]
            self.assertIn(FD.PLACEHOLDER["price"], texts)
            self.assertIn(FD.PLACEHOLDER["allergens"], texts)


if __name__ == "__main__":
    unittest.main()
