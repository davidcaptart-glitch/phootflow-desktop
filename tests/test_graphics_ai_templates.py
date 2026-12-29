"""Plantillas para la IA de GRAPHICS con el interruptor (graphics_ai_templates, 29-12-2026): apagado = lo de siempre;
encendido = por medida, también las del catálogo, ordenadas con una regla que se ve."""
import json
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import actions.graphics as AGR  # noqa: E402
import ai_system.small as SM  # noqa: E402
import graphics_ai_core as C  # noqa: E402
import graphics_ai_templates as AT  # noqa: E402
import graphics_engine as G  # noqa: E402


class Switch(unittest.TestCase):
    def setUp(self):
        self.was = AT.ON
        self.addCleanup(AT.set_on, self.was)

    def test_off_is_the_tool_of_always(self):
        AT.set_on(False)
        r = C.templates(None, C.Ctx())
        self.assertEqual(set(r), {"templates", "sizes", "styles"})
        self.assertEqual([t["name"] for t in r["templates"]], list(G.TEMPLATES))
        self.assertNotIn("size", json.dumps(AGR._templates_list().params))
        self.assertNotIn("photos 0", SM.hint(SM.START))
        with self.assertRaises(C.ToolError):
            C.template_slots(None, C.Ctx(), next(iter(AT.catalog())))

    def test_on_lists_one_size_short_and_ranked(self):
        AT.set_on(True)
        r = C.templates(None, C.Ctx(), size="Instagram vertical 4:5", query="taller de cerámica")
        self.assertNotIn("sizes", r)
        self.assertLessEqual(len(r["templates"]), AT.LIST_MAX)
        self.assertGreater(r["more"], 0)
        self.assertLess(len(json.dumps(r, ensure_ascii=False)), 1500)
        self.assertTrue(all(AT.size(t["name"]) == "Instagram vertical 4:5" for t in r["templates"]))
        self.assertIn("taller", AT.words(r["templates"][0]["name"]))
        self.assertEqual(r["templates"][0]["photos"], 0)
        self.assertIn("size", AGR._templates_list().params)
        self.assertIn("photos 0", SM.hint(SM.START))
        with self.assertRaises(C.ToolError):
            C.templates(None, C.Ctx())
        self.assertIn("note", C.templates(None, C.Ctx(), size="Roll up 85 × 200"))
        import actions.registry as R
        self.assertIn("query", R.get("graphics.templates.list").params)
        AT.set_on(False)
        self.assertNotIn("query", R.get("graphics.templates.list").params)

    def test_rank_rule(self):
        AT.set_on(True)
        some = [n for n in AT.names() if AT.size(n) == "Instagram vertical 4:5"][:6]
        with_photo = {some[0]: 2}
        got = AT.rank(some, "", lambda n: with_photo.get(n, 0))
        self.assertEqual(got[-1], some[0])                  # a igualdad de palabras, las de foto al final
        self.assertEqual(got[:-1], sorted(some[1:], key=AT.fold))

    def test_catalog_templates_work_end_to_end(self):
        AT.set_on(True)
        self.assertGreater(len(AT.catalog()), 150)
        name = C.templates(None, C.Ctx(), size="Instagram vertical 4:5", query="taller")["templates"][0]["name"]
        s = C.template_slots(None, C.Ctx(), name)
        self.assertEqual(s["size"], "Instagram vertical 4:5")
        self.assertTrue(s["texts"])
        d = C.new_design(C.Ctx(), size="Instagram cuadrado", template=name, brand=False)
        self.assertEqual((d["w"], d["h"]), (1080.0, 1080.0))
        self.assertTrue(d["elements"])
        self.assertTrue(all(0 <= e["x"] <= d["w"] for e in d["elements"]))
        ids = [e["id"] for e in d["elements"]]
        self.assertEqual(len(ids), len(set(ids)))
        texts = C.template_texts()
        self.assertTrue(any(C._norm_text(x["text"]) in texts for x in s["texts"] if len(x["text"].split()) >= 2))

    def test_names_never_clash(self):
        AT.set_on(True)
        names = AT.names()
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(names), len(G.TEMPLATES) + len(AT.catalog()))


if __name__ == "__main__":
    unittest.main()


class FillTools(unittest.TestCase):
    def test_fill_is_shorter_only_when_on(self):
        was = AT.ON
        self.addCleanup(AT.set_on, was)
        AT.set_on(False)
        self.assertIn("graphics.page.fill", SM.stage_tools(SM.FILL))
        AT.set_on(True)
        tools = SM.stage_tools(SM.FILL)
        self.assertFalse(set(SM.FILL_BY_SIZE_DROP) & set(tools))
        self.assertIn("graphics.page.write", tools)
        self.assertIn("graphics.el.add_photo", tools)
        self.assertEqual(SM.stage_tools(SM.START), SM.STAGES[SM.START])
