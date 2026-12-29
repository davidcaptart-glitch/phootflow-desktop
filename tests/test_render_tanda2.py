"""RENDER, tanda 2 de las fichas 3D: a qué piezas da cada luz, tu foto detrás, la sombra suelta y materiales con tus fotos."""
import io
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
from render3d import lights as LT  # noqa: E402
from render3d import materials as MT  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import photo_maps as PH  # noqa: E402
from render3d import plate as PL  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import shots as SH  # noqa: E402
from render3d import still as ST  # noqa: E402
from render3d import views as VW  # noqa: E402
from tests.test_render3d_viewer import ball  # noqa: E402
from tests.test_render_view import Base, model  # noqa: E402

OFF = pbr.SceneOffscreen()


def tearDownModule():
    OFF.close()


def two(rough=0.4) -> dict:
    """Dos bolas sobre un suelo, con un sol de frente y casi sin entorno."""
    sc = SC.new_scene()
    mat = SC.add_material(sc, SC.material(color="#606060", roughness=rough))
    floor = SC.add_material(sc, SC.material(color="#B0B0B0", roughness=0.9))
    for name, x in (("a", -70.0), ("b", 70.0)):
        m = np.eye(4)
        m[0, 3] = x
        SC.add_object(sc, {**ball(40, 32), "mat": mat}, name, m, oid=name)
    q = np.array([[-300, -40, -300], [300, -40, -300], [300, -40, 300], [-300, -40, 300]], float)
    SC.add_object(sc, SC.prim(q, np.array([[0, 2, 1], [0, 3, 2]]), np.tile([0.0, 1, 0], (4, 1)), np.zeros((4, 2)), floor), "suelo", oid="suelo")
    sc["lights"] = [SC.light("sun", id="sol", dir=[0.0, -1, -0.8], intensity=6)]
    sc["env"]["strength"] = 0.02
    return sc


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class PorPieza(unittest.TestCase):
    def shot(self, sc) -> np.ndarray:
        c = VW.ViewCamera("persp")
        c.fit((np.array([-140.0, -40, -60]), np.array([140.0, 40, 60])), 2.0)
        c.pitch = 35
        im = OFF.render(sc, c, QSize(320, 160), opts={"grid": False}).convertToFormat(QImage.Format_RGBA8888)
        return np.frombuffer(im.constBits(), np.uint8).reshape(160, 320, 4)[..., :3].astype(int).copy()

    def changed(self, was, now):
        """La parte de la izquierda y de la derecha que cambia."""
        d = np.abs(now - was).max(-1) > 3
        return d[:, :160].mean(), d[:, 160:].mean()

    def test_each_thing_on_its_own(self):
        sc = two()
        was, li = self.shot(sc), sc["lights"][0]
        for what in SC.SKIP:
            LT.keep_off(li, "a", what)
            left, right = self.changed(was, self.shot(sc))
            self.assertGreater(left, 0.005, what)
            self.assertLess(right, 0.004, what)
            LT.keep_off(li, "a", what, False)
            self.assertNotIn("skip", li)
        np.testing.assert_array_equal(self.shot(sc), was)

    def test_what_each_one_takes_away(self):
        sc = two()
        was, li = self.shot(sc), sc["lights"][0]
        LT.keep_off(li, "a", "shine")
        now = self.shot(sc)
        self.assertTrue((now <= was + 1).all())                           # solo quita
        self.assertGreater(now[:, :160].max(), 60)                          # y le sigue dando
        LT.keep_off(li, "a", "shine", False)
        LT.keep_off(li, "a", "shadow")
        now = self.shot(sc)
        self.assertTrue((now >= was - 1).all())                           # donde había sombra, luz

    def test_a_group_takes_what_it_carries(self):
        sc = two()
        g = SC.add_node(sc, None, "Grupo")
        for n in sc["nodes"]:
            if n["name"] in "ab":
                n["parent"] = g
        LT.keep_off(sc["lights"][0], g, "light")
        self.assertEqual(SC.kept_off(sc, sc["lights"][0], "light"), {g, "a", "b"})


