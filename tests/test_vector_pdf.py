"""VECTOR: exportar a PDF (vector_pdf)."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_model as VM  # noqa: E402
import vector_pdf as VP  # noqa: E402


def _doc():
    d = VM.new_document(VP.mm_to_px(85), VP.mm_to_px(55), "Tarjeta")
    d["artboards"][0]["bg"] = "#1E2A44"
    d["artboards"].append(VM.artboard(500, 0, VP.mm_to_px(100), VP.mm_to_px(50), "Reverso", "#FFFFFF"))
    VM.layers(d)[0]["children"].append(VM.rect(-20, -20, 140, 120, st=VM.style(fill="#F5B70D")))
    return d


class PdfTest(unittest.TestCase):
    def test_pages_trim_and_bleed(self):
        path = os.path.join(tempfile.mkdtemp(), "t.pdf")
        rep = VP.export_pdf(_doc(), path, bleed_mm=3, marks=True)
        self.assertTrue(rep["ok"], rep["errors"])
        self.assertEqual(rep["pages"], 2)
        self.assertEqual(rep["pages_mm"], [(85.0, 55.0), (100.0, 50.0)])
        for (x0, y0, x1, y1), (bx0, by0, bx1, by1), (w, h) in zip(rep["trim_pt"], rep["bleed_pt"], rep["pages_mm"]):
            self.assertAlmostEqual(x1 - x0, w * VP.PT_PER_MM, places=2)
            self.assertAlmostEqual(y1 - y0, h * VP.PT_PER_MM, places=2)
            self.assertAlmostEqual(bx1 - bx0, (w + 6) * VP.PT_PER_MM, places=2)
            self.assertAlmostEqual(by1 - by0, (h + 6) * VP.PT_PER_MM, places=2)
        self.assertFalse(os.path.exists(path + ".part"))

    def test_preview_bleed_has_background(self):
        img = VP.preview(_doc(), 0, bleed_mm=3, marks=False, px_per_mm=4)
        self.assertEqual(img.pixelColor(2, img.height() - 2).name(), "#1e2a44")   # sangrado con el fondo
        self.assertEqual(img.pixelColor(2, 2).name(), "#f5b70d")                  # lo que sale de la mesa

    def test_one_board_and_empty(self):
        path = os.path.join(tempfile.mkdtemp(), "t.pdf")
        self.assertEqual(VP.export_pdf(_doc(), path, boards=[1])["pages"], 1)
        d = VM.new_document()
        d["artboards"] = []
        with self.assertRaises(ValueError):
            VP.export_pdf(d, path)


class UiTest(unittest.TestCase):
    def test_dialog_options_and_preview(self):
        import vector
        import vector_pdf_ui as VPU
        v = vector.VectorView(tempfile.mkdtemp())
        try:
            d = _doc()
            v.doc["artboards"] = d["artboards"]
            VM.layers(v.doc)[0]["children"] = VM.layers(d)[0]["children"]
            v.canvas.ab_sel = 1
            dlg = VPU.PdfDialog(v)
            self.assertIsNotNone(dlg.preview.pixmap())
            self.assertIn("2 páginas", dlg.note.text())
            dlg.what.setCurrentIndex(dlg.what.findData("current"))
            dlg.bleed.setValue(3)
            self.assertEqual(dlg.options()["boards"], [1])
            self.assertIn("1 página", dlg.note.text())
            dlg.reject()
        finally:
            v.close()


if __name__ == "__main__":
    unittest.main()
