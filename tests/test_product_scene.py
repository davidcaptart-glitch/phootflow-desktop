"""PRODUCT STUDIO, fase 3: escena (fondo, suelo, sombras de contacto y proyectada, reflejo, luz común) y su página.
Recortes sintéticos; el producto nunca se remuestrea ni se retoca."""
import os
import shutil
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import product.cutout as C  # noqa: E402
import product.model as PM  # noqa: E402
import product.scene as SC  # noqa: E402
import product.store as PS  # noqa: E402


def bottle():
    c = np.zeros((300, 180, 4), np.uint8)
    cv2.rectangle(c, (40, 90), (140, 295), (40, 90, 170, 255), -1)
    cv2.circle(c, (90, 90), 50, (40, 90, 170, 255), -1)
    cv2.putText(c, "AB", (55, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (250, 250, 250, 255), 3)
    return c


class TestEngine(unittest.TestCase):
    def test_clean(self):
        self.assertIsNone(SC.clean(None))
        s = SC.clean({"scale": 5, "azimuth": 999, "background": "nope", "aspect": "7:3", "cast": "x"})
        self.assertEqual(s["scale"], 0.98)
        self.assertEqual(s["azimuth"], 180)
        self.assertEqual(s["background"], SC.DEFAULTS["background"])
        self.assertEqual(s["aspect"], SC.DEFAULTS["aspect"])
        self.assertEqual(s["cast"], SC.DEFAULTS["cast"])

    def test_product_untouched_and_layout(self):
        c = bottle()
        for st in ({}, {"background": "negro", "reflect": 80, "azimuth": 170}, {"aspect": "16:9", "scale": 0.4},
                   {"background": "gris_estudio", "x": 0.0, "floor": 1.0}):
            out, lay = SC.render(c, st)
            self.assertEqual(SC.fidelity(out, c, lay), 0, st)
            s = SC.clean(st)
            self.assertAlmostEqual(lay["w"] / lay["h"], SC.ASPECTS[s["aspect"]], delta=0.01)
            self.assertEqual((lay["ph"], lay["pw"]), SC.crop_to_alpha(c).shape[:2])   # sin remuestrear
            self.assertLessEqual(lay["x0"] + lay["pw"], lay["w"])
            self.assertLessEqual(lay["y0"] + lay["ph"], lay["h"])

    def test_shadow_follows_light(self):
        c = bottle()
        base = {"background": "white", "contact": 0, "reflect": 0, "cast": 100, "elevation": 30, "intensity": 0}
        left, lay = SC.render(c, dict(base, azimuth=-80))      # luz por la izquierda: sombra a la derecha
        right, _ = SC.render(c, dict(base, azimuth=80))
        cx = lay["x0"] + lay["pw"] // 2
        band = slice(lay["base"] - 40, lay["base"] + 1)
        dark = lambda img, cols: 255 - img[band, cols].mean()                  # noqa: E731
        self.assertGreater(dark(left, slice(cx + 120, None)), dark(left, slice(0, cx - 120)) + 1)
        self.assertGreater(dark(right, slice(0, cx - 120)), dark(right, slice(cx + 120, None)) + 1)
        none, _ = SC.render(c, dict(base, cast=0))
        self.assertTrue((none == 255).sum() > (left == 255).sum())             # sin sombra, más blanco puro

    def test_reflection_below_base(self):
        c = bottle()
        st = {"background": "white", "contact": 0, "cast": 0, "intensity": 0}
        a, lay = SC.render(c, dict(st, reflect=0))
        b, _ = SC.render(c, dict(st, reflect=100))
        below = slice(lay["base"] + 3, lay["base"] + 30)
        cols = slice(lay["x0"] + 20, lay["x0"] + lay["pw"] - 20)
        self.assertEqual(int(a[below, cols].min()), 255)
        self.assertLess(b[below, cols][..., 2].mean(), 250)   # tinte del producto volteado
        self.assertEqual(SC.fidelity(b, c, lay), 0)

    def test_empty_cutout(self):
        with self.assertRaises(ValueError):
            SC.render(np.zeros((20, 20, 4), np.uint8), {})


class TestPrepared(unittest.TestCase):
    def test_prepared_scenes_keep_product(self):
        cut = bottle()
        here = dict(SC.DEFAULTS, aspect="4:5", scale=0.6, x=0.4)
        for key in SC.PREPARED:
            s = SC.prepared(key, here)
            self.assertEqual((s["aspect"], s["scale"], s["x"]), ("4:5", 0.6, 0.4), key)
            img, lay = SC.render(cut, s)
            self.assertEqual(SC.fidelity(img, cut, lay), 0, key)


class TestProject(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        self.folder = os.path.join(self.dir, "Fotos")
        src = os.path.join(self.dir, "sérum.png")
        img = np.full((400, 300, 3), (236, 232, 226), np.uint8)
        cv2.rectangle(img, (110, 80), (190, 360), (40, 90, 170), -1)
        cv2.imencode(".png", img[..., ::-1])[1].tofile(src)
        self.src = src

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def make(self, doc):
        p = PM.add_product(doc, "Sérum")
        im = PM.import_photos(doc, p["id"], [self.src])[0]
        cut = C.save(doc, p["id"], im["id"], {"method": "classic"})[0]
        return p, im, cut

    def test_save_scene(self):
        doc = PM.new_project("C", "cosmetica", self.folder)
        p, im, cut = self.make(doc)
        with self.assertRaises(ValueError):
            SC.save(doc, p["id"], im["id"], {})                      # de una foto sin recortar, no
        out = SC.save(doc, p["id"], cut["id"], {"background": "gris_estudio", "reflect": 40})
        path = PM.image_path(doc, out)
        self.assertTrue(path.endswith("-escena.png") and os.sep + PM.SCENES + os.sep in path)
        self.assertEqual((out["process"], out["derived_from"], out["origin"]), ("scene", cut["id"], "edited"))
        self.assertEqual(cut["scene"]["background"], "gris_estudio")
        rgb = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)[..., ::-1]
        cutimg = cv2.cvtColor(cv2.imdecode(np.fromfile(PM.image_path(doc, cut), np.uint8), cv2.IMREAD_UNCHANGED),
                              cv2.COLOR_BGRA2RGBA)
        _, lay = SC.render(cutimg, cut["scene"])
        self.assertEqual(SC.fidelity(rgb, cutimg, lay), 0)       # también en el archivo guardado (PNG)
        again = SC.save(doc, p["id"], cut["id"], {"background": "negro"})
        self.assertEqual(again["id"], out["id"])
        steps = {s["key"]: s for s in PM.pipeline(doc)}
        self.assertEqual(steps["scene"]["state"], "done")
        self.assertEqual(steps["photos"]["detail"], "1 foto(s)")
        saved = PM.normalize(dict(doc)) if hasattr(PM, "normalize") else doc
        self.assertEqual(PM.image(saved, p["id"], cut["id"])["scene"]["background"], "negro")

    def test_page(self):
        from PySide6.QtCore import QSettings
        import product.view as PV
        v = PV.ProductView(self.cfg, None)
        v.qs = QSettings(os.path.join(self.dir, "p.ini"), QSettings.IniFormat)
        try:
            doc = PS.create(self.cfg, "C", self.folder, "cosmetica")
            v.open_project(doc["id"])
            p, im, cut = self.make(v.doc)
            v._changed("Recorte")
            v._refresh_products(select=p["id"])
            v._refresh_images(select=cut["id"])
            self.assertTrue(v.b_scene.isVisibleTo(v) or not v.isVisible())
            v.open_scene()
            pg = v.scene
            pg.sync = True
            self.assertEqual(v.frame.current(), "scene")
            self.assertEqual(pg.c_cut.currentData(), cut["id"])
            self.assertIsNotNone(pg.preview.img)
            w0 = pg.preview.img.width()
            pg.c_aspect.setCurrentIndex(pg.c_aspect.findData("16:9"))
            pg._set(aspect="16:9")
            self.assertGreater(pg.preview.img.width(), w0)
            pg.sliders["reflect"][0].setValue(50)
            self.assertEqual(pg.s["reflect"], 50)
            self.assertFalse(pg.b_edits.isEnabled())
            pg.save()
            self.assertEqual(len(PM.derived(v.doc, p["id"], cut["id"], "scene")), 1)
            self.assertTrue(pg.b_edits.isEnabled())
        finally:
            v.close()
            v.deleteLater()

    def test_no_own_styles(self):
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "product", "scene_ui.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("setStyleSheet", src)
        self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}\b", src))


if __name__ == "__main__":
    unittest.main()
