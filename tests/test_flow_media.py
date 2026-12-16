"""FLOW: vídeo (cartel, marco, EPUB) y tipografías del documento (sin interfaz)."""
import os
import shutil
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import flow_assets as FA  # noqa: E402
import flow_epub as FE  # noqa: E402
import flow_media as FMD  # noqa: E402
import flow_model as FM  # noqa: E402
import graphics_engine as G  # noqa: E402

FONT = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arial.ttf")


def make_video(path, seconds=2, fps=10, size=(160, 90)):
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    for k in range(seconds * fps):
        f = np.zeros((size[1], size[0], 3), np.uint8)
        f[:] = (0, 0, int(255 * k / (seconds * fps - 1)))   # cada vez más rojo
        w.write(f)
    w.release()


class VideoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mp4 = os.path.join(self.tmp.name, "clip.mp4")
        make_video(self.mp4)
        self.posters = os.path.join(self.tmp.name, "carteles")
        self.rec = FA.asset_record(self.mp4, "file")

    def tearDown(self):
        self.tmp.cleanup()

    def test_probe_and_poster(self):
        self.assertEqual(self.rec["kind"], "video")
        info = FMD.probe(self.mp4)
        self.assertEqual((info["w"], info["h"]), (160, 90))
        self.assertAlmostEqual(info["duration"], 2.0, delta=0.15)
        a = FMD.poster(self.mp4, 0.1, self.posters)
        b = FMD.poster(self.mp4, 1.8, self.posters)
        self.assertNotEqual(a, b)
        self.assertEqual(FMD.poster(self.mp4, 0.1, self.posters), a, "en caché")
        ra = cv2.imread(a)[..., 2].mean()
        rb = cv2.imread(b)[..., 2].mean()
        self.assertLess(ra, rb, "el fotograma pedido")
        self.assertIsNone(FMD.probe(os.path.join(self.tmp.name, "no.mp4")))

    def test_frame_paints_and_relink(self):
        doc = FM.new_document("Vídeo")
        el = FMD.add_video(doc, 0, self.rec, 10, 10, w=320, folder=self.posters)
        self.assertTrue(FMD.is_video(el))
        self.assertAlmostEqual(el["h"], 180, delta=0.5)
        self.assertTrue(el["path"].endswith(".png"))
        self.assertEqual(FMD.video_path(doc, el), self.rec["path"])
        img = __import__("flow_render").render_page(doc, 0, G.ImageCache(), 0.5, True)
        self.assertFalse(img.isNull())
        moved = os.path.join(self.tmp.name, "movido.mp4")
        shutil.copy2(self.mp4, moved)
        FA.relink(doc, el["asset"], moved)
        self.assertTrue(el["path"].endswith(".png"), "el cartel no se cambia por el vídeo")
        self.assertEqual(FMD.video_path(doc, el), os.path.abspath(moved))
        old = el["path"]
        self.assertTrue(FMD.set_poster(doc, el, 1.5, self.posters))
        self.assertNotEqual(el["path"], old)
        os.remove(el["path"])
        FMD.refresh_posters(doc, self.posters)
        self.assertTrue(os.path.exists(el["path"]), "el cartel que faltaba, rehecho")

    def test_notices(self):
        doc = FM.new_document("Vídeo")
        el = FMD.add_video(doc, 0, self.rec, 0, 0, w=200, folder=self.posters)
        self.assertEqual([n["code"] for n in FMD.notices(doc, "pdf")], ["video_poster"])
        self.assertEqual(FMD.notices(doc, "epub"), [])
        doc["assets"][el["asset"]]["path"] = os.path.join(self.tmp.name, "falta.mp4")
        self.assertEqual([n["code"] for n in FMD.notices(doc, "epub")], ["video_missing"])

    def test_epub_has_video(self):
        doc = FM.new_document("Libro")
        FM.add_page(doc)
        FMD.add_video(doc, 1, self.rec, 20, 20, w=300, folder=self.posters, loop=True)
        out = os.path.join(self.tmp.name, "libro.epub")
        FE.export(doc, out, G.ImageCache(), max_side=600)
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
            vids = [n for n in names if n.startswith("OEBPS/video/") and n.endswith(".mp4")]
            self.assertEqual(len(vids), 1)
            page2 = z.read("OEBPS/p0002.xhtml").decode("utf-8")
            self.assertIn("<video", page2)
            self.assertIn('loop="loop"', page2)
            self.assertNotIn("<video", z.read("OEBPS/p0001.xhtml").decode("utf-8"))
            self.assertIn('media-type="video/mp4"', z.read("OEBPS/libro.opf").decode("utf-8"))


@unittest.skipUnless(os.path.isfile(FONT), "sin arial.ttf")
class FontTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ttf = os.path.join(self.tmp.name, "mia.ttf")
        shutil.copy2(FONT, self.ttf)

    def tearDown(self):
        self.tmp.cleanup()

    def test_attach_missing_collect(self):
        doc = FM.new_document("Tipos")
        rec = FA.asset_record(self.ttf, "file")
        self.assertEqual(rec["kind"], "font")
        added = FMD.attach_fonts(doc, [rec])
        fam = next(iter(added))
        self.assertIn(rec["id"], doc["assets"])
        self.assertEqual(FMD.load_fonts(doc), [])
        t = FM.add_text(doc, 0, "Hola", "body")
        t["font"] = fam
        FM.add_text(doc, 0, "Otra", "body")["font"] = "Familia Que No Existe"
        self.assertEqual(FMD.missing(doc), ["Familia Que No Existe"])
        self.assertEqual(FMD.unused_fonts(doc), [])
        out = FMD.collect(doc, os.path.join(self.tmp.name, "paquete"))
        self.assertEqual([os.path.basename(p) for p in out], ["mia.ttf"])
        self.assertEqual(FMD.collect(doc, os.path.join(self.tmp.name, "paquete")), [], "sin pisar")
        t["font"] = "Segoe UI"
        self.assertEqual(FMD.unused_fonts(doc), [fam])
        doc["assets"][rec["id"]]["path"] = os.path.join(self.tmp.name, "no.ttf")
        self.assertEqual(FMD.load_fonts(doc), [fam])


if __name__ == "__main__":
    unittest.main()
