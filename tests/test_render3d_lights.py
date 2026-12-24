"""Luces: EV, kelvin, suavidad, recetas a cualquier tamaño, fondo infinito, varias sombras y sombras proyectadas.
Las de OpenGL se saltan sin él; para pasarlas, QT_QPA_PLATFORM=windows."""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from render3d import glsl as SL  # noqa: E402
from render3d import lights as LT  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import scene_glb as SG  # noqa: E402
from render3d.views import ViewCamera  # noqa: E402
from tests.test_render3d_viewer import at, one, solid  # noqa: E402

app = QApplication.instance() or QApplication([])
OFF = pbr.SceneOffscreen()


def tearDownModule():
    OFF.close()


class Luz(unittest.TestCase):
    def test_power_in_ev(self):
        li = SC.light("spot", intensity=100, ev=1)
        self.assertEqual(SC.power(li), 200)
        self.assertEqual(SC.light("sun", ev="x", gobo=None, angle=500)["angle"], 90.0)

    def test_kelvin(self):
        self.assertEqual(LT.kelvin_color(5600), "#FFFFFF")
        warm, cold = LT.kelvin_color(3000), LT.kelvin_color(9000)
        self.assertGreater(int(warm[1:3], 16), int(warm[5:7], 16))
        self.assertLess(int(cold[1:3], 16), int(cold[5:7], 16))

    def test_softer_is_bigger_with_the_same_light(self):
        t = [0, 100, 0]
        for kind in SC.LIGHT_TYPES:
            li = LT.make({"type": kind, "yaw": 30, "pitch": 30, "lux": 5}, t, 100)
            li["ev"] = 1.0
            lux, shape = LT.lux_at(li, t), li["size"][0] / li["size"][1]
            for s in (0.0, 0.4, 0.9):
                LT.set_softness(li, s, t)
                self.assertAlmostEqual(LT.softness(li, t), s, places=6)
                self.assertAlmostEqual(LT.lux_at(li, t), lux, places=6)
            self.assertAlmostEqual(li["size"][0] / li["size"][1], shape)

    def test_glb_carries_the_real_power(self):
        sc = one()
        sc["lights"].append(SC.light("point", intensity=10, ev=2))
        self.assertAlmostEqual(SG.parse(SG.glb_bytes(sc))[0]["lights"][0]["intensity"], 40, places=4)


