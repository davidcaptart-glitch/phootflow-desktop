"""Materiales: textura en mm reales igual en el visor y en el GLB, biblioteca, asignar y texturas sin costura.
Las de OpenGL se saltan sin él; para pasarlas, QT_QPA_PLATFORM=windows."""
import math
import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from render3d import materials as MT  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import scene_glb as SG  # noqa: E402
from render3d import textures as TX  # noqa: E402
from render3d import uv as UV  # noqa: E402
from render3d import views as VW  # noqa: E402
from tests.test_render3d_scene import ball  # noqa: E402
from tests.test_render3d_viewer import one, solid  # noqa: E402

app = QApplication.instance() or QApplication([])
OFF = pbr.SceneOffscreen()


def tearDownModule():
    OFF.close()


def half(rows=False) -> bytes:
    """Una imagen con la mitad de la izquierda (o de arriba) blanca y la otra negra."""
    a = np.zeros((64, 64, 3), np.uint8)
    a[(slice(0, 32),) if rows else (slice(None), slice(0, 32))] = 255
    return cv2.imencode(".png", a)[1].tobytes()


def bumps() -> bytes:
    y, x = np.mgrid[0:64, 0:64] / 64
    return TX._normal(np.sin(2 * np.pi * x) + 0.5 * np.sin(4 * np.pi * y), 1.0)


class Colocacion(unittest.TestCase):
    def test_matrix(self):
        t = SC.placement({"scale": [2, 4], "rotation": 90})
        np.testing.assert_allclose(SC.tex_matrix(t) @ [1, 0], [0, -2], atol=1e-9)        # igual que KHR_texture_transform
        t = SC.placement({"map": "real", "size": [50, 200], "rotation": 0})
        np.testing.assert_allclose(SC.tex_matrix(t) @ [100, 100], [2, 0.5])
        self.assertEqual(SC.placement({"size": [0, "x"], "scale": [0, 1], "map": 3, "offset": None}),
                         {**SC.TEX, "scale": [1.0, 1.0]})

    def test_real_size_in_the_glb(self):
        sc = one(solid(100), SC.material(tex={"map": "real", "size": [25, 50]}), np.diag([2.0, 1.0, 1.0, 1.0]))
        next(iter(sc["materials"].values()))["maps"]["base"] = SC.add_texture(sc, half())
        back, _ = SG.parse(SG.glb_bytes(sc))
        p = next(iter(back["meshes"].values()))["prims"][0]
        front = np.unique(np.abs(p["uv"][np.abs(p["nrm"][:, 2]) > 0.9]), axis=0)
        np.testing.assert_allclose(np.ptp(p["uv"][p["nrm"][:, 2] > 0.9], axis=0), [8, 2], atol=1e-4)     # 200 mm de ancho
        self.assertGreater(len(front), 0)

    def test_khr_texture_transform_is_read(self):
        maps = {}
        SG._tex({"index": 0, "extensions": {"KHR_texture_transform": {"scale": [2, 3], "offset": [0.5, 0]}}}, "base", {0: "t"}, maps, (sk := []), "M")
        self.assertEqual((maps["base"], maps[""]["scale"], sk), ("t", [2.0, 3.0], []))
        SG._tex({"index": 0}, "normal", {0: "t"}, maps, sk, "M")               # el relieve puede llevar la suya
        self.assertEqual((sk, maps["+"]["scale"]), ([], [1.0, 1.0]))
        SG._tex({"index": 0}, "orm", {0: "t"}, maps, sk, "M")                  # las demás, no
        self.assertEqual(len(sk), 1)


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Pintado(unittest.TestCase):
    def shot(self, sc, view="front", half_mm=50, size=200) -> np.ndarray:
        cam = VW.ViewCamera(view)
        cam.target, cam.radius = np.zeros(3), 100.0
        cam.dist = half_mm / math.tan(math.radians(cam.fov) / 2)
        img = OFF.render(sc, cam, QSize(size, size), opts={"grid": False, "edges": False, "shadows": False}).convertToFormat(QImage.Format_RGB888)
        return np.frombuffer(img.constBits(), np.uint8).reshape(size, img.bytesPerLine())[:, :size * 3].reshape(size, size, 3).astype(int)

    def test_a_repeat_measures_what_it_says(self):
        """Bandas de 25 mm (repetición de 50) en una pieza agrandada por su matriz: siguen midiendo 25 mm."""
        for k in (1.0, 0.5):
            sc = one(solid(100 / k), SC.material("matte", color="#FFFFFF", tex={"map": "real", "size": [50, 50]}), np.diag([k, k, k, 1.0]))
            next(iter(sc["materials"].values()))["maps"]["base"] = SC.add_texture(sc, half())
            line = self.shot(sc)[100, :, 1] > 100
            jumps = np.flatnonzero(np.diff(line.astype(int)))
            np.testing.assert_allclose(jumps, [49, 99, 149], atol=1)

    def test_viewer_and_export_agree(self):
        """Lo que pinta el sombreador es lo que se escribe en el GLB: color y relieve, en las dos colocaciones."""
        for tex in ({"map": "real", "size": [40, 70], "rotation": 30, "offset": [0.2, 0.1]}, {"map": "uv", "scale": [3, 2], "rotation": 40, "offset": [0.3, 0]}):
            sc = one(solid(100), SC.material("matte", color="#FFFFFF", tex=tex))
            m = next(iter(sc["materials"].values()))
            m["maps"].update(base=SC.add_texture(sc, half(True)), normal=SC.add_texture(sc, bumps()))
            sc["lights"].append(SC.light("sun", dir=[-0.6, -0.3, -1], intensity=3.0))
            baked = {**sc, "meshes": {k: {**me, "prims": [UV.placed(p, m["tex"]) for p in me["prims"]]} for k, me in sc["meshes"].items()},
                     "materials": {k: {**v, "tex": SC.placement()} for k, v in sc["materials"].items()}}
            for view in ("front", "right", "top", "back"):
                d = np.abs(self.shot(sc, view) - self.shot(baked, view))
                self.assertLess(np.percentile(d, 95), 6, (tex, view))
                self.assertLess(d.mean(), 1.5, (tex, view))
            self.assertGreater(self.shot(sc).std(), 20)

    def test_included_materials_paint(self):
        with tempfile.TemporaryDirectory() as cfg:
            lib = MT.Library(cfg)
            for m in lib.all():
                sc, mid = lib.scene_of(m["id"])
                p = ball(40, 24)
                p["mat"] = mid
                SC.add_object(sc, p)
                a = self.shot(sc)
                self.assertGreater(np.abs(a[100, 100] - a[2, 2]).max() + a[60:140, 60:140].std(), 5, m["id"])


