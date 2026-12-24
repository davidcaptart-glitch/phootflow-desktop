"""El ensayo de D-231 en RENDER: una prenda de FASHION, un vehículo de SIGNAGE, una pieza de FORMS y una figura de SCULPT nacida
de un dibujo de VECTOR, juntas en una escena; cada una avisa si cambia, se actualiza al pedirlo, y salen la imagen y el vídeo.
`PHOOTFLOW_ENSAYO=<carpeta>` guarda la imagen, el vídeo y la captura."""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_render_view as TV  # noqa: E402  (primero: prepara Qt)

from PySide6.QtGui import QImage  # noqa: E402

import fashion_design as DZ  # noqa: E402
import fashion_doc as FD  # noqa: E402
import fashion_garments as FG  # noqa: E402
import graphics_engine as G  # noqa: E402
from forms import doc as FO  # noqa: E402
from forms import store as FST  # noqa: E402
from render3d import link as LK  # noqa: E402
from render3d import scene as SC  # noqa: E402
from sculpt import store as SST  # noqa: E402
from signage import catalog as C  # noqa: E402
from signage import model as SM  # noqa: E402
from signage import sheet as SH  # noqa: E402
from signage.store import STORE as SIG  # noqa: E402
from tests import forms_parts as P  # noqa: E402
from tests import sculpt_drawing as SD  # noqa: E402

OUT = os.environ.get("PHOOTFLOW_ENSAYO")


class Base(TV.Base):
    def garment(self):
        d = FG.catalog(self.cfg)["tee-classic"]
        self.fd = FD.new_project("Verano")
        self.g = FD.add_garment(self.fd, d, name="Camiseta", color="#20304A")
        DZ.add_layer(self.g, DZ.new_layer("shape", "front", color="#F2B02E", w=180.0, h=180.0, x=0.0, y=300.0))
        FD.save(self.cfg, self.fd)

    def vehicle(self):
        v = next(v for v in C.Catalog(self.cfg).all() if v["origin"] == "parametric")
        self.sp = SM.new_project("Reparto")
        SM.set_vehicle(self.sp, v)
        self.var = SM.active_variant(self.sp)
        self.var["base_color"] = "#E8E4DA"
        SIG.save(self.cfg, self.sp)
        SH.create(self.cfg, self.sp, self.var, v)
        self.side("#C03A2B")

    def side(self, color):
        d = SH.load_face(self.cfg, self.sp["id"], self.var["id"], "left")
        d["elements"].append(G.shape_el(d, "rect", x=d["w"] * 0.3, y=d["h"] * 0.4, w=1200, h=500, fill=color))
        SH.save_face(self.cfg, self.sp["id"], self.var["id"], d)

    def piece(self):
        self.form = FO.new_form("Placa", P.plate()[0])
        FO.first(self.form)["color"] = "#D08A3C"
        FST.STORE.save(self.cfg, self.form)

    def figure(self):
        self.fig, _d = SD.model(os.path.dirname(self.cfg), 6.0)
        SST.save(self.cfg, self.fig)

    def mid(self, kind):
        return next(m for m in self.v.doc["models"] if LK.source(self.v.doc, m).get("kind") == kind)


class Enlaces(Base):
    """Lo nuevo, sin tarjeta gráfica: FORMS y SCULPT enlazados."""

    def test_la_figura(self):
        self.figure()
        self.v.bring(LK.figures(self.cfg))
        m = self.mid("figure")
        self.assertEqual(self.said, [])
        names = [n["name"] for n in self.v.doc["nodes"] if n.get("model") == m and n["mesh"]]
        self.assertEqual(sorted(names), sorted(p["name"] for p in self.fig.doc["parts"]))
        self.assertEqual(LK.state(self.cfg, self.v.doc, m), "ok")
        kid = next(n for n in self.v.doc["nodes"] if n.get("model") == m and n["mesh"])
        kid["visible"] = False
        self.fig.doc["name"] = "Otro nombre"                                        # no se ve: no avisa
        SST.save(self.cfg, self.fig)
        self.assertEqual(LK.state(self.cfg, self.v.doc, m), "ok")
        self.fig.doc["parts"][0]["color"] = "#112233"
        SST.save(self.cfg, self.fig)
        self.assertEqual(LK.state(self.cfg, self.v.doc, m), "modified")
        self.v.update_model(m)
        self.assertEqual([LK.state(self.cfg, self.v.doc, m), SC.node(self.v.doc, kid["id"])["visible"]], ["ok", False])
        os.remove(SST.STORE.path_of(self.cfg, self.fig.doc["id"]))
        self.assertEqual(LK.state(self.cfg, self.v.doc, m), "missing")

    @unittest.skipUnless(P.HAS, P.WHY)
    def test_la_pieza(self):
        self.piece()
        path = FST.STORE.path_of(self.cfg, self.form["id"])
        with open(path, "rb") as f:
            before = f.read()
        self.assertTrue(self.v.open_path(path))
        self.assertEqual(self.said, [])
        m = self.mid("part")
        box = SC.bbox(self.v.sc, SC.children(self.v.sc, [self.v.doc["models"][m]["root"]]))
        for a, b in zip(box[1] - box[0], (60, 8, 40)):                              # en mm y con la z de FORMS hacia arriba
            self.assertAlmostEqual(a, b, places=2)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)
        FO.set_param(FO.first(self.form), "grueso", 20)
        FST.STORE.save(self.cfg, self.form)
        self.assertEqual(LK.state(self.cfg, self.v.doc, m), "modified")
        self.v.update_model(m)
        self.assertEqual(LK.state(self.cfg, self.v.doc, m), "ok")
        box = SC.bbox(self.v.sc, SC.children(self.v.sc, [self.v.doc["models"][m]["root"]]))
        self.assertAlmostEqual(box[1][1] - box[0][1], 20, places=2)

    def test_sin_motor_se_dice(self):
        self.piece()
        from unittest import mock
        from forms import engine as EN
        with mock.patch.object(EN, "find", lambda: None):
            self.v.bring(LK.pieces(self.cfg))
        self.assertIn("No se puede traer «Placa»", self.said[-1])
        self.assertEqual(self.v.doc["models"], {})


