"""Material comercial de REAL ESTATE STUDIO (F6): ficha, folleto y redes como diseños de Graphics, solo con datos
verificados y su fuente. Fotos sintéticas."""
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication  # noqa: E402

import graphics_engine as G  # noqa: E402
import realestate.marketing as MK  # noqa: E402
import realestate.model as RM  # noqa: E402
import realestate.plans as PL  # noqa: E402
from tests.test_realestate_plans import plan_png  # noqa: E402


def room_photo(path, col):
    img = np.full((800, 1200, 3), col, np.uint8)
    cv2.rectangle(img, (300, 500), (900, 760), (60, 60, 60), -1)
    cv2.imencode(".jpg", img)[1].tofile(path)


class MarketingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        res = os.path.join(self.dir, "res")
        os.makedirs(res)
        self.doc = d = RM.new_property("Ático Sol")
        d["address"] = "Calle Sol 3"
        for i, (room, col) in enumerate((("salon", (200, 190, 170)), ("cocina", (180, 200, 210)),
                                         ("dormitorio", (210, 200, 220)))):
            p = os.path.join(self.dir, f"f{i}.jpg")
            room_photo(p, col)
            x = RM.add_file(d, p)
            RM.set_item(d, x["id"], room=room, pick="yes")
        staged = os.path.join(self.dir, "staged.jpg")
        room_photo(staged, (150, 150, 150))
        RM.add_derived(d, staged, [d["items"][2]["id"]], "composite", {"op": "staging"})
        RM.set_fact(d, "bedrooms", 2)
        RM.set_fact(d, "built_m2", 84)
        png = os.path.join(self.dir, "planta.png")
        plan_png(png)
        pl = PL.import_plan(d, png, res)
        PL.calibrate(pl, [50, 50], [450, 50], 8)
        r = PL.add_room(pl, [[50, 50], [450, 50], [450, 350], [50, 350]], room="salon")
        PL.set_area(pl, r["id"], 47.2, "medida con láser")
        PL.save_render(d, pl, res)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _texts(self, path):
        d = G.load(path)
        G.sync_page(d)
        return " ".join(el.get("text", "") for pg in d["pages"] for el in pg["elements"])

    def test_no_source_no_facts(self):
        path, warns = MK.make(self.cfg, self.doc, "sheet")
        self.assertTrue(any("fuente" in w for w in warns))
        self.assertNotIn("Dormitorios", self._texts(path))

    def test_sheet_brochure_social(self):
        self.doc["facts_source"] = "Nota simple del Registro"
        self.doc["description"] = "Salón con salida a la terraza."
        photos = MK.photos(self.doc)
        self.assertEqual(photos[0]["room"], "salon")
        self.assertEqual(photos[-1]["edit"], "composite", "el resultado sustituye a su original")
        for kind in MK.KINDS:
            path, warns = MK.make(self.cfg, self.doc, kind)
            self.assertFalse(warns, (kind, warns))
            txt = self._texts(path)
            self.assertIn("Datos: Nota simple del Registro.", txt)
            if kind in ("sheet", "brochure", "window"):
                self.assertIn("Dormitorios: 2", txt)
                self.assertIn("Superficie aproximada de las estancias: 47,2\u00a0m²", txt)
                if kind != "window":                               # el escaparate lleva solo la foto grande
                    self.assertIn(RM.STAGING_DISCLOSURE, txt, "el amueblado virtual lo dice")
                self.assertNotIn("Baños", txt, "lo que falta no se nombra")
            else:
                self.assertIn("2 dorm.", txt)
        self.assertEqual(len(G.load(MK.make(self.cfg, self.doc, "brochure")[0])["pages"]), 4)
        self.assertEqual(MK.outdated(self.doc), [])
        RM.set_fact(self.doc, "bathrooms", 1)
        self.assertEqual(len(MK.outdated(self.doc)), 5, "cambió un dato: avisa de todo lo hecho")


if __name__ == "__main__":
    unittest.main()
