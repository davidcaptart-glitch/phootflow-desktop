"""La imagen por muestras: colores fieles, sombra suave, enfoque, rincones, fondo transparente, y que se pueda parar.
Con QT_QPA_PLATFORM=windows (sin OpenGL se saltan)."""
import math
import os
import sys
import tempfile
import unittest

import numpy as np
from PySide6.QtGui import QImage

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

import export_formats as EF  # noqa: E402
from render3d import gizmo as GZ  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import shots as SH  # noqa: E402
from render3d import still as ST  # noqa: E402
from tests.test_render3d_lights import cut_stone  # noqa: E402
from tests.test_render3d_viewer import at, one, solid  # noqa: E402


def card(sc, color, size=100, m=None, **kw):
    """Un cartón mate mirando al frente."""
    r = size / 2
    mat = SC.add_material(sc, SC.material("matte", color=color, roughness=1.0, ior=1.0, **kw))
    return SC.add_object(sc, SC.prim([[-r, -r, 0], [r, -r, 0], [r, r, 0], [-r, r, 0]], [[0, 1, 2], [0, 2, 3]], mat=mat), matrix=m)


def shot(sc, half=50, size=(200, 200), dist=None, **kw):
    s = SH.new(sc, size=size)
    c = SH.camera(s)
    c.yaw = c.pitch = 0.0
    c.target, c.radius = np.zeros(3), 300.0
    c.dist = dist or half / math.tan(math.radians(c.fov) / 2)
    s.update(view=c.state(), **kw)
    return s


class Muestras(unittest.TestCase):
    def test_well_spread(self):
        for n in (24, 160):
            p = ST.pattern(n, 2)
            self.assertEqual(len(p), n)
            self.assertLess(np.abs(np.mean([s["sky"] for s in p], axis=0)).max(), 0.02)
            self.assertLess(np.abs(np.mean([s["lens"] for s in p], axis=0)).max(), 0.05)
            self.assertLessEqual(max(np.linalg.norm(s["lens"]) for s in p), 1)
            self.assertLess(np.abs(np.mean([s["lights"][1] for s in p], axis=0) - 0.5).max(), 0.07)
            np.testing.assert_allclose(np.mean([4 * max(s["sky"][1], 0) for s in p]), 1, atol=0.02)     # el cielo suma 1
        np.testing.assert_array_equal(ST.pattern(24, 1)[5]["px"], ST.pattern(24, 1)[5]["px"])

    def test_lens_keeps_the_focus_plane(self):
        c = SH.camera(shot(one()))
        eye, back = c.eye(), c.axes()[2]
        near, far = eye - back * 200, eye - back * 400
        for px in ((0.0, 0.0), (0.01, -0.02)):
            q = [GZ.project(ST.SampleCam(c, s, 200, px), 100, 100, [near + c.axes()[0] * 9, far])[0] for s in ((0, 0), (5, -3))]
            np.testing.assert_allclose(q[0][0], q[1][0], atol=1e-6)
            self.assertGreater(np.linalg.norm(q[0][1] - q[1][1]), 0.5)

    def test_jitter_stays_on_the_light(self):
        li = SC.light("area", pos=[0, 500, 0], dir=[0, -1, 0], size=[100, 40])
        p = np.array([pbr.jitter(li, u, v)["pos"] for u in (0, 1) for v in (0, 1)])
        self.assertEqual(sorted(np.ptp(p, axis=0).round(6)), [0, 40, 100])
        d = pbr.jitter(SC.light("sun", dir=[0, -1, 0], angle=10), 1, 0.3)["dir"]
        self.assertAlmostEqual(math.degrees(math.acos(-d[1] / np.linalg.norm(d))), 5, places=4)


