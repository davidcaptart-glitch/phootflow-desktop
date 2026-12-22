"""CMYK con el perfil de la imprenta en los PDF vectoriales (`pdf_cmyk`): Graphics, Flow y Vector."""
import os
import re
import tempfile
import unittest
import zlib

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtCore import QRectF, QSizeF  # noqa: E402
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPageSize, QPainter, QPdfWriter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import color_cmyk as CC  # noqa: E402
import graphics_engine as G  # noqa: E402
import pdf_cmyk as PC  # noqa: E402
import production as PR  # noqa: E402

COLOR_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "spool", "drivers", "color")
RSWOP = os.path.join(COLOR_DIR, "RSWOP.icm")
SRGB = os.path.join(COLOR_DIR, "sRGB Color Space Profile.icm")
HAVE = CC.is_cmyk_profile(RSWOP)


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def all_objects(path):
    """Cada objeto del PDF leído por su desplazamiento en la tabla xref (falla si alguno no está donde dice)."""
    data = read(path)
    offs, _ = PC._xref(data)
    return {n: PC._read(data, n, off, offs) for n, off in offs.items()}


def images(path):
    return [o for o in all_objects(path).values() if re.search(rb"/Subtype\s*/Image\b", o.head)]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def p(self, name):
        return os.path.join(self.dir, name)


