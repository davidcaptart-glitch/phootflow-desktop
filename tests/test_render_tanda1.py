"""RENDER, tanda 1 de las fichas 3D: fondo degradado, luz donde tocas, sombra con tu imagen y halo."""
import math
import os
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

import export_formats as EF  # noqa: E402
import night_fx as NF  # noqa: E402
import render_panels as RP  # noqa: E402
from render3d import gobo as GO  # noqa: E402
from render3d import lights as LT  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import shots as SH  # noqa: E402
from render3d import still as ST  # noqa: E402
from render3d.pick import pick_scene  # noqa: E402
from tests.test_render3d_still import card, shot  # noqa: E402
from tests.test_render3d_viewer import one  # noqa: E402
from tests.test_render_view import Base  # noqa: E402

OFF = pbr.SceneOffscreen()
UP = {"kind": "up", "a": "#2040C0", "b": "#E0D0A0"}


def img(sc, s, n=16, **k) -> np.ndarray:
    return EF.qimage_to_array(ST.render(OFF, sc, s, n, **k)).astype(int)


def rgb(h: str) -> list[int]:
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


class Datos(unittest.TestCase):
    def test_a_scene_without_it_is_written_as_before(self):
        self.assertNotIn("grad", SC.environment({}))
        self.assertNotIn("grad", SC.environment({"grad": {"kind": "otra"}}))
        self.assertEqual(SC.environment({"grad": {"kind": "up", "a": "#abcdef", "b": "x"}})["grad"], {"kind": "up", "a": "#ABCDEF", "b": "#8E9299"})
        self.assertEqual(SD.normalize({**SD.new_doc("x"), "env": {"grad": UP}})["env"]["grad"], UP)


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Degradado(unittest.TestCase):
    def scene(self, g=None):
        sc = SC.new_scene()
        card(sc, "#808080", 20)
        sc["env"] = SC.environment({"grad": g})
        return sc

    def test_the_colours_are_the_ones_chosen(self):
        sc = self.scene(UP)
        a = img(sc, shot(sc))
        np.testing.assert_allclose(a[1, 5][:3], rgb(UP["a"]), atol=3)
        np.testing.assert_allclose(a[-2, 5][:3], rgb(UP["b"]), atol=3)
        g = {"kind": "center", "a": "#FFFFFF", "b": "#202020"}
        a = img(sc := self.scene(g), shot(sc))
        np.testing.assert_allclose(a[0, 0][:3], rgb(g["b"]), atol=3)
        self.assertGreater(a[70, 100][0], 200)

    def test_a_zone_is_a_piece_of_the_whole(self):
        for g in (UP, {**UP, "kind": "center"}):
            sc = self.scene(g)
            s = shot(sc)
            whole, part = img(sc, s), img(sc, {**s, "region": [0.5, 0.0, 1.0, 0.5]})
            np.testing.assert_allclose(part, whole[:100, 100:], atol=1)

    def test_transparent_has_no_background(self):
        sc = self.scene(UP)
        self.assertEqual(img(sc, shot(sc, transparent=True))[2, 2][3], 0)

    def test_on_the_backdrop_it_is_painted_and_nothing_else_changes(self):
        def make(g):
            sc = self.scene(g)
            p = LT.backdrop_prim(20.0)
            p["mat"] = SC.add_material(sc, SC.material("matte", color="#E9E6E1", double_sided=True))
            m = np.eye(4)
            m[1, 3] = -11
            n = SC.add_object(sc, p, "Fondo", m)
            SC.node(sc, n)["role"] = "backdrop"
            return sc
        plain, g = make(None), make(UP)
        a, b = img(plain, shot(plain, half=30, auto=False)), img(g, shot(g, half=30, auto=False))
        self.assertGreater(b[10, 100][2] - b[10, 100][0], 40)                       # arriba, azul
        self.assertGreater(b[190, 100][0], b[190, 100][2])                          # el suelo, arena
        np.testing.assert_allclose(a[100, 100], b[100, 100], atol=3)                # la pieza, igual


