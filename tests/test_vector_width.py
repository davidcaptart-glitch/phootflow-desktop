"""VECTOR: trazo de ancho variable (vector_width, vector_width_ui)."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_render as VR  # noqa: E402
import vector_width as VW  # noqa: E402


def _pt(x, y):
    return {"p": [x, y], "i": [x, y], "o": [x, y]}


def _line_doc(profile="taper_end", cap="butt"):
    doc = VM.new_document(400, 200)
    ln = VM.path([{"nodes": [_pt(50, 100), _pt(350, 100)], "closed": False}],
                 VM.style(fill=None, stroke="#000000", stroke_w=40))
    ln["style"]["cap"] = cap
    ln["style"]["width"] = VW.PRESETS[profile][1]
    VM.layers(doc)[0]["children"].append(ln)
    return doc, ln


def _dark(img, x, y):
    return img.pixelColor(x, y).red() < 128


class ProfileTest(unittest.TestCase):
    def test_clean_and_value(self):
        self.assertIsNone(VW.clean([[0, 1], [1, 1]]))
        self.assertEqual(VW.clean([[0.5, 2], [0.2, -1]]), [[0.0, 0.0], [0.2, 0.0], [0.5, 1.0], [1.0, 1.0]])
        p = VW.PRESETS["taper"][1]
        self.assertAlmostEqual(VW.value(p, 0.0), 0.0)
        self.assertAlmostEqual(VW.value(p, 0.5), 1.0)
        self.assertAlmostEqual(VW.value(p, 0.25), 0.5)
        self.assertEqual(VW.preset_of(p), "taper")

    def test_outline_width_follows_profile(self):
        _doc, ln = _line_doc("taper_end")
        q = VW.outline(ln)
        self.assertTrue(q.contains(QPointF(60, 100 + 18)))     # al principio, casi 40 de grosor
        self.assertFalse(q.contains(QPointF(340, 100 + 10)))   # al final, casi nada
        self.assertTrue(q.contains(QPointF(200, 100 + 8)))

    def test_round_cap_and_closed(self):
        _doc, ln = _line_doc("pinch", cap="round")
        self.assertTrue(VW.outline(ln).contains(QPointF(40, 100)))   # punta redonda antes del inicio
        e = VM.ellipse(100, 100, 60, 40)
        e["style"] = {"fill": None, "stroke": "#000", "stroke_w": 20, "width": VW.PRESETS["pinch"][1]}
        q = VW.outline(e)
        self.assertFalse(q.contains(QPointF(100, 100)))           # el centro queda hueco
        self.assertTrue(q.contains(QPointF(160, 100)))            # en el inicio, grosor entero

    def test_render_ops_undo(self):
        doc, ln = _line_doc("taper_end")
        img = VR.render_image(doc, 0, 1.0)
        self.assertTrue(_dark(img, 60, 116))
        self.assertFalse(_dark(img, 340, 112))
        h = VH.History()
        tx = h.begin("u")
        self.assertEqual(VW.set_profile(tx, doc, [ln["id"]], "uniform"), 1)
        tx.commit()
        self.assertNotIn("width", ln["style"])
        img = VR.render_image(doc, 0, 1.0)
        self.assertTrue(_dark(img, 340, 112))
        h.undo()
        self.assertEqual(ln["style"]["width"], VW.PRESETS["taper_end"][1])

    def test_svg_and_expand(self):
        import vector_offset as VOF
        import vector_svg as VS
        doc, ln = _line_doc("taper")
        svg = VS.to_svg(doc)
        self.assertIn('data-pf-type="vwidth"', svg)
        self.assertIn(VW.OUTLINE_ATTR, svg)
        g, _ = VS.parse_svg(svg)
        got = [n for n, _, _ in VM.walk(g) if n.get("type") == "path"]
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["style"]["width"], VW.PRESETS["taper"][1])
        self.assertEqual(got[0]["style"]["stroke_w"], 40)
        h = VH.History()
        tx = h.begin("e")
        out = VOF.expand_stroke(tx, doc, [ln["id"]])
        tx.commit()
        n = VM.find(doc, out[0])[0]
        b = VR.node_qpath(n).boundingRect()
        self.assertLess(b.height(), 42)
        img = VR.render_image(doc, 0, 1.0)
        self.assertTrue(_dark(img, 200, 115))
        self.assertFalse(_dark(img, 345, 110))


class UiTest(unittest.TestCase):
    def test_actions_and_editor(self):
        import vector as V
        import vector_actions as VA
        import vector_width_ui as VWU
        from actions import bind as AB
        v = V.VectorView(tempfile.mkdtemp())
        VA.attach(v)
        c = v.canvas
        ln = VM.path([{"nodes": [_pt(0, 0), _pt(100, 0)], "closed": False}],
                     VM.style(fill=None, stroke="#000000", stroke_w=10))
        c.do("línea", lambda tx: tx.insert(VM.find(c.doc, c.active_layer)[0]["children"], 0, ln))
        ed = VWU.WidthProfileEditor(v)
        self.assertFalse(ed.isEnabled())
        c.set_selection([ln["id"]])
        self.assertTrue(ed.isEnabled())
        self.assertTrue(AB.run("vector.stroke.width_taper"))
        self.assertEqual(ln["style"]["width"], VW.PRESETS["taper"][1])
        self.assertEqual(ed.combo.currentData(), "taper")
        steps = len(v.history.undo_stack)
        ed._edited([[0, 0.5], [0.5, 1], [1, 0.5]], False)
        ed._edited([[0, 0.4], [0.5, 1], [1, 0.4]], True)
        self.assertEqual(ln["style"]["width"][0], [0.0, 0.4])
        self.assertEqual(len(v.history.undo_stack), steps + 1)   # un arrastre = un paso
        self.assertEqual(ed.combo.currentData(), "")
        self.assertTrue(AB.run("vector.stroke.width_uniform"))
        self.assertNotIn("width", ln["style"])


if __name__ == "__main__":
    unittest.main()
