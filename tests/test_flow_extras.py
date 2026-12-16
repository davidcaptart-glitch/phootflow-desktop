"""FLOW: cuadrícula base, EPUB de diseño fijo y comentarios sin leer (sin interfaz ni red)."""
import os
import tempfile
import unittest
import zipfile
import xml.dom.minidom as MD

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtGui import QFontMetricsF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import flow_baseline as BL  # noqa: E402
import flow_epub as EP  # noqa: E402
import flow_model as FM  # noqa: E402
import flow_notify as NT  # noqa: E402
import flow_share as SH  # noqa: E402
import flow_templates as TP  # noqa: E402
import flow_text as FT  # noqa: E402
import graphics_engine as G  # noqa: E402


def _baselines(el):
    lays, _ = G._text_layout(el)
    asc = QFontMetricsF(G.text_font(el)).ascent()
    return [el["y"] + lay.lineAt(k).position().y() + asc for lay in lays for k in range(lay.lineCount())]


class BaselineTest(unittest.TestCase):
    def setUp(self):
        self.d = FM.new_document("Prueba")
        FT.ensure_styles(self.d)
        self.size = BL.suggest_size(self.d)
        BL.set_grid(self.d, self.size)

    def test_lines_fall_on_grid(self):
        body = FM.add_text(self.d, 0, "Uno\nDos\nTres", "body")
        FT.set_para_style(self.d, body, "cuerpo")
        title = FM.add_text(self.d, 0, "Título\nlargo", "title")
        FT.set_para_style(self.d, title, "titulo")
        FT.apply_styles(self.d)
        body["y"], title["y"] = 137.3, 301.0
        before = (body["y"], title["y"])
        self.assertEqual(BL.snap_page(self.d, 0), 2)
        top = FM.margins(self.d, 0)[0]
        for el, y0 in zip((body, title), before):
            self.assertGreaterEqual(el["y"] + 1e-6, y0 - self.size, "no sube más de una línea")
            for b in _baselines(el):
                r = (b - top) / self.size
                self.assertAlmostEqual(r, round(r), places=2)
            self.assertTrue(BL.on_grid(self.d, 0, el))
        self.assertIn("line", body.get("over", {}), "con estilo, como modificación local")

    def test_styles_and_remove(self):
        BL.set_grid(self.d, self.size / 2)
        self.assertTrue(BL.snap_styles(self.d))
        self.assertEqual(BL.snap_styles(self.d), [], "la segunda vez no cambia nada")
        self.assertTrue(BL.lines(self.d, 0))
        BL.set_grid(self.d, None)
        self.assertIsNone(BL.grid(self.d))
        self.assertEqual(BL.lines(self.d, 0), [])


class EpubTest(unittest.TestCase):
    def test_export(self):
        d = TP.create("revista_boda")
        d["layout"]["spreads"] = True
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "libro.epub")
            info = EP.export(d, p, G.ImageCache(), max_side=600)
            self.assertEqual(info["pages"], len(d["pages"]))
            with zipfile.ZipFile(p) as z:
                first = z.infolist()[0]
                self.assertEqual((first.filename, first.compress_type), ("mimetype", zipfile.ZIP_STORED))
                self.assertEqual(z.read("mimetype"), b"application/epub+zip")
                for n in z.namelist():
                    if n.endswith((".xhtml", ".opf", ".xml")):
                        MD.parseString(z.read(n))
                opf = z.read("OEBPS/libro.opf").decode()
                self.assertIn("pre-paginated", opf)
                self.assertIn("page-spread-right", opf)
                self.assertIn("Ana &amp; Luis", z.read("OEBPS/nav.xhtml").decode())
                self.assertIn("Ana &amp; Luis", z.read("OEBPS/p0001.xhtml").decode(), "texto buscable")
            book = d["epub_id"]
            EP.export(d, p, G.ImageCache(), pages=[1], max_side=300)
            self.assertEqual(d["epub_id"], book, "mismo identificador al volver a exportar")


class FakeDrive:
    def __init__(self):
        self.data = {}

    def comments(self, fid):
        return self.data.get(fid, [])


def _c(cid, who, text, t, replies=()):
    return {"id": cid, "author": {"displayName": who}, "content": text, "createdTime": t, "replies": list(replies)}


class NotifyTest(unittest.TestCase):
    def test_unread_flow(self):
        doc = FM.new_document("Prueba")
        FM.add_page(doc)
        s = SH.new_share(doc, "review", "Revisión")
        s["items"] = SH.review_items(doc)
        s["folder_id"] = "F"
        for k, it in enumerate(s["items"]):
            it["file_id"] = f"f{k}"
        dr = FakeDrive()
        dr.data["f0"] = [_c("a", "Ana", "Bonita", "2026-12-01T10:00:00Z")]
        self.assertEqual(NT.check(dr, doc), [], "lo que ya había al empezar se da por visto")
        dr.data["f1"] = [_c("b", "Ana", "Cambiar la foto", "2026-12-02T10:00:00Z")]
        dr.data["f0"][0]["replies"] = [{"id": "r1", "author": {"displayName": "Yo", "me": True},
                                        "content": "Gracias", "createdTime": "2026-12-02T11:00:00Z"}]
        found = NT.check(dr, doc)
        self.assertEqual([u["kind"] for u in found[0]["unread"]], ["new"], "mi respuesta no cuenta")
        self.assertIn("pág. 2", NT.message(doc, found))
        self.assertEqual(NT.unread_count(doc), 1)
        dr.data["f1"][0]["replies"] = [{"id": "r2", "author": {"displayName": "Ana"}, "content": "¡Ya!",
                                        "createdTime": "2026-12-03T10:00:00Z"}]
        SH.sync(dr, s)
        self.assertEqual(NT.unread_count(doc), 2)
        NT.mark_seen(s, "f1")
        self.assertEqual(NT.unread_count(doc), 0)

    def test_error_does_not_stop(self):
        doc = FM.new_document("Prueba")
        s = SH.new_share(doc, "review", "R")
        s["items"] = SH.review_items(doc)
        s["folder_id"] = "F"
        s["items"][0]["file_id"] = "f0"

        class Broken:
            def comments(self, fid):
                raise OSError("sin red")
        out = NT.check(Broken(), doc)
        self.assertIn("sin red", out[0]["error"])


if __name__ == "__main__":
    unittest.main()
