"""Planos de REAL ESTATE STUDIO (F5): importar, calibrar, estancias con la superficie medida por el usuario.
Planos sintéticos."""
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

import realestate.model as RM
import realestate.plans as PL


def plan_png(path):
    img = np.full((600, 900, 3), 255, np.uint8)
    cv2.rectangle(img, (50, 50), (450, 350), (0, 0, 0), 3)        # 400 px = 8 m a 50 px/m → salón 8 × 6
    cv2.rectangle(img, (450, 50), (850, 350), (0, 0, 0), 3)
    cv2.imencode(".png", img)[1].tofile(path)


DXF = """0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n{u}\n0\nENDSEC\n0\nSECTION\n2\nENTITIES
0\nLINE\n8\n0\n10\n0\n20\n0\n11\n5000\n21\n0
0\nLINE\n8\n0\n10\n5000\n20\n0\n11\n5000\n21\n4000
0\nCIRCLE\n8\n0\n10\n1000\n20\n1000\n40\n300
0\nENDSEC\n0\nEOF\n"""


class PlansTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.res = os.path.join(self.dir, "res")
        os.makedirs(self.res)
        self.png = os.path.join(self.dir, "planta.png")
        plan_png(self.png)
        self.doc = RM.new_property("Piso Sol")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_calibrate_rooms_and_measured_area(self):
        p = PL.import_plan(self.doc, self.png, self.res, floor="Planta 1")
        self.assertEqual(RM.item(self.doc, p["item"])["kind"], "plan")
        self.assertIsNone(PL.drawn_m2(p, [[0, 0], [10, 0], [0, 10]]), "sin escala no se mide nada")
        with self.assertRaises(ValueError):
            PL.calibrate(p, [50, 50], [52, 50], 3)
        self.assertAlmostEqual(PL.calibrate(p, [50, 50], [450, 50], 8), 50.0)
        r = PL.add_room(p, [[50, 50], [450, 50], [450, 350], [50, 350]], room="salon")
        self.assertEqual(r["name"], "Salón")
        self.assertAlmostEqual(PL.drawn_m2(p, r["poly"]), 48.0)
        # sus esquinas sobre el plano que el usuario ha puesto a escala: es su medida, y lo dice (lámina D-339)
        self.assertEqual((r["area_m2"], r["area_source"]), (48.0, PL.SCALE_SRC))
        with self.assertRaises(ValueError):
            PL.set_area(p, r["id"], 46, "")                        # sin fuente, no
        PL.set_area(p, r["id"], 46.5, "medida con láser")
        self.assertFalse([c for c in PL.check(p) if c["level"] == "warn"])
        PL.set_area(p, r["id"], 30, "medida con láser")
        self.assertTrue(any("no" in c["text"] or "Revisa" in c["text"] for c in PL.check(p)), "no cuadra: avisa")
        r2 = PL.add_room(p, [[450, 50], [850, 50], [850, 350]], "Cocina", "cocina")
        self.assertEqual(r2["area_m2"], 24.0)
        PL.set_area(p, r2["id"], "", "")                            # borrada a mano: sin medir
        t = PL.totals(self.doc)
        self.assertEqual(t["measured_m2"], 30)
        self.assertEqual(len(t["missing"]), 1)
        self.assertNotIn("built_m2", self.doc["facts"], "nunca pasa a los datos de la propiedad")
        doc2 = RM.normalize(self.doc)                               # se guarda y se relee igual
        self.assertEqual(PL.plan(doc2, p["id"])["rooms"][0]["area_source"], "medida con láser")
        x = PL.save_render(self.doc, p, self.res)
        self.assertEqual((x["kind"], x["derived_from"]), ("plan", [p["item"]]))
        self.assertTrue(os.path.exists(RM.item_path(self.doc, x)))
        self.assertTrue(PL.remove_room(p, r2["id"]))

    def test_dxf_scale_and_units(self):
        path = os.path.join(self.dir, "planta.dxf")
        with open(path, "w") as f:
            f.write(DXF.format(u=0))                                # sin unidades
        with self.assertRaises(ValueError) as cm:
            PL.import_plan(self.doc, path, self.res)
        self.assertIn("needs_units", str(cm.exception))
        p = PL.import_plan(self.doc, path, self.res, units="mm")
        self.assertTrue(PL.calibrated(p))
        self.assertTrue(os.path.exists(p["image"]))
        img = cv2.imdecode(np.fromfile(p["image"], np.uint8), cv2.IMREAD_GRAYSCALE)
        self.assertAlmostEqual((img.shape[1] - 80) / p["scale"]["px_per_m"], 5.0, places=2)

    def test_refuses_unknown(self):
        bad = os.path.join(self.dir, "plano.pdf")
        with open(bad, "wb") as f:
            f.write(b"%PDF-1.4")
        with self.assertRaises(ValueError):
            PL.import_plan(self.doc, bad, self.res)


if __name__ == "__main__":
    unittest.main()
