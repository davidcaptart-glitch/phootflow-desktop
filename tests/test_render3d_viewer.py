"""Visor común de los módulos 3D: aristas y caras, vistas y reparto, picking en la escena, pintor PBR y ratón.
Las de OpenGL se saltan sin él (con `offscreen`); para pasarlas, QT_QPA_PLATFORM=windows."""
import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QPointF, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from render3d import edges as ED  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import uv as UV  # noqa: E402
from render3d import views as VW  # noqa: E402
from render3d.pick import pick_scene  # noqa: E402
from render3d.viewer import SceneViewer  # noqa: E402
from tests.test_render3d import cube  # noqa: E402
from tests.test_render3d_scene import ball  # noqa: E402

app = QApplication.instance() or QApplication([])
OFF = pbr.SceneOffscreen()


def tearDownModule():
    OFF.close()


def at(x, y, z, k=1.0):
    m = np.diag([k, k, k, 1.0])
    m[:3, 3] = x, y, z
    return m


def solid(size=100.0) -> dict:
    """El cubo de las pruebas en una sola primitiva (24 vértices)."""
    pos, nrm, tri, uv = [], [], [], []
    for i, p in enumerate(cube(size)["pieces"].values()):
        pos.append(p["pos"])
        nrm.append(p["nrm"])
        uv.append(np.array([[0, 1], [1, 1], [1, 0], [0, 0]], float))
        tri.append(p["tri"] + 4 * i)
    return SC.prim(np.concatenate(pos), np.concatenate(tri), np.concatenate(nrm), np.concatenate(uv))


def one(prim=None, mat=None, m=None) -> dict:
    sc = SC.new_scene()
    p = prim or solid()
    p["mat"] = SC.add_material(sc, mat or SC.material("matte"))
    SC.add_object(sc, p, "Pieza", at(0, 0, 0) if m is None else m)
    return sc


class Aristas(unittest.TestCase):
    def test_a_cube_has_twelve_edges_and_six_faces(self):
        p = solid()
        self.assertEqual(len(ED.feature_edges(p)), 12)
        self.assertEqual(len(ED.all_edges(p)), 18)          # y las seis diagonales
        self.assertEqual(ED.face_groups(p).tolist(), [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5])

    def test_a_ball_has_none(self):
        self.assertEqual(len(ED.feature_edges(ball(50, 24))), 0)

    def test_closed_and_volume(self):
        p = solid()
        self.assertTrue(ED.is_closed(p))
        self.assertAlmostEqual(ED.volume(p), 1e6, delta=1)
        self.assertFalse(ED.is_closed(SC.prim(p["pos"], p["tri"][:-1], p["nrm"])))
        t = p["tri"].copy()
        t[0] = t[0][::-1]
        self.assertFalse(ED.is_closed(SC.prim(p["pos"], t, p["nrm"])))
        self.assertAlmostEqual(ED.volume(ball(50, 40)) / (4 / 3 * math.pi * 50 ** 3), 1, delta=0.01)

    def test_the_faces_of_the_solid_win(self):
        p = solid()
        p["face"] = np.array([0] * 4 + [1] * 8)
        self.assertEqual(ED.face_groups(p).tolist(), [0] * 4 + [1] * 8)
        self.assertLess(len(ED.feature_edges(p)), 12)

    def test_degenerate_triangles_do_not_break(self):
        p = SC.prim([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 0, 0], [0, 1, 2]])
        self.assertEqual(len(ED.feature_edges(p)), 3)
        self.assertEqual(len(ED.face_groups(p)), 2)


