"""G3 · importar SVG en Graphics sobre `vector_svg.parse_svg(untrusted=True)`.

`graphics_online.svg_to_vector` da lo mismo que el importador de antes (copia fija en `tests/data/svg_graphics_old.py`)
con todo SVG que aquel aceptaba: mismo viewbox, mismo número de trazados, mismos colores y SSIM ≥ 0,99 al pintarlo.
Lo que antes se rasterizaba por no poder hacerse bien (máscaras, recortes, filtros, texto, imágenes, patrones,
degradados en el trazo, <switch>) sigue lanzando `Unsupported`; <use>/<symbol> y las clases CSS ahora entran como
vector y se ven como el SVG. Un SVG con entidades nunca se abre como vector."""
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "data"))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import graphics_engine as G  # noqa: E402
import graphics_online as O  # noqa: E402
import svg_graphics_old as OLD  # noqa: E402
from ai_core.vectorize.render import ssim  # noqa: E402

app = QApplication.instance() or QApplication([])

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'


def S(body, vb="0 0 24 24", extra=""):
    return f'<svg {NS} viewBox="{vb}" {extra}>{body}</svg>'


# SVG que el importador de antes ya convertía: tienen que dar lo mismo
SAME = {
    "corazon": S('<g fill="currentColor"><path d="M12 21.35l-1.45-1.32C5.4 15.36 2 12.27 2 8.5C2 5.41 4.42 3 7.5 3c1.74 '
                 '0 3.41.81 4.5 2.08z"/><path fill-rule="evenodd" d="M14 3h6v6h-6zM16 5h2v2h-2z"/><path d="M3 20a2 2 0 '
                 '104 0 2 2 0 10-4 0zm6-2q2-3 4 0t4 0s2 2 3 0"/></g><rect x="15" y="12" width="6" height="5" rx="1.5" '
                 'fill="#F50D8A" transform="rotate(10 18 14)"/><circle cx="18" cy="20" r="2" fill="none" '
                 'stroke="currentColor" stroke-width="1.2"/><polygon points="9,10 11,14 7,14" fill="rgb(46,134,171)" '
                 'opacity="0.8"/>'),
    "formas": S('<rect x="1" y="1" width="10" height="8"/><ellipse cx="17" cy="6" rx="5" ry="3" fill="red"/>'
                '<line x1="2" y1="14" x2="22" y2="20" stroke="#2E86AB" stroke-width="2"/>'
                '<polyline points="2,22 6,16 10,22 14,16" fill="none" stroke="black" stroke-width="1.5"/>'),
    "grupos": S('<g transform="translate(2 2) scale(0.9)" opacity="0.6"><g transform="rotate(20 10 10)" '
                'fill="#C9A86A"><rect width="12" height="6"/><circle cx="14" cy="14" r="5" opacity="0.5"/></g></g>'),
    "opacidades": S('<path d="M2 2h20v20H2z" fill="#E63946" fill-opacity=".4"/><path d="M6 6h12v12H6z" fill="none" '
                    'stroke="#1F2A44" stroke-opacity=".7" stroke-width="3"/>'),
    "arcos": S('<path d="M2 12 A10 6 30 1 1 22 12 L22 22 Z" fill="#8A9A86"/>'
               '<path d="M4 4a4 4 0 1 0 8 0a4 4 0 1 0-8 0" fill="none" stroke="#000" stroke-width="1"/>'),
    "viewbox_desplazado": S('<rect x="10" y="10" width="20" height="10" fill="#2E86AB"/>', vb="10 5 30 30"),
    "sin_viewbox": f'<svg {NS} width="40" height="20"><circle cx="20" cy="10" r="8" fill="#F2C14E"/></svg>',
    "ocultos": S('<rect width="24" height="24" fill="#05070F"/><circle cx="12" cy="12" r="6" fill="#fff" '
                 'style="display:none"/><g visibility="hidden"><rect width="5" height="5" fill="red"/></g>'),
    "estilos_en_linea": S('<path d="M3 3h18v18H3z" style="fill:#D94F3D;stroke:#05070F;stroke-width:2"/>'),
    "colores_con_nombre": S('<rect width="12" height="12" fill="navy"/><rect x="12" width="12" height="12" '
                            'fill="#abc"/>'),
    "trazo_escalado": S('<g transform="scale(2)"><path d="M1 1L10 10" stroke="#000" stroke-width="0.5"/></g>'),
    "lineal": S('<defs><linearGradient id="a" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1e6fd9"/>'
                '<stop offset="1" stop-color="#F50D8A"/></linearGradient></defs><rect x="2" y="2" width="20" '
                'height="20" fill="url(#a)"/>'),
    "lineal_usuario": S('<defs><linearGradient id="a" gradientUnits="userSpaceOnUse" x1="2" y1="12" x2="22" y2="12">'
                        '<stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#000" stop-opacity=".5"/>'
                        '</linearGradient></defs><circle cx="12" cy="12" r="10" fill="url(#a)"/>'),
    "radial": S('<defs><radialGradient id="r" cx="0.5" cy="0.5" r="0.5" fx="0.35" fy="0.35"><stop offset="0" '
                'stop-color="#fff"/><stop offset="1" stop-color="#2E86AB"/></radialGradient></defs>'
                '<circle cx="12" cy="12" r="10" fill="url(#r)"/>'),
    "href": S('<defs><linearGradient id="base"><stop offset="0" stop-color="#1e6fd9"/><stop offset="1" '
              'stop-color="#8A9A86"/></linearGradient><linearGradient id="b" xlink:href="#base" x1="0" y1="1" x2="0" '
              'y2="0"/></defs><path d="M2 2h20v20H2z" fill="url(#b)" fill-opacity=".8"/>'),
}