class QtPdfTest(Base):
    """Un PDF de Qt en CMYK con todo lo que escribe: plano, texto negro, gris, foto, degradado y transparencia."""

    def make(self, path):
        w = QPdfWriter(path)
        w.setResolution(300)
        w.setColorModel(QPdfWriter.ColorModel.CMYK)
        w.setPageSize(QPageSize(QSizeF(100, 100), QPageSize.Millimeter))
        q = QPainter(w)
        q.fillRect(QRectF(10, 10, 300, 300), QColor(200, 30, 40))
        q.fillRect(QRectF(320, 10, 100, 100), QColor(128, 128, 128))
        q.setPen(QColor(0, 0, 0))
        f = q.font()
        f.setPixelSize(60)
        q.setFont(f)
        q.drawText(50, 500, "Hola negro")
        img = QImage(40, 30, QImage.Format_RGB32)
        img.fill(QColor(20, 120, 220))
        q.drawImage(QRectF(400, 400, 200, 150), img)
        g = QLinearGradient(0, 0, 300, 0)
        g.setColorAt(0, QColor(255, 0, 0))
        g.setColorAt(1, QColor(0, 0, 255))
        q.fillRect(QRectF(10, 700, 300, 200), QBrush(g))
        q.setOpacity(0.5)
        q.fillRect(QRectF(600, 10, 200, 200), QColor(0, 200, 0))
        q.setOpacity(1.0)
        # degradado con opacidad, foto recortada con transparencia y texto de color
        ga = QLinearGradient(0, 0, 0, 200)
        ga.setColorAt(0, QColor(250, 120, 0, 255))
        ga.setColorAt(1, QColor(250, 120, 0, 60))
        q.fillRect(QRectF(350, 700, 200, 200), QBrush(ga))
        rgba = QImage(60, 60, QImage.Format_ARGB32)
        rgba.fill(QColor(200, 40, 160, 128))
        q.save()
        q.setClipRect(QRectF(620, 620, 80, 80))
        q.drawImage(QRectF(600, 600, 180, 180), rgba)
        q.restore()
        q.setPen(QColor(30, 90, 200))
        q.drawText(50, 650, "Azul")
        q.end()
        return path

    @unittest.skipUnless(HAVE, "sin RSWOP.icm")
    def test_profile_converts_colors_keeps_black_k(self):
        path = self.make(self.p("a.pdf"))
        before = PC.cmyk_ops(path)
        self.assertIn((0.0, 0.0, 0.0, 1.0), before)
        fonts = PR.inspect_pdf(path)["fonts_embedded"]
        rep = PC.apply_profile(path, RSWOP)
        self.assertTrue(rep["output_intent"])
        self.assertGreaterEqual(rep["colors"], 2)
        self.assertGreaterEqual(rep["functions"], 1)
        self.assertGreaterEqual(rep["images"], 1)
        ins = PR.inspect_pdf(path)
        self.assertTrue(ins["ok"], ins["errors"])
        self.assertEqual(ins["fonts_embedded"], fonts)
        after = PC.cmyk_ops(path)
        # el negro del texto y el gris siguen en solo K
        self.assertIn((0.0, 0.0, 0.0, 1.0), after)
        self.assertTrue(any(c == m == y == 0 and 0.4 < k < 0.6 for c, m, y, k in after))
        # el rojo es el del perfil, no el de la fórmula
        want = CC.color((200 / 255, 30 / 255, 40 / 255), RSWOP)
        self.assertNotAlmostEqual(want[3], CC.simple(200 / 255, 30 / 255, 40 / 255)[3], places=2)
        self.assertTrue(any(all(abs(a - b) < 0.002 for a, b in zip(v, want)) for v in after), after)
        # la foto, en CMYK sin pérdida y con su tamaño
        im = next(o for o in images(path) if b"/Width 40" in o.head)
        self.assertIn(b"/DeviceCMYK", im.head)
        self.assertEqual(len(zlib.decompress(im.raw)), 40 * 30 * 4)
        px = np.frombuffer(zlib.decompress(im.raw), np.uint8)[:4] / 255
        np.testing.assert_allclose(px, CC.color((20 / 255, 120 / 255, 220 / 255), RSWOP), atol=0.02)
        # el perfil incrustado como intención de salida
        data = read(path)
        self.assertIn(b"/OutputIntents", data)
        self.assertIn(b"/DestOutputProfile", data)
        self.assertEqual(data.count(b"startxref"), 1)

    @unittest.skipUnless(HAVE, "sin RSWOP.icm")
    def test_keep_gray_off_converts_black(self):
        path = self.make(self.p("b.pdf"))
        PC.apply_profile(path, RSWOP, keep_gray=False, output_intent=False)
        after = PC.cmyk_ops(path)
        self.assertNotIn((0.0, 0.0, 0.0, 1.0), after)
        self.assertNotIn(b"/OutputIntents", read(path))

    @unittest.skipUnless(HAVE, "sin RSWOP.icm")
    def test_everything_survives(self):
        """Con transparencias, degradado con opacidad, foto con recorte y alfa y texto: el PDF reescrito se lee
        entero, conserva páginas, fuentes, máscaras y estados gráficos, y no queda ningún RGB en las fotos."""
        path = self.make(self.p("e.pdf"))
        before = all_objects(path)
        n_smask = sum(1 for o in before.values() if b"/SMask" in o.head and b"/Subtype /Image" in o.head)
        n_gs = sum(1 for o in before.values() if b"/ExtGState" in o.head)
        rep = PC.apply_profile(path, RSWOP)
        after = all_objects(path)
        self.assertGreaterEqual(rep["images"], 2)
        self.assertEqual(rep["images_skipped"], 0)
        self.assertEqual(sum(1 for o in after.values() if b"/SMask" in o.head and b"/Subtype /Image" in o.head),
                         n_smask)
        self.assertEqual(sum(1 for o in after.values() if b"/ExtGState" in o.head), n_gs)
        for o in after.values():
            if o.raw is not None and b"/FlateDecode" in o.head:
                zlib.decompress(o.raw)
        self.assertFalse([o for o in images(path) if b"/DeviceRGB" in o.head])
        blue = CC.color((30 / 255, 90 / 255, 200 / 255), RSWOP)
        self.assertTrue(any(all(abs(a - b) < 0.002 for a, b in zip(v, blue)) for v in PC.cmyk_ops(path)))

    def test_safe_apply_keeps_old_pdf_when_it_fails(self):
        """Si la reescritura saliera mal, queda el PDF de antes, entero, y vuelve el aviso."""
        path = self.make(self.p("f.pdf"))
        before = read(path)
        orig = PC._write
        def broken(p, *a, **k):
            with open(p, "wb") as f:
                f.write(b"%PDF-1.4\nroto")
        PC._write = broken
        try:
            note = PC.safe_apply(path, RSWOP if HAVE else "")
        finally:
            PC._write = orig
        self.assertTrue(note)
        self.assertIn("conversión simple", note)
        self.assertEqual(read(path), before)
        self.assertFalse(os.path.exists(path + ".cmyk"))

    def test_rgb_profile_refused_file_untouched(self):
        path = self.make(self.p("c.pdf"))
        before = read(path)
        with self.assertRaises(ValueError):
            PC.apply_profile(path, SRGB if os.path.isfile(SRGB) else "")
        self.assertEqual(read(path), before)

    @unittest.skipUnless(HAVE, "sin RSWOP.icm")
    def test_after_incremental_boxes(self):
        """Con las cajas de `add_page_boxes` (actualización incremental) delante: se conservan."""
        path = self.make(self.p("d.pdf"))
        PR.add_page_boxes(path, [(0, 0, 283, 283, 10, 10, 273, 273)])
        PC.apply_profile(path, RSWOP)
        ins = PR.inspect_pdf(path)
        self.assertTrue(ins["ok"], ins["errors"])
        self.assertEqual(ins["trim_pt"][0], [10.0, 10.0, 273.0, 273.0])