class Recetas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def doc(self, k=1.0):
        doc = SD.new_doc()
        blobs = SD.STORE.blobs(self.dir, doc["id"])
        SD.add_scene(doc, one(solid(100), SC.material("matte", color="#C04040"), at(0, 50 * k, 0, k)), blobs)
        return doc, blobs

    def test_all_recipes_at_any_size(self):
        for k in (0.2, 40.0):                                             # de 2 cm a 4 m
            doc, blobs = self.doc(k)
            for r in LT.recipes():
                LT.apply(doc, SD.resolve(doc, blobs)[0], blobs, r["id"])
                self.assertIn(r["env"], SL.ENVIRONMENTS)
                self.assertEqual(len(doc["lights"]), len(r["lights"]))
                self.assertEqual(LT.backdrop(doc) is not None, bool(r["backdrop"]))
                for li, s in zip(doc["lights"], r["lights"]):
                    self.assertIn(li["gobo"], SL.GOBOS)
                    self.assertAlmostEqual(LT.lux_at(li, [0, 50 * k, 0]), s["lux"], places=5)
                self.assertEqual(SD.normalize(doc)["lights"], doc["lights"])
            self.assertEqual((len(doc["nodes"]), len(doc["meshes"]), len(doc["materials"])), (1, 1, 1))   # sin restos

    def test_backdrop(self):
        doc, blobs = self.doc()
        box = SC.bbox(SD.resolve(doc, blobs)[0])
        LT.set_backdrop(doc, SD.resolve(doc, blobs)[0], blobs, "#336699")
        sc = SD.resolve(doc, blobs)[0]
        np.testing.assert_array_equal(SC.bbox(sc), box)                   # no cuenta al encuadrar
        nid = LT.backdrop(doc)["id"]
        lo, hi = SC.bbox(sc, {nid})
        self.assertLess(lo[1], 0)
        self.assertGreater(lo[1], -0.1)
        self.assertGreater(hi[1], 300)
        p = next(p for me in sc["meshes"].values() if me["name"] == "Fondo infinito" for p in me["prims"])
        n = np.cross(p["pos"][p["tri"][:, 1]] - p["pos"][p["tri"][:, 0]], p["pos"][p["tri"][:, 2]] - p["pos"][p["tri"][:, 0]])
        self.assertTrue((np.sum(n * p["nrm"][p["tri"][:, 0]], axis=1) > 0).all())        # mira hacia el sujeto
        LT.set_backdrop(doc, sc, blobs)
        self.assertIn("#336699", {m["color"] for m in doc["materials"].values()})        # el color se conserva
        self.assertEqual(len(doc["nodes"]), 2)


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Pintado(unittest.TestCase):
    def shot(self, sc, cam=None, **o) -> np.ndarray:
        img = OFF.render(sc, cam or self.cam(), QSize(300, 300), opts={"grid": False, "edges": False, **o}).convertToFormat(QImage.Format_RGB888)
        return np.frombuffer(img.constBits(), np.uint8).reshape(300, img.bytesPerLine())[:, :900].reshape(300, 300, 3).astype(int)

    def cam(self):
        c = ViewCamera("top")
        c.target, c.dist, c.radius = np.array([0.0, 0, 0]), 400 / np.tan(np.radians(c.fov) / 2), 400.0
        return c

    def scene(self, *lights):
        sc = one(solid(100), SC.material("matte", color="#FFFFFF"), at(0, 60, 0))
        q = LT.backdrop_prim(100)
        q["mat"] = next(iter(sc["materials"]))
        n = SC.add_object(sc, q, "Fondo")
        SC.node(sc, n)["role"] = "backdrop"
        sc["env"]["strength"] = 0.1
        sc["lights"] += lights
        return sc

    def test_each_light_has_its_own_shadow(self):
        def at_floor(a, x):
            return a[150, round(150 + x * 150 / 400), 1]
        suns = [SC.light("sun", dir=[d, -1, 0], intensity=2.0) for d in (1.5, -1.5)]
        both, none = self.shot(self.scene(*suns)), self.shot(self.scene(*suns), shadows=False)
        one_sun = self.shot(self.scene(suns[0]))
        self.assertLess(at_floor(one_sun, 110), 100)                       # la del primero cae a la derecha
        self.assertGreater(at_floor(one_sun, -110), at_floor(one_sun, 110) + 40)
        for x in (110, -110):
            self.assertLess(at_floor(both, x), at_floor(none, x) - 15)
        self.assertGreater(at_floor(both, 280), at_floor(both, 110) + 15)

    def test_shadow_reaches_far_backdrop(self):
        low = SC.light("sun", dir=[1, -0.28, 0], intensity=4.0)            # muy rasante: la sombra cae lejos
        a = self.shot(self.scene(low))
        self.assertLess(a[150, 150 + 90, 1], a[230, 150 + 90, 1] - 30)

    def test_gobos(self):
        plain = self.shot(self.scene(SC.light("sun", dir=[0.3, -1, 0])))
        for g in list(SL.GOBOS)[1:]:
            a = self.shot(self.scene(SC.light("sun", dir=[0.3, -1, 0], gobo=g, gobo_strength=1.0)))
            self.assertGreater(np.abs(a - plain).mean(), 0.5, g)
            off = self.shot(self.scene(SC.light("sun", dir=[0.3, -1, 0], gobo=g, shadow=False)))
            self.assertGreater(np.abs(off - plain).mean(), 0.5, g)

    def test_more_shadows_than_there_is_room_for(self):
        ls = [SC.light("spot", pos=[300 * np.cos(i), 500, 300 * np.sin(i)], dir=[-np.cos(i), -1.6, -np.sin(i)], intensity=0.2) for i in range(7)]
        self.assertGreater(self.shot(self.scene(*ls)).std(), 3)
        self.assertEqual(OFF.gl.ctx.functions().glGetError() if OFF.gl.make_current() else 0, 0)
        self.shot(self.scene(ls[0]))                                       # y de vuelta a una sola


def cut_stone(k: int = 8, r: float = 50.0, repeat: bool = False) -> dict:
    """Una piedra tallada sencilla: tabla, corona y culata, en facetas planas."""
    a = np.arange(k) * 2 * np.pi / k
    ring = lambda q, y: np.column_stack([q * np.cos(a), np.full(k, y), q * np.sin(a)])  # noqa: E731
    top, mid, low = ring(r * .55, r * .35), ring(r, 0.0), np.array([0, -r * .8, 0])
    t = []
    for i in range(k):
        j = (i + 1) % k
        t += [(np.array([0, r * .35, 0]), top[j], top[i]), (top[i], top[j], mid[j]), (top[i], mid[j], mid[i]), (mid[i], mid[j], low)]
    p = np.array(t + (t[:3] if repeat else []))
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    out = (n * p.mean(axis=1)).sum(axis=1) < 0
    p[out] = p[out][:, ::-1]
    n[out] *= -1
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    return SC.prim(p.reshape(-1, 3), np.arange(len(p) * 3).reshape(-1, 3), np.repeat(n, 3, axis=0))


