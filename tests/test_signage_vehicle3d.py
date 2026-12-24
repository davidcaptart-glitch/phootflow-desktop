"""SIGNAGE: el vehículo en 3D con sus láminas puestas a escala, al día (signage.vehicle3d)."""
import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import graphics_engine as G  # noqa: E402
from render3d import link as LK  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from signage import catalog as C  # noqa: E402
from signage import mesh3d as M3  # noqa: E402
from signage import model as SM  # noqa: E402
from signage import sheet as SH  # noqa: E402
from signage import vehicle3d as V3  # noqa: E402
from signage.store import STORE  # noqa: E402


class Base(unittest.TestCase):
    vehicle = "van_medium_generic"

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg = t.name
        self.v = C.Catalog(self.cfg).get(self.vehicle)
        self.p = SM.new_project("Reparto")
        SM.set_vehicle(self.p, self.v)
        self.var = SM.active_variant(self.p)
        self.var["base_color"] = "#20A040"
        SH.create(self.cfg, self.p, self.var, self.v)
        STORE.save(self.cfg, self.p)

    def face(self, face, fn):
        d = SH.load_face(self.cfg, self.p["id"], self.var["id"], face)
        fn(d)
        SH.save_face(self.cfg, self.p["id"], self.var["id"], d)
        return d

    def rect(self, face, u, v, w, h, color="#FF00FF"):
        """Un rectángulo puesto en mm del vehículo (u, v = su esquina de arriba a la izquierda, vista desde fuera)."""
        def go(d):
            u0, v1 = d["signage"]["origin"]
            d["elements"].insert(0, G.shape_el(d, "rect", x=u - u0, y=v1 - v, w=w, h=h, fill=color))
        return self.face(face, go)


class Coche(Base):
    def car(self):
        return V3.open_car(self.cfg, self.p["id"], self.var["id"])

    def seen(self, car, face):
        """[(u, v del mundo, color)] de los triángulos de una cara, leídos de la escena como los leería el visor."""
        sc = car.scene
        node = next(n for n in sc["nodes"] if n["name"] == LK.FACE_NAMES[face])
        out = []
        for p in sc["meshes"][node["mesh"]]["prims"]:
            img = cv2.imdecode(np.frombuffer(sc["textures"][sc["materials"][p["mat"]]["maps"]["base"]]["data"], np.uint8), 1)[..., ::-1]
            uv = p["uv"][p["tri"]].mean(axis=1)
            px = img[np.clip((uv[:, 1] * img.shape[0]).astype(int), 0, img.shape[0] - 1), np.clip((uv[:, 0] * img.shape[1]).astype(int), 0, img.shape[1] - 1)]
            out += list(zip(M3.to_face(face, p["pos"][p["tri"]].mean(axis=1)), px))
        return out

    def test_the_sheet_is_on_it_at_scale(self):
        for face in ("left", "right", "rear"):
            u0, v0, u1, v1 = self.v["faces"][face]["rect_mm"]
            u, v = (u0 + u1) / 2 - 500, v0 + (v1 - v0) * .75
            self.rect(face, u, v, 1000, 700)
            inside = outside = 0
            for (a, b), px in self.seen(self.car(), face):
                deep = min(a - u, u + 1000 - a, v - b, b - (v - 700))      # mm hacia dentro del rectángulo
                if abs(deep) < 5 or px[1] < 60 and px[0] < 200:            # el borde, y lo que no es carrocería (faros, gomas, cristales)
                    continue
                pink = px[0] > 200 and px[1] < 60
                self.assertEqual(pink, deep > 0, (face, a, b, px))
                inside, outside = inside + pink, outside + (not pink)
            self.assertGreater(min(inside, outside), 5, face)

    def test_only_what_changed_is_painted_again(self):
        car = self.car()
        self.assertEqual(car.changed(), {"faces": [], "vehicle": False})
        ids = [n["id"] for n in car.scene["nodes"]]
        maps = {m["name"]: dict(m["maps"]) for m in car.scene["materials"].values()}
        self.face("left", lambda d: d.update(name="Otro nombre"))                       # eso no se ve
        self.assertEqual(car.changed()["faces"], [])
        self.rect("left", -300, 1500, 600, 400)
        self.assertEqual(car.changed(), {"faces": ["left"], "vehicle": False})
        self.assertEqual(car.refresh()["faces"], ["left"])
        self.assertEqual(car.changed()["faces"], [])
        now = {m["name"]: dict(m["maps"]) for m in car.scene["materials"].values()}
        self.assertEqual([k for k in now if now[k] != maps[k]], ["Lateral izquierdo"])
        self.assertEqual([n["id"] for n in car.scene["nodes"]], ids)
        used = {t for m in car.scene["materials"].values() for t in m["maps"].values()}
        self.assertEqual(set(car.scene["textures"]), used)                               # sin restos de la de antes
        self.assertTrue(any(px[0] > 200 and px[1] < 60 for _p, px in self.seen(car, "left")))

    def test_it_says_what_to_know(self):
        n = " ".join(self.car().notes)
        self.assertIn("no para fabricar", n)
        self.assertNotIn("Faltan", n)
        os.remove(SH.face_path(self.cfg, self.p["id"], self.var["id"], "top"))
        self.face("rear", lambda d: d["signage"].update(sha256="de otra versión"))
        self.face("left", lambda d: d["elements"].insert(0, {**G.shape_el(d, "rect", x=0, y=0, w=9, h=9), "type": "image", "path": "Z:/no/logo.png"}))
        n = " ".join(self.car().notes)
        for t in ("Sin lámina: techo", "(trasera)", "logo.png"):
            self.assertIn(t, n)

    def test_the_variant_is_gone(self):
        car = self.car()
        os.remove(STORE.path_of(self.cfg, self.p["id"]))
        with self.assertRaises((LookupError, OSError)):
            car.changed()

    def test_render_says_which_face(self):
        doc = SD.new_doc()
        blobs = SD.STORE.blobs(self.cfg, doc["id"])
        mid, notes = LK.add(doc, blobs, LK.read(self.cfg, LK.vehicles(self.cfg)[0]))
        self.assertEqual(notes, [])                                                      # orientativo no es un fallo: va en su ficha
        SD.STORE.save(self.cfg, doc)
        doc = SD.STORE.load(self.cfg, doc["id"])                                         # las huellas sobreviven al guardar
        self.assertEqual((LK.state(self.cfg, doc, mid), LK.changed_faces(self.cfg, doc, mid)), ("ok", []))
        self.assertIn("no para fabricar", LK.source(doc, mid)["about"])
        self.rect("rear", -200, 1200, 400, 300)
        self.assertEqual((LK.state(self.cfg, doc, mid), LK.changed_faces(self.cfg, doc, mid)), ("modified", ["Trasera"]))


if __name__ == "__main__":
    unittest.main()
