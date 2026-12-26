"""Prendas de FASHION y vehículos de SIGNAGE en una escena, enlazados: entran como son, avisan si cambian y se actualizan
sin perder lo hecho en la escena."""
import os
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import fashion_design as DZ  # noqa: E402
import fashion_doc as FD  # noqa: E402
import fashion_garments as FG  # noqa: E402
import fashion_mesh as FM  # noqa: E402
import fashion_sim as FS  # noqa: E402
import graphics_engine as G  # noqa: E402
from render3d import link as LK  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import scene_glb as SG  # noqa: E402
from render3d import textures as TX  # noqa: E402
from signage import catalog as C  # noqa: E402
from signage import model as SM  # noqa: E402
from signage import sheet as SH  # noqa: E402
from signage.store import STORE  # noqa: E402

app = QApplication.instance() or QApplication([])


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg = t.name
        self.doc = SD.new_doc()
        self.blobs = SD.STORE.blobs(self.cfg, self.doc["id"])


class Prendas(Base):
    def setUp(self):
        super().setUp()
        # la caída tiene sus propias pruebas (test_fashion): aquí basta la prenda construida
        p = mock.patch.object(FS, "drape", lambda d, size, **k: FM.build(d, size, 24))
        p.start()
        self.addCleanup(p.stop)
        self.cat = FG.catalog(self.cfg)
        self.d = self.cat["tshirt"] if "tshirt" in self.cat else next(iter(self.cat.values()))
        self.proj = FD.new_project("Verano")
        self.g = FD.add_garment(self.proj, self.d, name="Camiseta roja", color="#B02020")
        self.layer = DZ.add_layer(self.g, DZ.new_layer("shape", "front", color="#00FF00", w=150.0, h=150.0, x=0.0, y=300.0))
        FD.save(self.cfg, self.proj)

    def bring(self, **kw):
        row = LK.garments(self.cfg)[0]
        return LK.add(self.doc, self.blobs, LK.read(self.cfg, {**row, **kw}))

    def test_it_comes_in_as_it_is(self):
        rows = LK.garments(self.cfg)
        self.assertEqual([(r["name"], r["project_name"]) for r in rows], [("Camiseta roja", "Verano")])
        mid, notes = self.bring()
        self.assertEqual(notes, [])
        by = {n["name"]: n for n in self.doc["nodes"]}
        self.assertIn("Camiseta roja", by)
        lo, hi = SC.bbox(SD.resolve(self.doc, self.blobs)[0])
        self.assertAlmostEqual(lo[1], 0, places=3)
        self.assertTrue(400 < hi[1] < 1000)                                    # en mm, como el patrón
        mats = {m["name"]: m for m in self.doc["materials"].values()}
        plain = [m for m in mats.values() if "base" not in m["maps"]]
        self.assertIn("#B02020", {m["color"].upper() for m in plain})
        art = [m for m in mats.values() if "base" in m["maps"]]
        self.assertEqual(len(art), 1)                                          # solo el delantero lleva estampado
        self.assertEqual(art[0]["inside"].upper(), "#B02020")                  # por dentro no se ve el estampado
        self.assertEqual(LK.state(self.cfg, self.doc, mid), "ok")

    def test_it_warns_and_updates_keeping_what_was_done_here(self):
        mid, _n = self.bring()
        kid = next(n for n in self.doc["nodes"] if n.get("model") == mid and n["mesh"])
        kid["visible"] = False
        root = SC.node(self.doc, self.doc["models"][mid]["root"])
        root["matrix"][0][3] = 500.0
        self.g["name"], self.g["view"]["yaw"] = "Otro nombre", 80              # nada de esto se ve
        FD.save(self.cfg, self.proj)
        self.assertEqual(LK.state(self.cfg, self.doc, mid), "ok")
        FD.set_color(self.g, "#2030B0")
        FD.save(self.cfg, self.proj)
        self.assertEqual(LK.state(self.cfg, self.doc, mid), "modified")
        LK.update(self.doc, self.blobs, mid, LK.read(self.cfg, LK.source(self.doc, mid)))
        self.assertEqual(LK.state(self.cfg, self.doc, mid), "ok")
        self.assertIn("#2030B0", {m["color"].upper() for m in self.doc["materials"].values()})
        self.assertFalse(SC.node(self.doc, kid["id"])["visible"])
        self.assertEqual(SC.node(self.doc, root["id"])["matrix"][0][3], 500.0)
        FD.remove_garment(self.proj, self.g["id"])
        FD.save(self.cfg, self.proj)
        self.assertEqual(LK.state(self.cfg, self.doc, mid), "missing")
        LK.unlink(self.doc, mid)
        self.assertEqual(LK.state(self.cfg, self.doc, mid), "copied")

    def test_colorway_and_wash(self):
        cw = FD.add_colorway(self.g, "Azul")
        cw["data"]["base"] = "#1122CC"
        FD.set_wash(self.g, "vintage")
        FD.save(self.cfg, self.proj)
        self.assertEqual(LK.garments(self.cfg)[0]["colorways"], [{"id": cw["id"], "name": "Azul"}])
        mid, notes = self.bring(colorway=cw["id"])
        self.assertIn("#1122CC", {m["color"].upper() for m in self.doc["materials"].values()})
        self.assertIn("lavado", notes[0])
        self.assertEqual(LK.source(self.doc, mid)["colorway"], cw["id"])

    def test_survives_saving(self):
        mid, _n = self.bring()
        SD.STORE.save(self.cfg, self.doc)
        back, warn = SD.STORE.open(self.cfg, self.doc["id"])
        self.assertFalse(warn)
        self.assertEqual(back["materials"], self.doc["materials"])             # con el punto de la tela y el color de dentro
        self.assertEqual(LK.state(self.cfg, back, mid), "ok")


