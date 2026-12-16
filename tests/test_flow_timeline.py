"""FLOW: línea temporal visual (sin interfaz)."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import flow_assets as FA  # noqa: E402
import flow_model as FM  # noqa: E402
import flow_timeline as TL  # noqa: E402


class TimelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.recs = []
        for k, t in enumerate([0, 5, 10, 90, 95, 200, 205, 400, 600, 605, 900, 905]):
            p = os.path.join(self.tmp.name, f"f{k}.jpg")
            cv2.imwrite(p, np.full((200, 300 if k % 3 else 150, 3), 120, np.uint8))
            r = FA.asset_record(p, "events", "photo")
            r["mtime"] = 1765000000 + t * 60
            self.recs.append(r)

    def tearDown(self):
        self.tmp.cleanup()

    def test_pages_moments_remove(self):
        doc = FM.new_document("Prueba")
        info = TL.build(doc, self.recs, per_page=4, title="Boda", size_of=lambda p: (300, 200))
        self.assertEqual(info["moments"], 6)
        self.assertEqual(len(info["pages"]), 2)
        frames = [e for e in TL.elements(doc, info["id"]) if e["type"] == "image"]
        self.assertEqual(len(frames), info["photos"])
        self.assertTrue(all(e["asset"] in doc["assets"] for e in frames))
        for i in info["pages"]:
            w, h = FM.page_size(doc, doc["pages"][i])
            for e in doc["pages"][i]["elements"]:
                self.assertTrue(-1 <= e["x"] and e["x"] + e["w"] <= w + 1 and -1 <= e["y"] and e["y"] + e["h"] <= h + 1)
        FM.add_page(doc)
        n = len(doc["pages"])
        TL.remove(doc, info["id"])
        self.assertEqual(len(doc["pages"]), n - 2, "solo sus páginas")

    def test_canvas_grows(self):
        doc = FM.new_document("Lienzo", FM.CANVAS)
        w0 = FM.page_size(doc, doc["pages"][0])[0]
        info = TL.build(doc, self.recs, size_of=lambda p: (300, 200))
        self.assertEqual(len(info["pages"]), 1)
        self.assertGreaterEqual(FM.page_size(doc, doc["pages"][info["pages"][0]])[0], w0)


if __name__ == "__main__":
    unittest.main()
