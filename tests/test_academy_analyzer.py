"""ACADEMY F1: analizador asistido sin IA (academy/analyzer.py) y su entrada en el editor de recetas."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from academy import analyzer as AZ  # noqa: E402
from academy import recipe as RC  # noqa: E402
from actions import registry as R  # noqa: E402

LOGO = """Logo a partir de un boceto
1. Abre Illustrator y coloca el boceto.
2. Convierte la imagen en vector con 30 % de detalle.
3. Agrupa todo.
4. Exporta en PDF a 300 ppp.
5. Toma un café mientras tanto."""

DEVELOP = ("En Lightroom sube la exposición +0,7 EV y pon la temperatura a 5600 K. Recorta la foto. "
           "Pásala a blanco y negro.")


class Analyzer(unittest.TestCase):
    def test_values_with_units(self):
        v = AZ.values_in("Sube +0,7 EV, -40 %, f/1.8, 5600 K, 1/250 s, ISO 800, 35 mm, 300 ppp, 15° y 12 px")
        self.assertEqual([x["unit"] for x in v], ["ev", "%", "f", "k", "s", "iso", "mm", "ppp", "°", "px"])
        self.assertAlmostEqual(v[0]["value"], 0.7)
        self.assertAlmostEqual(v[1]["value"], -40)
        self.assertAlmostEqual(v[2]["value"], 1.8)
        self.assertAlmostEqual(v[4]["value"], 1 / 250)
        self.assertEqual(v[0]["quote"], "+0,7 EV")

    def test_split(self):
        self.assertEqual(len(AZ.split_steps(LOGO)), 5)
        self.assertEqual(AZ.split_steps("Haz esto. Luego aquello; y al final lo otro!"),
                         ["Haz esto.", "Luego aquello;", "y al final lo otro!"])

    def test_draft_only_registry_ids_and_always_review(self):
        d = AZ.analyze(LOGO, "https://youtu.be/abc123?si=rastreo")
        r = d.recipe
        self.assertEqual(r["name"], "Logo a partir de un boceto")
        self.assertEqual((r["origin"], r["reviewed"], r["needs_review"]), ("importada", False, True))
        self.assertEqual(r["source"]["url"], "https://www.youtube.com/watch?v=abc123")
        self.assertEqual(RC.validate(r), [])
        self.assertEqual(d.problems, [])
        for s in r["steps"]:
            self.assertIn(s["analysis"]["status"], AZ.STATUSES)
            if s["action"]:
                self.assertIsNotNone(R.get(s["action"]))
                self.assertEqual(s["kind"], RC.ASSISTED)
                self.assertTrue(s["confirm"])
                self.assertEqual(s["params"], {})
            else:
                self.assertEqual(s["kind"], RC.MANUAL)
                self.assertTrue(s["text_md"])
        rows = {r["step"]: r for r in d.rows}
        self.assertEqual(R.get(rows[3]["action"]).env, "vector")            # «Illustrator» → Vector
        self.assertEqual(rows[5]["status"], AZ.UNKNOWN)                      # el café no es una herramienta
        self.assertEqual(rows[4]["values"][0]["quote"], "300 ppp")
        # nada se hace solo: el plan lo deja todo asistido o manual
        self.assertTrue(all(p["kind"] != RC.AUTOMATED for p in RC.plan(r)))

    def test_identified_needs_the_literal_name(self):
        d = AZ.analyze(DEVELOP)
        rows = d.rows
        bw = next(r for r in rows if "blanco y negro" in r["quote"])
        self.assertEqual((bw["status"], bw["action"]), (AZ.IDENTIFIED, "studio.develop.bw"))
        self.assertEqual(bw["confidence"], 0.9)
        crop = next(r for r in rows if "Recorta" in r["quote"])
        self.assertEqual(crop["status"], AZ.INFERRED)
        self.assertLess(crop["confidence"], 0.9)
        expo = rows[0]
        self.assertEqual(expo["status"], AZ.UNKNOWN)                         # no hay acción de exposición
        self.assertEqual([v["quote"] for v in expo["values"]], ["+0,7 EV", "5600 K"])

    def test_closed_vocabulary_and_repair(self):
        class Fake:
            def __init__(self, i, env, name):
                self.id, self.env, self.name, self.keywords, self.kind = i, env, name, "", "command"
        p = AZ.Assisted([Fake("nada.inventada", "studio", "Hacer magia")])
        d = p.analyze("1. Hacer magia con la foto.\n2. Otra cosa.")
        self.assertIsNone(d.recipe["steps"][0]["action"])                   # no pasa la validación: manual
        self.assertEqual(d.rows[0]["status"], AZ.UNKNOWN)
        self.assertEqual(RC.validate(d.recipe), [])

    def test_no_network_and_bad_url(self):
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("sin red")):
            d = AZ.analyze("1. Agrupa.\n2. Exporta.", "javascript:alert(1)")
        self.assertNotIn("url", d.recipe["source"])
        with self.assertRaises(ValueError):
            AZ.analyze("x", provider="nube")
        self.assertEqual([p.id for p in AZ.providers()], ["assisted"])

    def test_empty_text(self):
        d = AZ.analyze("   ")
        self.assertEqual(d.recipe["steps"], [])
        self.assertEqual(d.rows, [])


class Editor(unittest.TestCase):
    def test_draft_into_the_recipe_editor(self):
        from academy import store as S
        from academy.ui import analyze_ui, builder
        with tempfile.TemporaryDirectory() as cfg:
            st = S.Store(cfg)
            dlg = analyze_ui.AnalyzeDialog()
            dlg.text.setPlainText(LOGO)
            dlg.run()
            self.assertEqual(dlg.table.rowCount(), 5)
            self.assertTrue(dlg.b_use.isEnabled())
            ed = builder.RecipeEditor(st)
            self.assertTrue(ed.add_draft(dlg.draft))
            self.assertEqual(ed.e_name.text(), "Logo a partir de un boceto")
            self.assertEqual(len(ed.steps), 5)
            r = ed.collect()
            self.assertEqual((r["origin"], r["reviewed"], r["needs_review"]), ("importada", False, True))
            self.assertTrue(ed.save(confirm=False))
            saved = st.recipe(r["id"]) if hasattr(st, "recipe") else ed.saved
            self.assertFalse(saved["reviewed"])
            self.assertTrue(saved["needs_review"])
            ed.deleteLater()


if __name__ == "__main__":
    unittest.main()