@unittest.skipUnless((OFF := pbr.SceneOffscreen()).ok, "sin OpenGL 3.3")
class Imagen(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        OFF.close()

    def img(self, sc, s, n=32, **k) -> np.ndarray:
        return EF.qimage_to_array(ST.render(OFF, sc, s, n, **k)).astype(int)

    def lit(self, color, lux=math.pi, **kw):
        """Un cartón con la luz justa para verse de su color."""
        sc = SC.new_scene()
        sc["env"] = SC.environment({"strength": 0.0})
        card(sc, color, **kw)
        sc["lights"] = [SC.light("sun", dir=[0, 0, -1], intensity=lux, angle=0)]
        return sc

    def test_colours_come_out_as_they_are(self):
        for col in ("#27406B", "#B02020", "#808080", "#101418", "#D8D0C0"):
            sc = self.lit(col)
            a = self.img(sc, shot(sc, auto=False))[100, 100]
            np.testing.assert_allclose(a[:3], [int(col[i:i + 2], 16) for i in (1, 3, 5)], atol=3, err_msg=col)

    def test_the_same_colour_with_or_without_a_texture(self):
        from PySide6.QtGui import QColor
        from render3d.link import _png
        t = QImage(8, 8, QImage.Format_RGB888)
        t.fill(QColor("#27406B"))
        sc = self.lit("#FFFFFF")
        next(iter(sc["materials"].values()))["maps"] = {"base": SC.add_texture(sc, _png(t))}
        np.testing.assert_allclose(self.img(sc, shot(sc, auto=False))[100, 100][:3], [0x27, 0x40, 0x6B], atol=3)

    def test_exposure_measures_itself(self):
        got = []
        for lux in (0.3, 3, 60):
            sc = self.lit("#808080", lux)
            got.append(self.img(sc, shot(sc))[100, 100][0])
        self.assertLess(max(got) - min(got), 8)
        self.assertAlmostEqual(np.mean(got), 128, delta=10)

    def test_soft_shadow_grows_with_distance(self):
        width = []
        for gap in (20, 120):
            sc = SC.new_scene()
            sc["env"] = SC.environment({"strength": 0.0})
            card(sc, "#FFFFFF", 400)
            card(sc, "#000000", 60, at(0, 0, gap))
            sc["lights"] = [SC.light("area", pos=[0, 0, 600], dir=[0, 0, -1], size=[100, 100], intensity=1.0)]
            c = shot(sc, half=100)
            c["view"].update(target=[0, 0, 0], yaw=0.0)
            sc["nodes"][1]["matrix"] = at(0, 0, gap)
            c["view"]["yaw"] = 50.0                                                # de lado, para ver la sombra
            row = self.img(sc, c, 96)[100, :, 0]
            hi = row.max()
            width.append(int(((row > hi * 0.15) & (row < hi * 0.85)).sum()))
        self.assertGreater(width[1], width[0] * 2)

    def test_out_of_focus(self):
        sc = self.lit("#FFFFFF", m=at(50, 0, -400))
        s = shot(sc, dist=1000, auto=False)

        def edge(s):
            row = self.img(sc, s, 96)[100, :, 0]
            return int(((row > 55) & (row < 235)).sum())
        sharp = edge(s)
        s["fstop"] = 1.4
        blur = edge(s)
        s["focus"] = [0, 0, -400]
        self.assertLessEqual(edge(s), sharp + 1)
        self.assertGreater(blur, sharp + 4)

    def test_corners_get_darker(self):
        sc = SC.new_scene()
        card(sc, "#FFFFFF", 1000)
        sc["lights"] = [SC.light("sun", on=True, dir=[0, 0, -1], intensity=1e-4)]
        s = shot(sc, half=100, auto=False)
        open_ = self.img(sc, s, 96)[100, 145, 0]
        SC.add_object(sc, solid(60), matrix=at(0, 0, 30))
        near, away = self.img(sc, s, 96)[100, [145, 195], 0]
        self.assertLess(near, open_ - 15)
        self.assertGreater(away, near + 8)

    def test_transparent(self):
        sc = self.lit("#C04040")
        sc["env"]["bg"] = "#00FF00"
        s = shot(sc, half=100, auto=False, transparent=True)
        a = self.img(sc, s)
        self.assertEqual(a.shape, (200, 200, 4))
        self.assertEqual((a[5, 5, 3], a[100, 100, 3]), (0, 255))
        edge = a[(a[..., 3] > 40) & (a[..., 3] < 215)]
        self.assertLess((edge[:, 1] - edge[:, 0]).max(), 0)                        # sin restos del fondo en el borde
        s["transparent"] = False
        a = self.img(sc, s)
        np.testing.assert_allclose(a[5, 5][:3], [0, 255, 0], atol=1)

    def test_region_is_the_same_piece_of_the_whole(self):
        """Solo una zona: los mismos píxeles que en la imagen entera, con enfoque, sombra, foto de fondo y luz medida."""
        sc = SC.new_scene()
        card(sc, "#909090", 400)
        SC.add_object(sc, solid(40), matrix=at(10, 5, 30))
        sc["lights"] = [SC.light("sun", on=True, dir=[0.3, -0.4, -1], intensity=2)]
        s = shot(sc, half=100, size=(200, 160), fstop=2.0)
        s = SH.clean({**s, "region": [0.7, 0.75, 0.3, 0.2]})
        self.assertEqual(s["region"], [0.3, 0.2, 0.7, 0.75])                        # ordenada
        self.assertEqual(SH.region_px(s["region"], 200, 160), (60, 32, 80, 88))
        cut, whole = self.img(sc, s, 48), self.img(sc, {**s, "region": None}, 48)
        self.assertEqual(cut.shape[:2], (88, 80))
        self.assertGreater(np.ptp(cut), 40)
        d = np.abs(cut.astype(int) - whole[32:120, 60:140].astype(int))
        self.assertLess(d.mean(), 0.6)
        self.assertLessEqual(np.percentile(d, 99), 3)

    def test_region_background(self):
        """El entorno de detrás tampoco se mueve ni se estira."""
        import cv2
        from render3d import hdr as HDR
        y, x = np.mgrid[0:128, 0:256].astype(np.float32)
        a = np.dstack([0.5 + 0.4 * np.sin(x / 9), 0.5 + 0.4 * np.cos(y / 7), np.full_like(x, 0.4)]).astype(np.float32)
        with tempfile.TemporaryDirectory() as t:
            cv2.imencode(".hdr", a)[1].tofile(os.path.join(t, "sala.hdr"))
            doc = SD.new_doc("Sala")
            blobs = SD.STORE.blobs(t, doc["id"])
            HDR.set_photo(doc, blobs, os.path.join(t, "sala.hdr"))
            doc["env"]["show"] = True
            sc, _n = SD.resolve(doc, blobs)
        s = SH.clean({**shot(sc, size=(200, 160), auto=False), "region": [0.1, 0.5, 0.4, 0.9]})
        cut, whole = self.img(sc, s, 8), self.img(sc, {**s, "region": None}, 8)
        self.assertGreater(np.ptp(cut), 40)
        self.assertLess(np.abs(cut.astype(int) - whole[80:144, 20:80].astype(int)).max(), 4)

    def test_region_that_makes_no_sense(self):
        for r in (None, [0, 0, 1, 1], [0.2, 0.2, 0.2, 0.9], [0, 1], "x", [0, 0, float("nan"), 1]):
            self.assertIsNone(SH.region(r), r)
        self.assertEqual(SH.region([-1, 0.5, 0.5, 9]), [0, 0.5, 0.5, 1])

    def test_step_by_step(self):
        sc = self.lit("#808080")
        OFF.gl.make_current()
        try:
            s = ST.Still(OFF.r, sc, shot(sc), 6)
            self.assertTrue(s.image().isNull())
            self.assertTrue(s.step())
            half = s.image()
            n = 1
            while s.step():
                n += 1
            self.assertEqual((n, s.k, s.step()), (5, 6, False))
            self.assertAlmostEqual(half.pixelColor(100, 100).red(), s.image().pixelColor(100, 100).red(), delta=3)
            s.release()
        finally:
            OFF.gl.done()
        after = OFF.render(sc)                                                     # el pintor queda como estaba
        self.assertFalse(after.isNull())


@unittest.skipUnless(OFF.ok, "sin OpenGL")
class PiedraYMetal(unittest.TestCase):
    """La piedra tallada ve el metal de alrededor y ese metal la ve a ella; sin piedra, nada cambia."""
    def scene(self, stone=True, wall=False):
        sc = SC.new_scene()
        red = SC.add_material(sc, SC.material(color="#FF2000", metallic=1.0, roughness=0.1))
        r = 60
        SC.add_object(sc, SC.prim([[-r, -r, 0], [r, -r, 0], [r, r, 0], [-r, r, 0]], [[0, 1, 2], [0, 2, 3]], mat=red), "Chapa", matrix=at(0, 0, -25))
        if wall:                                                  # una pared negra entre las dos
            SC.add_object(sc, SC.prim([[-r, -r, 0], [r, -r, 0], [r, r, 0], [-r, r, 0]], [[0, 1, 2], [0, 2, 3]],
                                      mat=SC.add_material(sc, SC.material(color="#000000", roughness=1.0))), "Pared", matrix=at(0, 0, -22))
        if stone:
            p = cut_stone()
            k = 30 / np.ptp(p["pos"], axis=0).max()
            p = SC.prim(p["pos"] * k, p["tri"], p["nrm"], None, SC.add_material(sc, SC.material(color="#FFFFFF", roughness=0.0, transmission=1.0, ior=2.417)))
            SC.add_object(sc, p, "Piedra")
        return sc

    def paint(self, sc, look=True):
        real = pbr.SceneRenderer.look_around
        try:
            if not look:
                pbr.SceneRenderer.look_around = lambda self, on=True: 0
            im = ST.render(OFF, sc, shot(sc, half=40), 24).convertToFormat(QImage.Format_RGB888)
        finally:
            pbr.SceneRenderer.look_around = real
        return np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :600].reshape(200, 200, 3).astype(int)

    def test_the_stone_takes_the_colour_of_its_metal(self):
        sc = self.scene()
        a, b = self.paint(sc, False)[85:115, 85:115], self.paint(sc)[85:115, 85:115]
        red = lambda x: float((x[..., 0] - x[..., 2]).mean())  # noqa: E731
        self.assertGreater(red(b), red(a) + 15)

    def test_the_metal_shows_the_stone_unless_hidden(self):
        moved = lambda sc: np.abs(self.paint(sc) - self.paint(sc, False)).max(axis=2)[:45].max()  # noqa: E731
        self.assertGreater(np.abs(self.paint(self.scene()) - self.paint(self.scene(), False)).max(), 20)
        self.assertLessEqual(moved(self.scene(wall=True)), 1)

    def test_without_a_stone_nothing_changes(self):
        sc = self.scene(stone=False)
        np.testing.assert_array_equal(self.paint(sc), self.paint(sc, False))

    def test_it_lets_go(self):
        self.paint(self.scene())
        self.assertEqual((OFF.r.around, OFF.r.main_gem), ({}, None))


if __name__ == "__main__":
    unittest.main()