# Antes se rasterizaban y ahora entran como vector
NEW = {
    "use": S('<defs><path id="p" d="M2 2h8v8H2z" fill="#F50D8A"/></defs><use href="#p"/>'
             '<use xlink:href="#p" x="10" y="10"/>'),
    "symbol": S('<defs><symbol id="s" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4" fill="#2E86AB"/></symbol>'
                '</defs><use href="#s" width="10" height="10"/>'),
    "css": S('<style>.a{fill:#D94F3D}.b{fill:none;stroke:#05070F;stroke-width:2}</style><rect class="a" x="2" y="2" '
             'width="10" height="10"/><circle class="b" cx="16" cy="16" r="5"/>'),
}

# Siguen sin poderse hacer bien como vector de Graphics: se rasterizan
RASTER = {
    "mascara": S('<defs><mask id="m"><rect width="12" height="24" fill="#fff"/></mask></defs>'
                 '<rect width="24" height="24" mask="url(#m)"/>'),
    "recorte": S('<defs><clipPath id="c"><circle cx="12" cy="12" r="6"/></clipPath></defs>'
                 '<rect width="24" height="24" clip-path="url(#c)"/>'),
    "recorte_css": S('<defs><clipPath id="c"><circle cx="12" cy="12" r="6"/></clipPath></defs>'
                     '<style>.k{clip-path:url(#c)}</style><rect class="k" width="24" height="24"/>'),
    "filtro": S('<defs><filter id="f"><feGaussianBlur stdDeviation="2"/></filter></defs>'
                '<rect width="24" height="24" style="filter:url(#f)"/>'),
    "texto": S('<text x="2" y="20" font-size="12">Hola</text>'),
    "imagen": S('<image href="data:image/png;base64,iVBORw0KGgo=" width="10" height="10"/>'),
    "patron": S('<defs><pattern id="p" width="4" height="4"><rect width="2" height="2"/></pattern></defs>'
                '<rect width="24" height="24" fill="url(#p)"/>'),
    "degradado_trazo": S('<defs><linearGradient id="a"><stop offset="0" stop-color="#fff"/><stop offset="1" '
                         'stop-color="#000"/></linearGradient></defs><rect x="2" y="2" width="20" height="20" '
                         'fill="none" stroke="url(#a)" stroke-width="2"/>'),
    "degradado_vacio": S('<defs><linearGradient id="g"/></defs><rect width="10" height="10" fill="url(#g)"/>'),
    "switch": S('<switch><rect width="24" height="24" fill="red"/><rect width="24" height="24" fill="blue"/></switch>'),
    "vacio": S(''),
    "roto": '<svg viewBox="0 0 10 10"><rect',
    "entidades": ('<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaaaaaaaa">]>'
                  f'<svg {NS} viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'),
}


