"""Edits con la distribución aprobada (edits_layout): grupos, paleta flotante, capas y menús."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestEditsLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.qa = A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.v = cls.sh.edits

    def test_mockup_pieces(self):
        import edits_layout as EDL
        v = self.v
        self.assertEqual([b.text() for b in v.ed_group_btn.values()],
                         ["Retoque", "Pintar", "Selección", "Fotomontaje", "Texto", "Efectos"])
        self.assertEqual(v.ed_right.width(), 340)
        self.assertEqual(v.ed_left.width(), 250)
        self.assertEqual(v.ed_portrait.text(), "Retrato en un clic")
        self.assertIsInstance(v.layer_list.itemDelegate(), EDL.LayersDelegate)
        texts = [b.text() for b in v.ed_right.findChildren(__import__("PySide6.QtWidgets", fromlist=["x"]).QToolButton)]
        for t in ("＋ Capa", "Máscara", "Grupo", "fx"):
            self.assertIn(t, texts)
        # ninguna herramienta se queda sin grupo
        import edits
        for key, *_ in edits.TOOLS:
            self.assertIn(key, EDL.TOOL_GROUP)

    def test_references_and_heal_opacity(self):
        import tempfile
        v = self.v
        self.assertEqual(v.refs.width(), 300)
        self.assertIsNotNone(v.refs_fold.strip)
        v.refs.colorPicked.emit("#123456")
        self.assertEqual(v.swatches.fg.name(), "#123456")       # cuentagotas de Referencias = color frontal
        d = tempfile.mkdtemp()
        v.open_folder(d)
        self.assertEqual(os.path.normcase(v.refs.board.project), os.path.normcase(os.path.abspath(d)))
        v.set_tool("heal")
        self.assertEqual((v.ed_vstr.label, v.ed_vstr.lo, v.ed_vstr.suffix), ("Opacidad", 0, " %"))

    def test_group_follows_tool(self):
        import edits_layout as EDL
        v = self.v
        EDL.select_group(v, "select")
        self.assertIn(v.tool, ("marquee", "lasso", "subject", "wand"))
        v.set_tool("brush")
        self.assertEqual(v.ed_group, "paint")
        self.assertTrue(v.ed_tool_btn["brush"].isChecked())
        self.assertFalse(v.ed_vcard.isHidden())
        v.set_tool("type")
        self.assertEqual(v.ed_group, "text")

    def test_hand_and_zoom_stay_chosen(self):
        import edits_layout as EDL
        v = self.v
        for g in ("retouch", "paint", "text"):
            EDL.select_group(v, g)
            for t in ("hand", "zoom"):                      # antes acababan en el Corrector (tecla H)
                v.set_tool(t)
                self.assertEqual((v.tool, v.ed_group), (t, g))
        EDL.select_group(v, "retouch")

    def test_vertical_slider_sets_radius(self):
        import edits_layout as EDL
        v = self.v
        v.set_tool("heal")
        EDL._vset(v, "size", 77)
        self.assertEqual(v.radius["heal"], 77)

    def test_size_slider_is_square_root(self):
        import edits_layout as EDL
        v = self.v
        v.set_tool("heal")
        s = v.ed_vsize
        self.assertEqual(s.curve, 0.5)
        r = s._bar()
        s._from_y(r.bottom() - r.height() * 0.55)        # 120 px ≈ la mitad de la barra, como en la maqueta
        self.assertAlmostEqual(s.value, 120, delta=4)
        self.assertEqual(v.radius["heal"], s.value)

    def test_lists_fit_their_rows(self):
        import edits_layout as EDL
        v = self.v
        EDL._fit_layers(v)
        n = max(1, min(6, v.layer_list.count()))
        self.assertEqual(v.layer_list.height(), n * EDL.LAYER_ROW + 4)
        from PySide6.QtWidgets import QToolButton
        menus = {b.text(): [a.text() for a in b.menu().actions()] for b in v.findChildren(QToolButton) if b.menu()}
        self.assertTrue(any(t.startswith("Con un clic") for t in menus["Quitar ▾"]))
        self.assertIn("Dibujo de VECTOR o SVG…", menus["Colocar ▾"])

    def test_bar_never_widens_the_window(self):
        import edits_layout as EDL
        import entitlements as EN
        sh, v = self.sh, self.v
        old = type(sh)._entitlements
        type(sh)._entitlements = lambda self: EN.Entitlements(None)
        try:
            sh.resize(1440, 900)
            sh.show()
            sh.switch("edits")
            for key, *_ in EDL.GROUPS:                       # cada grupo cabe: lo que sobra, a «Más ▾»
                EDL.select_group(v, key)
                self.qa.processEvents()
                self.assertLessEqual(v.minimumSizeHint().width(), 1440 - 80, key)
            EDL.select_group(v, "select")
            self.qa.processEvents()
            mid = v.ed_mid
            self.assertTrue(mid.hidden and mid.more.isVisible())
            for w in mid.hidden:
                self.assertFalse(w.isVisible())
            undo = [w for w in mid.tail if getattr(w, "fold_group", "") == "undo"]
            self.assertEqual(len({w.isVisible() for w in undo}), 1)   # Deshacer y Rehacer, juntos
            mid._fill_menu()
            self.assertTrue(mid.more.menu().actions())
            sh.resize(2400, 900)
            self.qa.processEvents()
            self.assertEqual(mid.hidden, [])
        finally:
            type(sh)._entitlements = old
            sh.hide()

    def test_photo_menu(self):
        import edits_layout as EDL
        from PySide6.QtWidgets import QMenu
        m = QMenu()
        acts = EDL.fill_photo_menu(self.v, m)
        titles = [a.menu().title() for a in acts if a.menu()]
        self.assertEqual(titles, ["Imagen", "Capa", "Texto", "Selección", "Filtro"])


if __name__ == "__main__":
    unittest.main()
