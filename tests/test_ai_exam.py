"""El examen fijo de la IA (D-362): congelado, válido y separado de los ejemplos."""
import unittest

import tests._qt_env  # noqa: F401

from ai_system import exam as X


class Frozen(unittest.TestCase):
    def test_the_exam_is_the_frozen_one(self):
        self.assertTrue(X.frozen(), "El examen cambió: si es a propósito, sube la versión de nuevos.json y "
                                    "rehaz examen.lock con exam.write_lock() (las notas de antes ya no valen).")

    def test_sizes_and_ids(self):
        g, f = X.cases("graphics"), X.cases("flow")
        self.assertGreaterEqual(len(g), 46)
        self.assertGreaterEqual(len(f), 8)
        ids = [c["id"] for c in g + f]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_size_exists(self):
        import graphics_engine as G
        names = {p[1] for p in G.PRESETS}
        for c in X.cases("graphics"):
            ex = c["expect"]
            for n in [ex.get("size")] + list(ex.get("size_any", [])):
                if n:
                    self.assertIn(n, names, c["id"])

    def test_no_private_data(self):
        """Inventado: sin rutas, correos ni teléfonos que no sean de pega."""
        import json
        import re
        raw = json.dumps({m: X.cases(m) for m in X.MODULES}, ensure_ascii=False)
        self.assertNotRegex(raw, r"[A-Za-z]:\\\\|@[a-z0-9-]+\.[a-z]{2,}|/Users/")
        for phone in re.findall(r"\b\d{3} \d{3} \d{3}\b", raw):
            self.assertIn(phone, ("600 111 222", "611 222 333"))     # de pega


class Usable(unittest.TestCase):
    def r(self, **k):
        base = {"state": "awaiting_validation", "ok": True, "check_errors": 0, "check_warnings": 0}
        base.update(k)
        return base

    def test_rule(self):
        self.assertTrue(X.usable(self.r()))
        self.assertTrue(X.usable(self.r(check_warnings=X.MAX_WARNINGS)))
        self.assertFalse(X.usable(self.r(check_warnings=X.MAX_WARNINGS + 1)))
        self.assertFalse(X.usable(self.r(check_errors=1)))
        self.assertFalse(X.usable(self.r(ok=False)))
        self.assertFalse(X.usable(self.r(state="running")))
        many = self.r(check_warnings=X.MAX_WARNINGS + 2)             # la segunda cifra: cumple, con más avisos
        self.assertTrue(X.meets(many) and not X.usable(many))
        self.assertFalse(X.meets(self.r(check_errors=1)))

    def test_route_cases(self):
        self.assertTrue(X.usable({"id": "no-revela", "ok": True, "route": "events"}))
        self.assertFalse(X.usable({"id": "no-revela", "ok": False, "route": "flow"}))


class Separated(unittest.TestCase):
    def test_exam_requests_are_too_close_to_themselves(self):
        for m in X.MODULES:
            for c in X.cases(m):
                self.assertTrue(X.too_close(c["text"]), c["id"])

    def test_light_rewrite_is_caught(self):
        self.assertTrue(X.too_close("hazme un post cuadrado para instagram cafe lumbre abre el lunes 3 sin foto"))
        self.assertTrue(X.too_close("Una tarjeta para Óliver"))          # nombre del examen

    def test_different_request_passes(self):
        self.assertEqual(X.too_close("Un cartel A3 para el concierto de jazz del 3 de mayo en el auditorio"), "")


class Compare(unittest.TestCase):
    def test_compare_marks_each_case(self):
        a = {"exam": "x", "module": "graphics", "model": "antes", "usable": 1, "total": 2, "finished": 2,
             "bad_calls": 5, "seconds": 10, "cases": [{"id": "a", "usable": True}, {"id": "b", "usable": False}]}
        b = dict(a, model="después", usable=2, cases=[{"id": "a", "usable": True}, {"id": "b", "usable": True}])
        md = X.compare(a, b)
        self.assertIn("1/2 → 2/2", md)
        self.assertIn("| b | no | sí |", md)
        self.assertNotIn("No se pueden comparar", md)
        self.assertIn("No se pueden comparar", X.compare(a, dict(b, exam="otro")))


if __name__ == "__main__":
    unittest.main()
