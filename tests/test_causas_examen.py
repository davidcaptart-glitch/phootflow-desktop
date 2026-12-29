import importlib.util
import os
import unittest

_spec = importlib.util.spec_from_file_location(
    "causas_examen", os.path.join(os.path.dirname(__file__), "..", "tools", "causas_examen.py"))
CE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CE)


def case(id, why, state="awaiting_validation", warnings=0, usable=False, bad=0):
    return {"id": id, "why": why, "state": state, "check_warnings": warnings, "usable": usable, "bad_calls": bad}


class CausasTest(unittest.TestCase):
    def test_principal_y_recuento(self):
        rep = {"total": 5, "usable": 1, "finished": 4, "bad_calls": 6, "cases": [
            case("a", ["no terminó: La comprobación: falta la fuente «X»", "falta «Nora»"], "stopped", bad=4),
            case("b", ["falta «14»"], bad=1),
            case("c", ["tamaño 1080.0×1080.0, no Post de LinkedIn", "falta «otoño»"], bad=1),
            case("d", [], warnings=4),
            case("e", [], usable=True)]}
        s = CE.classify(rep)
        self.assertEqual(s["failed"], 4)
        self.assertEqual(s["by_case"]["a"], ["font", "data"])
        self.assertEqual(s["first"], {"font": 1, "data": 1, "size": 1, "warnings": 1})
        self.assertEqual(s["seen"]["data"], 3)
        self.assertEqual(s["alone"], {"data": 1, "warnings": 1})
        self.assertEqual((s["bad_stopped"], s["bad_finished"]), (4, 2))
        self.assertIn("| falta algún dato pedido | 1 | 3 | 1 |", CE.text(s))


if __name__ == "__main__":
    unittest.main()