class Vehiculos(Base):
    def setUp(self):
        super().setUp()
        self.v = next(v for v in C.Catalog(self.cfg).all() if v["origin"] == "parametric")
        self.p = SM.new_project("Reparto")
        SM.set_vehicle(self.p, self.v)
        self.var = SM.active_variant(self.p)
        self.var["base_color"] = "#20A040"
        STORE.save(self.cfg, self.p)
        SH.create(self.cfg, self.p, self.var, self.v)
        d = SH.load_face(self.cfg, self.p["id"], self.var["id"], "left")
        d["elements"].append(G.shape_el(d, "rect", x=d["w"] * 0.45, y=d["h"] * 0.45, w=300, h=300, fill="#FF00FF"))
        SH.save_face(self.cfg, self.p["id"], self.var["id"], d)

    def test_it_comes_in_with_its_sheets(self):
        row = LK.vehicles(self.cfg)[0]
        self.assertEqual(row["vehicle"], self.v["name"])
        mid, _n = LK.add(self.doc, self.blobs, LK.read(self.cfg, row))
        sc = SD.resolve(self.doc, self.blobs)[0]
        lo, hi = SC.bbox(sc)
        self.assertAlmostEqual(hi[2] - lo[2], self.v["dims_mm"]["length"], delta=60)
        names = [n["name"] for n in self.doc["nodes"]]
        for n in ("Lateral izquierdo", "Lateral derecho", "Techo"):
            self.assertEqual(names.count(n), 1)
        m = next(m for m in sc["materials"].values() if m["name"] == "Lateral izquierdo")
        img = QImage.fromData(sc["textures"][m["maps"]["base"]]["data"])
        cols = {img.pixelColor(x, y).name() for x in range(0, img.width(), 12) for y in range(0, img.height(), 12)}
        self.assertTrue({"#ff00ff", "#20a040"} <= cols)                        # el arte y la pintura
        self.assertEqual(LK.state(self.cfg, self.doc, mid), "ok")
        d = SH.load_face(self.cfg, self.p["id"], self.var["id"], "left")
        d["elements"][-1]["x"] += 100
        SH.save_face(self.cfg, self.p["id"], self.var["id"], d)
        self.assertEqual(LK.state(self.cfg, self.doc, mid), "modified")
        LK.update(self.doc, self.blobs, mid, LK.read(self.cfg, LK.source(self.doc, mid)))
        self.assertEqual(LK.state(self.cfg, self.doc, mid), "ok")
        self.assertEqual(len(self.doc["nodes"]), len(names))
        os.remove(STORE.path_of(self.cfg, self.p["id"]))
        self.assertEqual(LK.state(self.cfg, self.doc, mid), "missing")


