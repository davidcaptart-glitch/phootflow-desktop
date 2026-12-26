"""Plantillas que parten de Canvix (MIT): conversión, procedencia y revisión."""
import json
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import template_canvix as X  # noqa: E402
import template_kit as K  # noqa: E402
from tools import canvix as TOOL  # noqa: E402


class TestCanvix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.all = X.load()

    def test_the_reader_takes_the_file_as_data(self):
        got = TOOL._python("slug: 'a-b', pages: [{ elements: [tx({ text: `Uno: \"dos\"`, bold: true, x: -3 }), st('🎨', { x: 1 })] }]")
        import ast
        d = ast.literal_eval("{" + got + "}")
        self.assertEqual(d["pages"][0]["elements"][0], ("tx", {"text": 'Uno: "dos"', "bold": True, "x": -3}))
        with self.assertRaises((ValueError, SyntaxError)):
            ast.literal_eval("{" + TOOL._python("slug: hola(1).x") + "}")

    def test_every_piece_is_named_unlocked_and_in_spanish(self):
        for i, t in self.all.items():
            for n, p in enumerate(X.build(t)["pages"]):
                ids = [e["id"] for e in p["elements"]]
                self.assertEqual(len(ids), len(set(ids)), i)
                for e in p["elements"]:
                    self.assertTrue(e["name"], i)
                    self.assertFalse(e.get("locked"), i)
                    if e["type"] == "text":
                        self.assertNotIn("{{", e["text"], i)

    def test_uses_and_spaces_exist(self):
        with open(os.path.join(K.KIT, "usos.json"), encoding="utf-8") as f:
            d = json.load(f)
        for t in self.all.values():
            self.assertIn(t["use"], {u["id"] for u in d["uses"]})
            self.assertIn(t["space"], {s["id"] for s in d["spaces"]})

    def test_nothing_is_cut_overlapped_or_hard_to_read(self):
        for i, t in self.all.items():
            self.assertEqual(X.check(t), [], i)

    def test_catalogue_is_up_to_date_and_says_where_each_comes_from(self):
        with open(TOOL.OUT, encoding="utf-8") as f:
            got = json.load(f)["templates"]
        self.assertEqual([t["id"] for t in got], list(self.all))
        for t in got:
            self.assertEqual((t["origin"]["license"], t["origin"]["template"]), ("MIT", self.all[t["id"]]["from"]))
            self.assertTrue(os.path.isfile(os.path.join(K.OUT, t["thumb"])))
        self.assertEqual(json.loads(json.dumps(X.entry(self.all[got[0]["id"]]))), got[0])
        with open(os.path.join(X.HERE, "LICENCIA.txt"), encoding="utf-8") as f:
            self.assertIn("Copyright (c) 2026 Ashiq Hussain Mir", f.read())


if __name__ == "__main__":
    unittest.main()
