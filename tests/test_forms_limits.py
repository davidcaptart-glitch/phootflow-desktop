"""Medidas con límites (tanda 3): no se pasa de ellos ni tirando ni escribiendo, y el deslizador cambia la pieza."""
import unittest

from PySide6.QtTest import QTest
from PySide6.QtCore import Qt

import forms_limits_ui as LIM
from forms import doc as D
from forms import params as PA
from forms import sizes as SZ
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_combine import box


class Cuentas(unittest.TestCase):
    def part(self):
        p = D.new_part("Caja")
        D.set_param(p, "alto", 20)
        D.set_param(p, "pared", "alto / 10")
        return p

    def test_stays_inside(self):
        p = self.part()
        D.set_limits(p, "alto", 10, 40)
        D.set_param(p, "alto", 40)
        self.assertEqual(p["params"]["alto"], {"value": 40.0, "min": 10.0, "max": 40.0})
        for v, say in ((41, "va de 10 a 40, y quedaría en 41"), ("5 * 1,5".replace(",", "."), "quedaría en 7,5")):
            with self.assertRaisesRegex(PA.ParamError, say):
                D.set_param(p, "alto", v)
        self.assertEqual(p["params"]["alto"]["value"], 40)
        D.set_limits(p, "pared", 1.5)                                                    # la que sale de otra también manda
        with self.assertRaisesRegex(PA.ParamError, "«pared» no baja de 1,5, y quedaría en 1,2"):
            D.set_param(p, "alto", 12)
        D.set_limits(p, "alto")
        self.assertEqual(p["params"]["alto"], {"value": 40.0})
        self.assertEqual(D.clean_part(p)["params"]["pared"], {"expr": "alto / 10", "min": 1.5})

    def test_bad_limits(self):
        p = self.part()
        for lo, hi, say in ((30, 10, "menor"), (25, None, "no baja de 25"), (None, 15, "no pasa de 15")):
            with self.assertRaisesRegex(PA.ParamError, say):
                D.set_limits(p, "alto", lo, hi)
        self.assertEqual(p["params"]["alto"], {"value": 20.0})

    def test_steps(self):
        self.assertEqual((LIM.step_of(0, 40), LIM.step_of(10, 100), LIM.step_of(0, 1)), (0.1, 0.5, 0.005))
        self.assertEqual((LIM.value_at(3, 10, 40), LIM.value_at(999, 10, 40)), (10.3, 40))

    def test_sizes_keep_them(self):
        p = self.part()
        D.set_limits(p, "alto", 10, 40)
        SZ.add(p)
        with self.assertRaises(ValueError):
            SZ.set_value(p, p["sizes"]["now"], "alto", 50)


@unittest.skipUnless(P.HAS, P.WHY)
class Ventana(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:
        locals()[_n] = None

    def test_the_slider(self):
        w = self.w
        w.change("Caja", lambda p: (D.set_param(p, "alto", 20), box(p, 0, 0, 40, 30, "alto"))[1] and None, True)
        self.idle()
        w.select("")
        row = w.ui.limits["alto"]
        self.assertIsNone(row["slider"])
        self.assertFalse(row["lo"].isVisible())
        row["button"].click()
        self.assertTrue(row["lo"].isVisible())
        for k, t in (("lo", "10"), ("hi", "40")):
            e = w.ui.limits["alto"][k]
            e.setText(t)
            e.setModified(True)
            e.editingFinished.emit()
            self.idle()
        s = w.ui.limits["alto"]["slider"]
        self.assertTrue(w.ui.limits["alto"]["hi"].isVisible())
        self.assertEqual(s.value(), 100)
        s.setSliderDown(True)
        s.setValue(200)
        V.wait(400)
        self.assertEqual((w.part["params"]["alto"]["value"], w.ui.limits["alto"]["value"].text()), (20, "30"))      # mientras se tira, solo se ve
        s.setSliderDown(False)
        self.idle()
        self.assertAlmostEqual(w.s.shown["body"]["volume"], 40 * 30 * 30, 3)
        QTest.keyClick(w.ui.limits["alto"]["slider"], Qt.Key_Right)
        self.idle()
        self.assertAlmostEqual(w.part["params"]["alto"]["value"], 30.1)
        self.assertFalse(w.set_param("alto", "60"))
        self.assertAlmostEqual(w.part["params"]["alto"]["value"], 30.1)
        w.undo()
        self.idle()
        self.assertEqual(w.part["params"]["alto"]["value"], 30)


if __name__ == "__main__":
    unittest.main()
