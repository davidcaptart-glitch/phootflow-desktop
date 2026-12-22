"""VECTOR: pegar SVG del portapapeles con parse_svg(untrusted=True)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (plataforma, fuentes y el portapapeles vacío al salir)

from PySide6.QtCore import QMimeData  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_model as VM  # noqa: E402


class PasteSvgTest(unittest.TestCase):
    def _paste(self, svg: str):
        import vector as V
        v = V.VectorView(tempfile.mkdtemp())
        md = QMimeData()
        md.setText(svg)
        QApplication.clipboard().setMimeData(md)
        before = sum(1 for _ in VM.walk(v.canvas.doc["root"]))
        v.canvas.paste()
        return v, sum(1 for _ in VM.walk(v.canvas.doc["root"])) - before

    def test_paste_shapes(self):
        v, added = self._paste('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
                               '<rect x="10" y="10" width="40" height="40" fill="#f00"/></svg>')
        self.assertGreaterEqual(added, 2)

    def test_external_image_not_read(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            path = f.name
        v, added = self._paste('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                               f'width="100" height="100"><image href="{path}" width="50" height="50"/>'
                               '<rect width="5" height="5"/></svg>')
        imgs = [n for n, _, _ in VM.walk(v.canvas.doc["root"]) if n.get("type") == "image"]
        self.assertEqual(imgs, [])

    def test_doctype_refused(self):
        v, added = self._paste('<?xml version="1.0"?>\n<!DOCTYPE svg [<!ENTITY a "x">]>'
                               '<svg xmlns="http://www.w3.org/2000/svg"><rect width="5" height="5"/></svg>')
        self.assertEqual(added, 0)


if __name__ == "__main__":
    unittest.main()
