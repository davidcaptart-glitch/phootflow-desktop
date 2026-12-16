"""parse_svg(untrusted=True): SVG de fuera (IA, internet, portapapeles) sin leer el disco, sin entidades en ningún
sitio y con límites. Sin `untrusted` todo sigue como antes."""
import base64
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import vector_model as VM  # noqa: E402
import vector_svg as VS  # noqa: E402

HEAD = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="100" height="100">'


def images(g):
    return [n for n, *_ in VM.walk(g) if n.get("type") == "image"]


class TestUntrusted(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.png = os.path.join(self.tmp.name, "secreto.png")
        cv2.imwrite(self.png, np.zeros((4, 4, 3), np.uint8))

    def tearDown(self):
        self.tmp.cleanup()

    def test_local_images_only_when_trusted(self):
        svg = HEAD + '<image href="secreto.png" width="10" height="10"/></svg>'
        g, rep = VS.parse_svg(svg, base_dir=self.tmp.name)
        self.assertEqual(len(images(g)), 1)                      # como siempre
        g, rep = VS.parse_svg(svg, base_dir=self.tmp.name, untrusted=True)
        self.assertEqual(images(g), [])
        self.assertIn("imagen externa (no se lee del disco)", rep.ignored)
        uri = "file:///" + self.png.replace("\\", "/")
        g, _ = VS.parse_svg(HEAD + f'<image xlink:href="{uri}" width="9" height="9"/></svg>', untrusted=True)
        self.assertEqual(images(g), [])

    def test_embedded_images_allowed(self):
        ok, buf = cv2.imencode(".png", np.zeros((4, 4, 3), np.uint8))
        href = "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode()
        g, _ = VS.parse_svg(HEAD + f'<image href="{href}" width="10" height="10"/></svg>', untrusted=True)
        self.assertEqual(len(images(g)), 1)

    def test_entities_anywhere(self):
        pad = "<!-- " + "x" * 6000 + " -->"
        svg = (pad + '<!DOCTYPE svg [<!ENTITY a "b">]>' + HEAD
               + '<rect width="10" height="10"/></svg>')
        with self.assertRaises(ValueError):
            VS.parse_svg(svg, untrusted=True)
        with self.assertRaises(ValueError):
            VS.parse_svg(pad + '<!DOCTYPE svg>' + HEAD + '<rect width="1" height="1"/></svg>', untrusted=True)

    def test_limits(self):
        deep = HEAD + "<g>" * 80 + '<rect width="1" height="1"/>' + "</g>" * 80 + "</svg>"
        VS.parse_svg(deep)                                       # sin untrusted, se abre como antes
        with self.assertRaises(ValueError):
            VS.parse_svg(deep, untrusted=True)
        old = VS.UNTRUSTED_MAX_ELEMENTS
        VS.UNTRUSTED_MAX_ELEMENTS = 10
        try:
            with self.assertRaises(ValueError):
                VS.parse_svg(HEAD + '<rect width="1" height="1"/>' * 20 + "</svg>", untrusted=True)
        finally:
            VS.UNTRUSTED_MAX_ELEMENTS = old

    def test_normal_drawing_unchanged(self):
        svg = HEAD + '<path d="M0 0l10 0 0 10z" fill="#FF0000"/><circle cx="5" cy="5" r="3"/></svg>'
        a, ra = VS.parse_svg(svg)
        b, rb = VS.parse_svg(svg, untrusted=True)
        self.assertEqual(ra.summary(), rb.summary())
        self.assertEqual(len(list(VM.walk(a))), len(list(VM.walk(b))))


if __name__ == "__main__":
    unittest.main()
