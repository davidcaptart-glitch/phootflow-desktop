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
        # QSettings(org, app) es siempre el registro de Windows (setDefaultFormat no vale): aquí, un INI aparte
        from unittest import mock
        from PySide6.QtCore import QSettings
        ini = os.path.join(tempfile.mkdtemp(), "ajustes.ini")
        p = mock.patch.object(VXL, "QSettings", lambda *_a: QSettings(ini, QSettings.IniFormat))
        p.start()
        cls.addClassCleanup(p.stop)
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

    def test_canvas_messages_are_seen(self):
        """Los avisos del lienzo se ven (antes iban a la barra de estado antigua, oculta) y ninguna orden calla."""
        import vector_canvas as VC
        from vector_actions import handlers
        v = self.v
        v.new_document(ask=False)
        self.addCleanup(v.canvas.set_tool, "select")
        h = handlers(v)
        said = lambda aid: (v.vx_toast.hide(), v.vx_toast.setText(""), h[aid](),   # noqa: E731
                            v.vx_toast.text() if v.vx_toast.isVisible() else "")[-1]
        for aid in ("vector.edit.duplicate", "vector.edit.delete", "vector.object.group", "vector.object.ungroup",
                    "vector.arrange.front", "vector.align.left", "vector.object.to_path", "vector.object.compound",
                    "vector.object.release_compound"):
            self.assertEqual(said(aid), VC.NEED_SEL, aid)
        for aid in ("vector.edit.select_all", "vector.bool.unite", "vector.fx.shadow", "vector.stroke.width_taper",
                    "vector.object.expand_stroke", "vector.object.symbol_create", "vector.layer.mask_invert",
                    "vector.layer.lock_alpha", "vector.tool.tec_line", "vector.edit.redo"):
            self.assertTrue(said(aid), aid)
        self._shapes()
        v.canvas.select_all()
        self.assertIn("no es un grupo", said("vector.object.ungroup"))
        v.vx_toast.hide()
        v.canvas.set_tool("rect")                    # la ayuda de la herramienta ya está en la píldora
        self.assertFalse(v.vx_toast.isVisible())

    def test_save_always_answers(self):
        import vector_model as VM
        v = self.v
        v.set_document(VM.new_document(400, 400, "Nuevo"), os.path.join(self.tmp, "recien creado.pfvector"))
        self.assertFalse(os.path.exists(v.path))
        v.save()
        self.assertTrue(os.path.exists(v.path))      # un dibujo nuevo sin tocar también se guarda si lo pides
        self.assertEqual(v.vx_toast.text(), "Guardado")
        v.save()
        self.assertEqual(v.vx_toast.text(), "Ya estaba guardado")

    def test_no_empty_layers_panel_after_modes(self):
        from PySide6.QtWidgets import QDockWidget
        v = self.v
        for p in ("brush", "vector", "export", "vector"):
            v.set_persona(p)
            self.qa.processEvents()
        self.assertEqual([d.windowTitle() for d in v.host.findChildren(QDockWidget) if d.isVisible()], [])

    def test_slider_whole_in_a_low_window(self):
        v = self.v
        self.addCleanup(v.resize, v.width(), v.height())
        for h in (560, 900):
            v.resize(1290, h)
            self.qa.processEvents()
            for w in (v.vx_vcard, v.vx_palette):
                self.assertLessEqual(w.geometry().bottom(), max(v.canvas.height(), v.vx_palette.geometry().bottom()))
            self.assertFalse(v.vx_vcard.geometry().intersects(v.vx_palette.geometry()))

    def test_low_canvas_keeps_every_tool(self):
        """Dentro de TATTOO el lienzo es bajo: los botones encogen y la última herramienta sigue dentro."""
        import vector_layout as VXL
        v, c = self.v, self.v.canvas
        VXL.select_group(v, "shapes")
        h = c.height()
        try:
            c.resize(c.width(), 370)
            VXL.place(v)
            self.assertLessEqual(v.vx_palette.y() + v.vx_palette.height(), 370)
        finally:
            c.resize(c.width(), h)
            VXL.place(v)
            VXL.select_group(v, "draw")

    def test_fine_stroke_is_not_zero(self):
        import vector_layout as VXL
        s = VXL.VectorVSlider("Trazo", 0, 50, lambda *_: None)
        for x, t in ((0.3, "0,3"), (0.25, "0,25"), (2, "2"), (12.4, "12")):
            s.set("Trazo", 0, 50, x, " mm")
            self.assertEqual(s.number(), t)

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
