"""Elegir módulo en la bienvenida (C «Describe o suelta») y en Ctrl+K: usan module_cards.route sin cambiar su aspecto."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


class Welcome(unittest.TestCase):
    def test_search_uses_route(self):
        import shell_welcome as W
        hits = W.search("quitar los granitos de la cara")
        self.assertEqual(hits[0].id, "mod:edits")
        self.assertNotIn("mod:edits", [i.id for i in W.INTENTS])          # no sale como tarjeta
        self.assertEqual(W.INTENT["mod:edits"].open, "edits")
        ask = W.search("editar una foto")
        self.assertEqual({h.id for h in ask[:2]}, {"edit", "mod:edits"})
        self.assertEqual(W.search("un tatuaje para el antebrazo")[0].id, "tattoo")


class Palette(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_route_on_top(self):
        import ui
        acts = [("studio", "Ir a Studio", "modulo", lambda: "studio"),
                ("edits", "Ir a Edits", "modulo", lambda: "edits"),
                ("key", "Licencia", "clave", lambda: "lic")]
        p = ui.CommandPalette(None, acts)
        p.refill("quitar los granos de la cara")
        self.assertTrue(p.list.item(0).text().startswith("Ir a Edits ·"))
        p.refill("editar una foto")
        self.assertTrue(p.list.item(0).text().endswith("?"))   # «¿Cuál necesito?»: la pregunta de cabecera
        self.assertEqual({p.list.item(i).text().split(" ·")[0] for i in (1, 2)}, {"Ir a Studio", "Ir a Edits"})
        self.assertEqual(p.list.currentRow(), 1)
        p.refill("licencia")                       # una palabra: la lista de siempre
        self.assertEqual(p.list.item(0).text(), "Licencia")
        p.deleteLater()


if __name__ == "__main__":
    unittest.main()
