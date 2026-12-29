"""GRAPHICS · la letra que falta: se pinta con una de las nuestras del mismo tipo, se dice, y el diseño no la pierde."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import _qt_env  # noqa: E402,F401
from PySide6.QtGui import QFontInfo  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import graphics_engine as G  # noqa: E402
import graphics_fonts as GF  # noqa: E402

GONE = "Letra Inventada"


class MissingFontTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_kind_by_name(self):
        for name, k in (("Raleway", "Sans"), ("Playfair Display", "Serif"), ("Dancing Script", "Manuscrita"), ("Space Mono", "Mono"),
                        ("Barlow Condensed", "Estrecha"), ("Lobster", "Display"), (GONE + " Script", "Manuscrita"), (GONE + " Serif", "Serif"),
                        (GONE + " Sans Serif", "Sans"), (GONE, "Sans")):
            self.assertEqual(GF.kind(name), k, name)

    def test_every_stand_in_is_ours_and_paints(self):
        for k, name in GF.STAND_IN.items():
            self.assertIn(name, GF.FILES, k)
        for name in (GONE, GONE + " Serif", GONE + " Script", GONE + " Mono", GONE + " Narrow"):
            f = G.text_font({"font": name, "size": 40})
            self.assertEqual(f.family(), GF.STAND_IN[GF.kind(name)])
            self.assertTrue(f.family().startswith(QFontInfo(f).family()), name)       # Windows da «Archivo» por «Archivo Black»

    def test_the_ones_here_are_not_touched(self):
        for name in ("Segoe UI", "Georgia", "Archivo Black", "Jost"):
            self.assertEqual(GF.usable(name), name)
        self.assertEqual(GF.usable(None), GF.usable("Segoe UI"))

    def test_the_design_keeps_its_font_and_says_it(self):
        d = G.ensure_pages(G.new_design(400, 300))
        d["elements"] += [G.text_el(d, "Hola", font=GONE), G.text_el(d, "Tú", font="Georgia")]
        before = copy.deepcopy(d)
        self.assertFalse(G.render_image(d, G.ImageCache()).isNull())
        self.assertEqual(GF.missing(d), [GONE])
        self.assertEqual(d, before)
        self.assertIn(GONE, GF.summary([GONE]))
        self.assertIn("2 letras", GF.summary([GONE, GONE + " Mono"]))
        self.assertEqual(GF.summary([]), "")

    def test_what_has_to_be_read_shows_over_the_canvas(self):
        import tempfile
        from PySide6.QtTest import QTest
        import graphics
        with tempfile.TemporaryDirectory() as tmp:
            v = graphics.GraphicsView(tmp)
            v.resize(1200, 700)
            v.show()
            d = G.ensure_pages(G.new_design(400, 300))
            d["elements"].append(G.text_el(d, "Hola", font=GONE))
            v.load_design(d)
            v.open_editor()
            QTest.qWait(400)
            pill = v.saved_lbl.pill
            self.assertTrue(pill.isVisible())
            self.assertIn(GONE, pill.text())
            self.assertTrue(v.rect().contains(pill.geometry()))
            v.saved_lbl.setText("Guardado")                      # lo de siempre no tapa ni quita lo que se está leyendo
            QTest.qWait(300)
            self.assertIn(GONE, pill.text())
            # el botón derecho sobre un elemento lo elige y da lo de cada día; lo que ahora no vale, apagado
            v.rebuild(select=[])
            m = v.element_menu(v.d["elements"][0])
            acts = {a.data(): a for a in m.actions() if a.data()}
            self.assertEqual([e["id"] for e in v.selected()], [v.d["elements"][0]["id"]])
            self.assertFalse(acts["graphics.object.group"].isEnabled())
            n = len(v.d["elements"])
            acts["graphics.edit.duplicate"].trigger()
            self.assertEqual(len(v.d["elements"]), n + 1)
            v.undo()
            self.assertEqual(len(v.d["elements"]), n)
            v.close()
            v.deleteLater()
            QTest.qWait(50)


if __name__ == "__main__":
    unittest.main()
