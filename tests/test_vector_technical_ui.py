"""Capa técnica en la ventana de VECTOR (D-216, pieza 2): grupo «Técnico», distintivo en Capas, reglas en mm,
etiqueta del lienzo y tinta azul solo en pantalla. En una capa normal no cambia nada."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import theme as T  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_render as VR  # noqa: E402
import vector_technical as VTE  # noqa: E402
import vector_technical_ui as VTEU  # noqa: E402
from sketch2d import model as SM  # noqa: E402
from sketch2d import vector_bridge as VB  # noqa: E402


def paint(doc, screen, w=200, h=200):
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor("#FFFFFF"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    VR.paint_document(p, doc, screen=screen)
    p.end()
    return img


def blueish(c: QColor) -> bool:
    return c.blue() > 150 and c.red() < 160 and c.blue() - c.red() > 60


class InkTest(unittest.TestCase):
    def doc_with_line(self, technical=True):
        doc = VM.new_document(200, 200)
        if technical:
            with __import__("vector_history").History().begin("t") as tx:
                lid = VTE.new_layer(tx, doc)
            lay = VM.find(doc, lid)[0]
            sk = SM.new_sketch()
            SM.add_line(sk, (5, 26), (45, 26))            # y = 200 px − 26 mm ≈ 101 px
            lay["children"] += VB.to_vector(sk, origin=VTE.default_origin(doc), st=VTE.ink())["children"]
        else:
            VM.layers(doc)[0]["children"].append(VM.line(20, 101, 170, 101))
        return doc

    def test_blue_only_on_screen(self):
        doc = self.doc_with_line()
        screen, export = paint(doc, True), paint(doc, False)
        ys = [y for y in range(95, 108) if blueish(screen.pixelColor(100, y))]
        self.assertTrue(ys, "en pantalla, tinta azul")
        self.assertFalse(any(blueish(export.pixelColor(100, y)) for y in range(95, 108)))
        self.assertTrue(any(export.pixelColor(100, y).value() < 120 for y in range(95, 108)), "fuera, negro")
        img = VR.render_image(doc, 0)
        self.assertFalse(any(blueish(img.pixelColor(100, y)) for y in range(95, 108)))   # exportar: sin azul

    def test_normal_layer_pixel_identical(self):
        doc = self.doc_with_line(technical=False)
        doc["root"]["children"][0]["children"].append(VM.ellipse(60, 60, 30, 20))
        self.assertEqual(paint(doc, True), paint(doc, False))


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import vector
        import vector_layout as VXL
        cls.tmp = tempfile.mkdtemp()
        cls.v = vector.VectorView(cls.tmp)
        VXL.install(cls.v, None)
        cls.v.resize(1300, 820)
        cls.v.show()
        APP.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.v.save_timer.stop()
        cls.v.hide()

    def test_group_only_with_technical_layer(self):
        v = self.v
        normal = v.canvas.active_layer
        VTEU.sync(v)
        b = v.vx_tech_btn
        self.assertFalse(b.isVisibleTo(v))
        self.assertEqual(list(v.vx_group_btn), ["draw", "shapes", "nodes", "text", "color", "combine"])
        lid = VTEU.new_layer(v)
        self.assertEqual(v.canvas.active_layer, lid)
        self.assertTrue(b.isVisibleTo(v))
        self.assertIn("tech", v.vx_group_btn)
        b.click()
        self.assertEqual(v.vx_group, "tech")
        v.canvas.active_layer = normal
        v._sync_tree_selection()
        self.assertFalse(b.isVisibleTo(v))
        self.assertNotIn("tech", v.vx_group_btn)
        self.assertEqual(v.vx_group, "draw")
        v.undo()
        self.assertFalse(VTE.technical_layers(v.doc))

    def test_group_button_fits_bold_text(self):
        from PySide6.QtGui import QFont, QFontMetrics
        v = self.v
        VTEU.new_layer(v)
        b = v.vx_tech_btn
        f = QFont(b.font())
        f.setWeight(QFont.Bold)
        self.assertGreaterEqual(b.minimumWidth(), QFontMetrics(f).horizontalAdvance("Técnico") + 32)
        v.undo()

    def test_make_and_back_from_window(self):
        v = self.v
        v.canvas.add_nodes([VM.line(10, 10, 110, 10)])
        lid = v.canvas.active_layer
        rep = VTEU.make_technical(v, lid)
        self.assertEqual(rep["entities"], 1)
        self.assertIn("elementos exactos", v.st_msg.text())
        lay = VM.find(v.doc, lid)[0]
        self.assertTrue(VTE.is_technical(lay))
        it = next(i for i in v._tree_items() if i.data(0, 0x0100) == lid)
        self.assertTrue(v.tech_delegate.is_tech(v.tree.indexFromItem(it)))
        m = VTEU.layer_menu(v, v.tree.visualItemRect(it).center())
        self.assertIn("Volver a capa normal", [a.text() for a in m.actions()])
        VTEU.make_normal(v, lid)
        self.assertFalse(VTE.is_technical(lay))
        self.assertIn("dejan de ser exactas", v.st_msg.text())
        v.undo()
        v.undo()
        v.undo()

    def test_rulers_badge_and_actions(self):
        from actions import bind as AB
        v = self.v
        c = v.canvas
        self.assertIsNone(c.tech_origin())
        AB.run("vector.tech.new_layer", external=False)
        self.assertEqual(c.tech_origin(), tuple(VTE.default_origin(v.doc)))
        c.set_view_opt("rulers", True) if hasattr(c, "set_view_opt") else None
        img = c.grab().toImage()
        x0 = img.width() - 30
        found = any(blueish(img.pixelColor(x, y)) for x in range(x0 - 120, x0) for y in range(20, 60))
        self.assertTrue(found, "etiqueta «Capa técnica · mm · 1:1» arriba a la derecha")
        v.undo()
        self.assertIsNone(c.tech_origin())



class InkOnPaperTest(unittest.TestCase):
    def test_the_ink_follows_the_paper_not_the_theme(self):
        """Sobre papel blanco, azul oscuro; sobre negro, claro; cada mesa la suya, también dentro de una capa con opacidad."""
        import theme as T
        import vector_model as VM
        import vector_render as VR
        import vector_technical as VTE
        from brand_core.color import contrast
        from PySide6.QtGui import QColor, QImage, QPainter
        from sketch2d import vector_bridge as VB
        for bg in ("#FFFFFF", "#05070F", "#F5E9C8", None):
            self.assertGreaterEqual(contrast(VTE.ink_over(bg), bg or "#FFFFFF"), 4.5)
        doc = VM.new_document(100, 100)
        doc["artboards"].append(VM.artboard(100, 0, 100, 100, "Negra", "#05070F"))
        lay = VM.layers(doc)[0]
        lay[VTE.KEY] = {"v": VTE.VERSION, "units": "mm"}
        lay["children"] = [VB.entity_node({"type": "line", "id": f"e{x}", "a": [x, 50.0], "b": [x + 60.0, 50.0]}, VTE.ink()) for x in (20.0, 120.0, 220.0)]
        for opacity in (1.0, 0.99):
            lay["opacity"] = opacity
            im = QImage(300, 100, QImage.Format_ARGB32_Premultiplied)
            im.fill(QColor("#FF0000"))
            p = QPainter(im)
            VR.paint_document(p, doc, screen=True)
            p.end()
            got = [im.pixelColor(x, 50).name().upper() for x in (50, 150, 250)]
            if opacity == 1.0:
                self.assertEqual(got, [VTE.ink_over("#FFFFFF"), VTE.ink_over("#05070F"), T.TECH.upper()])
            else:
                self.assertNotIn("#FF0000", got)


if __name__ == "__main__":
    unittest.main()
