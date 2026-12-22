"""`actions.bind.call` (fase 0.2 de la IA): parámetros comprobados con `actions.params` y resultado; `run` sigue
igual encima de ella y los oyentes del historial siguen viendo antes y después."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from actions import bind as AB  # noqa: E402
from actions import registry as REG  # noqa: E402
from actions.registry import Action  # noqa: E402

SCHEMA = {"n": {"type": "int", "min": 1, "max": 5, "required": True},
          "mode": {"type": "choice", "choices": ["a", "b"], "default": "a"}}


class Call(unittest.TestCase):
    def setUp(self):
        self.saved = (dict(AB._HANDLERS), dict(AB._PREPARE), list(AB._LISTENERS))
        REG.register(Action("graphics.zz.plain", "graphics", "Sin parámetros"))
        REG.register(Action("graphics.zz.withp", "graphics", "Con parámetros", params=SCHEMA))
        self.got = []
        self.seen = []
        AB.bind("graphics", {"graphics.zz.plain": lambda: self.got.append("plain") or 7,
                             "graphics.zz.withp": lambda n, mode: self.got.append((n, mode))})
        AB.add_listener(lambda aid, ph: self.seen.append((aid, ph)))

    def tearDown(self):
        AB._HANDLERS.clear(); AB._HANDLERS.update(self.saved[0])
        AB._PREPARE.clear(); AB._PREPARE.update(self.saved[1])
        AB._LISTENERS[:] = self.saved[2]
        for k in [k for k in REG._REGISTRY if ".zz." in k]:
            REG._REGISTRY.pop(k)

    def test_plain_and_run_unchanged(self):
        r = AB.call("graphics.zz.plain")
        self.assertEqual((r.ok, r.code, r.value), (True, "done", 7))
        self.assertIs(AB.run("graphics.zz.plain"), True)
        self.assertIs(AB.run("graphics.zz.nope"), False)
        self.assertEqual(AB.call("graphics.zz.nope").code, "unbound")
        self.assertEqual(self.seen, [("graphics.zz.plain", "before"), ("graphics.zz.plain", "after")] * 2)

    def test_params_checked_and_filled(self):
        r = AB.call("graphics.zz.withp", {"n": 3})
        self.assertTrue(r.ok)
        self.assertEqual(self.got, [(3, "a")])                       # default puesto
        for bad in ({}, {"n": 9}, {"n": 2, "mode": "z"}, {"n": 2, "x": 1}):
            r = AB.call("graphics.zz.withp", bad)
            self.assertEqual(r.code, "invalid_params", bad)
            self.assertTrue(r.problems)
        self.assertEqual(len(self.got), 1)                           # lo inválido no llega a la vista
        self.assertIs(AB.run("graphics.zz.withp"), False)            # exige n: run no la lanza

    def test_undeclared_params_rejected(self):
        r = AB.call("graphics.zz.plain", {"x": 1})
        self.assertEqual(r.code, "invalid_params")
        self.assertEqual(self.got, [])

    def test_prepare_only_external(self):
        prep = []
        AB.bind("graphics", {}, prepare=lambda: prep.append(1))
        AB.call("graphics.zz.plain")
        AB.call("graphics.zz.plain", external=False)
        self.assertEqual(prep, [1])

    def test_errors_propagate(self):
        def boom():
            raise RuntimeError("x")
        AB.bind("graphics", {"graphics.zz.plain": boom})
        with self.assertRaises(RuntimeError):
            AB.call("graphics.zz.plain")
        self.assertEqual(AB.running(), "")


if __name__ == "__main__":
    unittest.main()