class Vistas(unittest.TestCase):
    BOX = (np.array([-100.0, 0, -50]), np.array([100.0, 80, 50]))

    def project(self, cam, pt, aspect=1.0):
        proj, view = cam.matrices(aspect)
        q = proj @ view @ np.append(np.asarray(pt, float), 1)
        return q[:3] / q[3]

    def test_named_views_look_where_they_say(self):
        want = {"top": ("x", "-z"), "front": ("x", "y"), "right": ("-z", "y"), "left": ("z", "y"), "back": ("-x", "y")}
        ax = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}
        for name, (right, up) in want.items():
            c = VW.ViewCamera(name)
            c.fit(self.BOX)
            for lab, k in ((right, 0), (up, 1)):
                v = np.array(ax[lab[-1]], float) * (-1 if lab[0] == "-" else 1) * 10
                d = self.project(c, c.target + v) - self.project(c, c.target)
                self.assertGreater(d[k], 0.01, name)
                self.assertAlmostEqual(d[1 - k], 0, places=6, msg=name)

    def test_fit_shows_everything(self):
        for name in VW.VIEWS:
            for size in (1e-1, 1.0, 1e3):                    # de un anillo a un edificio
                box = tuple(v * size for v in self.BOX)
                for aspect in (0.4, 1.0, 2.5):
                    c = VW.ViewCamera(name)
                    c.fit(box, aspect)
                    q = np.array([self.project(c, (x, y, z), aspect) for x in (box[0][0], box[1][0])
                                  for y in (box[0][1], box[1][1]) for z in (box[0][2], box[1][2])])
                    self.assertLessEqual(np.abs(q).max(), 1.0, (name, size, aspect))
                    self.assertGreater(np.abs(q[:, :2]).max(), 0.6, (name, size, aspect))

    def test_zoom_keeps_what_is_under_the_cursor(self):
        c = VW.ViewCamera("front")
        c.fit(self.BOX, 1.5)
        o, d = c.ray(300, 50, 600, 400)
        p = o + d * c.dist
        c.zoom(0.5, 300, 50, 600, 400)
        q = self.project(c, p, 1.5)
        self.assertAlmostEqual((q[0] + 1) * 300, 300, places=4)
        self.assertAlmostEqual((1 - q[1]) * 200, 50, places=4)

    def test_pan_follows_the_mouse(self):
        for name in ("top", "front", "persp"):
            c = VW.ViewCamera(name)
            c.fit(self.BOX, 1.5)
            p = c.target.copy()
            c.pan(30, -20, 400)
            q = self.project(c, p, 1.5)
            np.testing.assert_allclose([(q[0] + 1) * 300 - 300, (1 - q[1]) * 200 - 200], [30, -20], atol=1e-3)

    def test_isometric(self):
        c = VW.ViewCamera("iso")
        c.fit(self.BOX)
        lengths = [np.linalg.norm((self.project(c, c.target + v) - self.project(c, c.target))[:2]) for v in np.eye(3) * 10]
        np.testing.assert_allclose(lengths, lengths[0], rtol=1e-9)        # los tres ejes miden lo mismo

    def test_turning_a_plan_makes_it_3d(self):
        c = VW.ViewCamera("top")
        c.orbit(10, -10)
        self.assertEqual((c.view, c.ortho), ("persp", False))

    def test_layout(self):
        lay = VW.ViewLayout()
        self.assertEqual(lay.rects(800, 600), {lay.main: (0, 0, 800, 600)})
        lay.set_mode("quad")
        r = lay.rects(801, 601)
        self.assertEqual(sum(a[2] * a[3] for a in r.values()), (801 - VW.GAP) * (601 - VW.GAP))
        self.assertEqual([lay.at(*p, 801, 601) for p in ((5, 5), (790, 5), (5, 590), (790, 590))], [0, 1, 2, 3])
        self.assertEqual(lay.splitter(400, 20, 801, 601), "x")
        self.assertEqual(lay.splitter(400, 300, 801, 601), "xy")
        lay.drag("x", 0, 0, 801, 601)
        self.assertGreater(lay.rects(801, 601)[0][2], 80)     # nunca se pierde una vista
        lay.toggle_big(2)
        self.assertEqual(lay.rects(800, 600), {2: (0, 0, 800, 600)})
        lay.toggle_big(2)
        self.assertEqual(len(lay.rects(800, 600)), 4)

    def test_order_is_data(self):
        for name, views in VW.ORDERS.items():
            lay = VW.ViewLayout(name)
            self.assertEqual([c.view for c in lay.cams], list(views))
            self.assertEqual([lay.cams[i].view for i in lay.shown()], ["persp"])
            self.assertEqual(VW.ViewLayout.from_dict(lay.to_dict()).to_dict(), lay.to_dict())
        lay = VW.ViewLayout("rhino")
        lay.set_mode("quad")
        lay.active, cam = 2, lay.cams[2]                         # el alzado, con su cámara
        lay.set_order("european")
        self.assertIs(lay.cams[0], cam)
        self.assertEqual(lay.active, 0)
        a, p = lay.cams[0], lay.cams[2]
        self.assertEqual((a.view, p.view), ("front", "top"))      # la planta, debajo del alzado
        self.assertEqual(lay.set_order("otro"), {0: 0, 1: 1, 2: 2, 3: 3})

    def test_saved_layout_survives_and_bad_ones_do_not_break(self):
        import json
        lay = VW.ViewLayout()
        lay.set_mode("quad")
        lay.fit(self.BOX, 800, 600)
        lay.drag("xy", 500, 200, 800, 600)
        lay.cams[1].orbit(40, 5)
        back = VW.ViewLayout.from_dict(json.loads(json.dumps(lay.to_dict())))
        self.assertEqual(back.to_dict(), lay.to_dict())
        for bad in (None, [], {"mode": 3}, {"order": []}, {"order": "x"}, {"mode": "quad", "active": "x", "big": 9, "ratios": ["a", None]},
                    {"mode": "quad", "ratios": [float("nan"), 5], "cams": [None, {"view": [], "dist": -1}] * 4},
                    {"cams": [{"target": [1, float("inf"), 0], "yaw": "x", "fov": 0}], "active": {}}):
            got = VW.ViewLayout.from_dict(bad)
            self.assertTrue(got.rects(800, 600))
            for c in got.cams:
                self.assertTrue(np.isfinite(c.matrices(1.0)[0]).all())