class Reflejos(unittest.TestCase):
    def test_only_a_cut_stone_has_facets(self):
        g = pbr.gem_planes(cut_stone())
        self.assertEqual(len(g), 17)                                         # tabla + 8 de corona + 8 de culata
        self.assertEqual(len(pbr.gem_planes(cut_stone(repeat=True))), 17)    # con caras repetidas, la misma
        p = cut_stone()
        self.assertIsNone(pbr.gem_planes({**p, "tri": p["tri"][:-3]}))       # abierta
        self.assertIsNone(pbr.gem_planes({**p, "nrm": p["pos"] / np.linalg.norm(p["pos"], axis=1, keepdims=True)}))   # suavizada
        self.assertIsNone(pbr.gem_planes(next(iter(one()["meshes"].values()))["prims"][0]))   # un cubo

    @unittest.skipUnless(OFF.ok, "sin OpenGL")
    def test_a_mirror_shows_the_panel(self):
        """Una luz de área se ve en un metal como un panel de bordes limpios; en uno mate, no."""
        def look(rough, kind):
            sc = SC.new_scene()
            m = SC.add_material(sc, SC.material(color="#FFFFFF", metallic=1.0, roughness=rough))
            p = np.array([[-100, -100, 0], [100, -100, 0], [100, 100, 0], [-100, 100, 0]], float)
            SC.add_object(sc, SC.prim(p, [[0, 1, 2], [0, 2, 3]], np.tile([0, 0, 1.0], (4, 1)), None, m), "Espejo")
            sc["env"]["strength"] = 0.0
            li = SC.light(kind, size=[80, 80], radius=1.0)
            LT.place(li, [0, 0, 0], 0, 0, 400)
            LT.set_lux(li, [0, 0, 0], 2.0)
            sc["lights"].append(li)
            v = ViewCamera("front")
            v.fit((np.array([-100, -100, 0.]), np.array([100, 100, 0.])))
            return OFF.render(sc, v, QSize(200, 200), opts={"grid": False, "edges": False, "bg": "#000000"})
        im = look(0.05, "area")
        self.assertGreater(im.pixelColor(100, 100).lightness(), 240)
        self.assertLess(im.pixelColor(100, 20).lightness(), 60)
        side = [im.pixelColor(x, 100).lightness() for x in range(0, 200)]
        self.assertGreater(sum(v > 200 for v in side), 15)                    # un panel, no un punto

    @unittest.skipUnless(OFF.ok, "sin OpenGL")
    def test_jewelry_light_reaches_under_the_metal(self):
        """Un metal pulido solo enseña lo que refleja: con la luz «Joyería», por abajo no puede quedar negro ni quemado."""
        a, b = np.meshgrid(np.linspace(0, 2 * np.pi, 65), np.linspace(0, np.pi, 33))
        n = np.column_stack([(np.sin(b) * np.cos(a)).ravel(), np.cos(b).ravel(), (np.sin(b) * np.sin(a)).ravel()])
        i = (np.arange(32)[:, None] * 65 + np.arange(64)).ravel()
        tri = np.concatenate([np.column_stack([i, i + 1, i + 65]), np.column_stack([i + 1, i + 66, i + 65])])
        r = next(x for x in LT.recipes() if x["id"] == "jewelry")
        for color in ("#F2C063", "#F3F1EC", "#E9E4D8"):                       # oro, plata y platino
            sc = SC.new_scene()
            SC.add_object(sc, SC.prim(n * 50, tri, n, None, SC.add_material(sc, SC.material(color=color, metallic=1.0, roughness=0.14))), "Bola")
            sc["env"].update(kind=r["env"], strength=r["strength"])
            c, rad, _y = LT.subject(sc)
            sc["lights"] = [LT.make(s, c, rad) for s in r["lights"]]
            v = ViewCamera("front")
            v.fit((np.full(3, -50.0), np.full(3, 50.0)))
            im = OFF.render(sc, v, QSize(200, 200), opts={"grid": False, "edges": False, "bg": "#000000"})
            low = [im.pixelColor(x, y).lightness() for x in range(80, 121, 4) for y in range(115, 161, 5)]
            self.assertGreater(min(low), 60, color)
            self.assertLess(np.mean(low), 235, color)

    @unittest.skipUnless(OFF.ok, "sin OpenGL")
    def test_facets_sparkle(self):
        """La piedra tallada refracta: sus facetas quedan muy distintas entre sí y con destellos de color."""
        sc = SC.new_scene()
        m = SC.add_material(sc, SC.material("glass", ior=2.42))
        SC.add_object(sc, {**cut_stone(), "mat": m}, "Piedra")
        sc["env"]["kind"], sc["env"]["strength"] = "studio", 0.6
        r = next(x for x in LT.recipes() if x["id"] == "jewelry")
        c, rad, _y = LT.subject(sc)
        sc["lights"] = [LT.make(s, c, rad) for s in r["lights"]]
        v = ViewCamera("front")
        v.fit((np.array([-50, -40, -50.]), np.array([50, 18, 50.])))
        im = OFF.render(sc, v, QSize(200, 200), opts={"grid": False, "edges": False, "bg": "#808080"})
        c = [im.pixelColor(x, y) for x in range(70, 131, 3) for y in range(80, 121, 3)]
        self.assertGreater(np.std([q.lightness() for q in c]), 25)
        self.assertGreater(max(abs(q.red() - q.blue()) for q in c), 12)


if __name__ == "__main__":
    unittest.main()
