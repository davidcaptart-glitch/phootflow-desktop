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
        self.assertEqual([r.key for r in g.rows], ["ai_trial", "ai_trial_model", "ai_trial_notice", "ai_trial_key", "ai_trial_budget",
                                                    "ai_trial_costs", "ai_trial_battery"])
        from ai_system import tiers as TI
        self.assertEqual(TI.get(self.s), TI.CHEAP)               # de partida, Económico
        self.assertEqual(g.rows[1].control.layout().itemAt(1).widget().currentText(), "Económico")
        g.rows[0].control.setChecked(True)
        self.assertTrue(EN.trial_on(self.s))
        self.assertTrue(g.rows[2].isHidden())                     # el aviso de DeepSeek, solo con DeepSeek
        box = g.rows[3].control
        lbl, field, save, drop = [box.layout().itemAt(i).widget() for i in range(4)]
        field.setText(KEY)
        save.click()
        self.assertEqual(field.text(), "")                       # no se queda en el campo
        self.assertTrue(KY.Keys(self.cfg).has("anthropic"))
        self.assertNotIn(KEY[8:-4], lbl.text())                  # no se vuelve a enseñar
        self.assertTrue(field.isHidden() and not drop.isHidden())
        t, m = [g.rows[4].control.layout().itemAt(i).widget() for i in range(2)]
        t.setValue(0.5)
        m.setValue(5)
        self.assertEqual(BU.Budget(self.cfg).limits(), {"per_task": 0.5, "per_month": 5.0})
        drop.click()
        self.assertFalse(KY.Keys(self.cfg).has("anthropic"))


if __name__ == "__main__":
    unittest.main()