def ball(rough=0.3, r=50.0) -> dict:
    pos, tri, nrm, uv = RP._sphere(r, 24)
    return one(SC.prim(pos, tri, nrm, uv), SC.material("steel", color="#303030", metallic=0.0, roughness=rough))


class Brillo(unittest.TestCase):
    def test_the_light_goes_to_the_mirror_side(self):
        sc = ball()
        for kind in SC.LIGHT_TYPES:
            for at in ((0, 0), (20, 15), (-25, 10)):
                hit = pick_scene(sc, [*at, 400], [0, 0, -1])
                li = SC.light(kind, pos=[0, 0, 300], dir=[0, 0, -1], radius=5)
                lux = LT.lux_at(li, [0, 0, 0])
                self.assertTrue(LT.shine(li, sc, hit, [0, 0, -1]))
                n = np.array(hit["point"]) / 50                               # la de la bola, no la del triángulo
                out = -np.asarray(li["dir"])
                half = out + [0, 0, 1]
                np.testing.assert_allclose(half / np.linalg.norm(half), n / np.linalg.norm(n), atol=0.03)
                if kind != "sun":
                    self.assertAlmostEqual(LT.lux_at(li, [0, 0, 0]) / lux, 1, places=6)
                    np.testing.assert_allclose(np.cross(np.asarray(li["pos"]) - hit["point"], out), 0, atol=1e-6)

    def test_never_from_below_the_floor(self):
        sc = ball()
        hit = pick_scene(sc, [0, -40, 400], [0, 0, -1])
        li = SC.light("area", pos=[0, 0, 300])
        self.assertFalse(LT.shine(li, sc, hit, [0, 0, -1]))
        self.assertGreater(li["pos"][1], -50)

    @unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
    def test_the_shine_falls_there(self):
        sc = ball(0.25)
        sc["env"] = SC.environment({"strength": 0.0})
        s = shot(sc, half=60)
        eye = np.array([0, 0, 60 / math.tan(math.radians(SH.camera(s).fov) / 2)])
        for at in ((20, 15), (-18, 22)):
            look = np.array([*at, 45.0]) - eye
            hit = pick_scene(sc, eye, look)
            li = SC.light("spot", pos=[0, 0, 300], radius=3)
            LT.shine(li, sc, hit, look)
            sc["lights"] = [li]
            a = img(sc, s)[..., 0]
            y, x = np.unravel_index(np.argmax(a), a.shape)
            k = 100 / 60 * eye[2] / (eye[2] - hit["point"][2])
            np.testing.assert_allclose([x - 100, 100 - y], np.array(hit["point"][:2]) * k, atol=4)


def letter(path: str, alpha=True) -> str:
    """Una «F» en la mitad izquierda: ni simétrica ni igual del revés."""
    a = np.zeros((200, 200, 4), np.uint8)
    a[..., :3] = 255
    a[..., 3] = 0 if alpha else 255
    for y, x in ((slice(20, 180), slice(20, 60)), (slice(20, 60), slice(20, 170)), (slice(90, 120), slice(20, 130))):
        a[y, x] = (250, 250, 250, 255) if alpha else (20, 20, 20, 255)              # con transparencias da igual de qué color sea
    Image.fromarray(a).save(path)
    return path