def render_vec(vec, side=256):
    img = QImage(side, side, QImage.Format_RGB32)
    img.fill(0xFFFFFFFF)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    vw, vh = vec["viewbox"]
    k = side * 0.9 / max(vw, vh)
    el = G.vector_el(vec, side * 0.05, side * 0.05, vw * k, vh * k)
    p.setTransform(G.element_transform(el))
    G.paint_element(p, el, G.ImageCache())
    p.end()
    img = img.convertToFormat(QImage.Format_RGB888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :side * 3] \
        .reshape(side, side, 3).copy()


def render_svg(svg, side=256):
    """El SVG tal cual con QtSvg, en el mismo sitio que `render_vec`."""
    from PySide6.QtCore import QByteArray, QRectF
    from PySide6.QtSvg import QSvgRenderer
    img = QImage(side, side, QImage.Format_RGB32)
    img.fill(0xFFFFFFFF)
    r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    vb = r.viewBoxF()
    k = side * 0.9 / max(vb.width(), vb.height())
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(side * 0.05, side * 0.05, vb.width() * k, vb.height() * k))
    p.end()
    img = img.convertToFormat(QImage.Format_RGB888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :side * 3] \
        .reshape(side, side, 3).copy()


def compare(test, svg, color="#05070F"):
    old = OLD.svg_to_vector(svg, color)
    new = O.svg_to_vector(svg, color)
    test.assertEqual(new["viewbox"], old["viewbox"])
    test.assertEqual(len(new["paths"]), len(old["paths"]))
    test.assertEqual([p["fill"] for p in new["paths"]], [p["fill"] for p in old["paths"]])
    test.assertEqual([p.get("rule") for p in new["paths"]], [p.get("rule") for p in old["paths"]])
    test.assertEqual([("grad" in p, p.get("stroke")) for p in new["paths"]],
                     [("grad" in p, p.get("stroke")) for p in old["paths"]])
    for a, b in zip(new["paths"], old["paths"]):
        test.assertAlmostEqual(a.get("stroke_w", 0.0), b.get("stroke_w", 0.0), places=3)
    test.assertGreaterEqual(ssim(render_vec(old), render_vec(new)), 0.99)


class SameAsBefore(unittest.TestCase):
    def test_same_result(self):
        for name, svg in SAME.items():
            for color in ("#05070F", "#FFFFFF"):
                with self.subTest(name=name, color=color):
                    compare(self, svg, color)


class NowVector(unittest.TestCase):
    def test_use_symbol_css(self):
        for name, svg in NEW.items():
            with self.subTest(name=name):
                with self.assertRaises(OLD.Unsupported):
                    OLD.svg_to_vector(svg, "#05070F")
                vec = O.svg_to_vector(svg, "#05070F")
                self.assertTrue(vec["paths"])
                self.assertGreaterEqual(ssim(render_svg(svg), render_vec(vec)), 0.97)


class StillRaster(unittest.TestCase):
    def test_unsupported(self):
        for name, svg in RASTER.items():
            with self.subTest(name=name):
                with self.assertRaises(O.Unsupported):
                    O.svg_to_vector(svg, "#05070F")


class LocalIconCache(unittest.TestCase):
    """Con los iconos de Iconify ya descargados en este equipo (si los hay; nunca van al repositorio)."""

    def test_cached_icons(self):
        root = os.path.join(os.environ.get("APPDATA", ""), "PhootFlow", "online", "iconos")
        files = []
        for dp, _dn, fs in os.walk(root):
            files += [os.path.join(dp, f) for f in fs if f.endswith(".svg")]
        if not files:
            self.skipTest("sin iconos descargados")
        for f in sorted(files)[:600]:
            with open(f, encoding="utf-8", errors="replace") as fh:
                svg = fh.read()
            try:
                OLD.svg_to_vector(svg, "#05070F")
            except Exception:  # noqa: BLE001  (antes se rasterizaba: no hay con qué comparar)
                continue
            with self.subTest(icon=os.path.basename(f)):
                compare(self, svg)


if __name__ == "__main__":
    unittest.main()