class Tela(unittest.TestCase):
    def test_knits_repeat_without_a_seam(self):
        import cv2
        for kind in TX.KNITS:
            a = cv2.imdecode(np.frombuffer(TX.knit(kind)["normal"], np.uint8), 1).astype(float)
            for ax in (0, 1):
                inner = np.abs(np.diff(a, axis=ax)).mean(axis=(1 - ax, 2)).max()
                seam = np.abs(np.take(a, 0, ax) - np.take(a, -1, ax)).mean()
                self.assertLessEqual(seam, inner * 1.05 + 1, (kind, ax))
        self.assertEqual(TX.knit("flat"), {})

    def test_detail_goes_out_and_comes_back(self):
        sc = SC.new_scene()
        t = SC.add_texture(sc, TX.knit("rib")["normal"])
        b = SC.add_texture(sc, TX.knit("rib")["occlusion"])
        m = SC.add_material(sc, SC.material("fabric", maps={"base": b, "normal": t}, detail={"scale": [30, 20], "rotation": 90}))
        SC.add_object(sc, SC.prim([[0, 0, 0], [9, 0, 0], [0, 9, 0]], [[0, 1, 2]], uv=[[0, 1], [1, 1], [0, 0]], mat=m))
        back, skipped = SG.parse(SG.glb_bytes(sc))
        got = next(iter(back["materials"].values()))
        self.assertEqual((skipped, got["detail"]["scale"], got["tex"]), ([], [30, 20], SC.placement()))
        self.assertAlmostEqual(got["detail"]["rotation"], 90)