class Imagen(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name

    def test_what_lets_the_light_through(self):
        for alpha in (True, False):
            a = GO.read(letter(os.path.join(self.dir, "f.png"), alpha))
            self.assertEqual((a[100, 40], a[150, 150]), (0, 255))
        svg = os.path.join(self.dir, "f.svg")
        with open(svg, "w", encoding="utf-8") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20"><rect width="20" height="20" fill="#fff"/></svg>')
        a = GO.read(svg)
        self.assertEqual((a.shape, a[200, 100], a[200, 900]), ((512, 1024), 0, 255))

    def test_what_cannot_be_used_says_why(self):
        p = os.path.join(self.dir, "liso.png")
        Image.new("RGB", (50, 50), "#777777").save(p)
        with self.assertRaisesRegex(ValueError, "toda igual"):
            GO.read(p)
        with open(p, "wb") as f:
            f.write(b"nada")
        with self.assertRaisesRegex(ValueError, "No se puede leer"):
            GO.read(p)

    def test_it_goes_with_the_scene_and_leaves_when_unused(self):
        blobs, d = SD.Blobs(os.path.join(self.dir, "escena")), SD.new_doc("x")
        self.assertNotIn("gobo_tex", SC.light("spot", gobo="window"))                # las de siempre se escriben igual
        d["lights"] = [SC.light("spot"), SC.light("sun")]
        src = letter(os.path.join(self.dir, "logo.png"))
        GO.set_image(d, blobs, d["lights"][0], src)
        GO.set_image(d, blobs, d["lights"][0], src)
        os.remove(src)
        self.assertEqual([t["name"] for t in d["textures"].values()], ["logo"])
        d = SD.normalize(d)
        sc, warn = SD.resolve(d, SD.Blobs(os.path.join(self.dir, "escena")))
        self.assertEqual((warn, len(sc["textures"])), ([], 1))
        d["lights"].pop(0)
        GO.prune(d)
        self.assertEqual(d["textures"], {})

    @unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
    def test_the_shadow_reads_the_right_way(self):
        blobs, d = SD.Blobs(self.dir), SD.new_doc("x")
        sc = SC.new_scene()
        card(sc, "#FFFFFF", 200)
        SD.add_scene(d, sc, blobs)
        d["env"] = SC.environment({"strength": 0.0})
        li = SC.light("sun", dir=[0, 0, -1], intensity=3, angle=0, gobo_strength=1.0)
        d["lights"] = [li]
        GO.set_image(d, blobs, li, letter(os.path.join(self.dir, "f.png")))

        def lit(**kw):
            li.update(kw)
            sc = SD.resolve(d, blobs)[0]
            return img(sc, shot(sc, half=100, auto=False))[..., 0] > 100
        a = lit()
        ys, xs = np.nonzero(~a)
        x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
        self.assertGreater(x1 - x0, 60)
        at = lambda u, v: bool(a[int(y0 + (y1 - y0) * v), int(x0 + (x1 - x0) * u)])     # noqa: E731
        self.assertEqual([at(0.1, 0.9), at(0.9, 0.1), at(0.9, 0.9), at(0.6, 0.55)], [False, False, True, False])      # una F, derecha
        self.assertGreater((~lit(gobo_size=1.5)).sum(), (~a).sum() * 1.8)
        inv = lit(gobo_size=1.0, gobo_invert=True)
        self.assertLess((inv == a).mean(), 0.06)
        turned = lit(gobo_invert=False, gobo_turn=90.0)
        self.assertGreater((turned != a).mean(), 0.05)
        self.assertGreater(lit(gobo_tex="no está").mean(), 0.99)                      # si falta, no tapa nada

    @unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
    def test_two_lights_with_two_images(self):
        blobs, d = SD.Blobs(self.dir), SD.new_doc("x")
        sc = SC.new_scene()
        card(sc, "#FFFFFF", 200)
        SD.add_scene(d, sc, blobs)
        d["env"] = SC.environment({"strength": 0.0})
        half = os.path.join(self.dir, "m.png")
        Image.fromarray(np.uint8(np.r_[np.zeros((50, 100)), np.full((50, 100), 255)])).save(half)
        out = []
        for order in ((0, 1), (1, 0)):
            d["lights"] = [SC.light("sun", dir=[0, 0, -1], intensity=2, angle=0, gobo_strength=1.0, color=c) for c in ("#FF0000", "#0000FF")]
            for k, p in zip(order, (letter(os.path.join(self.dir, "f.png")), half)):
                GO.set_image(d, blobs, d["lights"][k], p)
            sc = SD.resolve(d, blobs)[0]
            out.append(img(sc, shot(sc, half=100, auto=False)))
        np.testing.assert_allclose(out[0][..., 0], out[1][..., 2], atol=25)
        self.assertGreater(np.abs(out[0][..., 0] - out[0][..., 2]).max(), 100)


class Halo(unittest.TestCase):
    def neon(self, back="#101010", strength=6.0):
        sc = SC.new_scene()
        sc["env"] = SC.environment({"strength": 0.0, "bg": back})
        card(sc, "#FFFFFF", 20, emissive="#FF2E88", emissive_strength=strength)
        return sc

    def test_studio_bloom_is_the_same_as_before(self):
        a = np.random.default_rng(3).random((60, 80, 3), np.float32)
        lin = NF._lin(a)
        hl = NF.highlight_mask(lin, 0.6)
        glow = NF._glow(lin * hl[..., None], 45) * (40 / 100.0 * 1.8)
        np.testing.assert_array_equal(NF.bloom(a, 40, 45, 0.6), NF._srgb(1 - (1 - np.clip(lin, 0, 1)) * (1 - np.clip(glow, 0, 1))))

    def test_nothing_is_written_until_used(self):
        self.assertNotIn("glow", SH.clean({}))
        self.assertNotIn("glow_radius", SH.clean({"glow": 0, "glow_radius": 50}))
        self.assertEqual(SH.clean({"glow": 400})["glow"], 100)

    @unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
    def test_a_neon_glows_with_its_colour(self):
        sc = self.neon()
        s = shot(sc, auto=False)
        a, b = img(sc, s), img(sc, {**s, "glow": 60, "glow_radius": 40})
        np.testing.assert_array_equal(a, img(sc, {**s, "glow": 0}))
        near, far = b[100, 125, :3] - a[100, 125, :3], b[3, 3, :3] - a[3, 3, :3]
        self.assertGreater(near[0], 40)
        self.assertGreater(near[0], near[1] * 2)
        self.assertLess(far.max(), near[0] / 4)

    @unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
    def test_a_white_background_does_not_glow(self):
        sc = self.neon("#FFFFFF", 0.0)
        s = shot(sc, auto=False)
        np.testing.assert_array_equal(img(sc, s), img(sc, {**s, "glow": 100}))

    @unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
    def test_over_transparent_it_can_be_laid_on_anything(self):
        sc = self.neon("#000000")
        s = {**shot(sc, auto=False), "glow": 60, "glow_radius": 40}
        a, b = img(sc, s), img(sc, {**s, "transparent": True})
        self.assertGreater(b[100, 125, 3], 30)
        self.assertLess(b[3, 3, 3], b[100, 125, 3] / 3)
        np.testing.assert_allclose(b[..., :3] * b[..., 3:] / 255, a[..., :3], atol=30)
        self.assertLess(np.abs(b[..., :3] * b[..., 3:] / 255 - a[..., :3]).mean(), 0.3)      # sobre negro, lo mismo que con fondo negro
        self.assertEqual(b[100, 100, 3], 255)


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Ventana(Base):
    def test_how_big_a_real_size_drawing_is(self):
        """«Dibujo» en un material a su tamaño real: al doble, la mitad de repeticiones. Lo guardado antes se ve igual."""
        v = self.load()
        v.select("node", next(n["id"] for n in v.doc["nodes"] if n["mesh"]))
        v.use_material("pf.wood")
        tex = lambda: v.doc["materials"][v.mat_id]["tex"]                              # noqa: E731
        was = SC.tex_matrix(tex())
        self.assertNotIn("zoom", tex())
        np.testing.assert_allclose(SC.tex_matrix({**tex(), "scale": [4.0, 4.0]}), was)
        v.ui._zoom(200)
        np.testing.assert_allclose(SC.tex_matrix(tex()), was / 2)
        v.ui._s_material()
        self.assertEqual(round(v.ui.m_scale.value()), 200)
        self.assertEqual(SD.normalize(v.doc)["materials"][v.mat_id]["tex"]["zoom"], 2.0)
        v._name = lambda *a: "Mi madera"
        v.save_material()
        mine = next(m for m in v.lib.all() if m["mine"])
        self.assertEqual(v.lib.load(mine["id"])[0]["tex"]["zoom"], 2.0)
        v.undo()
        np.testing.assert_allclose(SC.tex_matrix(tex()), was)

    def test_the_halo_in_the_panel(self):
        v = self.load()
        v.ui.show_tab("camera")
        self.assertTrue(v.ui.c_glow_r.isHidden())
        v.edit_shot(glow=35)
        self.assertFalse(v.ui.c_glow_r.isHidden())
        self.assertEqual(v.shot()["glow_radius"], SH.GLOW_RADIUS)
        v.edit_shot(glow=0)
        self.assertNotIn("glow", v.shot())

    def test_your_image_as_a_shadow(self):
        v = self.load()
        v.ui.show_tab("light")
        logo = letter(os.path.join(self.cfg, "..", "logo.png"))
        v._open_paths = lambda *_a: [logo]
        area = next(li for li in v.doc["lights"] if li["type"] == "area")
        v.select("light", area["id"])
        n = len(v.doc["lights"])
        v.gobo_dialog()
        self.assertEqual((len(v.doc["lights"]), v.light()["type"], v.light()["gobo"]), (n + 1, "spot", "image"))
        self.assertFalse(v.ui.l_img.isHidden())
        self.assertIn("logo", v.ui.l_img_name.text())
        v.pick_gobo("window")
        self.assertTrue(v.ui.l_img.isHidden())
        v._open_paths = lambda *_a: self.fail("ya la tiene")
        v.pick_gobo("image")
        self.assertEqual(v.light()["gobo"], "image")
        v.edit_light("gobo_size", gobo_size=0.5)
        v.save_now()
        w = self.make()
        self.assertTrue(w.open_id(v.doc["id"]))
        self.assertEqual(w.doc["lights"][-1]["gobo_size"], 0.5)
        self.assertEqual(len(w.sc["textures"]), 1)
        v._open_paths = lambda *_a: []                                                # se arrepiente: nada cambia
        steps = len(v.hist.undo_stack)
        v.gobo_dialog()
        self.assertEqual(len(v.hist.undo_stack), steps)

    def test_touch_drag_and_undo(self):
        v = self.load()
        v.look_through(False)
        v.select("", "")
        v.set_tool("shine")
        self.assertEqual((v.tool(), v.item[0]), ("shine", "light"))
        li = v.light()
        before, steps = list(li["dir"]), len(v.hist.undo_stack)
        ray = v.viewer.layout3d.ray
        eye = v.viewer.layout3d.cams[v.viewer.layout3d.main].eye()
        c = LT.subject(v.sc)[0]
        hit = pick_scene(v.sc, eye, c - eye)
        v.viewer.pick = lambda x, y: hit
        v.viewer.layout3d.ray = lambda *a: (0, eye, c - eye)
        self.addCleanup(setattr, v.viewer.layout3d, "ray", ray)
        w = v.viewer
        QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, QPoint(300, 300))
        self.assertNotEqual(v.light()["dir"], before)
        self.assertEqual(len(v.hist.undo_stack), steps)                              # todo el arrastre, un paso
        QTest.mouseMove(w, QPoint(310, 300))
        QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, QPoint(310, 300))
        self.assertEqual(len(v.hist.undo_stack), steps + 1)
        self.assertTrue(v.ui.l_shine.isChecked() or v.ui.tab != "light")
        v.undo()
        np.testing.assert_allclose(v.doc["lights"][0]["dir"], before)

    def load(self):
        self.v.import_file(self.path)
        self.wait(lambda: not self.v.empty)
        return self.v

    def test_choose_change_and_undo(self):
        v = self.load()
        v.ui.show_tab("light")
        before = dict(v.doc["env"])
        v.ready_gradient("sky")
        self.assertEqual(v.doc["env"]["grad"]["kind"], "up")
        self.assertFalse(v.ui.b_box.isHidden())
        self.assertEqual(v.ui.b_names[0].text(), "Arriba")
        v.swap_gradient()
        self.assertEqual(v.doc["env"]["grad"]["a"], "#E6EEF3")
        v.set_gradient("center")
        self.assertEqual((v.doc["env"]["grad"]["a"], v.ui.b_names[0].text()), ("#E6EEF3", "En el centro"))
        v.set_gradient("")
        self.assertEqual(v.doc["env"], before)
        self.assertTrue(v.ui.b_box.isHidden())
        v.set_gradient("up")
        self.assertEqual(v.doc["env"]["grad"]["a"], "#E6EEF3")                      # recuerda el último
        for _ in range(5):
            v.undo()
        self.assertEqual(v.doc["env"], before)


if __name__ == "__main__":
    unittest.main()