class Biblioteca(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = tmp.name
        self.lib = MT.Library(self.cfg)
        self.doc = SD.new_doc()
        self.blobs = SD.STORE.blobs(self.cfg, self.doc["id"])

    def test_textures_repeat_without_a_seam(self):
        for k in TX.SIZE:
            for name, png in TX.make(k).items():
                a = cv2.imdecode(np.frombuffer(png, np.uint8), 1).astype(float)
                for ax in (0, 1):
                    inside = np.abs(np.diff(a, axis=ax)).mean(axis=(1 - ax, 2))
                    seam = np.abs(np.take(a, 0, ax) - np.take(a, -1, ax)).mean()
                    self.assertLessEqual(seam, inside.max() * 1.3 + 1, (k, name, ax))
            self.assertEqual(TX.make(k), TX.make(k))

    def test_put_is_not_repeated_until_edited(self):
        a = MT.put(self.doc, self.blobs, self.lib, "pf.denim")
        self.assertEqual(MT.put(self.doc, self.blobs, self.lib, "pf.denim"), a)
        self.assertEqual(self.doc["materials"][a]["tex"]["map"], "real")
        MT.edit(self.doc, a, color="#112233", tex={"rotation": 45}, roughness=9)
        m = self.doc["materials"][a]
        self.assertEqual((m["color"], m["tex"]["rotation"], m["tex"]["size"], m["roughness"]), ("#112233", 45.0, [16.0, 16.0], 1.0))
        b = MT.put(self.doc, self.blobs, self.lib, "pf.denim")
        self.assertNotEqual(a, b)
        self.assertEqual(len(self.doc["textures"]), 2)                     # las imágenes se comparten
        self.assertEqual(SD.normalize(self.doc)["materials"], self.doc["materials"])

    def test_assign_only_to_what_was_asked(self):
        sc = one()
        SC.add_node(sc, sc["nodes"][0]["mesh"], "Gemelo")
        a, b = SD.add_scene(self.doc, sc, self.blobs)
        old, gold = MT.of(self.doc, a), MT.put(self.doc, self.blobs, self.lib, "pf.gold")
        MT.assign(self.doc, [a], gold)
        self.assertEqual((MT.of(self.doc, a), MT.of(self.doc, b), MT.of(self.doc, b, 9)), (gold, old, None))

    def test_mine_save_replace_delete(self):
        mid = MT.put(self.doc, self.blobs, self.lib, "pf.wood")
        MT.edit(self.doc, mid, color="#AA8866")
        i = self.lib.save(self.doc, self.blobs, mid, "Mi roble")
        self.assertEqual((self.lib.all()[0]["name"], self.lib.all()[0]["category"]), ("Mi roble", MT.MINE))
        m, texs = self.lib.load(i)
        self.assertEqual((m["color"], m["tex"]["size"], sorted(texs)), ("#AA8866", [400.0, 400.0], ["base", "normal", "orm"]))
        self.lib.save(self.doc, self.blobs, mid, "Otra madera", "pf.wood")          # tapa la incluida…
        self.assertEqual(self.lib.get("pf.wood")["name"], "Otra madera")
        self.lib.delete("pf.wood")
        self.assertEqual(self.lib.get("pf.wood")["name"], "Madera")                 # …y vuelve
        with open(os.path.join(self.lib.dir, i + ".json"), "wb") as f:
            f.write(bytes(300))
        self.assertEqual(self.lib.all()[0]["mine"], False)                          # uno dañado no molesta
        with self.assertRaises(ValueError):
            self.lib.save(self.doc, self.blobs, mid, "x", "../fuera")

    def test_set_map(self):
        mid = MT.put(self.doc, self.blobs, self.lib, "pf.plastic")
        MT.set_map(self.doc, self.blobs, mid, "base", half(), name="logo")
        self.assertEqual(SC.problems(SD.resolve(self.doc, self.blobs)[0]), [])
        MT.set_map(self.doc, self.blobs, mid, "base", None)
        self.assertEqual(self.doc["materials"][mid]["maps"], {})
        with self.assertRaises(ValueError):
            MT.set_map(self.doc, self.blobs, mid, "base", b"x", "text/html")


if __name__ == "__main__":
    unittest.main()
