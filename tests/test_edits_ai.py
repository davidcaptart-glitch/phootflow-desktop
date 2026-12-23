"""EDITS para la IA sin ventana (`edits_ai_core`): leer, comprobar, capas y retoque, con fotos dibujadas."""
import copy
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])     # el texto en arco usa las fuentes de Qt

import edits_ai_core as C  # noqa: E402
import edits_engine as EE  # noqa: E402
import engine as E  # noqa: E402
import masks as M  # noqa: E402
import tests.edits_scenes as X  # noqa: E402
import tests.studio_scenes as S  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = S.save(self.dir, "sala.jpg", S.room())
        self.ctx, self.doc = C.Ctx.open(self.path)

    def rules(self, doc=None):
        return {i["rule"]: i["severity"] for i in C.check(doc or self.doc, self.ctx)["issues"]}


class ReadTest(Base):
    def test_read_has_no_paths(self):
        p = os.path.join(self.dir, "logo.png")
        cv2.imencode(".png", np.full((80, 200, 3), 200, np.uint8))[1].tofile(p)
        EE.add_layer(self.doc, "image", path=p)
        EE.add_layer(self.doc, "text", text="Hola")
        EE.add_layer(self.doc, "adjust", adj="vibrance", p={"vibrance": 20.0})
        r = C.read(self.doc, self.ctx)
        self.assertEqual((r["width"], r["height"]), (1500, 1000))
        self.assertEqual([l["kind"] for l in r["layers"]], ["adjust", "image", "text"])
        self.assertEqual(r["layers"][0]["values"], {"vibrance": 20.0, "saturation": 0.0})
        self.assertAlmostEqual(r["layers"][1]["box"][0], 0.3, delta=0.01)
        self.assertNotIn(self.dir.replace("\\", "/").split("/")[-1], str(r))

    def test_measure_free_zones(self):
        row = np.array([[100, 80, 260, 300] + [0] * 10 + [.95]], np.float32)
        with mock.patch.object(E, "faces_raw_shared", return_value=row):
            m = C.measure(self.doc, self.ctx)
        self.assertEqual(len(m["faces"]), 1)
        z = {x["zone"]: x for x in m["zones"]}
        self.assertGreater(z["left"]["faces"], 10)
        self.assertEqual(z["bottom-right"]["faces"], 0)
        self.assertGreater(z["bottom-right"]["free"], z["left"]["free"])
        self.assertEqual(z["bottom"]["text_color"], "#ffffff")          # el suelo es oscuro
        self.assertNotIn("skin_texture", m)

    def test_check_finds_each_problem(self):
        self.assertEqual(self.rules(), {})
        cases = (("text", dict(text="Bien", size=8.0, x=.5, y=.9, anchor="mm", color="#ffffff"), None),
                 ("text", dict(text="Mal", size=8.0, x=.5, y=.9, anchor="mm", color="#3a342d", shadow=False), "contrast"),
                 ("text", dict(text="mini", size=1.0, x=.5, y=.9, anchor="mm"), "small_text"),
                 ("text", dict(text="Se sale por aquí", size=9.0, x=1.0, y=.9, anchor="mm"), "off_canvas"),
                 ("text", dict(text="Nada", size=8.0, x=.5, y=1.6, anchor="mm"), "off_canvas"),
                 ("text", dict(text="Fuente", size=8.0, x=.5, y=.9, anchor="mm", font="No Existe"), "font"),
                 ("image", dict(path=os.path.join(self.dir, "no.png")), "missing_image"),
                 ("liquify", dict(strokes=[{"mode": "push", "r": .05, "pts": [[.5, .5], [.55, .5]], "s": .5}]), "shape"),
                 ("portrait", dict(teeth=100), "overdone"))
        for kind, kw, want in cases:
            d = EE.new_doc()
            EE.add_layer(d, kind, **kw)
            got = self.rules(d)
            self.assertEqual(want in got if want else got == {}, True, (kw, got))

    def test_small_image_blown_up(self):
        p = os.path.join(self.dir, "mini.png")
        cv2.imencode(".png", np.full((60, 90, 3), 90, np.uint8))[1].tofile(p)
        EE.add_layer(self.doc, "image", path=p, width=60)
        self.assertEqual(self.rules().get("low_res"), "warn")

    def test_never_downloads(self):
        """Sin el modelo de personas no se pinta lo que lo pediría (lo descargaría) y se dice."""
        EE.add_layer(self.doc, "background", mode="bw")
        EE.add_layer(self.doc, "skin")
        with mock.patch.object(C, "person_ready", return_value=False), \
                mock.patch.object(M, "ensure_model", side_effect=AssertionError("no se descarga")):
            m = C.measure(self.doc, self.ctx)
            self.assertIsNone(m["people"])
            self.assertEqual(len(m["not_painted"]), 2)
            self.assertIn("not_measured", self.rules())


