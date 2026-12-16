"""VECTOR: efectos de apariencia (vector_effects, vector_effects_ui)."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_effects as VFX  # noqa: E402
import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_render as VR  # noqa: E402


def _doc():
    doc = VM.new_document(400, 300)
    r = VM.rect(100, 80, 150, 100)
    r["style"] = {"fill": "#3366FF", "stroke": None}
    VM.layers(doc)[0]["children"].append(r)
    return doc, r


def _px(img, x, y, s=1.0):
    c = img.pixelColor(round(x * s), round(y * s))
    return c.red(), c.green(), c.blue(), c.alpha()


class DataTest(unittest.TestCase):
    def test_clean_and_limits(self):
        e = VFX.clean({"type": "shadow", "blur": -5, "opacity": 7, "color": "rojo", "extra": 1})
        self.assertEqual((e["blur"], e["opacity"], e["color"], e["extra"]), (0.0, 1.0, "#000000", 1))
        self.assertIsNone(VFX.clean({"type": "nada"}))
        self.assertEqual(VFX.effects({"fx": [{"type": "nada"}, {"type": "blur"}]})[0]["type"], "blur")

    def test_ops_and_undo(self):
        doc, r = _doc()
        h = VH.History()
        tx = h.begin("a")
        VFX.add(tx, doc, [r["id"]], "shadow", dx=4)
        tx.commit()
        fx0 = r["fx"]
        tx = h.begin("b")
        VFX.update(tx, doc, [r["id"]], 0, blur=20)
        VFX.add(tx, doc, [r["id"]], "glow")
        VFX.move(tx, doc, [r["id"]], 1, 0)
        tx.commit()
        self.assertEqual([e["type"] for e in r["fx"]], ["glow", "shadow"])
        self.assertEqual(r["fx"][1]["blur"], 20)
        self.assertEqual(fx0[0]["blur"], 8.0)   # la lista anterior no cambió en su sitio
        h.undo()
        self.assertEqual(r["fx"], fx0)
        tx = h.begin("c")
        VFX.remove(tx, doc, [r["id"]])
        tx.commit()
        self.assertNotIn("fx", r)
        h.undo()
        self.assertEqual(r["fx"], fx0)


class PaintTest(unittest.TestCase):
    def test_shadow_and_off(self):
        doc, r = _doc()
        plain = VR.render_image(doc, 0, 1.0)
        r["fx"] = [VFX.new("shadow", dx=20, dy=20, blur=4, opacity=1.0)]
        img = VR.render_image(doc, 0, 1.0)
        self.assertEqual(_px(img, 170, 130), _px(plain, 170, 130))       # el dibujo, igual
        self.assertLess(_px(img, 262, 192)[0], 80)                      # la sombra, abajo a la derecha
        self.assertEqual(_px(img, 90, 70), (255, 255, 255, 255))         # arriba a la izquierda, nada
        r["fx"][0]["on"] = False
        off = VR.render_image(doc, 0, 1.0)
        self.assertEqual(_px(off, 262, 192), (255, 255, 255, 255))

    def test_shadow_follows_page_axes_and_zoom(self):
        doc, r = _doc()
        r["fx"] = [VFX.new("shadow", dx=20, dy=0, blur=0, opacity=1.0)]
        r["transform"] = [0, 1, -1, 0, 175 + 130, 130 - 175]   # girado 90° sobre su centro
        img = VR.render_image(doc, 0, 2.0)
        cx, cy = 175, 130
        self.assertLess(_px(img, cx + 60, cy, 2.0)[0], 60)   # girado mide 100 de ancho: sombra a la derecha (eje de la página)
        self.assertEqual(_px(img, cx, cy + 75 + 10, 2.0), (255, 255, 255, 255))

    def test_inner_and_blur(self):
        doc, r = _doc()
        r["fx"] = [VFX.new("inner_shadow", dx=10, dy=10, blur=2, opacity=1.0)]
        img = VR.render_image(doc, 0, 1.0)
        self.assertLess(sum(_px(img, 104, 84)[:3]), sum(_px(img, 200, 150)[:3]))   # oscuro junto al borde
        self.assertEqual(_px(img, 95, 75), (255, 255, 255, 255))                   # no sale fuera
        r["fx"] = [VFX.new("blur", blur=20)]
        img = VR.render_image(doc, 0, 1.0)
        self.assertLess(_px(img, 95, 130)[0], 255)    # el desenfoque sale del borde

    def test_group_and_pdf(self):
        import vector_pdf as VP
        doc, r = _doc()
        g = VM.group([VM.find(doc, r["id"])[0]])
        VM.layers(doc)[0]["children"] = [g]
        g["fx"] = [VFX.new("glow", blur=10, color="#FF0000", opacity=1.0)]
        img = VR.render_image(doc, 0, 1.0)
        rr, gg, bb, _ = _px(img, 96, 130)
        self.assertGreater(rr, gg + 40)
        self.assertTrue(VP.has_raster(doc))
        path = os.path.join(tempfile.mkdtemp(), "fx.pdf")
        VP.export_pdf(doc, path, res=96)
        self.assertGreater(os.path.getsize(path), 500)


class SvgTest(unittest.TestCase):
    def test_round_trip_and_filter(self):
        import vector_svg as VS
        doc, r = _doc()
        r["fx"] = [VFX.new("shadow"), VFX.new("inner_glow", on=False)]
        svg = VS.to_svg(doc)
        self.assertIn("<filter", svg)
        self.assertIn("feGaussianBlur", svg)
        self.assertIn('filter="url(#', svg)
        g, _rep = VS.parse_svg(svg)
        got = [n for n, _, _ in VM.walk(g) if n.get("fx")]
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["fx"], VFX.effects(r))
        g, _rep = VS.parse_svg(svg, untrusted=True)
        self.assertTrue(any(n.get("fx") for n, _, _ in VM.walk(g)))


class UiTest(unittest.TestCase):
    def test_actions_and_panel(self):
        import vector as V
        import vector_actions as VA
        import vector_effects_ui as VFU
        from actions import bind as AB
        v = V.VectorView(tempfile.mkdtemp())
        VA.attach(v)
        c = v.canvas
        r = VM.rect(0, 0, 50, 50)
        c.do("forma", lambda tx: tx.insert(VM.find(c.doc, c.active_layer)[0]["children"], 0, r))
        p = VFU.EffectsPanel(v)
        c.set_selection([r["id"]])
        self.assertTrue(AB.run("vector.fx.shadow"))
        self.assertEqual(r["fx"][0]["type"], "shadow")
        p.refresh()
        self.assertEqual(p.list.count(), 1)
        steps = len(v.history.undo_stack)
        p.spins["blur"].setValue(12)
        p.spins["blur"].setValue(14)
        self.assertEqual(r["fx"][0]["blur"], 14)
        self.assertEqual(len(v.history.undo_stack), steps + 1)   # el regulador = un paso
        self.assertTrue(AB.run("vector.fx.clear"))
        self.assertNotIn("fx", r)
        v.history.undo()
        self.assertEqual(r["fx"][0]["blur"], 14)


if __name__ == "__main__":
    unittest.main()
