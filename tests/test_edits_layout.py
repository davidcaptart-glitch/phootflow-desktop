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

    def test_vertical_slider_sets_radius(self):
        import edits_layout as EDL
        v = self.v
        v.set_tool("heal")
        EDL._vset(v, "size", 77)
        self.assertEqual(v.radius["heal"], 77)

    def test_photo_menu(self):
        import edits_layout as EDL
        from PySide6.QtWidgets import QMenu
        m = QMenu()
        acts = EDL.fill_photo_menu(self.v, m)
        titles = [a.menu().title() for a in acts if a.menu()]
        self.assertEqual(titles, ["Imagen", "Capa", "Texto", "Selección", "Filtro"])


if __name__ == "__main__":
    unittest.main()
