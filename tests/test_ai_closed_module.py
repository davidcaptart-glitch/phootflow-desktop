"""La IA no abre un módulo cerrado (D-484): con la regla de un solo entorno, un encargo en un módulo que la licencia no
abre no empieza, ni al seguir uno de antes. Sin derechos que mirar o con el módulo abierto, como siempre."""
import unittest

import derechos as D
import entitlements as EN
from ai_system import entry as ENT


def _ent(gratuito):
    uso = D.uso({"derechos": {}}, {"gratuito": gratuito, "turnos": {"actual": gratuito}})
    return EN.Entitlements({}, {}, uso)


class IACerrada(unittest.TestCase):
    def test_modulo_cerrado(self):
        e = _ent("PF-PHO")                              # Photography gratuito: Graphics y Vector cerrados
        self.assertTrue(e.rule)
        for m in ("graphics", "vector"):
            why = ENT.closed_refusal(m, e)
            self.assertIn("la IA tampoco trabaja", why, m)
        self.assertEqual(ENT.closed_refusal("flow", e), "")      # Flow es de Photography: abierto (gratuita)

    def test_sin_elegir_todo_cerrado(self):
        e = _ent(None)
        for m in ("graphics", "vector", "flow"):
            self.assertTrue(ENT.closed_refusal(m, e), m)

    def test_sin_regla_y_sin_derechos(self):
        self.assertEqual(ENT.closed_refusal("graphics", None), "")
        self.assertEqual(ENT.closed_refusal("graphics", EN.Entitlements(None)), "")   # token v1: todo

    def test_runner_de_antes_no_sigue(self):
        from ai_system import errand as ER
        e = ER.new_errand("un cartel", "", "graphics", "x", "m")
        with self.assertRaises(PermissionError):
            ENT.make_runner("/no/existe", e, object(), ent=_ent("PF-PHO"))

    def test_begin_no_empieza(self):
        class Ajustes:                                   # la prueba encendida; el resto da igual: se para antes
            def value(self, k, d=None):
                return True
        r = ENT.begin("/no/existe", "hazme un cartel para la fiesta", settings=Ajustes(), ent=_ent("PF-PHO"),
                      battery_ok=lambda m: True)
        self.assertFalse(r.ok)                              # el enrutado ya lo da por cerrado, o lo frena la puerta
        self.assertIsNone(r.errand)


if __name__ == "__main__":
    unittest.main()
