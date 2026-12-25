"""PRODUCT STUDIO, fase 2: flujos como ajustes de Studio, recorte del producto (IS-Net con una sesión falsa y el
método clásico), pincel, resultados derivados y la página «Recorte». Imágenes sintéticas; sin red ni modelo real."""
import json
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import product.cutout as C  # noqa: E402
import product.model as PM  # noqa: E402
import product.profiles as PP  # noqa: E402
import product.store as PS  # noqa: E402
import product.workflows as W  # noqa: E402
import studio_engine as SE  # noqa: E402


def product_photo(path, size=(480, 640)):
    """Frasco azul con letras blancas sobre un fondo claro de estudio."""
    h, w = size
    img = np.full((h, w, 3), (236, 232, 226), np.uint8)
    cv2.rectangle(img, (w * 2 // 5, h // 4), (w * 3 // 5, h * 5 // 6), (40, 90, 170), -1)
    cv2.putText(img, "AB", (w * 2 // 5 + 10, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (250, 250, 250), 3)
    cv2.imencode(".png", img[..., ::-1])[1].tofile(path)
    gt = np.zeros((h, w), bool)
    gt[h // 4:h * 5 // 6 + 1, w * 2 // 5:w * 3 // 5 + 1] = True
    return img, gt


class FakeSession:
    """Lo que hace IS-Net, sin el modelo: «objeto» = lo que no es claro. Comprueba la entrada."""
    def __init__(self, test):
        self.t = test
        self.calls = 0

    def get_inputs(self):
        class I:
            name = "input_image"
        return [I()]

    def run(self, _out, feeds):
        self.calls += 1
        x = feeds["input_image"]
        self.t.assertEqual(x.shape, (1, 3, C.MODEL_SIDE, C.MODEL_SIDE))
        self.t.assertLessEqual(float(x.max()), 0.5 + 1e-6)          # im / max − 0,5
        y = (x[0].mean(0) < 0.2).astype(np.float32) * 7 - 3         # sin normalizar: el min-max lo deja en 0..1
        return [y[None, None]]


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        self.folder = os.path.join(self.dir, "Fotos de producto")
        os.makedirs(os.path.join(self.dir, "tarjeta"))
        self.src = os.path.join(self.dir, "tarjeta", "sérum.png")
        self.img, self.gt = product_photo(self.src)
        C.configure(os.path.join(self.dir, "modelos"))

    def tearDown(self):
        C.configure("")
        shutil.rmtree(self.dir, ignore_errors=True)

    def project(self):
        doc = PM.new_project("Cosmética", "cosmetica", self.folder)
        p = PM.add_product(doc, "Sérum")
        im = PM.import_photos(doc, p["id"], [self.src])[0]
        return doc, p, im

    def iou(self, a):
        m = a > 0.5
        return (m & self.gt).sum() / (m | self.gt).sum()


class TestWorkflows(Tmp):
    def test_catalog(self):
        flows = W.all_workflows()
        self.assertEqual(set(flows), set(PP.workflows()))
        for wid, w in flows.items():
            self.assertTrue(w["name"] and w["description"], wid)
            self.assertIn(w["background"], W.BACKGROUNDS)
            self.assertEqual([k for k in w["studio"] if k not in SE.DEFAULTS], [], wid)
        for p in PP.all_profiles(self.cfg).values():
            self.assertTrue(set(p["workflows"]) <= set(flows), p["id"])

    def test_apply_restore_keeps_other_settings(self):
        photo = self.src
        os.makedirs(os.path.dirname(W.studio_path(photo)), exist_ok=True)
        with open(W.studio_path(photo), "w", encoding="utf-8") as fh:
            json.dump({"exposure": 0.7, "contrast": -3, "rating": 4}, fh)
        self.assertIn("contrast", W.changes(photo, "premium"))
        prev = W.apply(photo, "premium")
        with open(W.studio_path(photo), encoding="utf-8") as fh:
            now = json.load(fh)
        self.assertEqual(now["exposure"], 0.7)                    # no es del flujo: se queda
        self.assertEqual(now["rating"], 4)
        self.assertEqual(now["contrast"], W.get("premium")["studio"]["contrast"])
        self.assertEqual(W.changes(photo, "premium"), {})
        W.restore(photo, prev)
        with open(W.studio_path(photo), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"exposure": 0.7, "contrast": -3, "rating": 4})


class TestEngine(Tmp):
    def test_predict_pre_and_post(self):
        s = FakeSession(self)
        a = C.predict(self.img, s)
        self.assertEqual(a.shape, (C.MODEL_SIDE, C.MODEL_SIDE))
        self.assertAlmostEqual(float(a.min()), 0.0)
        self.assertAlmostEqual(float(a.max()), 1.0)
        big = cv2.resize(a, (self.img.shape[1], self.img.shape[0]))
        self.assertGreater(self.iou(big), 0.9)

    def test_ai_without_model(self):
        self.assertFalse(C.model_ready())
        with self.assertRaises(C.ModelMissing):
            C.cutout(self.src, {"method": "ai"})

    def test_classic_and_cache(self):
        rgb, a = C.cutout(self.src, {"method": "classic"})
        self.assertEqual(a.shape, rgb.shape[:2])
        self.assertGreater(self.iou(a), 0.9)
        cache = os.path.join(os.path.dirname(self.src), C.CACHE_DIR)
        self.assertEqual(len(os.listdir(cache)), 1)                # ruta con tilde: se lee y se escribe
        _, b = C.cutout(self.src, {"method": "classic"})
        np.testing.assert_allclose(a, b, atol=1e-6)

    def test_refine_and_strokes(self):
        rgb = self.img
        base = self.gt.astype(np.float32)
        base[10:20, 10:20] = 1                                      # mota suelta
        base[200:203, 300:303] = 0                                  # agujerito dentro
        plain = C.refine(rgb, base, {**PM.CUTOUT_DEFAULTS, "edge": False})
        self.assertLess(plain[15, 15], 0.5)                         # solo el producto principal
        self.assertGreater(plain[201, 301], 0.5)                    # motas tapadas
        grown = C.refine(rgb, base, {**PM.CUTOUT_DEFAULTS, "edge": False, "shift": 10})
        shrunk = C.refine(rgb, base, {**PM.CUTOUT_DEFAULTS, "edge": False, "shift": -10})
        self.assertGreater((grown > .5).sum(), (plain > .5).sum())
        self.assertLess((shrunk > .5).sum(), (plain > .5).sum())
        st = PM.clean_cutout({"strokes": [{"op": "remove", "r": 0.02, "pts": [[0.5, 0.5]]},
                                          {"op": "add", "r": 0.02, "pts": [[0.1, 0.9], [0.2, 0.9]]}]})
        out = C.refine(rgb, base, {**st, "edge": False})
        h, w = base.shape
        self.assertLess(out[h // 2, w // 2], 0.1)
        self.assertGreater(out[int(0.9 * h), int(0.15 * w)], 0.9)

    def test_pressure_strokes(self):
        """Con la presión del lápiz el trazo es más fino donde se apretó menos; sin ella, igual que siempre."""
        old = {"op": "add", "r": 0.03, "pts": [[0.2, 0.5], [0.8, 0.5]]}
        self.assertEqual(PM.clean_cutout({"strokes": [old]})["strokes"][0]["pts"], old["pts"])
        m0 = C.stroke_mask((300, 400), old)
        full = C.stroke_mask((300, 400), {**old, "pts": [[0.2, 0.5, 1.0], [0.8, 0.5, 1.0]]})
        self.assertLess(np.abs(m0 - full).mean(), 0.01)
        st = PM.clean_cutout({"strokes": [{"op": "add", "r": 0.03, "pts": [[0.2, 0.5, 0.25], [0.8, 0.5, 1.0]]}]})
        self.assertEqual(st["strokes"][0]["pts"][0], [0.2, 0.5, 0.25])
        m = C.stroke_mask((300, 400), st["strokes"][0])
        thin, thick = (m[:, 90] > .5).sum(), (m[:, 310] > .5).sum()
        self.assertLess(thin, thick * 0.6)

    def test_save_derived_never_touches_original(self):
        doc, p, im = self.project()
        photo = PM.image_path(doc, im)
        with open(photo, "rb") as fh:
            before = fh.read()
        out = C.save(doc, p["id"], im["id"], {"method": "classic"}, ("transparent", "white"))
        with open(photo, "rb") as fh:
            self.assertEqual(fh.read(), before)
        self.assertEqual([o["process"] for o in out], ["cutout", "cutout"])
        self.assertTrue(all(o["derived_from"] == im["id"] and o["origin"] == "edited" for o in out))
        paths = [PM.image_path(doc, o) for o in out]
        self.assertTrue(all(os.sep + PM.CUTOUTS + os.sep in q for q in paths))
        rgba = cv2.imdecode(np.fromfile(paths[0], np.uint8), cv2.IMREAD_UNCHANGED)[..., [2, 1, 0, 3]]
        src = cv2.imdecode(np.fromfile(photo, np.uint8), cv2.IMREAD_COLOR)[..., ::-1]
        vis = rgba[..., 3] > 0
        self.assertEqual(int(np.abs(rgba[..., :3][vis].astype(int) - src[vis].astype(int)).max()), 0)
        self.assertEqual(im["cutout"]["method"], "classic")
        again = C.save(doc, p["id"], im["id"], {"method": "classic", "shift": 3})
        self.assertEqual(again[0]["id"], out[0]["id"])              # rehacer: mismo archivo, misma ficha
        self.assertEqual(len(p["images"]), 3)
        with self.assertRaises(ValueError):
            C.save(doc, p["id"], out[0]["id"], {})
        steps = {s["key"]: s for s in PM.pipeline(doc)}
        self.assertEqual(steps["cutout"]["state"], "done")
        self.assertEqual(steps["photos"]["detail"], "1 foto(s)")    # los resultados no cuentan como fotos


class TestPage(Tmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        import product.view as PV
        self.v = PV.ProductView(self.cfg, None)
        self.v.qs = QSettings(os.path.join(self.dir, "p.ini"), QSettings.IniFormat)
        self.v.cutout.sync = True

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_cutout_page(self):
        doc = PS.create(self.cfg, "Cosmética", self.folder, "cosmetica")
        self.v.open_project(doc["id"])
        p = PM.add_product(self.v.doc, "Sérum")
        im = PM.import_photos(self.v.doc, p["id"], [self.src])[0]
        im["cutout"] = PM.clean_cutout({"method": "classic"})
        self.v._changed("Importar")
        self.v._refresh_products(select=p["id"])
        self.v._refresh_images(select=im["id"])
        self.v.open_cutout()
        pg = self.v.cutout
        self.assertEqual(self.v.frame.current(), "cutout")
        self.assertEqual(pg.c_photo.currentData(), im["id"])
        self.assertIsNotNone(pg.result)
        n = (pg.result[1] > .5).sum()
        pg.sliders["shift"].setValue(8)
        self.assertGreater((pg.result[1] > .5).sum(), n)
        pg.canvas.mode = "remove"
        before = pg.result[1].copy()
        st = {"op": "remove", "r": 0.05, "pts": [[0.5, 0.5]]}
        pg._stroke(st)
        self.assertEqual(len(pg.s["strokes"]), 1)
        quick = pg.result[1].copy()                                  # al momento, sin recalcular…
        pg.render()
        self.assertTrue(np.allclose(quick, pg.result[1], atol=1e-6))   # …lo mismo que recalcularlo todo
        pg._undo_stroke()
        self.assertEqual(pg.s["strokes"], [])
        pg._stroke(st)
        pg._undo_stroke()
        self.assertTrue(np.allclose(pg.result[1], before))           # deshacer trazo, también al momento
        # acercar hasta ver los píxeles y pintar: el trazo cae en el mismo sitio de la foto
        cv = pg.canvas
        cv.resize(600, 500)
        mid = QPointF(300, 250)
        at0 = cv.to_image(QPointF(320, 260))
        cv.zoom_at(QPointF(320, 260), 8.0)
        at1 = cv.to_image(QPointF(320, 260))
        self.assertAlmostEqual(at0.x(), at1.x(), 3)
        self.assertAlmostEqual(at0.y(), at1.y(), 3)
        cv.zoom_at(mid, 100.0)
        self.assertEqual(cv.zoom, cv.MAX_ZOOM)
        cv.fit()
        self.assertEqual(cv.zoom, 1.0)
        # el lápiz: la presión va en el trazo y la goma quita aunque el pincel sea «Añadir»
        from PySide6.QtCore import QEvent

        class Pen:
            def __init__(self, t, x, y, p, eraser=False):
                self.t, self.q, self.p, self.er = t, QPointF(x, y), p, eraser

            def type(self):
                return self.t

            def position(self):
                return self.q

            def pressure(self):
                return self.p

            def pointerType(self):
                from PySide6.QtGui import QPointingDevice
                return QPointingDevice.PointerType.Eraser if self.er else QPointingDevice.PointerType.Pen

            def pointingDevice(self):
                return None

            def buttons(self):
                return Qt.LeftButton

            def accept(self):
                pass
        cv._input = None
        got = []
        cv.stroked.disconnect()
        cv.stroked.connect(got.append)
        cv.mode = "add"
        for ev in (Pen(QEvent.TabletPress, 280, 250, 0.2), Pen(QEvent.TabletMove, 300, 250, 0.6),
                   Pen(QEvent.TabletMove, 320, 250, 1.0), Pen(QEvent.TabletRelease, 320, 250, 0.0)):
            cv.tabletEvent(ev)
        self.assertEqual(got[0]["op"], "add")
        self.assertEqual([len(q) for q in got[0]["pts"]], [3] * len(got[0]["pts"]))
        self.assertLess(got[0]["pts"][0][2], got[0]["pts"][-1][2])
        for ev in (Pen(QEvent.TabletPress, 300, 250, 1.0, True), Pen(QEvent.TabletRelease, 300, 250, 0.0, True)):
            cv.tabletEvent(ev)
        self.assertEqual(got[1]["op"], "remove")
        pg.ch_jpg.setChecked(True)
        pg.save()
        self.assertEqual(len(PM.derived(self.v.doc, p["id"], im["id"], "cutout")), 2)
        self.assertEqual(pg.c_photo.count(), 1)                     # los resultados no se recortan
        self.v._refresh_images(select=im["id"])
        self.v.im_flow.setCurrentIndex(self.v.im_flow.findData("fondo_blanco"))
        self.v.apply_workflow()
        self.assertEqual(self.v.doc["products"][0]["images"][0]["workflow"], "fondo_blanco")
        self.assertTrue(PM.edit_state(PM.image_path(self.v.doc, im))["studio"])
        self.v.undo_workflow()
        self.assertEqual(self.v.doc["products"][0]["images"][0]["workflow"], "")

    def test_no_own_styles(self):
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "product", "cutout_ui.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("setStyleSheet", src)
        self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}\b", src))


class EditedTest(Tmp):
    def test_what_you_did_in_studio_and_edits_is_used(self):
        """El recorte (y con él la escena y la tienda, y COMIDA) sale de la foto como la dejaste, no de la original."""
        import edits_engine as EE
        plain, was = C.load(self.src), C.look(self.src)
        folder = os.path.dirname(self.src)
        SE.save(folder, self.src, dict(SE.load(folder, self.src) or {}, rating=5))
        self.assertEqual(C.look(self.src), was, "las estrellas no son una edición")
        SE.save(folder, self.src, dict(SE.DEFAULTS, exposure=-1.5))
        dark, studio = C.load(self.src), C.look(self.src)
        self.assertEqual(dark.shape, plain.shape)
        self.assertLess(dark.mean(), plain.mean() - 20)
        self.assertNotEqual(studio, was)
        C.base_alpha(self.src, "classic")
        doc = EE.new_doc()
        doc["layers"].append(EE.new_layer("skin"))
        EE.save(folder, self.src, doc)
        self.assertEqual(C.edited(self.src), "edits")
        self.assertNotEqual(C.look(self.src), studio, "retocarla otra vez hace el recorte de nuevo")
        self.assertEqual(C.load(self.src, 320).shape, (240, 320, 3))


if __name__ == "__main__":
    unittest.main()