class GraphicsTest(Base):
    def design(self):
        d = G.new_design(80, 50, unit="mm", name="Prueba")
        d["elements"].append(G.base_el("shape", 0, 0, 400, 300, shape="rect", fill="#C81E28"))
        d["elements"].append(G.text_el(d, "Texto negro", "title", fill="#000000"))
        ph = self.p("foto.png")
        Image.fromarray(np.full((60, 80, 3), (20, 120, 220), np.uint8)).save(ph)
        d["elements"].append(G.base_el("image", 500, 50, 200, 150, path=ph))
        return G.ensure_pages(d)

    def test_without_profile_unchanged(self):
        """Sin perfil el PDF sale como siempre: CMYK de Qt, fotos en RGB, sin OutputIntent."""
        path = G.export_pdf(self.design(), self.p("g.pdf"), G.ImageCache(), 3.0, True, True)
        data = read(path)
        self.assertIn(b"DeviceCMYK", data)
        self.assertNotIn(b"/OutputIntents", data)
        self.assertTrue(all(b"/DeviceRGB" in o.head for o in images(path)))

    @unittest.skipUnless(HAVE, "sin RSWOP.icm")
    def test_with_profile(self):
        d = self.design()
        d["icc"] = RSWOP
        path = G.export_pdf(d, self.p("g.pdf"), G.ImageCache(), 3.0, True, True)
        self.assertIn(b"/OutputIntents", read(path))
        self.assertIn((0.0, 0.0, 0.0, 1.0), PC.cmyk_ops(path))
        self.assertTrue(PR.inspect_pdf(path)["ok"])
        self.assertTrue(all(b"/DeviceCMYK" in o.head for o in images(path)
                            if b"/DeviceGray" not in o.head))
        # en RGB el perfil no se usa
        path2 = G.export_pdf(d, self.p("rgb.pdf"), G.ImageCache(), 3.0, True, False)
        self.assertNotIn(b"/OutputIntents", read(path2))


class FlowTest(Base):
    @unittest.skipUnless(HAVE, "sin RSWOP.icm")
    def test_print_pdf_with_profile(self):
        doc = PR.new_print_document("Tarjeta de visita 85×55")
        pg = doc["pages"][0]
        pg["elements"].append(G.base_el("shape", 0, 0, 300, 200, shape="rect", fill="#C81E28"))
        prof = dict(PR.generic_profile(), icc=RSWOP)
        rep = PR.export_print_pdf(doc, self.p("f.pdf"), G.ImageCache(), prof)
        self.assertTrue(rep["ok"], rep["errors"])
        self.assertTrue(rep["trim_pt"][0])
        self.assertIn(b"/OutputIntents", read(self.p("f.pdf")))
        info = [i for i in PR.preflight(doc, prof, G.ImageCache()) if i["code"] == "icc_pdf"]
        self.assertTrue(info and "solo K" in info[0]["message"])

    def test_print_pdf_without_profile(self):
        doc = PR.new_print_document("Tarjeta de visita 85×55")
        rep = PR.export_print_pdf(doc, self.p("f.pdf"), G.ImageCache(), PR.generic_profile())
        self.assertTrue(rep["ok"])
        self.assertNotIn(b"/OutputIntents", read(self.p("f.pdf")))


class VectorTest(Base):
    def doc(self):
        import vector_model as VM
        d = VM.new_document(300, 200, "Prueba")
        VM.layers(d)[0]["children"].append(VM.rect(0, 0, 200, 150, st=VM.style(fill="#C81E28", stroke="#000000",
                                                                              stroke_w=4)))
        return d

    def test_cmyk_without_profile(self):
        import vector_pdf as VP
        rep = VP.export_pdf(self.doc(), self.p("v.pdf"), cmyk=True)
        self.assertTrue(rep["ok"])
        data = read(self.p("v.pdf"))
        self.assertIn(b"DeviceCMYK", data)
        self.assertNotIn(b"/OutputIntents", data)
        self.assertIn((0.0, 0.0, 0.0, 1.0), PC.cmyk_ops(self.p("v.pdf")))

    def test_rgb_by_default(self):
        import vector_pdf as VP
        VP.export_pdf(self.doc(), self.p("v.pdf"))
        self.assertEqual(PC.cmyk_ops(self.p("v.pdf")), [])

    @unittest.skipUnless(HAVE, "sin RSWOP.icm")
    def test_cmyk_with_profile(self):
        import vector_pdf as VP
        rep = VP.export_pdf(self.doc(), self.p("v.pdf"), bleed_mm=3, marks=True, cmyk=True, icc=RSWOP)
        self.assertTrue(rep["ok"], rep["errors"])
        self.assertTrue(rep["trim_pt"][0])
        self.assertIn(b"/OutputIntents", read(self.p("v.pdf")))
        ops = PC.cmyk_ops(self.p("v.pdf"))
        self.assertIn((0.0, 0.0, 0.0, 1.0), ops)
        want = CC.color("#C81E28", RSWOP)
        self.assertTrue(any(all(abs(a - b) < 0.002 for a, b in zip(v, want)) for v in ops))


if __name__ == "__main__":
    unittest.main()
