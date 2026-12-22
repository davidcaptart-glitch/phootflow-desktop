"""G8: Marca y Efectos de texto en el registro común de acciones de Graphics."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import actions.bind as AB  # noqa: E402
import actions.registry as R  # noqa: E402
import graphics_engine as G  # noqa: E402
import graphics_textfx as TFX  # noqa: E402


class RegistryTest(unittest.TestCase):
    def test_registered(self):
        R.load_builtin()
        ids = {a.id for a in R.actions("graphics")}
        for k in TFX.FX:
            self.assertIn(f"graphics.textfx.{k}", ids)
        for k in ("panel", "apply_fonts", "apply_palette", "save_palette"):
            self.assertIn(f"graphics.brand.{k}", ids)
        self.assertEqual(R.get("graphics.textfx.neon").undo, "history")
        self.assertEqual(R.conflicts(), [])


class ViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import graphics
        cls.tmp = tempfile.TemporaryDirectory()
        cls.v = graphics.GraphicsView(os.path.join(cls.tmp.name, "cfg"))

    @classmethod
    def tearDownClass(cls):
        cls.v.deleteLater()
        cls.tmp.cleanup()

    def test_all_bound(self):
        self.assertEqual([a for a in AB.missing("graphics") if ".brand." in a or ".textfx." in a], [])

    def test_menus_come_from_the_registry(self):
        """Cada entrada de los menús de Graphics es una acción del registro con su función (Ctrl+K, recetas,
        INSIGHTS) y su tecla no se pone dos veces (la de la ventana no va también en el menú)."""
        import actions.graphics as AGR

        def walk(acts):
            for a in acts:
                if a.isSeparator():
                    continue
                if a.menu() is not None:
                    yield from walk(a.menu().actions())
                else:
                    yield a
        got = list(walk(self.v.menu_bar.actions()))
        self.assertGreater(len(got), 60)
        for a in got:
            aid = a.data()
            self.assertIsInstance(aid, str, a.text())
            self.assertIsNotNone(R.get(aid), aid)
            self.assertIsNotNone(AB.handler(aid), aid)
            if R.get(aid).via != "menu":
                self.assertEqual(a.shortcuts(), [], f"{aid}: la tecla ya la pone la ventana")
        self.assertEqual(dict(AGR.PATHFINDER), G.PATHFINDER)
        self.assertEqual(AB.missing("graphics"), [])

    def test_snap_and_advanced_are_checkboxes(self):
        v = self.v
        self.assertTrue(v.snap_cb.isCheckable() and v.snap_cb.isChecked() and v.canvas.snap_on)
        v.snap_cb.trigger()                                          # clic en el menú
        self.assertFalse(v.canvas.snap_on)
        self.assertTrue(AB.run("graphics.view.snap"))                # Ctrl+K o una receta
        self.assertTrue(v.snap_cb.isChecked() and v.canvas.snap_on)
        was = v.adv_act.isChecked()
        AB.run("graphics.view.advanced")
        self.assertEqual(v.adv_act.isChecked(), not was)
        self.assertEqual(v.tools_col.isVisibleTo(v), not was)
        AB.run("graphics.view.advanced")
        self.assertEqual(v.adv_act.isChecked(), was)

    def test_text_effect_and_undo(self):
        v = self.v
        v.new_from_preset("Instagram cuadrado")
        t = G.text_el(v.d, "Hola", "title")
        v.d["elements"] = [t, G.shape_el(v.d, "rect", x=0, y=0, w=50, h=50)]
        v.rebuild(select=[e["id"] for e in v.d["elements"]])
        v.commit()
        self.assertTrue(AB.run("graphics.textfx.neon"))
        self.assertEqual(t["tfx"], {"type": "neon"})
        self.assertNotIn("tfx", v.d["elements"][1], "solo a los textos")
        t["tfx"]["amount"] = 80
        self.assertEqual(v.apply_text_fx("neon"), 1)
        self.assertEqual(t["tfx"]["amount"], 80, "el mismo efecto conserva sus ajustes")
        AB.run("graphics.textfx.none")
        self.assertIsNone(v.d["elements"][0]["tfx"])
        v.undo()
        self.assertEqual(v.d["elements"][0]["tfx"]["type"], "neon")

    def test_brand_panel_and_palette(self):
        v = self.v
        AB.run("graphics.brand.panel")
        self.assertEqual(v.tabs.currentIndex(), 5)
        v.brand.setdefault("palettes", [])
        v.brand["palettes"][:] = [{"name": "Prueba", "colors": ["#112233", "#F50D8A", "#FFFFFF"]}]
        v.new_from_preset("Instagram cuadrado")
        G.apply_template(v.d, "Post de evento")
        v.rebuild()
        before = json_of(v.d)
        AB.run("graphics.brand.apply_palette")
        self.assertNotEqual(json_of(v.d), before)


def json_of(d):
    import json
    G.sync_page(d)
    return json.dumps(d["pages"], sort_keys=True)


if __name__ == "__main__":
    unittest.main()