class LayersTest(Base):
    def setUp(self):
        super().setUp()
        self.h = C.Host(self.path)
        y, x = np.mgrid[0:300, 0:300]
        img = np.zeros((300, 300, 3), np.uint8) + 255
        img[(x - 150) ** 2 + (y - 150) ** 2 < 110 ** 2] = (40, 40, 200)      # disco rojo sobre blanco
        cv2.imencode(".png", img)[1].tofile(os.path.join(self.dir, "disco.png"))

    def call(self, tool, **kw):
        return self.h.call("edits." + tool, **kw)

    def img(self):
        return self.h.ctx.look(self.h.doc)

    def bad(self, tool, **kw):
        was = copy.deepcopy(self.h.doc)
        with self.assertRaises(C.ToolError) as e:
            self.call(tool, **kw)
        self.assertEqual(self.h.doc, was)
        self.assertNotIn(self.dir, str(e.exception))
        return str(e.exception)

    def test_image(self):
        self.assertEqual(self.call("images.list")["images"], ["carpeta:disco.png"])
        with open(os.path.join(self.dir, "disco.png"), "rb") as f:
            orig = f.read()
        r = self.call("image.add", source="carpeta:disco.png", x=0.8, y=0.7, width=20, cut="color")
        i = r["layer"]["id"]
        px = self.img()
        h, w = px.shape[:2]
        self.assertGreater(px[int(.7 * h), int(.8 * w), 0], 0.6)                      # el disco
        room = C.EE.apply_crop(self.h.ctx.small, self.h.ctx.box)
        c = (int(.7 * h - .095 * w), int(.8 * w - .095 * w))                          # su esquina, sin el blanco
        self.assertLess(float(np.abs(px[c] - room[c]).max()), 0.05)
        self.call("layer.place", id=i, x=0.2, width=10, angle=30, flip=True)
        self.call("image.set", id=i, shadow=70, harmonize=40)
        lay = self.h.doc["layers"][0]
        self.assertEqual((lay["x"], lay["width"], lay["fx"]["shadow"]["on"], lay["harmonize"]), (0.2, 10, True, 40))
        self.assertTrue(lay["link"]["orig"].endswith("disco.png"))
        with open(os.path.join(self.dir, "disco.png"), "rb") as f:
            self.assertEqual(f.read(), orig)
        self.assertIn("disco.png", self.bad("image.add", source="carpeta:otra.png"))
        self.bad("image.add", source=os.path.join(self.dir, "disco.png"))
        self.bad("image.add", source="carpeta:disco.png", width=900)
        self.assertFalse(os.path.exists(EE.doc_path(self.dir, self.path)))           # nada guardado aún

    def test_only_reference_is_refused(self):
        import graphics_ai_core as GC
        with mock.patch.object(GC, "is_reference", return_value=True):
            self.assertIn("Solo referencia", self.bad("image.add", source="carpeta:disco.png"))

    def test_text(self):
        i = self.call("text.add", text="Ana y Luis", font="arial", y=0.9)["layer"]["id"]
        self.assertTrue(C.check(self.h.doc, self.h.ctx)["ok"])
        self.call("text.set", id=i, text="Boda", color="#FFDD00", curve=30)
        lay = self.h.doc["layers"][0]
        self.assertEqual((lay["text"], lay["color"], lay["font"], lay["on_path"]), ("Boda", "#ffdd00", "Arial", {"bend": 30}))
        for kw in (dict(font="Zzz"), dict(color="rojo"), dict(size=99), dict(text=" "), {}):
            self.bad("text.set", id=i, **kw)
        self.bad("layer.place", id=i, width=5)
        self.bad("mask.set", id=i, zone="all")

    def test_adjust_mask_and_order(self):
        a = self.call("adjust.add", adjust="exposure", exposure=1.5, zone="rect", box="0, 0, 0.5, 1")["layer"]
        px, room = self.img(), C.EE.apply_crop(self.h.ctx.small, self.h.ctx.box)
        d = (px - room).mean(-1)
        w = d.shape[1]
        self.assertGreater(d[:, :w // 3].mean(), 0.05)
        self.assertLess(abs(d[:, 2 * w // 3:]).mean(), 1e-3)
        self.call("adjust.set", id=a["id"], exposure=0.5)
        self.call("mask.set", id=a["id"], zone="ellipse", box="0.2,0.2,0.8,0.8", invert=True, edge=2)
        self.assertEqual(C.layer_info(self.h.doc["layers"][0])["mask"], "todo menos Elipse")
        self.call("mask.clear", id=a["id"])
        b = self.call("adjust.add", adjust="curves", points="0:0, 50:60, 100:100", channel="red")["layer"]
        self.assertEqual(b["values"], {"points_r": "0:0, 50:60, 100:100"})
        self.call("adjust.add", adjust="color_balance", tone="shadows", blue=20)
        self.call("adjust.add", adjust="levels", black=10, white=240)
        v = self.call("adjust.add", adjust="vignette", feather=30, zone="rect", box="0,0,1,0.5", edge=5)["layer"]["id"]
        lay = C.find(self.h.doc, v)
        self.assertEqual((lay["p"]["feather"], lay["mask"]["feather"]), (30, 0.05))   # cada uno, el suyo
        self.call("layer.order", id=a["id"], to="top")
        self.assertEqual(self.h.doc["layers"][-1]["id"], a["id"])
        self.call("layer.order", id=a["id"], to="down")
        self.assertEqual(self.h.doc["layers"][-2]["id"], a["id"])
        self.assertFalse(self.call("layer.order", id=b["id"], to="bottom")["changed"])
        self.call("layer.set", id=a["id"], opacity=40, blend="soft_light", name="Luz")
        n = len(self.h.steps)
        self.assertEqual(self.h.steps[-1][0], "Capa: opacidad, fusión, nombre")
        for kw in (dict(adjust="exposure", hue=3), dict(adjust="exposure", exposure=9), dict(adjust="nada"),
                   dict(adjust="exposure", exposure=float("nan")), dict(adjust="curves", points="x"),
                   dict(adjust="levels", black=250, white=20), dict(adjust="clarity", amount=-90),
                   dict(adjust="vibrance", vibrance=5, zone="rect", box="0,0,2,1")):
            self.bad("adjust.add", **kw)
        self.assertEqual(len(self.h.steps), n)
        while self.h.undo():
            pass
        self.assertEqual(self.h.doc["layers"], [])

    def test_order_with_groups_like_the_engine(self):
        g = EE.add_layer(self.h.doc, "group")
        ids = [EE.add_layer(self.h.doc, "adjust", adj="invert", parent=p)["id"] for p in (g["id"], g["id"], None)]
        EE.normalize(self.h.doc)
        self.call("layer.order", id=ids[0], to="top")
        kids = [l["id"] for l in self.h.doc["layers"] if l.get("parent") == g["id"]]
        self.assertEqual(kids, [ids[1], ids[0]])
        self.call("layer.order", id=g["id"], to="top")
        self.assertEqual(self.h.doc["layers"][-1]["id"], g["id"])

    def test_clip(self):
        i = self.call("image.add", source="carpeta:disco.png", width=20)["layer"]["id"]
        a = self.call("adjust.add", adjust="invert")["layer"]["id"]
        self.call("layer.clip_to", id=a)
        px, room = self.img(), C.EE.apply_crop(self.h.ctx.small, self.h.ctx.box)
        self.assertLess(float(np.abs(px[5, 5] - room[5, 5]).max()), 0.01)
        self.call("layer.clip_to", id=a, on=False)
        self.call("layer.order", id=a, to="bottom")
        self.bad("layer.clip_to", id=a)
        self.bad("layer.clip_to", id="zz")
        self.assertTrue(i)

    def test_cropped_photo_uses_what_you_see(self):
        self.h.ctx.box = [0.5, 0.0, 1.0, 1.0]
        self.call("adjust.add", adjust="solid", color="#ff0000", zone="rect", box="0,0,0.5,1")
        px = self.img()
        w = px.shape[1]
        self.assertGreater(px[50, w // 4, 0] - px[50, w // 4, 1], 0.9)
        self.assertLess(px[50, 3 * w // 4, 0] - px[50, 3 * w // 4, 1], 0.2)

    def test_what_a_person_shaped_by_hand_is_not_touched(self):
        lay = EE.add_layer(self.h.doc, "liquify", strokes=[{"mode": "push", "r": .05, "pts": [[.5, .5], [.55, .5]], "s": .5}])
        self.assertIn("persona", self.bad("layer.set", id=lay["id"], opacity=20))
        self.assertFalse([t for t in C.CHANGE if "liqu" in t or "delete" in t or "export" in t])


class RetouchTest(unittest.TestCase):
    """Con la cara dibujada y sustitutos de los modelos (tests/edits_scenes.py)."""
    @classmethod
    def setUpClass(cls):
        cls.img, cls.who, cls.marks = X.portrait()

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        seg, faces = X.models(self.who)
        for p in (mock.patch.object(M, "segment", side_effect=seg), mock.patch.object(M, "faces_scaled", side_effect=faces),
                  mock.patch.object(C, "person_ready", return_value=True), mock.patch.object(C, "mesh_ready", return_value=True),
                  mock.patch.object(M, "ensure_model", side_effect=AssertionError("no se descarga"))):
            p.start()
            self.addCleanup(p.stop)
        self.h = C.Host(X.save(os.path.join(self.dir, "retrato.jpg"), self.img))

    call, bad, img_ = LayersTest.call, LayersTest.bad, LayersTest.img

    def test_levels_keep_the_texture(self):
        for lv in (*C.LEVELS, "natural"):
            r = self.call("retouch.portrait", level=lv)
            self.assertGreaterEqual(r["skin_texture"], C.TEXTURE_KEEP, lv)
            self.assertEqual({l.get(C.MARK) for l in self.h.doc["layers"]}, {lv})
        self.assertEqual(r["blemishes"], 0)                       # Natural no quita granos
        self.assertEqual(self.call("retouch.portrait", level="off")["removed"], 2)
        self.assertEqual(self.h.doc["layers"], [])
        self.bad("retouch.portrait", level="plástico")

    def test_nothing_takes_the_skin_under_the_limit(self):
        r = self.call("retouch.skin", amount=60, texture=40)
        self.assertGreaterEqual(r["skin_texture"], C.TEXTURE_KEEP)
        lay = self.h.doc["layers"][0]
        lay.update(amount=100, texture=0, opacity=5)              # una capa a mano, casi apagada
        self.assertIn("textura", self.bad("layer.set", id=lay["id"], opacity=100))
        lay = self.h.doc["layers"][0]
        lay["opacity"] = 100
        self.assertIn("plastic_skin", [i["rule"] for i in C.check(self.h.doc, self.h.ctx)["issues"]])
        self.assertTrue(self.call("layer.set", id=lay["id"], opacity=60)["changed"])     # mejorarla, siempre
        self.bad("retouch.skin", amount=90)
        self.bad("retouch.skin", texture=10)

    def test_blemishes(self):
        r = self.call("retouch.blemishes")
        self.assertGreaterEqual(r["found"], 5)
        px = self.h.ctx.look(self.h.doc)
        k = px.shape[1] / X.W
        red = [px[int(y * k), int(x * k), 0] - px[int(y * k), int(x * k), 1] for x, y, _r in self.marks]
        self.assertGreaterEqual(sum(v < 0.28 for v in red[:-1]), 7, red)
        x, y, _r = self.marks[-1]                                          # el lunar se queda
        was = self.h.ctx.small
        self.assertLess(float(np.abs(px[int(y * k), int(x * k)] - was[int(y * k), int(x * k)]).max()), 0.02)
        self.assertFalse(self.call("retouch.blemishes")["changed"])

    def test_face_only_light_and_colour(self):
        r = self.call("retouch.face", teeth=50, undereye=40)
        self.assertEqual(r["layer"]["values"]["teeth"], 50)
        self.assertEqual(self.h.doc["layers"][0]["iris_color"], "")
        px, was = self.h.ctx.look(self.h.doc), self.h.ctx.small
        k = px.shape[1] / X.W
        y, x = int(818 * k), int(600 * k)
        self.assertGreater(px[y, x, 2] - px[y, x, 0], was[y, x, 2] - was[y, x, 0] + 0.05)     # menos amarillos
        self.assertLess(float(np.abs(px[:200] - was[:200]).max()), 0.004)
        for kw in ({}, dict(teeth=90), dict(iris=10)):
            self.bad("retouch.face", **kw)

    def test_no_part_of_a_person_is_removed(self):
        with mock.patch.object(EE, "lama_ready", return_value=True), \
                mock.patch.object(EE, "lama_inpaint", side_effect=lambda c, h: c):
            for box in ("0.45,0.42,0.55,0.52", "0.3,0.2,0.7,0.65", "0.1,0.85,0.4,1"):         # nariz, cabeza, hombro
                self.assertIn("parte de una persona", self.bad("retouch.remove", box=box))
            self.assertTrue(self.call("retouch.remove", box="0.02,0.25,0.09,0.3")["changed"])
            self.bad("retouch.remove")
            self.bad("retouch.remove", box="0,0,1,1")
            self.bad("retouch.remove", x=0.5, box="0,0,.1,.1")
        with mock.patch.object(EE, "lama_ready", return_value=False):
            self.assertIn("no se descarga", self.bad("retouch.remove", x=0.05, y=0.3))

    def test_background_and_light(self):
        r = self.call("retouch.background", mode="studio", backdrop="blanco")
        self.assertAlmostEqual(r["subject"], (self.who > .5).mean() * 100, delta=4)
        px = self.img_()
        self.assertLess(float(px[60:200, 20:200].std()), 0.05)                    # sin estantes
        self.call("retouch.background", mode="blur", amount=60)
        self.assertEqual(len(self.h.doc["layers"]), 1)
        r = self.call("retouch.light", amount=50)
        self.assertEqual(r["nature"], "Ajuste fotográfico")
        self.assertEqual(self.call("retouch.light", kind="rim", amount=20)["nature"], "Simulación")
        for kw in (dict(kind="flash"), dict(amount=100)):
            self.bad("retouch.light", **kw)
        self.bad("retouch.background", mode="nada")

    def test_the_background_never_takes_part_of_a_face(self):
        """Visto en la foto de ejemplo: el modelo dejó media cara como fondo y salió desenfocada."""
        full = M.segment.side_effect
        self.assertTrue(self.call("retouch.background", mode="blur")["changed"])
        M.segment.side_effect = lambda im, key="": np.concatenate(
            [1 - (full(im, key)[..., 1:].sum(-1) * (np.arange(im.shape[1]) < im.shape[1] * .53))[..., None],
             full(im, key)[..., 1:] * (np.arange(im.shape[1]) < im.shape[1] * .53)[None, :, None]], -1)
        self.h.ctx.key += "otra"
        for mode in C.MODES:
            self.assertIn("de una cara", self.bad("retouch.background", mode=mode))
        self.assertIn("face_in_background", [i["rule"] for i in C.check(self.h.doc, self.h.ctx)["issues"]])

    def test_no_models_no_download(self):
        with mock.patch.object(C, "person_ready", return_value=False):
            for tool, kw in (("portrait", {}), ("skin", {}), ("face", dict(teeth=5)), ("blemishes", {}), ("background", {}),
                             ("light", {})):
                self.assertIn("no está en este equipo", self.bad("retouch." + tool, **kw))

    def test_no_face(self):
        with mock.patch.object(M, "faces_scaled", return_value=[]):
            self.assertIn("ninguna cara", self.bad("retouch.portrait"))


class ThreeJobs(unittest.TestCase):
    """Los tres encargos de ejemplo, resueltos solo con llamadas (las imágenes que miró una persona salen de aquí)."""
    setUpClass, setUp = RetouchTest.__dict__["setUpClass"], RetouchTest.setUp       # la cara dibujada y sus modelos
    call = LayersTest.call

    def open(self, name, img):
        self.h = C.Host(X.save(os.path.join(self.dir, name), img))
        with open(self.h.ctx.path, "rb") as f:
            self.was = f.read()

    def done(self):
        self.assertEqual(C.check(self.h.doc, self.h.ctx)["issues"], [])
        with open(self.h.ctx.path, "rb") as f:
            self.assertEqual(f.read(), self.was)
        px, room = self.h.ctx.look(self.h.doc), EE.apply_crop(self.h.ctx.small, self.h.ctx.box)
        self.assertEqual(px.shape, room.shape)
        return px, room

    def test_portrait(self):
        self.open("retrato.jpg", self.img)
        self.call("retouch.blemishes")
        self.call("retouch.portrait", level="editorial", blemishes=False)
        self.call("retouch.background", mode="blur", amount=55)
        self.call("adjust.add", adjust="curves", points="0:0, 25:22, 75:79, 100:100")
        px, was = self.done()
        self.assertGreaterEqual(C.texture(self.h.doc, self.h.ctx), C.TEXTURE_KEEP)
        k = px.shape[1] / X.W
        eye = (slice(int(575 * k), int(625 * k)), slice(int(645 * k), int(740 * k)))
        self.assertGreater(np.corrcoef(px[eye].ravel(), was[eye].ravel())[0, 1], 0.97)       # el ojo, el mismo
        shelf = (slice(0, int(110 * k)), slice(0, int(1100 * k)))
        edges = [float(np.abs(np.diff(i[shelf], axis=1)).max()) for i in (px, was)]
        self.assertLess(edges[0], 0.4 * edges[1])                                            # los libros, borrosos

    def test_beach(self):
        img, at = X.beach()
        self.open("playa.jpg", img)
        with mock.patch.object(M, "segment", side_effect=lambda im, key="": np.dstack(
                [np.ones(im.shape[:2], np.float32)] + [np.zeros(im.shape[:2], np.float32)] * 5)), \
                mock.patch.object(M, "faces_scaled", return_value=[]), \
                mock.patch.object(EE, "lama_ready", return_value=True), \
                mock.patch.object(EE, "lama_inpaint", side_effect=lambda c, h: cv2.inpaint(
                    (c * 255).astype(np.uint8), (h > .5).astype(np.uint8), 5, cv2.INPAINT_TELEA).astype(np.float32) / 255):
            self.call("retouch.remove", box="0.645,0.69,0.81,0.9")
            self.call("adjust.add", adjust="vibrance", vibrance=30)
            self.call("adjust.add", adjust="look", look="golden", amount=35)
            self.assertEqual(self.call("photo.measure")["zones"][0]["zone"], "top")
            t = self.call("text.add", text="Verano", y=.2, size=13, font="Georgia")["layer"]["id"]
            self.assertIn("contrast", [i["rule"] for i in C.check(self.h.doc, self.h.ctx)["issues"]])
            self.call("text.set", id=t, color="#14304f", shadow=False)               # lo que pide el aviso
            px, was = self.done()
        h, w = px.shape[:2]
        x, y = int(at["ball"][0] * w), int(at["ball"][1] * h)
        self.assertGreater(was[y, x, 0] - was[y, x, 1], 0.4)
        self.assertLess(px[y, x, 0] - px[y, x, 1], 0.25)

    def test_product(self):
        bg = np.empty((1000, 1500, 3), np.float32)
        bg[:], bg[660:] = (.52, .39, .30), (.36, .25, .17)
        self.open("mesa.jpg", bg)
        pr = np.full((600, 600, 3), .97, np.float32)
        X._ell(pr, (300, 330), (170, 200), (.12, .36, .34), 1.5)
        X.save(os.path.join(self.dir, "frasco.jpg"), pr)
        i = self.call("image.add", source="carpeta:frasco.jpg", x=.36, y=.56, width=34, cut="color",
                      harmonize=35)["layer"]["id"]
        self.call("image.set", id=i, shadow=45, shadow_size=2.5, shadow_distance=2.2, shadow_angle=60)
        with mock.patch.object(M, "faces_scaled", return_value=[]):
            self.call("adjust.add", adjust="exposure", exposure=-.7, zone="ellipse", box="0.08,0.1,0.66,0.98", invert=True,
                      edge=9)
            self.call("text.add", text="Agua\nde pino", x=.78, y=.42, size=9, font="Georgia", color="#fff4e0")
            px, was = self.done()
        h, w = px.shape[:2]
        self.assertGreater(px[int(.6 * h), int(.36 * w), 1], px[int(.6 * h), int(.36 * w), 0])          # el frasco verde
        self.assertLess(float(px[int(.38 * h), int(.22 * w)].max()), 0.6)                              # sin su fondo blanco
        self.assertLess(px[20, -20].mean(), was[20, -20].mean() * .9)                                  # esquinas más oscuras


if __name__ == "__main__":
    unittest.main()