@unittest.skipUnless(TV.GL and P.HAS, "sin OpenGL 3.3 o sin el motor de FORMS")
class Ensayo(Base):
    def test_todo_junto(self):
        v = self.v
        self.garment(), self.vehicle(), self.piece(), self.figure()
        v.bring(LK.vehicles(self.cfg) + LK.garments(self.cfg) + LK.pieces(self.cfg) + LK.figures(self.cfg))
        kinds = ("garment", "vehicle", "part", "figure")
        self.assertEqual({LK.source(v.doc, m)["kind"] for m in v.doc["models"]}, set(kinds))
        for kind, on in (("vehicle", True), ("figure", False)):                     # las medidas orientativas, en la ficha del vehículo
            v.select("node", v.doc["models"][self.mid(kind)]["root"])
            self.assertEqual((not v.ui.o_about.isHidden(), "no para fabricar" in v.ui.o_about.text()), (on, on))
        # cada una a la vista, a un tamaño que se pueda ver junto a las otras
        for kind, k, at in (("garment", 1.4, (-900, 900)), ("part", 9.0, (-100, 1500)), ("figure", 4.0, (900, 1100))):
            root = v.doc["models"][self.mid(kind)]["root"]
            v.place_node(root, scale=k)
            x = v.position(root)
            v.place_node(root, pos=[at[0], x[1], 1400 + at[1]])
        v.fit_camera()
        v.edit_shot(size=[960, 720])
        v.show()
        self.wait(lambda: v.viewer._live_img is not None, 60)
        if OUT:
            os.makedirs(OUT, exist_ok=True)
            v.grab().save(os.path.join(OUT, "ventana.png"))
            v.viewer.grabFramebuffer().save(os.path.join(OUT, "vista.png"))
        v.set_output(kind="image", quality="draft")
        one = self.render()
        # cambia cada original: avisa, y solo entra al pedirlo
        FD.set_color(self.g, "#7A1F3D")
        FD.save(self.cfg, self.fd)
        self.side("#2B6CC0")
        FO.set_param(FO.first(self.form), "grueso", 20)
        FST.STORE.save(self.cfg, self.form)
        for p in self.fig.doc["parts"]:
            p["color"], p["tex"] = "#3FA060", None
        SST.save(self.cfg, self.fig)
        nodes = len(v.doc["nodes"])
        v.check_links()
        self.assertEqual({v.states[self.mid(k)] for k in kinds}, {"modified"})
        where = {k: v.position(v.doc["models"][self.mid(k)]["root"])[[0, 2]].round(0).tolist() for k in kinds}
        for k in kinds:
            v.update_model(self.mid(k))
        self.assertEqual({v.states[self.mid(k)] for k in kinds}, {"ok"})
        self.assertEqual(len(v.doc["nodes"]), nodes)
        self.assertEqual({k: v.position(v.doc["models"][self.mid(k)]["root"])[[0, 2]].round(0).tolist() for k in kinds}, where)
        two = self.render()
        self.assertNotEqual(QImage(one), QImage(two))
        got = []
        v.set_output(seconds=1.0)
        v.video_to_share(lambda *a: got.append(a))
        self.wait(lambda: got, 180)
        self.assertEqual(got[0][1], "")
        # y se vuelve a abrir igual
        v.save_now()
        pid = v.doc["id"]
        w = self.make()
        self.assertTrue(w.open_id(pid))
        self.assertEqual({w.states[m] for m in w.doc["models"]}, {"ok"})
        self.assertEqual(self.said, [])
        if OUT:
            for p, n in ((one, "antes.png"), (two, "despues.png"), (got[0][0], "giro.mp4")):
                shutil.copyfile(p, os.path.join(OUT, n))

    def render(self):
        self.assertTrue(self.v.render())
        self.wait(lambda: self.v.job().is_final, 180)
        TV.app.processEvents()
        return self.v.renders()[0]["path"]


if __name__ == "__main__":
    unittest.main()
