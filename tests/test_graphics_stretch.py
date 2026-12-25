"""«Anchura de letra» (`el["stretch"]`, %) = veces la letra sin estirar, con cualquier fuente.

Qt cuenta `QFont.setStretch` desde la anchura «normal» de la familia: con una fuente que Windows tiene por condensada
(Impact), 100 salía un 33 % más ancha y de 1,00 a 1,01 había un salto. Se mide con la fuente real."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402

APP = tests._qt_env.app()

import graphics_engine as G  # noqa: E402


def _installed(family: str) -> bool:
    from PySide6.QtGui import QFont, QFontInfo
    return QFontInfo(QFont(family)).family().lower() == family.lower()


class StretchTest(unittest.TestCase):
    def widths(self, family: str, text: str = "HEMOA"):
        from PySide6.QtGui import QFontMetricsF
        base = dict(G.base_el("text", 0, 0, 4000, 400), text=text, font=family, size=200)
        base["h"] = G.text_height(base)
        out = {}
        for st in (100, 101, 120, 136):
            e = dict(base, stretch=st)
            out[st] = (G.text_outline(e).boundingRect().width(),                  # contornos (PDF, SVG)
                       QFontMetricsF(G.text_font(e)).horizontalAdvance(text))    # lo que maqueta y pinta
        return out

    def check(self, family: str):
        w = self.widths(family)
        for i in (0, 1):
            self.assertAlmostEqual(w[101][i] / w[100][i], 1.01, delta=0.006, msg=family)   # sin salto
            self.assertAlmostEqual(w[120][i] / w[100][i], 1.20, delta=0.01, msg=family)
            self.assertAlmostEqual(w[136][i] / w[100][i], 1.36, delta=0.01, msg=family)

    def test_condensed_font(self):
        fam = next((f for f in ("Impact", "Haettenschweiler") if _installed(f)), None)
        if fam is None:
            self.skipTest("sin una fuente condensada de Windows")
        self.assertLess(G._stretch_base(fam, False, False), 0.95)      # Windows la tiene por condensada
        self.check(fam)

    def test_normal_font(self):
        fam = next((f for f in ("Arial", "Segoe UI") if _installed(f)), None)
        if fam is None:
            self.skipTest("sin Arial ni Segoe UI")
        self.assertEqual(G._stretch_base(fam, False, False), 1.0)
        self.check(fam)


if __name__ == "__main__":
    unittest.main()
