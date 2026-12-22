"""LIBRARY: buscar por contenido (library/content.py): EXIF y etiquetas de la IA local, en el catálogo. Sin red."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from library import catalog as C  # noqa: E402
from library import content as CT  # noqa: E402
from library import schema as S  # noqa: E402


def _jpeg(path, w=640, h=400, color=(200, 40, 40), exif=True, rotate=False):
    im = Image.new("RGB", (w, h), color)
    ex = Image.Exif()
    if exif:
        ex[0x010F] = "SONY"
        ex[0x0110] = "ILCE-6700"
        ex[0x0112] = 6 if rotate else 1
        ifd = ex.get_ifd(0x8769)
        ifd[0x8827] = 800
        ifd[0x9003] = "2026:06:14 18:30:05"
        ifd[0x829D] = 2.8
        ifd[0x920A] = 35.0
        ifd[0xA434] = "E 35mm F1.8 OSS"
    im.save(path, "JPEG", exif=ex)
    return path


class FakeTagger:
    def __init__(self):
        self.seen = 0

    def labels(self, rgb):
        self.seen += 1
        red = float(rgb[..., 0].mean()) > float(rgb[..., 2].mean())
        return [("atardecer", 0.6), ("playa", 0.2)] if red else [("agua", 0.7)]


class Content(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cat = C.Catalog(os.path.join(self.tmp, "cat.db"), S.Schema(self.tmp))

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_exif_meta(self):
        m = CT.exif_meta(_jpeg(os.path.join(self.tmp, "a.jpg"), rotate=True))
        self.assertEqual(m["camera"], "SONY ILCE-6700")
        self.assertEqual(m["lens"], "E 35mm F1.8 OSS")
        self.assertEqual(m["captured"], "2026-06-14T18:30:05")
        self.assertEqual((m["width"], m["height"], m["orientation"]), (400, 640, "vertical"))
        self.assertEqual(m["exif"]["iso"], 800)
        self.assertAlmostEqual(m["exif"]["fnumber"], 2.8)
        self.assertAlmostEqual(m["exif"]["focal"], 35.0)
        m = CT.exif_meta(_jpeg(os.path.join(self.tmp, "b.jpg"), exif=False))
        self.assertEqual(m, {"width": 640, "height": 400, "orientation": "horizontal"})

    def test_load_small(self):
        rgb = CT.load_small(_jpeg(os.path.join(self.tmp, "a.jpg"), 2000, 1000))
        self.assertEqual(max(rgb.shape[:2]), CT.SMALL_PX)
        self.assertGreater(rgb[..., 0].mean(), 0.6)
        self.assertIsNone(CT.load_small(os.path.join(self.tmp, "no.jpg")))

    def test_run_searches_by_content_and_camera(self):
        a = self.cat.add_asset(_jpeg(os.path.join(self.tmp, "IMG_1.jpg")))
        b = self.cat.add_asset(_jpeg(os.path.join(self.tmp, "IMG_2.jpg"), color=(30, 60, 220), exif=False))
        modified = self.cat.asset(a["id"])["modified"]
        t = FakeTagger()
        self.assertEqual(CT.run(self.cat, t), 2)
        a = self.cat.asset(a["id"])
        self.assertEqual(a["meta"]["content"], ["atardecer", "playa"])
        self.assertEqual(a["meta"]["camera"], "SONY ILCE-6700")
        self.assertEqual(a["modified"], modified)                     # leer no cuenta como un cambio
        # buscar por lo que sale (con sinónimos y tildes), por la cámara y por el objetivo
        ids = lambda txt: {x["id"] for x in self.cat.find(text=txt)}  # noqa: E731
        self.assertEqual(ids("puesta de sol"), {a["id"]})
        self.assertEqual(ids("piscina"), {b["id"]})
        self.assertEqual(ids("ilce-6700"), {a["id"]})
        self.assertEqual(ids("35mm"), {a["id"]})
        self.assertEqual([x["id"] for x in CT.find_by_content(self.cat, "agua")], [b["id"]])
        # ya leídas: no se repite; volver a indexarlas (un módulo) no lo pierde
        self.assertEqual(CT.run(self.cat, t), 0)
        self.assertEqual(t.seen, 2)
        self.cat.add_asset(a["path"])
        self.assertEqual(ids("atardecer"), {a["id"]})
        # cambia el archivo: se vuelve a leer
        _jpeg(a["path"], color=(10, 10, 250))
        self.assertEqual(CT.run(self.cat, t), 1)
        self.assertEqual(self.cat.asset(a["id"])["meta"]["content"], ["agua"])
        self.assertEqual(ids("atardecer"), set())

    def test_without_model_only_exif_then_ai_later(self):
        a = self.cat.add_asset(_jpeg(os.path.join(self.tmp, "x.jpg")))
        self.assertEqual(CT.run(self.cat, None), 1)
        m = self.cat.asset(a["id"])["meta"]
        self.assertNotIn("content", m)
        self.assertEqual(m["camera"], "SONY ILCE-6700")
        self.assertEqual(CT.run(self.cat, None), 0)
        self.assertEqual(CT.run(self.cat, FakeTagger()), 1)            # con el modelo, ahora sí la IA
        self.assertIn("atardecer", self.cat.asset(a["id"])["meta"]["content"])

    def test_skips_missing_and_other_types(self):
        self.cat.add_asset(_jpeg(os.path.join(self.tmp, "gone.jpg")))
        os.remove(os.path.join(self.tmp, "gone.jpg"))
        p = os.path.join(self.tmp, "doc.pdf")
        with open(p, "wb") as f:
            f.write(b"%PDF-1.4")
        self.cat.add_asset(p)
        self.assertEqual(CT.pending(self.cat, False), [])
        cancelled = []
        self.cat.add_asset(_jpeg(os.path.join(self.tmp, "c.jpg")))
        self.assertEqual(CT.run(self.cat, None, cancelled=lambda: True, progress=lambda *a: cancelled.append(a)), 0)

    def test_labels_and_embeddings_agree(self):
        with open(os.path.splitext(CT.EMB)[0] + ".json", encoding="utf-8") as f:
            keys = json.load(f)["keys"]
        self.assertEqual(sorted(keys), sorted(CT.LABELS))
        self.assertEqual(np.load(CT.EMB).shape, (len(keys), 512))

    def test_real_clip_if_downloaded(self):
        cfg = os.path.join(os.environ.get("APPDATA", ""), "PhootFlow")
        t = CT.Tagger.for_cfg(cfg)
        if t is None:
            self.skipTest("sin el modelo de CLIP descargado")
        labs = t.labels(CT.load_small(_jpeg(os.path.join(self.tmp, "r.jpg"))))
        self.assertLessEqual(len(labs), CT.MAX_LABELS)
        self.assertTrue(all(k in CT.LABELS and p >= CT.MIN_P for k, p in labs))
        self.assertEqual(labs, sorted(labs, key=lambda kv: -kv[1]))


if __name__ == "__main__":
    unittest.main()
