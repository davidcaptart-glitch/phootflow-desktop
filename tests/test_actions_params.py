"""Parámetros comunes de las acciones (actions.params) y campos de IA del registro (fase 0 · C1)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import actions as A  # noqa: E402
from actions import params as P  # noqa: E402
from actions import registry as REG  # noqa: E402
from actions.registry import Action  # noqa: E402
from academy import recipe as R  # noqa: E402

SCHEMA = {
    "detail": {"type": "int", "min": 1, "max": 10, "required": True, "label": "Detalle", "help": "Más = más nodos"},
    "mode": {"type": "choice", "choices": ["color", "bn"], "default": "color"},
    "smooth": {"type": "bool", "default": False},
    "name": {"type": "str", "max_len": 5},
    "amount": {"type": "number", "min": 0, "max": 1},
}


class Spec(unittest.TestCase):
    def test_good(self):
        self.assertEqual(P.spec_problems(SCHEMA), [])
        self.assertEqual(P.spec_problems({}), [])
        self.assertEqual(P.spec_problems(None), [])

    def test_bad(self):
        for bad in ({"x": {"type": "float"}}, {"x": {"type": "choice"}}, {"x": {"type": "str", "min": 1}},
                    {"x": {"type": "int", "min": 5, "max": 1}}, {"x": {"type": "int", "default": "a"}},
                    {"x": {"type": "bool", "colour": 1}}, {"1x": {"type": "bool"}}, {"x": "int"},
                    {"x": {"type": "choice", "choices": ["a", "a"]}}, {"x": {"type": "str", "max_len": 0}}):
            self.assertTrue(P.spec_problems(bad), bad)
        self.assertTrue(P.spec_problems(["x"]))


class Check(unittest.TestCase):
    def test_values(self):
        self.assertEqual(P.check(SCHEMA, {"detail": 3, "mode": "bn", "smooth": True, "amount": 0.5}), [])
        self.assertIn("falta el parámetro detail", P.check(SCHEMA, {}))
        self.assertIn("parámetro desconocido: x", P.check(SCHEMA, {"detail": 1, "x": 1}))
        for bad in ({"detail": 2.5}, {"detail": True}, {"detail": 11}, {"detail": 0}, {"detail": 1, "mode": "sepia"},
                    {"detail": 1, "smooth": "sí"}, {"detail": 1, "name": "demasiado"}, {"detail": 1, "amount": 2}):
            self.assertTrue(P.check(SCHEMA, bad), bad)
        self.assertTrue(P.check(SCHEMA, "detail=3"))

    def test_fill(self):
        self.assertEqual(P.fill(SCHEMA, {"detail": 2}), {"detail": 2, "mode": "color", "smooth": False})
        self.assertEqual(P.fill(SCHEMA, {"mode": "bn"})["mode"], "bn")

    def test_json_schema(self):
        js = P.json_schema(SCHEMA)
        self.assertEqual(js["required"], ["detail"])
        self.assertFalse(js["additionalProperties"])
        self.assertEqual(js["properties"]["detail"], {"type": "integer", "minimum": 1, "maximum": 10,
                                                      "description": "Detalle · Más = más nodos"})
        self.assertEqual(js["properties"]["mode"]["enum"], ["color", "bn"])
        self.assertEqual(js["properties"]["name"]["maxLength"], 5)
        self.assertEqual(P.json_schema({}), {"type": "object", "properties": {}, "additionalProperties": False})

    def test_recipes_use_the_same(self):
        a = Action("vector.zz.trace", "vector", "Calcar", params=SCHEMA)
        for vals in ({"detail": 3}, {}, {"detail": 2.5}, {"detail": 1, "x": 1}):
            self.assertEqual(R.check_params(a, vals), P.check(SCHEMA, vals))
        self.assertEqual(R.PARAM_TYPES, P.TYPES)


class Registry(unittest.TestCase):
    def tearDown(self):                      # lo registrado aquí no se queda en el registro común
        for k in [k for k in REG._REGISTRY if ".zz." in k]:
            REG._REGISTRY.pop(k)

    def test_builtin_still_valid_and_not_ai(self):
        acts = A.actions()
        self.assertGreater(len(acts), 400)
        for a in acts:
            self.assertEqual(P.spec_problems(a.params), [], a.id)
            self.assertIn(a.approval_level, ("execute", "confirm"))

    def test_register_rejects(self):
        for kw in ({"params": {"x": {"type": "nope"}}}, {"cost": "cloud"}, {"approval": "execute"},
                   {"approval": "never"}, {"ai": "sí"}, {"ai_doc": "x" * 401}, {"result": {"ok": 1}},
                   {"limits": {"max_files": 0}}, {"limits": {"max_files": True}}, {"ai": True, "kind": "gesture"}):
            with self.assertRaises(ValueError, msg=kw):
                A.register(Action("graphics.zz.bad" + str(abs(hash(str(kw))) % 10 ** 6), "graphics", "Mala", **kw))

    def test_defaults_unchanged(self):
        a = Action("graphics.zz.plain", "graphics", "Normal")
        self.assertEqual((a.ai, a.ai_doc, a.cost, a.external, a.approval, a.limits, a.result),
                         (False, "", "local", False, "", {}, {}))
        A.register(a)
        self.assertIs(A.get("graphics.zz.plain"), a)

    def test_risk_approval(self):
        def lvl(**kw):
            return Action("graphics.zz.r", "graphics", "R", **kw)
        self.assertEqual(lvl(effect="view").risk_approval, "execute")
        self.assertEqual(lvl(effect="none").risk_approval, "execute")
        self.assertEqual(lvl(effect="document", undo="history").risk_approval, "execute")
        self.assertEqual(lvl(effect="document", undo="snapshot").risk_approval, "confirm")
        self.assertEqual(lvl(effect="disk").risk_approval, "confirm")
        self.assertEqual(lvl(effect="destructive").risk_approval, "confirm")
        self.assertEqual(lvl(effect="view", external=True).risk_approval, "confirm")
        self.assertEqual(lvl(effect="view", cost="provider").risk_approval, "confirm")
        hard = lvl(effect="view", approval="confirm")
        self.assertEqual((hard.risk_approval, hard.approval_level), ("execute", "confirm"))

    def test_ai_tool_registers(self):
        a = A.register(Action("graphics.zz.tool", "graphics", "Herramienta", effect="document", undo="history",
                              ai=True, ai_doc="Cambia el color del texto elegido.",
                              params={"color": {"type": "str", "max_len": 9, "required": True}},
                              result={"changed": "si cambió algo"}, limits={"max_items": 50}))
        self.assertTrue(A.get(a.id).ai)
        self.assertEqual(A.get(a.id).approval_level, "execute")

    def test_rules(self):
        import approval as AP
        self.assertEqual(REG.CONFIRM_RULES, AP.FIXED_RULES)          # una sola lista de reglas fijas
        self.assertFalse(set(REG.CONFIRM_RULES) & set(REG.NEVER_RULES))
        a = Action("graphics.zz.share", "graphics", "Compartir", effect="view", rules=("share",))
        self.assertEqual((a.fixed_rules, a.risk_approval, a.never), (("share",), "confirm", False))
        b = Action("graphics.zz.x", "graphics", "X", effect="destructive", external=True, cost="provider")
        self.assertEqual(b.fixed_rules, ("delete", "cost", "external"))
        c = Action("graphics.zz.lic", "graphics", "Licencia", rules=("license",))
        self.assertTrue(c.never)
        A.register(c)                                                 # registrar sí; como herramienta, no
        for kw in ({"rules": ("nope",)}, {"rules": ["share"]}, {"rules": ("payment",), "ai": True}):
            with self.assertRaises(ValueError, msg=kw):
                A.register(Action("graphics.zz.r" + str(abs(hash(str(kw))) % 10 ** 6), "graphics", "R", **kw))
        self.assertEqual(Action("graphics.zz.plain2", "graphics", "P").rules, ())

    def test_ai_tools_declare_their_rules(self):
        """Hacia lo seguro: una herramienta de la IA que toca disco, borra, sale del equipo o cuesta dinero y no lo
        declara no se registra. Y ninguna de las registradas se lo salta."""
        bad = ({"effect": "destructive"}, {"effect": "view", "external": True}, {"effect": "view", "cost": "provider"},
               {"effect": "disk"}, {"effect": "destructive", "rules": ("share",)})
        for kw in bad:
            with self.assertRaises(ValueError, msg=kw):
                A.register(Action("graphics.zz.u" + str(abs(hash(str(kw))) % 10 ** 6), "graphics", "U", ai=True, **kw))
        good = ({"effect": "destructive", "rules": ("delete",)}, {"effect": "view", "external": True, "rules": ("external",)},
                {"effect": "disk", "approval": "confirm"}, {"effect": "disk", "rules": ("share",)},
                {"effect": "disk"} | {"ai": False})
        for i, kw in enumerate(good):
            kw = {"ai": True, **kw}
            A.register(Action(f"graphics.zz.g{i}", "graphics", "G", **kw))
        REG.load_builtin()
        self.assertEqual([a.id for a in A.actions() if a.ai and REG.undeclared_rules(a)], [])


if __name__ == "__main__":
    unittest.main()
