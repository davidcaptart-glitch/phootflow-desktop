"""Vector con la distribución aprobada (vector_layout): grupos, paleta flotante, tarjeta, capas y menús."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestVectorLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        import vector
        import vector_layout as VXL
        cls.qa = QApplication.instance() or QApplication([])
        cls.tmp = tempfile.mkdtemp()
        cls.v = vector.VectorView(cls.tmp)   # documentos en una carpeta temporal, no en los del usuario
        VXL.install(cls.v, None)
        cls.v.resize(1300, 820)
        cls.v.show()
        cls.qa.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.v.save_timer.stop()
        cls.v.hide()

    def _shapes(self):
        import vector_model as VM
        c = self.v.canvas
        c.add_nodes([VM.rect(50, 60, 200, 160, 0, VM.style(fill="#C9A77F")),
                     VM.ellipse(400, 200, 50, 120, VM.style(fill="#7E9A6C", stroke="#5F7A52", stroke_w=3.0),
                                name="Rama derecha")])
        return VM.layers(self.v.doc)[-1]["children"]

    def test_mockup_pieces(self):
        import vector
        import vector_layout as VXL
        v = self.v
        self.assertEqual([b.text() for b in v.vx_group_btn.values()],
                         ["Dibujar", "Formas", "Nodos", "Texto", "Color", "Combinar"])
        self.assertEqual(v.vx_prec.text(), "Precisión: reglas y cuadrícula")
        self.assertTrue(v.vx_sym.text().startswith("Simetría: "))
        self.assertTrue(v.vx_snap.text().startswith("Imán"))
        self.assertEqual((v.vx_undo.text(), v.vx_redo.text()), ("Deshacer", "Rehacer"))
        self.assertEqual(v.vx_card.width(), 250)
        self.assertTrue(v.vx_top.isHidden())          # la barra de arriba de vector.py no se ve
        self.assertNotIn("layers", v.host.docks)       # Capas se despliega desde «Capas ▴»
        self.assertTrue(v.vx_layers_btn.text().startswith("Capas"))
        # reparto aprobado: cada herramienta en su grupo o siempre a mano (mesa, perspectiva y zoom, con su tecla)
        import vector_dibujo as VD
        for t in vector.TOOL_ICONS:
            self.assertTrue(t in VXL.TOOL_GROUP or t in VD.ALWAYS or t in ("artboard", "perspective", "zoom"), t)
        self.assertEqual(VD.tools("draw"), ["pen", "pencil", "brush", "paint", "erase"])
        self.assertEqual(v.vx_snap.objectName(), "vxChipOn" if v.canvas.view_opt("snap") else "vxChip")

    def test_group_follows_tool(self):
        import vector_layout as VXL
        v = self.v
        VXL.select_group(v, "shapes")
        self.assertIn(v.canvas.tool, VXL.GROUPS[1][2])
        v.canvas.set_tool("text")
        self.assertEqual(v.vx_group, "text")
        self.assertTrue(v.vx_tool_btn["text"].isChecked())
        v.canvas.set_tool("gradient")
        self.assertEqual(v.vx_group, "color")
        self.assertFalse(v.vx_tool_btn["select"].isHidden())        # Selección y Mano, siempre
        self.assertFalse(v.vx_tool_btn["hand"].isHidden())
        VXL.select_group(v, "combine")
        self.assertEqual(v.vx_pill_name.text(), "Selección")
        pf = v.vx_tool_btn["Buscatrazos|menu"]
        self.assertFalse(pf.isHidden())
        self.assertEqual(len(pf.menu().actions()), 4)
        self.assertTrue(v.vx_tool_btn["text"].isHidden())
        VXL.select_group(v, "nodes")
        self.assertEqual(v.canvas.tool, "direct")
        self.assertFalse(v.vx_tool_btn["vector.object.simplify|action"].isHidden())
        v.canvas.set_tool("hand")
        self.assertEqual(v.vx_group, "nodes")                         # Mano no cambia de grupo

    def test_card_and_sliders(self):
        import vector_layout as VXL
        v = self.v
        kids = self._shapes()
        c = v.canvas
        c.set_tool("select")
        c.sel = {kids[-1]["id"]}
        c.selectionChanged.emit()
        self.qa.processEvents()
        self.assertFalse(v.vx_card.isHidden())
        self.assertEqual(v.vx_card_title.text(), "RAMA DERECHA")
        self.assertAlmostEqual(v.vx_box["w"].value(), 100, delta=1)
        self.assertGreater(v.vx_box["x"].lineEdit().width(), 20)   # el número se ve
        # el regulador vertical y la barra de grosor mueven el trazo
        VXL._vset(v, 7)
        self.assertAlmostEqual(kids[-1]["style"]["stroke_w"], 7, delta=0.01)
        v.vx_width.set_value(4, emit=True)
        self.assertAlmostEqual(kids[-1]["style"]["stroke_w"], 4, delta=0.01)
        # X de la tarjeta mueve lo elegido
        v.vx_box["x"].setValue(500)
        self.assertAlmostEqual(v.f_x.value(), 500, delta=0.5)
        # lineal / plano
        v.vx_kind["linear"].click()
        self.assertEqual(kids[-1]["style"]["fill"]["type"], "linear")
        v.vx_kind["flat"].click()
        self.assertIsInstance(kids[-1]["style"]["fill"], str)
        c.sel = set()
        c.set_tool("select")
        c.selectionChanged.emit()
        self.assertTrue(v.vx_card.isHidden())

    def test_layers_and_docks(self):
        import vector_layout as VXL
        v = self.v
        VXL.toggle_layers(v, True)
        self.assertFalse(v.vx_layers.isHidden())
        self.assertIn("▾", v.vx_layers_btn.text())
        VXL.toggle_layers(v, False)
        self.assertTrue(v.vx_layers.isHidden())
        VXL.toggle_dock(v, "color")
        self.assertTrue(v.host.docks["color"].isVisible())
        VXL.toggle_dock(v, "color")
        self.assertFalse(v.host.docks["color"].isVisible())
        v.set_persona("brush")
        self.assertNotIn("text", [t for t, b in v.vx_tool_btn.items() if not b.isHidden()])
        v.set_persona("vector")

    def test_menus(self):
        import vector_layout as VXL
        from PySide6.QtWidgets import QMenu
        m = QMenu()
        VXL.fill_photo_menu(self.v, m)
        titles = [a.text() for a in m.actions()]
        for t in ("Archivo", "Objeto", "Ver", "Alinear y distribuir", "Exportar…  (Ctrl+E)"):
            self.assertTrue(any(x.startswith(t) for x in titles), (t, titles))
        w = QMenu()
        texts = [a.text() for a in VXL.fill_window_menu(self.v, w)]
        self.assertIn("Capas  (F7)", texts)
        self.assertTrue(any(t.startswith("Modo Pincel") for t in texts))


if __name__ == "__main__":
    unittest.main()
