"""Ajustes de la prueba de encargos en Graphics (D-250): escondida en una instalación normal; clave cifrada que no
se vuelve a enseñar; topes de gasto."""
import tests._qt_env  # noqa: E402,F401

import os
import shutil
import tempfile
import unittest

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

import app_settings_ui as AJ
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import keys as KY
from ai_system import trial_ui as TU

APP = QApplication.instance() or QApplication([])
KEY = "sk-ant-PRUEBA-NO-ES-UNA-CLAVE-1234567890abcdef"


class TrialUi(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.s = QSettings(os.path.join(self.cfg, "s.ini"), QSettings.IniFormat)

    def tearDown(self):
        os.environ.pop(EN.TRIAL_ENV, None)
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_hidden_normally(self):
        os.environ.pop(EN.TRIAL_ENV, None)
        page = AJ.Page("ai")
        n = len(page.groups)
        TU.build_group(page, self.s, self.cfg, AJ)
        self.assertEqual(len(page.groups), n)
        self.s.setValue(EN.TRIAL_KEY, True)
        self.assertFalse(EN.trial_on(self.s))                    # sin la variable, ni encendida cuenta

    @unittest.skipUnless(KY.available(), "sin DPAPI")
    def test_group_key_and_limits(self):
        os.environ[EN.TRIAL_ENV] = "1"
        page = AJ.Page("ai")
        TU.build_group(page, self.s, self.cfg, AJ)
        g = page.groups[-1]
        self.assertEqual([r.key for r in g.rows], ["ai_trial_missing", "ai_trial", "ai_trial_model", "ai_trial_notice",
                                                    "ai_trial_key", "ai_trial_budget", "ai_trial_costs", "ai_trial_battery",
                                                    "ai_trial_battery_flow", "ai_trial_battery_vector",
                                                    "ai_trial_battery_ws:print3d"])
        self.assertEqual(g.rows[-1].words[0], "Batería de Impresión 3D")
        todo = g.rows.pop(0).control                            # lo que falta, arriba y al día; nada de esto gasta
        for x in ("encender la prueba", "la clave de Anthropic", "los topes de gasto", "pasar la batería"):
            self.assertIn(x, todo.text())
        from ai_system import tiers as TI
        self.assertEqual(TI.get(self.s), TI.CHEAP)               # de partida, Económico
        self.assertEqual(g.rows[1].control.layout().itemAt(1).widget().currentText(), "Económico")
        g.rows[0].control.setChecked(True)
        self.assertTrue(EN.trial_on(self.s))
        self.assertNotIn("encender", todo.text())
        self.assertTrue(g.rows[2].isHidden())                     # el aviso de DeepSeek, solo con DeepSeek
        box = g.rows[3].control
        lbl, field, save, drop = [box.layout().itemAt(i).widget() for i in range(4)]
        field.setText(KEY)
        save.click()
        self.assertEqual(field.text(), "")                       # no se queda en el campo
        self.assertTrue(KY.Keys(self.cfg).has("anthropic"))
        self.assertNotIn(KEY[8:-4], lbl.text())                  # no se vuelve a enseñar
        self.assertTrue(field.isHidden() and not drop.isHidden())
        self.assertNotIn("la clave", todo.text())
        t, m = [g.rows[4].control.layout().itemAt(i).widget() for i in range(2)]
        t.setValue(0.5)
        m.setValue(5)
        self.assertEqual(BU.Budget(self.cfg).limits(), {"per_task": 0.5, "per_month": 5.0})
        self.assertEqual(todo.text(), "Falta: pasar la batería de un módulo.")
        page2 = AJ.Page("ai")                                    # con clave y topes, la batería dice cuánto antes de gastar
        TU.build_group(page2, self.s, self.cfg, AJ)
        bat = [r for r in page2.groups[-1].rows if r.key == "ai_trial_battery"][0]
        from PySide6.QtWidgets import QLabel
        self.assertIn("Como mucho", " ".join(x.text() for x in bat.findChildren(QLabel)))
        self.assertIn("pide «sí»", " ".join(x.text() for x in bat.findChildren(QLabel)))
        from ai_system import battery as BT
        plan = BT.cost_plan(self.cfg, "graphics", EN.provider_for(self.s, self.cfg))
        self.assertIn("Como mucho", plan["text"])
        self.assertLessEqual(plan["most"], 5.0)
        self.assertAlmostEqual(plan["most"], min(plan["cases"] * 0.5, 5.0))
        drop.click()
        self.assertFalse(KY.Keys(self.cfg).has("anthropic"))


    def test_battery_with_the_level_of_settings(self):
        """La batería se pasa con el nivel de Ajustes (el que usarán los encargos) y antes dice lo que costaría con
        cada uno; lo aprobado recuerda con cuál."""
        from ai_system import anthropic_api as AN
        from ai_system import battery as BT
        from ai_system import providers as PV
        BU.Budget(self.cfg).set_limits(0.5, 10.0)
        prov = AN.Anthropic(lambda: KEY)
        plan = BT.cost_plan(self.cfg, "graphics", prov, "cheap")
        self.assertEqual(plan["model"], "claude-haiku-5-5")
        self.assertEqual([x["tier"] for x in plan["levels"]], ["cheap", "balanced", "best"])
        self.assertLess(plan["levels"][0]["cost"], plan["levels"][2]["cost"])
        self.assertIn("Económico unos", plan["text"])
        self.assertIn("orientativo", plan["text"])
        self.assertEqual(BT.cost_plan(self.cfg, "graphics", prov, "best")["model"], "claude-opus-5-6")

        class Fake(PV.FakeProvider):
            id = "anthropic"
        f = Fake(fn=lambda req: PV.Turn(text="No sé.", stop=PV.END))
        f.models = {m: PV.Price(1.0, 5.0) for m in ("claude-haiku-5-5", "claude-opus-5-6")}
        rep = BT.run(self.cfg, "graphics", f, save=True, tier="cheap")
        self.assertEqual({r.model for r in f.requests}, {"claude-haiku-5-5"})   # el de Ajustes, no el más caro
        self.assertEqual((rep["model"], rep["tier"]), ("claude-haiku-5-5", "cheap"))
        self.assertEqual(BT.last(self.cfg, "graphics")["tier"], "cheap")


if __name__ == "__main__":
    unittest.main()
