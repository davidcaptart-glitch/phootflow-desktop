"""Galería y entrega de REAL ESTATE STUDIO (F7): portales con su página y «sin comprobar», aviso de composición al pie
solo donde el portal lo admite, nunca pisa, y Drive con el `module_share` común (Drive simulado)."""
import csv
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

import tests._qt_env  # noqa: F401
from tests.test_module_share import FakeDrive  # noqa: E402

import realestate.delivery as DL  # noqa: E402
import realestate.model as RM  # noqa: E402


def photo(path, col, w=3000):
    img = np.full((w * 2 // 3, w, 3), col, np.uint8)
    cv2.imencode(".jpg", img)[1].tofile(path)


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        self.dest = os.path.join(self.dir, "entrega")
        self.doc = d = RM.new_property("Casa Mar")
        for i, room in enumerate(("salon", "cocina")):
            p = os.path.join(self.dir, f"f{i}.jpg")
            photo(p, (180 + i * 20, 170, 160), 3000 if i == 0 else 1000)
            x = RM.add_file(d, p)
            RM.set_item(d, x["id"], room=room, pick="yes")
        st = os.path.join(self.dir, "staged.jpg")
        photo(st, (120, 120, 120))
        RM.add_derived(d, st, [d["items"][0]["id"]], "composite", {"op": "staging"})

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_profiles(self):
        ps = DL.portals()
        for p in ps.values():
            if not p.get("own"):
                self.assertTrue(p["url"].startswith("https://"))
                self.assertEqual(p["checked"], "2026-12-23")
        self.assertIn("Sin comprobar", DL.checked_text(ps["idealista"]))
        self.assertIn("si admite texto encima", DL.unverified(ps["habitaclia"]))
        self.assertEqual(DL.unverified(ps["web"]), [])

    def test_portals_notice_always_in_photo_and_file(self):
        foreign = os.path.join(self.dest, DL.PORTALES, "habitaclia", "01-Salón.jpg")
        os.makedirs(os.path.dirname(foreign))
        with open(foreign, "wb") as f:
            f.write(b"ajeno")
        e = DL.export_portals(self.cfg, self.doc, self.dest, ["habitaclia", "web"])
        with open(foreign, "rb") as f:
            self.assertEqual(f.read(), b"ajeno", "nunca pisa lo que no hizo esta entrega")
        by = {(f["portal"], f["edit"]): f for f in e["files"]}
        import realestate.handover as HO
        h = by[("habitaclia", "composite")]
        self.assertTrue(h["in_image"], "el aviso va en la foto aunque el portal no diga que admite texto encima")
        img = cv2.imdecode(np.fromfile(h["path"], np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(img.shape[1], 1600, "al ancho del portal: el aviso va dentro, sin cambiar la medida")
        self.assertEqual(HO.read_notice(h["path"]), h["notice"], "y en los datos del archivo")
        self.assertTrue(os.path.exists(os.path.join(os.path.dirname(h["path"]), "aviso_para_el_anuncio.txt")),
                        "y, para el texto del anuncio, aparte")
        w = by[("web", "composite")]
        self.assertTrue(w["in_image"])
        self.assertEqual(HO.read_notice(w["path"]), w["notice"])
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(w["path"]), "aviso_para_el_anuncio.txt")))
        small = next(f for f in e["files"] if f["portal"] == "habitaclia" and f["edit"] == "original"
                     and RM.item(self.doc, f["item"])["room"] == "cocina")
        self.assertEqual(cv2.imdecode(np.fromfile(small["path"], np.uint8), 1).shape[1], 1000, "nunca amplía")
        with open(os.path.join(self.dest, DL.PORTALES, "lista.csv"), encoding="utf-8-sig") as f:
            rows = list(csv.reader(f, delimiter=";"))
        self.assertEqual(len(rows) - 1, len(e["files"]))
        again = DL.export_portals(self.cfg, self.doc, self.dest, ["habitaclia"])
        self.assertEqual({f["path"] for f in again["files"]}, {f["path"] for f in e["files"]
                                                               if f["portal"] == "habitaclia"}, "rehacer = mismos")

    def test_cancel(self):
        e = DL.export_portals(self.cfg, self.doc, self.dest, ["fotocasa", "web"], cancel=lambda: True)
        self.assertTrue(e["cancelled"])
        self.assertEqual(e["files"], [])

    def test_gallery_and_delivery_drive(self):
        drive = FakeDrive()
        out = DL.publish_gallery(drive, self.cfg, self.doc)
        self.assertTrue(out["url"])
        self.assertEqual(len(self.doc["galleries"]), 1)
        self.assertTrue(any("aviso al pie" in n for n in out["notes"]))
        e = DL.export_portals(self.cfg, self.doc, self.dest, ["web"])
        DL.publish_delivery(drive, self.cfg, self.doc, e)
        self.assertEqual(self.doc["status"], "entregado")


if __name__ == "__main__":
    unittest.main()
