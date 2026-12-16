"""FLOW: IA narrativa (momentos del evento) con un clasificador falso; el real, solo si está instalado."""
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
import flow_moments as FMO  # noqa: E402
import flow_story as FS  # noqa: E402
import flow_timeline as TL  # noqa: E402

KEYS = list(FMO.MOMENTS)
T0 = 1765000000


class FakeAI:
    """El rojo medio de la imagen dice el momento (10·i + 5); `sure` = False da probabilidades bajas."""

    def __init__(self, sure=True):
        self.keys = KEYS
        self.calls = 0
        self.sure = sure

    def embed(self, rgb):
        self.calls += 1
        i = int(round((float(rgb[..., 0].mean()) * 255 - 5) / 10))
        e = np.zeros(len(KEYS) + 1, np.float32)
        e[min(max(i, 0), len(KEYS) - 1)] = 1.0
        e[-1] = 0.05 * (rgb[..., 1].mean())            # para que dos fotos del mismo momento no sean idénticas
        return e / np.linalg.norm(e)

    def scores_from_embed(self, emb):
        z = (20.0 if self.sure else 0.5) * emb[:len(KEYS)]
        p = np.exp(z - z.max())
        p /= p.sum()
        return {k: float(v) for k, v in zip(KEYS, p)}


class MomentsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def recs(self, seq):
        """seq = [(minuto, momento, verde)]."""
        out = []
        for k, (t, m, g) in enumerate(seq):
            p = os.path.join(self.tmp.name, f"f{k:03d}.jpg")
            img = np.zeros((120, 180, 3), np.uint8)
            img[..., 2] = 10 * KEYS.index(m) + 5          # BGR: el rojo
            img[..., 1] = g
            cv2.imwrite(p, img, [cv2.IMWRITE_JPEG_QUALITY, 100])
            r = FA.asset_record(p, "events", "photo")
            r["mtime"] = T0 + t * 60
            out.append(r)
        return out

    def photos(self, recs):
        return FS.sort_photos(FS.photo_info(recs, lambda p: (300, 200)), "time")

    def wedding(self):
        seq = [(k, "ceremonia", 10 * k) for k in range(7)]
        seq[3] = (3, "coctel", 30)                         # una suelta no parte el capítulo
        seq += [(7 + k, "coctel", 10 * k) for k in range(6)]
        return self.recs(seq)

    def test_split_and_names(self):
        photos = self.photos(self.wedding())
        info = FMO.analyze(photos, FakeAI())
        self.assertEqual(len(info), len(photos))
        chs = FMO.chapters(photos, info, gap_min=40)
        self.assertEqual([c["name"] for c in chs], ["Ceremonia", "Cóctel"])
        self.assertEqual([len(c["photos"]) for c in chs], [7, 6])
        chs = FMO.chapters(photos, info, gap_min=40, names=["Iglesia"])
        self.assertEqual(chs[0]["name"], "Iglesia", "lo escrito a mano manda")

    def test_unsure_keeps_hour(self):
        photos = self.photos(self.wedding())
        info = FMO.analyze(photos, FakeAI(sure=False))
        chs = FMO.chapters(photos, info, gap_min=40)
        self.assertEqual(len(chs), 1)
        self.assertEqual(chs[0]["moment"], "")
        self.assertEqual(chs[0]["name"], FS._when(photos[0]["time"]))

    def test_same_moment_twice_has_hour(self):
        recs = self.recs([(k, "fiesta", k) for k in range(5)] + [(120 + k, "fiesta", k) for k in range(5)])
        photos = self.photos(recs)
        chs = FMO.chapters(photos, FMO.analyze(photos, FakeAI()), gap_min=40)
        self.assertEqual(chs[0]["name"], "Fiesta")
        self.assertTrue(chs[1]["name"].startswith("Fiesta · "))

    def test_cache(self):
        photos = self.photos(self.wedding())
        cache = FMO.Cache(os.path.join(self.tmp.name, "c", "momentos.json"))
        ai = FakeAI()
        a = FMO.analyze(photos, ai, cache=cache)
        self.assertEqual(ai.calls, len(photos))
        ai2 = FakeAI()
        b = FMO.analyze(photos, ai2, cache=FMO.Cache(cache.path))
        self.assertEqual(ai2.calls, 0, "de la caché en disco")
        self.assertEqual(FMO.label(a[photos[0]["id"]]["p"]), FMO.label(b[photos[0]["id"]]["p"]))

    def test_diverse_and_hero(self):
        photos = self.photos(self.recs([(0, "pareja", 10), (1, "pareja", 11), (2, "grupos", 10)]))
        info = FMO.analyze(photos, FakeAI())
        pick = FMO.diverse(photos, info, 2)
        self.assertEqual([p["id"] for p in pick], [photos[0]["id"], photos[2]["id"]])
        photos[1]["score"] = 1.0
        self.assertIs(FMO.hero(photos, info, "pareja"), photos[1])

    def test_story_and_timeline_use_it(self):
        recs = self.wedding()
        info = FMO.analyze(self.photos(recs), FakeAI())
        doc = FM.new_document("Álbum")
        res = FS.build(doc, recs, size_of=lambda p: (300, 200), info=info)
        self.assertEqual(res["chapters"], 2)
        sections = [doc["pages"][i].get("section") for i in res["pages"]]
        self.assertIn("Ceremonia", sections)
        self.assertIn("Cóctel", sections)
        solo = [i for i in res["pages"] if len([e for e in doc["pages"][i]["elements"] if e["type"] == "image"]) == 1]
        self.assertGreaterEqual(len(solo), 2, "la foto que abre cada capítulo, sola")
        doc2 = FM.new_document("Línea")
        tl = TL.build(doc2, recs, size_of=lambda p: (300, 200), info=info)
        self.assertEqual(tl["moments"], 2)
        texts = [e.get("text", "") for i in tl["pages"] for e in doc2["pages"][i]["elements"]]
        self.assertTrue(any("Cóctel" in t for t in texts))

    def test_no_model_no_classifier(self):
        self.assertIsNone(FMO.classifier(self.tmp.name))
        self.assertTrue(FMO.available(), "los textos de los momentos van en el repositorio")

    def test_real_model_if_installed(self):
        ai = FMO.classifier()
        if ai is None:
            self.skipTest("sin el modelo de CLIP")
        p = ai.scores(np.full((224, 224, 3), 0.5, np.float32))
        self.assertEqual(set(p), set(KEYS))
        self.assertAlmostEqual(sum(p.values()), 1.0, places=4)


if __name__ == "__main__":
    unittest.main()