def scene_on_floor() -> dict:
    """Una bola apoyada, con un sol de lado, sin fondo."""
    sc = two()
    sc["nodes"] = [n for n in sc["nodes"] if n["id"] == "a"]
    sc["lights"] = [SC.light("sun", id="sol", dir=[1, -1, 0], intensity=6)]
    sc["env"].update(strength=0.05, bg="#3060A0")
    return sc


def flat(w=400, h=300, color=(200, 120, 60)) -> bytes:
    """Una foto lisa con la mitad de la izquierda más oscura."""
    a = np.full((h, w, 3), color, np.uint8)
    a[:, :w // 2] //= 2
    b = io.BytesIO()
    Image.fromarray(a).save(b, "PNG")
    return b.getvalue()


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class FotoDetras(unittest.TestCase):
    SIZE = (240, 160)

    def img(self, sc, s, n=24) -> np.ndarray:
        q = ST.render(OFF, sc, s, n).convertToFormat(QImage.Format_RGBA8888)
        return np.frombuffer(q.constBits(), np.uint8).reshape(q.height(), q.width(), 4).astype(int).copy()

    def shot(self, sc, **kw) -> dict:
        s = SH.new(sc, size=self.SIZE, focal=50)
        s["view"]["dist"] *= 2
        return SH.clean({**s, "auto": False, **kw})

    def plate(self, sc) -> None:
        sc["textures"]["f"] = {"name": "f", "mime": "image/png", "data": flat(), "wrap": "clamp"}
        sc["plates"] = {"f"}

    def test_the_photo_as_it_is_and_the_shadow_only_where_it_falls(self):
        sc = scene_on_floor()
        self.plate(sc)
        a = self.img(sc, self.shot(sc, plate={"tex": "f"}))
        self.assertTrue((a[..., 3] == 255).all())
        for x, want in ((3, (100, 60, 30)), (236, (200, 120, 60))):               # los colores de la foto no pasan por la luz ni el tono
            self.assertLess(np.abs(a[3, x, :3] - want).max(), 3)
        b = self.img(sc, self.shot(sc, plate={"tex": "f"}, ground_shadow=1.0))
        d = (a - b)[..., 0]
        self.assertGreater(d[:, 120:].max(), 60)                                   # el sol viene de la izquierda
        self.assertGreater((d > 20)[:, 120:].sum(), 4 * (d > 20)[:, :90].sum())
        self.assertLess(np.abs(d[:30]).max(), 3)                                  # arriba no hay suelo

    def test_also_while_something_moves(self):
        """La vista rápida: la foto en su hueco, sin el fondo infinito, con la sombra encima; y luego todo sigue como antes."""
        sc = scene_on_floor()
        self.plate(sc)
        c = VW.ViewCamera("persp")
        c.fit(SC.bbox(sc), 1.5)
        c.dist *= 2
        look = lambda **o: np.frombuffer((q := OFF.render(sc, c, QSize(240, 160), opts={"grid": False, **o}).convertToFormat(  # noqa: E731
            QImage.Format_RGBA8888)).constBits(), np.uint8).reshape(160, 240, 4).astype(int).copy()
        was = look()
        ctr, r, y = LT.subject(sc)
        p = {"tex": "f", "zoom": 1.0, "x": 0.0, "y": 0.0}
        a, b = look(plate=(p, 20, 20, 200, 120)), look(plate=(p, 20, 20, 200, 120), catch=(y, 1.0, ctr, r))
        self.assertLess(np.abs(a[25, 25, :3] - (100, 60, 30)).max(), 3)
        self.assertLess(np.abs(a[25, 214, :3] - (200, 120, 60)).max(), 3)
        np.testing.assert_array_equal(a[:18], was[:18])
        self.assertGreater((a - b)[..., 0][:, 120:].max(), 40)
        np.testing.assert_array_equal(look(), was)

    def test_the_loose_shadow_in_a_transparent_image(self):
        sc = scene_on_floor()
        a, b = self.img(sc, self.shot(sc, transparent=True)), self.img(sc, self.shot(sc, transparent=True, ground_shadow=1.0))
        more = b[..., 3] - a[..., 3]
        self.assertGreater(more.max(), 80)
        self.assertGreaterEqual(more.min(), -1)
        k = (more > 80) & (a[..., 3] == 0)
        self.assertLess(b[k][:, :3].max(), 3)                                     # negra, para poner sobre lo que sea
        self.assertEqual(b[2, 2, 3], 0)

    def test_put_on_the_photo_later_it_is_the_same(self):
        sc = scene_on_floor()
        self.plate(sc)
        one = self.img(sc, self.shot(sc, plate={"tex": "f"}, ground_shadow=0.7), 48)
        cut = self.img(sc, self.shot(sc, transparent=True, ground_shadow=0.7), 48)
        alone = self.img({**sc, "nodes": []}, self.shot(sc, plate={"tex": "f"}))
        k = cut[..., 3:] / 255
        self.assertLess(np.abs(cut[..., :3] * k + alone[..., :3] * (1 - k) - one[..., :3]).max(), 5)

    def test_a_region_is_the_same_piece_of_the_whole(self):
        sc = scene_on_floor()
        self.plate(sc)
        s = self.shot(sc, plate={"tex": "f", "zoom": 1.5, "x": 0.4}, ground_shadow=1.0)
        whole, part = self.img(sc, s), self.img(sc, {**s, "region": [0.4, 0.3, 0.9, 0.9]})
        x, y, w, h = SH.region_px([0.4, 0.3, 0.9, 0.9], *self.SIZE)
        self.assertLess((np.abs(whole[y:y + h, x:x + w] - part).max(-1) > 3).sum(), 6)          # algún punto suelto del borde de la sombra

    def test_nothing_changes_without_a_place_for_the_shadow(self):
        sc = scene_on_floor()
        np.testing.assert_array_equal(self.img(sc, self.shot(sc)), self.img(sc, self.shot(sc, ground_shadow=1.0)))


class Colocar(unittest.TestCase):
    def test_it_fills_the_frame_without_stretching(self):
        for size in ((300, 200), (200, 300), (400, 100)):
            for frame in (0.8, 1.0, 1.78):
                for zoom in (1.0, 2.5):
                    u, v, w, h = PL.placement({"zoom": zoom, "x": 1.0, "y": -1.0}, size, frame)
                    self.assertAlmostEqual(w * size[0] / (h * size[1]), frame)
                    self.assertTrue(-1e-9 <= u - w and u + w <= 1 + 1e-9 and -1e-9 <= v - h and v + h <= 1 + 1e-9)

    def test_only_written_when_used(self):
        s = SH.clean({"plate": {"tex": ""}, "ground_shadow": 0})
        self.assertFalse({"plate", "ground_shadow"} & s.keys())
        self.assertEqual(SH.clean({"plate": {"tex": "x", "zoom": 0.1, "x": 9}})["plate"], {"tex": "x", "zoom": 1.0, "x": 1.0, "y": 0.0})


def cloth(w=300, h=200) -> np.ndarray:
    """Una tela de rayas con la luz de un lado."""
    y, x = np.mgrid[0:h, 0:w]
    a = 0.5 + 0.2 * np.sin(x / 7) * np.cos(y / 5) + 0.25 * (x / w - 0.5)
    return np.uint8(np.clip(np.dstack([a, a * 0.7, a * 0.4]), 0, 1) * 255)


class ConTusFotos(unittest.TestCase):
    def test_what_each_file_is(self):
        for name, want in (("Madera_Color.jpg", ("base", "madera")), ("red_metal_diff_2k.png", ("base", "red metal")), ("Wood051_2K_NormalGL.png", ("normal", "wood051 2k")),
                           ("teja-roughness.png", ("rough", "teja")), ("suelo_ambient_occlusion.png", ("occlusion", "suelo")), ("BaldosaBaseColor.jpg", ("base", "baldosa")),
                           ("mi foto.jpg", ("", "")), ("color.jpg", ("", "")), ("DSC0123.JPG", ("", ""))):
            self.assertEqual(PH.role(name), want, name)

    def test_one_brings_the_rest_of_its_set(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("Muro_color.jpg", "Muro_rough.png", "Muro_NormalDX.png", "Muro_NormalGL.png", "Muro_leeme.txt", "Otro_color.jpg", "suelta.jpg"):
                with open(os.path.join(d, n), "wb") as f:
                    f.write(b"x")
            got = {k: os.path.basename(p) for k, p in PH.gather([os.path.join(d, "Muro_color.jpg")]).items()}
            self.assertEqual(got, {"base": "Muro_color.jpg", "rough": "Muro_rough.png", "normal": "Muro_NormalGL.png"})
            self.assertEqual(list(PH.gather([os.path.join(d, "suelta.jpg")])), ["base"])

    def test_it_repeats_without_a_seam(self):
        a = np.float32(cloth()) / 255
        b = PH.seamless(a)
        seam = lambda q: np.abs(q[:, 0] - q[:, -1]).mean() / np.abs(np.diff(q, axis=1)).mean()  # noqa: E731
        self.assertGreater(seam(a), 2.5)
        self.assertLess(seam(b), 1.6)
        self.assertLess(abs(float(a.mean() - b.mean())), 0.02)

    def test_relief_goes_the_right_way(self):
        y, x = np.mgrid[0:256, 0:256]
        h = np.float32(np.exp(-((x - 128) ** 2 + (y - 128) ** 2) / 60))
        n = PH.relief(h) * 2 - 1
        self.assertGreater(n[128, 136, 0], 0.1)                                   # la ladera de la derecha mira a la derecha
        self.assertLess(n[128, 120, 0], -0.1)
        self.assertGreater(n[120, 128, 1], 0.1)                                   # y la de arriba, arriba
        self.assertTrue(np.allclose(np.linalg.norm(n, axis=2), 1, atol=1e-3))

    def test_a_whole_set(self):
        with tempfile.TemporaryDirectory() as d:
            flat_ = lambda *c: Image.fromarray(np.full((20, 40, len(c)) if len(c) > 1 else (20, 40), c if len(c) > 1 else c[0], np.uint8))  # noqa: E731
            flat_(200, 100, 50).save(os.path.join(d, "x_color.png"))
            flat_(128, 200, 220).save(os.path.join(d, "x_normal_dx.png"))
            flat_(64).save(os.path.join(d, "x_gloss.png"))
            flat_(255).save(os.path.join(d, "x_metal.png"))
            out = PH.make(PH.gather([os.path.join(d, "x_color.png")]))
            px = {k: np.asarray(Image.open(io.BytesIO(v[0])).convert("RGB"))[10, 20].tolist() for k, v in out.items()}
            self.assertEqual(px["orm"], [255, 191, 255])                          # brillo = rugosidad al revés
            self.assertEqual(px["normal"], [128, 55, 220])                        # DirectX: el verde, al revés
            self.assertLess(np.abs(np.array(px["base"]) - (200, 100, 50)).max(), 4)


class Ventana(Base):
    def test_a_material_from_a_photo(self):
        v = self.v
        v.import_file(self.path)
        p = os.path.join(self.cfg, "Mi_tela.jpg")
        Image.fromarray(cloth()).save(p)
        v.select("light", "")
        v._open_paths = lambda *_a: [p]
        v.photo_material()
        self.assertFalse([m for m in v.doc["materials"].values() if m.get("photo")])          # hay que decir a qué pieza
        ball_ = self.node("Bola")
        v.select("node", ball_)
        v.photo_material()
        m = v.doc["materials"][MT.of(v.doc, ball_)]
        self.assertEqual((m["name"], set(m["maps"]), m["tex"]["map"]), ("Mi tela", {"base", "normal"}, "real"))
        self.assertEqual([round(x) for x in m["tex"]["size"]], [100, 67])
        v.ui.show_tab("materials")
        v.ui._wide(300)
        self.assertEqual([round(x) for x in v.doc["materials"][v.mat_id]["tex"]["size"]], [300, 200])
        self.assertFalse(v.ui.m_wide.isHidden())
        v.undo()
        v.undo()
        self.assertFalse(v.doc["materials"][MT.of(v.doc, ball_)].get("photo"))

    def test_a_photo_behind(self):
        v = self.v
        v.import_file(self.path)
        im = Image.new("RGB", (120, 80), "#C08040")
        ex = im.getexif()
        ex[0x010F] = "Marca"
        p = os.path.join(self.cfg, "Mesa.jpg")
        im.save(p, exif=ex)
        self.assertTrue(v.set_plate(p))
        s = v.shot()
        t = v.doc["textures"][s["plate"]["tex"]]
        self.assertEqual((t["name"], s["ground_shadow"], v.through), ("Mesa", 0.8, True))
        self.assertFalse(Image.open(io.BytesIO(v.sc["textures"][s["plate"]["tex"]]["data"])).getexif())      # sin los datos de la cámara
        v.edit_plate(zoom=2.0)
        self.assertEqual(v.shot()["plate"]["zoom"], 2.0)
        v.edit_shot(transparent=True)
        v.drop_plate()
        self.assertNotIn("plate", v.shot())
        self.assertEqual(v.shot()["ground_shadow"], 0.8)                          # la del PNG se queda
        bad = os.path.join(self.cfg, "x.png")
        with open(bad, "wb") as f:
            f.write(b"no")
        self.assertFalse(v.set_plate(bad))
        self.assertTrue(self.said)

    def test_from_the_list(self):
        v = self.v
        v.import_file(self.path)

        if not v.doc["lights"]:
            v.add_light("area")
        li = v.doc["lights"][0]
        v.select("light", li["id"])
        ui, nid = v.ui, v.doc["nodes"][0]["id"]
        ui.show_tab("light")
        self.assertEqual(ui.l_parts.text(), "A qué piezas da: todas")
        ui.l_parts.click()
        t = ui.l_list
        t._hit(t.topLevelItem(0), 1)
        li = v.doc["lights"][0]
        self.assertEqual(li["skip"], {"light": [nid]})
        self.assertEqual(ui.l_parts.text(), "A qué piezas da: todas menos 1")
        self.assertFalse(t.topLevelItem(0).data(2, Qt.UserRole + 1))          # sin luz no hay brillo que quitar
        v.undo()
        self.assertNotIn("skip", v.doc["lights"][0])
        self.assertTrue(t.topLevelItem(0).data(1, Qt.UserRole))


class Documento(unittest.TestCase):
    def test_only_written_when_used_and_forgotten_with_the_piece(self):
        self.assertNotIn("skip", SC.light("sun"))
        self.assertNotIn("skip", SC.light("sun", skip={"light": [], "otra": ["x"]}))
        doc = SD.normalize({"nodes": [{"id": "n1", "name": "A"}, {"id": "n2", "name": "B"}],
                            "lights": [{"id": "l1", "type": "sun", "skip": {"light": ["n1", "nadie"], "shadow": ["n2"]}}]})
        self.assertEqual(doc["lights"][0]["skip"], {"light": ["n1"], "shadow": ["n2"]})
        SD.remove_nodes(doc, ["n2"])
        self.assertEqual(doc["lights"][0]["skip"], {"light": ["n1"]})
        SD.remove_nodes(doc, ["n1"])
        self.assertNotIn("skip", doc["lights"][0])


if __name__ == "__main__":
    unittest.main()
