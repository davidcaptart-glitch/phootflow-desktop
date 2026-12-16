"""Gráficos de Iconify (graphics_online.svg_to_vector): los degradados lineales y radiales simples pasan a
`sp["grad"]` de Graphics en vez de rasterizar el icono. Se compara lo que pinta QtSvg con lo que pinta
graphics_engine.paint_element con el resultado."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import QByteArray, QRectF  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import graphics_engine as G  # noqa: E402
import graphics_online as GO  # noqa: E402

SIDE = 200


def _arr(img):
    img = img.convertToFormat(QImage.Format_RGB888)
    a = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(img.height(), img.bytesPerLine())
    return a[:, :img.width() * 3].reshape(img.height(), img.width(), 3).astype(np.int16)


def qt_svg(svg):
    img = QImage(SIDE, SIDE, QImage.Format_ARGB32)
    img.fill(0xFFFFFFFF)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, SIDE, SIDE))
    p.end()
    return _arr(img)


def graphics(vec):
    el = G.vector_el(vec, 0, 0, SIDE, SIDE)
    img = QImage(SIDE, SIDE, QImage.Format_ARGB32)
    img.fill(0xFFFFFFFF)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    G.paint_element(p, el, G.ImageCache())
    p.end()
    return _arr(img)


HEAD = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 24 24">'


class IconGradients(unittest.TestCase):
    def same(self, svg, tol=3.0):
        vec = GO.svg_to_vector(svg)
        diff = np.abs(qt_svg(svg) - graphics(vec))
        self.assertLess(diff.mean(), tol, f"diferencia media {diff.mean():.2f}")
        self.assertLess((diff.max(axis=2) > 60).mean(), 0.01)
        return vec

    def test_linear_bbox_units_with_transforms(self):
        svg = (HEAD + '<defs><linearGradient id="a" x1="0" y1="0" x2="1" y2="1">'
               '<stop offset="0" stop-color="#ff0066"/><stop offset=".5" stop-color="#ffd400"/>'
               '<stop offset="100%" style="stop-color:#00b3a4"/></linearGradient></defs>'
               '<g transform="translate(2 3) scale(1.2 0.8)"><rect x="1" y="2" width="14" height="20" '
               'fill="url(#a)"/></g></svg>')
        vec = self.same(svg)
        (sp,) = vec["paths"]
        self.assertEqual(sp["grad"]["type"], "linear")
        self.assertEqual(len(sp["grad"]["stops"]), 3)
        self.assertTrue(sp["fill"].startswith("#"))                    # el color medio, de respaldo

    def test_linear_user_space_rotated_and_href(self):
        svg = (HEAD + '<defs><linearGradient id="base"><stop offset="0" stop-color="#1e6fd9"/>'
               '<stop offset="1" stop-color="#05070f"/></linearGradient>'
               '<linearGradient id="b" xlink:href="#base" gradientUnits="userSpaceOnUse" x1="4" y1="4" x2="20" '
               'y2="12" gradientTransform="rotate(20 12 12)"/></defs>'
               '<circle cx="12" cy="12" r="10" fill="url(#b)"/></svg>')
        self.same(svg)

    def test_radial_and_opacity(self):
        svg = (HEAD + '<defs><radialGradient id="r" cx="0.5" cy="0.5" r="0.5" fx="0.35" fy="0.35">'
               '<stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#5b2a86" stop-opacity=".8"/>'
               '</radialGradient></defs><rect x="2" y="2" width="20" height="20" fill="url(#r)" '
               'fill-opacity="0.9"/></svg>')
        vec = self.same(svg)
        self.assertEqual(vec["paths"][0]["grad"]["type"], "radial")

    def test_still_rasterized(self):
        cases = {
            "radial deformado": HEAD + '<defs><radialGradient id="r"><stop offset="0" stop-color="#fff"/>'
                                '<stop offset="1" stop-color="#000"/></radialGradient></defs>'
                                '<rect x="0" y="6" width="24" height="12" fill="url(#r)"/></svg>',
            "repetido": HEAD + '<defs><linearGradient id="a" spreadMethod="repeat"><stop offset="0" '
                        'stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient></defs>'
                        '<rect width="24" height="24" fill="url(#a)"/></svg>',
            "en el trazo": HEAD + '<defs><linearGradient id="a"><stop offset="0" stop-color="#fff"/>'
                           '<stop offset="1" stop-color="#000"/></linearGradient></defs>'
                           '<path d="M2 2L22 22" stroke="url(#a)" stroke-width="2" fill="none"/></svg>',
            "máscara en el estilo": HEAD + '<rect width="24" height="24" style="mask:url(#m)"/></svg>',
            "sin definir": HEAD + '<rect width="24" height="24" fill="url(#nada)"/></svg>',
        }
        for name, svg in cases.items():
            with self.subTest(name), self.assertRaises(GO.Unsupported):
                GO.svg_to_vector(svg)

    def test_flat_icons_unchanged(self):
        svg = HEAD + '<path d="M2 2h20v20H2z" fill="#E63946" style="opacity:.5"/></svg>'
        vec = self.same(svg)
        self.assertNotIn("grad", vec["paths"][0])


if __name__ == "__main__":
    unittest.main()