class Elegir(unittest.TestCase):
    def test_moved_and_scaled_objects(self):
        sc = one(m=at(0, 0, 0))
        far = SC.add_object(sc, solid(), "Detrás", at(0, 0, -500, 3))
        h = pick_scene(sc, (0, 0, 1000), (0, 0, -1))
        self.assertAlmostEqual(h["dist"], 950, places=6)
        np.testing.assert_allclose(h["normal"], (0, 0, 1), atol=1e-9)
        np.testing.assert_allclose(h["point"], (0, 0, 50), atol=1e-6)
        h = pick_scene(sc, (120, 0, 1000), (0, 0, -7))        # fuera del pequeño; la dirección no hace falta unitaria
        self.assertEqual(h["node"], far)
        self.assertAlmostEqual(h["dist"], 1350, places=6)
        self.assertIsNone(pick_scene(sc, (999, 0, 1000), (0, 0, -1)))
        first = sc["nodes"][0]["id"]
        self.assertEqual(pick_scene(sc, (0, 0, 1000), (0, 0, -1), hidden=[first])["node"], far)

    def test_a_jewel(self):
        sc = one(solid(0.5))
        self.assertAlmostEqual(pick_scene(sc, (0, 0, 10), (0, 0, -1))["dist"], 9.75, places=6)

    def test_a_flattened_object_is_skipped(self):
        self.assertIsNone(pick_scene(one(m=np.diag([1.0, 1, 0, 1])), (0, 0, 10), (0, 0, -1)))


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Pintor(unittest.TestCase):
    BARE = {"grid": False, "edges": False, "bg": "#204060"}

    def shot(self, sc, view="front", opts=None, size=(120, 120), **kw) -> np.ndarray:
        c = VW.ViewCamera(view)
        c.fit((np.full(3, -60.0), np.full(3, 60.0)), size[0] / size[1])
        im = OFF.render(sc, c, QSize(*size), opts={**self.BARE, **(opts or {})}, **kw).convertToFormat(QImage.Format_RGBA8888)
        return np.frombuffer(im.constBits(), np.uint8).reshape(size[1], size[0], 4).astype(int)

    def sun(self, **k):
        return SC.light("sun", dir=[0, 0, -1], intensity=2.0, shadow=False, **k)

    def test_color_and_background(self):
        a = self.shot(one(mat=SC.material("matte", color="#C02020")))
        r, g, b, _ = a[60, 60]
        self.assertGreater(r, g + 60)
        self.assertEqual(tuple(a[2, 2]), (0x20, 0x40, 0x60, 255))

    def test_a_solid_with_its_own_edges_is_not_shown_as_a_mesh(self):
        """Alambre: si la pieza trae sus aristas (FORMS), solo esas y el contorno de lo curvo; si no (RENDER), la malla."""
        bg = np.array([0x20, 0x40, 0x60])

        def inked(p, view="front"):
            return np.abs(self.shot(one(p), view, {"mode": "wire"})[..., :3] - bg).sum(-1) > 40
        a, b = solid(), solid()
        b["lines"] = ED.feature_edges(b)
        self.assertGreater(inked(a)[50:70, 50:70].sum(), 0)            # la diagonal pasa por el centro
        self.assertEqual(inked(b)[50:70, 50:70].sum(), 0)
        self.assertGreater(inked(b).sum(), 200)
        a, b = ball(50, 24), ball(50, 24)
        b["lines"] = np.zeros((0, 2, 3))                               # una esfera no tiene ninguna arista
        for view in ("front", "persp"):
            m, s = inked(a, view), inked(b, view)
            self.assertGreater(s.sum(), 100)                           # y aun así se ve su contorno
            self.assertLess(s.sum() * 4, m.sum())
            self.assertEqual(s[45:75, 45:75].sum(), 0)

    def test_always_opaque(self):
        """Ni el cristal ni las líneas dejan ver lo que hay detrás de la ventana."""
        sc = one(mat=SC.material("glass"))
        for mode in pbr.MODES:
            a = self.shot(sc, "persp", {"mode": mode, "grid": True, "edges": True})
            self.assertEqual(a[..., 3].min(), 255, mode)

    def test_metal_is_not_plastic_and_rough_is_not_smooth(self):
        def mean(**k):
            sc = one(ball(50, 32), SC.material("matte", color="#D0A040", **k))
            sc["lights"] = [self.sun()]
            return self.shot(sc)
        smooth, rough = mean(metallic=1.0, roughness=0.1), mean(metallic=1.0, roughness=0.9)
        self.assertGreater(smooth[..., :3].sum(2).max(), rough[..., :3].sum(2).max())
        self.assertGreater(np.abs(smooth - mean(metallic=0.0, roughness=0.1)).max(), 40)

    def test_lights(self):
        sc = one(mat=SC.material("matte", color="#808080"))
        level = {}
        for name, li in (("sol", self.sun()), ("rojo", self.sun(color="#FF0000")),
                         ("cerca", SC.light("point", pos=[0, 0, 350], intensity=0.1, shadow=False)),
                         ("lejos", SC.light("point", pos=[0, 0, 1550], intensity=0.1, shadow=False)),
                         ("foco fuera", SC.light("spot", pos=[0, 0, 350], dir=[0, 1, 0], intensity=0.1, shadow=False)),
                         ("área de espaldas", SC.light("area", pos=[0, 0, 350], dir=[0, 0, 1], intensity=0.1, shadow=False))):
            sc["lights"] = [li]
            level[name] = self.shot(sc)[60, 60, :3]
        self.assertGreater(level["rojo"][0], level["rojo"][1] + 20)
        self.assertGreater(level["cerca"][0], level["lejos"][0] + 10)
        self.assertGreater(level["cerca"][0], level["foco fuera"][0] + 10)
        np.testing.assert_allclose(level["foco fuera"], level["área de espaldas"], atol=1)

    def test_shadow(self):
        sc = one(solid(40), m=at(0, 25, 0))
        floor = SC.prim([[-60, 0, -60], [-60, 0, 60], [60, 0, 60], [60, 0, -60]], [[0, 1, 2], [0, 2, 3]])
        floor["mat"] = SC.add_material(sc, SC.material("matte", color="#A0A0A0"))
        SC.add_object(sc, floor, "Suelo")
        sc["lights"] = [SC.light("sun", dir=[1, -1, 0], intensity=2.0)]
        on, off = self.shot(sc, "top"), self.shot(sc, "top", {"shadows": False})
        self.assertGreater((off - on)[60, 85, 0], 25)             # a la derecha del cubo cae la sombra
        np.testing.assert_allclose(on[60, 8], off[60, 8], atol=1)      # y a la izquierda, el suelo sin manchas

    def test_texture_the_right_way_up(self):
        img = QImage(8, 8, QImage.Format_RGB32)
        img.fill(QColor("#0000FF"))
        for x in range(8):
            for y in range(4):
                img.setPixelColor(x, y, QColor("#FF0000"))             # arriba, rojo
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        sc = one(mat=SC.material("matte", color="#FFFFFF"))
        t = SC.add_texture(sc, bytes(buf.data()))
        next(iter(sc["materials"].values()))["maps"]["base"] = t
        a = self.shot(sc)
        self.assertGreater(a[35, 60, 0], a[35, 60, 2] + 80)
        self.assertGreater(a[85, 60, 2], a[85, 60, 0] + 80)
        sc["textures"][t] = {**sc["textures"][t], "data": b"esto no es una imagen"}      # dañada: solo el color
        self.assertLess(np.ptp(self.shot(sc)[60, 60, :3]), 20)

    def test_glass_lets_see_behind(self):
        sc = one(solid(30), SC.material("matte", color="#E02020"), at(0, 0, -40))
        g = solid(80)
        g["mat"] = SC.add_material(sc, SC.material("glass"))
        SC.add_object(sc, g, "Vidrio", at(0, 0, 40))
        a = self.shot(sc)
        self.assertGreater(a[60, 60, 0], a[60, 60, 1] + 40)

    def test_modes_edges_and_selection(self):
        sc = one()
        nid = sc["nodes"][0]["id"]
        flat = self.shot(sc, opts={"mode": "hidden"})
        self.assertEqual(tuple(flat[60, 60, :3]), (0x20, 0x40, 0x60))      # el relleno, del color del fondo
        self.assertGreater(np.abs(flat[60, :, :3] - (0x20, 0x40, 0x60)).max(), 60)
        self.assertGreater(np.abs(self.shot(sc, selected=[nid]) - self.shot(sc)).max(), 15)
        mask = ED.face_groups(sc["meshes"][sc["nodes"][0]["mesh"]]["prims"][0]) == 0          # la cara de delante
        a = self.shot(sc, faces=[(nid, 0, mask)])
        np.testing.assert_allclose(a[60, 60, :3], (0xEB, 0x05, 0x73), atol=2)
        np.testing.assert_array_equal(self.shot(sc, "back", faces=[(nid, 0, mask)]), self.shot(sc, "back"))

    def test_four_views_are_the_same_as_each_one_alone(self):
        sc = one()
        lay = VW.ViewLayout()
        lay.set_mode("quad")
        lay.fit(SC.bbox(sc), 402, 302)
        im = OFF.render(sc, size=QSize(402, 302), layout=lay)
        for i, (x, y, w, h) in lay.rects(402, 302).items():
            solo = OFF.render(sc, lay.cams[i], QSize(w, h))
            self.assertEqual(im.pixelColor(x + w // 2, y + h // 2), solo.pixelColor(w // 2, h // 2), VW.ORDERS[lay.order][i])

    def test_only_what_changed_is_uploaded(self):
        sc = one()
        self.shot(sc)
        before = {k: v["vao"] for k, v in OFF.r.prims.items()}
        sc["nodes"][0]["matrix"] = at(10, 0, 0).tolist()
        self.shot(sc)
        self.assertEqual({k: v["vao"] for k, v in OFF.r.prims.items()}, before)
        self.shot(one(ball(20)))
        self.assertEqual(len(OFF.r.prims), 1)

    def test_empty_scene_and_no_scene(self):
        for sc in (SC.new_scene(), None):
            self.assertEqual(tuple(self.shot(sc)[60, 60, :3]), (0x20, 0x40, 0x60))

    def test_normal_map_moves_the_light(self):
        p = UV.planar(solid(), "z")
        sc = one(p, SC.material("matte", color="#A0A0A0"))
        sc["lights"] = [SC.light("sun", dir=[-1, 0, -1], intensity=2.0, shadow=False)]
        plain = self.shot(sc)[60, 60, 0]
        img = QImage(4, 4, QImage.Format_RGB32)
        img.fill(QColor(230, 128, 200))                               # inclinada hacia +X, de donde viene la luz
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        next(iter(sc["materials"].values()))["maps"]["normal"] = SC.add_texture(sc, bytes(buf.data()))
        self.assertGreater(self.shot(sc)[60, 60, 0], plain + 5)


class Raton(unittest.TestCase):
    """El visor sin enseñarlo: la selección y las cámaras no necesitan OpenGL."""

    def setUp(self):
        self.sc = one()
        self.b = SC.add_object(self.sc, solid(), "Otro", at(300, 0, 0))
        self.a = self.sc["nodes"][0]["id"]
        self.v = SceneViewer()
        self.addCleanup(self.v.deleteLater)
        self.v.resize(802, 602)
        self.v.set_order("rhino")
        self.v.set_mode("quad")
        self.v.set_scene(self.sc)

    def ev(self, kind, x, y, button=Qt.LeftButton, mods=Qt.NoModifier):
        fn = {"press": self.v.mousePressEvent, "move": self.v.mouseMoveEvent, "up": self.v.mouseReleaseEvent,
              "dbl": self.v.mouseDoubleClickEvent}[kind]
        fn(QMouseEvent(QEvent.MouseMove, QPointF(x, y), QPointF(x, y), button, button, mods))

    def click(self, x, y, mods=Qt.NoModifier):
        self.ev("press", x, y, mods=mods)
        self.ev("up", x, y, mods=mods)

    def where(self, pane, p):
        x, y, w, h = self.v.layout3d.rects(802, 602)[pane]
        proj, view = self.v.layout3d.cams[pane].matrices(w / h)
        q = proj @ view @ np.append(np.asarray(p, float), 1)
        return x + (q[0] / q[3] + 1) * w / 2, y + (1 - q[1] / q[3]) * h / 2

    def test_click_selects_in_any_view(self):
        for pane, p in ((0, (0, 50, 0)), (1, (0, 50, 0)), (2, (0, 0, 50))):
            self.v.select()
            self.click(*self.where(pane, p))
            self.assertEqual(self.v.nodes, [self.a], pane)
            self.assertEqual(self.v.layout3d.active, pane)
        self.click(*self.where(2, (300, 0, 50)), mods=Qt.ControlModifier)
        self.assertEqual(self.v.nodes, [self.a, self.b])
        self.click(*self.where(2, (0, 0, 50)), mods=Qt.ControlModifier)
        self.assertEqual(self.v.nodes, [self.b])
        self.click(*self.where(2, (150, 0, 0)))
        self.assertEqual(self.v.nodes, [])

    def test_faces(self):
        self.v.select_by = "face"
        self.click(*self.where(0, (0, 50, 0)))
        self.click(*self.where(2, (0, 0, 50)), mods=Qt.ShiftModifier)
        self.assertEqual([f[:2] for f in self.v.faces], [(self.a, 0)] * 2)
        self.assertEqual(len(set(self.v.faces)), 2)
        self.sc["nodes"] = [n for n in self.sc["nodes"] if n["id"] != self.a]
        self.v.set_scene(self.sc)                                      # se borró: deja de estar elegida
        self.assertEqual(self.v.faces, [])

    def test_drag_is_not_a_click(self):
        self.v.select([self.b])
        x, y = self.where(0, (0, 50, 0))
        cam = self.v.layout3d.cams[0]
        t = cam.target.copy()
        self.ev("press", x, y)
        self.ev("move", x + 30, y)
        self.ev("up", x + 30, y)
        self.assertEqual(self.v.nodes, [self.b])
        self.assertEqual(cam.view, "top")                              # en planta el izquierdo desplaza
        self.assertLess(cam.target[0], t[0])
        yaw = self.v.layout3d.cams[1].yaw
        self.ev("press", 700, 100)
        self.ev("move", 740, 100)
        self.ev("up", 740, 100)
        self.assertNotEqual(self.v.layout3d.cams[1].yaw, yaw)
        for mods, moves in ((Qt.NoModifier, False), (Qt.ShiftModifier, True)):       # central: orbitar; con Mayús, desplazar
            yaw, t = self.v.layout3d.cams[1].yaw, self.v.layout3d.cams[1].target.copy()
            self.ev("press", 700, 100, Qt.MiddleButton, mods)
            self.ev("move", 740, 100, Qt.MiddleButton, mods)
            self.ev("up", 740, 100, Qt.MiddleButton, mods)
            self.assertEqual(self.v.layout3d.cams[1].yaw == yaw, moves)
            self.assertEqual(not np.allclose(self.v.layout3d.cams[1].target, t), moves)

    def test_splitter_and_double_click(self):
        self.ev("press", 401, 100)
        self.ev("move", 300, 100)
        self.ev("up", 300, 100)
        self.assertAlmostEqual(self.v.layout3d.rx, 300 / 802)
        self.assertEqual(self.v.nodes, [])
        self.ev("dbl", 700, 500)
        self.assertEqual(self.v.layout3d.shown(), [3])
        self.ev("dbl", 700, 500)
        self.assertEqual(len(self.v.layout3d.shown()), 4)

    def test_changing_the_order_moves_the_options(self):
        self.v.set_option("mode", "hidden", 0)                         # la planta
        self.v.set_order("european")
        self.assertEqual(self.v.pane_opts, {2: {"mode": "hidden"}})
        self.click(*self.where(2, (0, 50, 0)))
        self.assertEqual(self.v.nodes, [self.a])

    def test_state(self):
        d = self.v.state()
        w = SceneViewer()
        self.addCleanup(w.deleteLater)
        w.restore(d)
        self.assertEqual(w.state(), d)

    @unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
    def test_on_screen(self):
        self.v.setAttribute(Qt.WA_ShowWithoutActivating)
        self.v.show()
        for _ in range(5):
            app.processEvents()
        self.assertTrue(self.v.r.ok, self.v.r.err)
        self.assertEqual(len(self.v.r.prims), 2)
        im = self.v.grab_image(1.0)
        self.assertEqual((im.width(), im.height()), (self.v.width(), self.v.height()))
        self.assertGreater(self.v.grab_image(2.0, pane=1).width(), 700)
        self.v.release_gl()
        self.v.hide()


class OtraVentana(unittest.TestCase):
    """Pasar a otro panel u otra ventana estrena contexto: lo de antes se suelta con el suyo aún vivo (si no, el programa se cerraba)."""

    def move(self, vw, first, tex, n=12):
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QVBoxLayout, QWidget
        ws = [QWidget(), QWidget()]
        for w in ws:
            w.setAttribute(Qt.WA_DontShowOnScreen, True)
            QVBoxLayout(w)
            w.resize(300, 300)
        ws[0].layout().addWidget(vw)
        for w in ws:
            w.show()
        QTest.qWait(60)
        if not vw.r.ok:
            self.skipTest("sin OpenGL 3.3 en pantalla")
        first()
        vw.update()
        QTest.qWait(60)
        for i in range(n):
            old = tex()
            self.assertTrue(old.isCreated())
            ws[(i + 1) % 2].layout().addWidget(vw)
            QTest.qWait(30)
            vw.grabFramebuffer()
            self.assertFalse(old.isCreated())
            self.assertTrue(tex().isCreated())                           # y se ha vuelto a subir
        last = tex()
        for w in ws:
            w.deleteLater()
        QTest.qWait(30)
        self.assertFalse(last.isCreated())                               # también al cerrar la ventana

    def test_the_scene_viewer(self):
        img = QImage(8, 8, QImage.Format_RGBA8888)
        img.fill(Qt.blue)
        b = QBuffer()
        b.open(QIODevice.WriteOnly)
        img.save(b, "PNG")
        sc = one()
        key = SC.add_texture(sc, bytes(b.data()))
        next(iter(sc["materials"].values()))["maps"] = {"base": key}
        vw = SceneViewer()
        self.move(vw, lambda: vw.set_scene(sc), lambda: vw.r.textures[key][1])

    def test_the_surface_viewer(self):
        from render3d.surface import SurfaceViewer
        vw, mesh = SurfaceViewer(), cube(100)
        pid = next(iter(mesh["pieces"]))
        img = QImage(8, 8, QImage.Format_RGBA8888)
        img.fill(Qt.blue)

        def first():
            vw.set_scene(mesh)
            vw.set_faces({pid: {"art": img, "mat": None, "rect": (0, 0, 1, 1)}})
        self.move(vw, first, lambda: vw.r.faces[pid]["art"])


if __name__ == "__main__":
    unittest.main()
