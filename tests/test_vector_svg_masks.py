"""SVG: máscaras, recortes a la de abajo y modos de fusión salen igual en otros programas y vuelven igual a VECTOR."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import QByteArray  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import vector_model as VM  # noqa: E402
import vector_raster as VRA  # noqa: E402
import vector_render as VR  # noqa: E402
import vector_svg as VS  # noqa: E402

app = QApplication.instance() or QApplication([])


def arr(img):
    img = img.convertToFormat(QImage.Format_RGBA8888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.width(), 4)[..., :3].astype(int)


def st(fill, stroke=None, w=0):
    return VM.style(fill=fill, stroke=stroke, stroke_w=w)


def paint(x, y, w, h, color=(120, 30, 20)):
    """Una pintura con un borrón suave en medio."""
    n = VRA.make(x, y, w, h)
    yy, xx = np.mgrid[0:h, 0:w]
    a = np.clip(1.6 - 2 * np.hypot((xx - w / 2) / w, (yy - h / 2) / h) * 1.6, 0, 1)
    VRA.from_rgba(n, np.dstack([np.full((h, w), c, np.uint8) for c in color] + [(a * 255).astype(np.uint8)]))
    return n


class MaskSvg(unittest.TestCase):
    def check(self, *nodes, other=True, lim=1.0):
        doc = VM.new_document(300, 200)
        VM.layers(doc)[0]["children"] += nodes
        want = arr(VR.render_image(doc, 0))
        svg = VS.to_svg(doc, background=True)
        img = QImage(300, 200, QImage.Format_ARGB32)
        img.fill(0xFFFFFFFF)
        if other:                                                            # como lo ve otro programa
            r = QSvgRenderer(QByteArray(svg.encode()))
            self.assertTrue(r.isValid())
            p = QPainter(img)
            r.render(p)
            p.end()
            self.assertLess(np.abs(arr(img) - want).mean(), lim)
        for untrusted in (False, True):
            got, _ = VS.parse_svg(svg, untrusted=untrusted)
            d2 = VM.new_document(300, 200)
            VM.layers(d2)[0]["children"] = [got]
            VM.normalize(d2)
            self.assertLess(np.abs(arr(VR.render_image(d2, 0)) - want).mean(), 0.4)
        return [n for n, _, _ in VM.walk(got)]

    def test_recorte_a_la_de_abajo(self):
        a, b, c = VM.ellipse(120, 100, 70, 60, st("#F4A259", "#222222", 6)), VM.rect(100, 20, 150, 90, 0, st("#2050C0")), paint(40, 60, 160, 120)
        b["clip"] = c["clip"] = True
        b["opacity"] = 0.7
        back = self.check(a, b, c, VM.rect(5, 5, 20, 20, 0, st("#00AA00")))
        self.assertEqual([bool(n.get("clip")) for n in back if n["type"] != "group"], [False, True, True, False])

    def test_mascara_de_forma(self):
        for invert in (False, True):
            n = VM.rect(40, 30, 200, 130, 0, st("#C81E1E", "#000000", 8))
            n["transform"] = [0.9, 0.2, -0.2, 0.9, 30, 0]
            n["mask"] = dict(VM.ellipse(130, 90, 80, 50, st("#123456")), invert=invert)
            back = self.check(n)
            self.assertEqual([x["mask"]["invert"] for x in back if x.get("mask")], [invert])

    def test_mascara_de_pintura(self):
        for invert, m in ((True, paint(60, 40, 120, 90)), (True, VRA.make(40, 30, 200, 130))):
            n = VM.rect(40, 30, 200, 130, 0, st("#C81E1E"))
            n["mask"] = dict(m, invert=invert) if m.get("bounds") is None else m
            n["mask"]["invert"] = invert
            back = self.check(n)
            mk = next(x["mask"] for x in back if x.get("mask"))
            self.assertEqual((mk["type"], mk["px"], mk["x"]), ("raster", m["px"], m["x"]))    # se puede seguir pintando en toda

    def test_fusion(self):
        for mode in ("multiply", "color_dodge", "luminosity"):
            n = VM.rect(80, 40, 160, 100, 0, st("#40A0D0"))
            n["blend"] = mode
            back = self.check(VM.ellipse(100, 100, 70, 60, st("#F4A259")), n, other=False)  # el visor de Qt no hace fusiones
            self.assertEqual([x.get("blend") for x in back if x["type"] == "rect"], [mode])

    def test_sin_nada_de_esto_el_svg_es_el_de_siempre(self):
        doc = VM.new_document(300, 200)
        VM.layers(doc)[0]["children"].append(VM.rect(80, 40, 160, 100, 0, st("#40A0D0")))
        svg = VS.to_svg(doc)
        self.assertFalse([k for k in ("<mask", "mix-blend", "data-pf-clip", "<defs") if k in svg])


if __name__ == "__main__":
    unittest.main()