@unittest.skipUnless((OFF := pbr.SceneOffscreen()).ok, "sin OpenGL 3.3")
class EnPantalla(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        OFF.close()

    def test_inside_has_its_own_colour(self):
        from render3d.views import ViewCamera
        for mirror in (1, -1):
            sc = SC.new_scene()
            m = SC.add_material(sc, SC.material("fabric", color="#FF0000", inside="#0000FF"))
            SC.add_object(sc, SC.prim([[-9, -9, 0], [9, -9, 0], [9, 9, 0], [-9, 9, 0]], [[0, 1, 2], [0, 2, 3]], mat=m),
                          matrix=np.diag([mirror, 1, 1, 1]).tolist())
            px = []
            for v in ("front", "back"):
                c = ViewCamera(v)
                c.fit(SC.bbox(sc))
                px.append(OFF.render(sc, c, QSize(60, 60), opts={"grid": False}).pixelColor(30, 30))
            self.assertGreater(px[0].red(), px[0].blue() + 50)
            self.assertGreater(px[1].blue(), px[1].red() + 50)


class Marca(unittest.TestCase):
    """La marca puesta en la escena: maquetas de BRAND STUDIO (D-326)."""

    def setUp(self):
        from brand_core import mockups as MK
        from tests import test_brand_mockups as TB
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg, self.MK = t.name, MK
        self.b = TB.brand(self.cfg)
        self.m = MK.new("bag", self.b)
        MK.save(self.cfg, self.b["id"], [self.m])
        self.glb = os.path.join(MK.folder(self.cfg, self.b["id"]), self.m["id"] + ".glb")

    def bring(self):
        doc = SD.new_doc()
        blobs = SD.STORE.blobs(self.cfg, doc["id"])
        mid, notes = LK.add(doc, blobs, LK.read(self.cfg, LK.mockup_at(self.cfg, self.glb)))
        self.assertEqual(notes, [])
        return doc, blobs, mid

    def test_the_brand_changes_and_it_is_brought_only_when_asked(self):
        from brand_core import store as BS
        self.assertIsNone(LK.mockup_at(self.cfg, os.path.join(self.cfg, self.m["id"] + ".glb")))
        doc, blobs, mid = self.bring()
        self.assertFalse({n["name"] for n in doc["nodes"]} & set(LK.ROOM))        # el suelo lo pone RENDER
        self.assertTrue(LK.has_mockup(doc))
        self.assertEqual((LK.state(self.cfg, doc, mid), LK.brand_changed(self.cfg, doc, mid)), ("ok", False))
        self.b["colors"][0]["hex"] = "#224488"
        self.b = BS.save(self.cfg, self.b)
        ids = [n["id"] for n in doc["nodes"]]
        self.assertEqual((LK.state(self.cfg, doc, mid), LK.brand_changed(self.cfg, doc, mid)), ("modified", True))
        got = LK.read(self.cfg, LK.source(doc, mid))
        self.assertEqual(LK._mockup(self.cfg, LK.source(doc, mid))[1]["color"].upper(), "#224488")     # el n.º 1 de la paleta sigue siéndolo
        LK.update(doc, blobs, mid, got)
        self.assertEqual((LK.state(self.cfg, doc, mid), LK.brand_changed(self.cfg, doc, mid)), ("ok", False))
        self.assertEqual([n["id"] for n in doc["nodes"]], ids)
        self.MK.update(self.cfg, self.b, [{**self.m, "palette": [c.upper() for c in LK.source(doc, mid)["palette"]]}], [self.m["id"]])
        self.assertEqual(LK.state(self.cfg, doc, mid), "ok")                       # actualizarla también en BRAND no la desfasa
        LK.unlink(doc, mid)
        self.assertEqual((LK.state(self.cfg, doc, mid), LK.has_mockup(doc)), ("copied", True))
        SD.STORE.save(self.cfg, doc)
        self.assertTrue(LK.has_mockup(SD.STORE.load(self.cfg, doc["id"])))

    def test_every_piece_has_a_name_anyone_understands(self):
        for kind in self.MK.KINDS:
            if kind == "tshirt":                                                  # los nombres de la prenda son de FASHION
                continue
            sc, _v = self.MK.scene(self.cfg, self.b, self.MK.new(kind, self.b))
            names = [n["name"] for n in sc["nodes"]]
            self.assertEqual(len(set(names)), len(names), kind)
            self.assertFalse([n for n in names if n.startswith("pieza")], kind)

    def test_a_scene_from_before_the_names_keeps_what_was_changed(self):
        doc, blobs, mid = self.bring()
        root = doc["models"][mid]["root"]
        old = [n for n in doc["nodes"] if n.get("model") == mid and n["id"] != root]
        for i, n in enumerate(old):                                               # como se guardaba antes
            n["name"], n["src"] = "pieza", "pieza" + (f"#{i + 1}" if i else "")
        ids = [n["id"] for n in old]
        old[0]["visible"] = False
        notes = LK.update(doc, blobs, mid, LK.read(self.cfg, LK.source(doc, mid)))
        now = [n for n in doc["nodes"] if n.get("model") == mid and n["id"] != root]
        self.assertEqual(notes, [])
        self.assertEqual([n["id"] for n in now], ids)
        self.assertFalse(now[0]["visible"])
        self.assertEqual(now[0]["name"], "Bolsa (delante)")

    def test_moving_the_logo_in_brand_is_not_a_brand_change(self):
        doc, _blobs, mid = self.bring()
        self.MK.save(self.cfg, self.b["id"], [{**self.m, "width": 200}])
        self.assertEqual((LK.state(self.cfg, doc, mid), LK.brand_changed(self.cfg, doc, mid)), ("modified", False))
        self.MK.save(self.cfg, self.b["id"], [])
        self.assertEqual(LK.state(self.cfg, doc, mid), "missing")


if __name__ == "__main__":
    unittest.main()
