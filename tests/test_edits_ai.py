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
        import masks as M
        with mock.patch.object(C, "person_ready", return_value=False), \
                mock.patch.object(M, "ensure_model", side_effect=AssertionError("no se descarga")):
            m = C.measure(self.doc, self.ctx)
            self.assertIsNone(m["people"])
            self.assertEqual(len(m["not_painted"]), 2)
            self.assertIn("not_measured", self.rules())


if __name__ == "__main__":
    unittest.main()
