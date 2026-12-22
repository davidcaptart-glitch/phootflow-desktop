"""Niveles de la IA (`ai_system.levels`): lo fijo no baja nunca (reglas de CONFIRM y de «nunca»), Manual y lo no
confiable solo explican, Híbrido pregunta lo que cambia el documento, y la política y «Confía en esta tarea» solo
bajan lo que se puede bajar. Con el motor: `test_ai_tools.py`."""
import itertools
import unittest

import approval as AP
from actions import registry as REG
from actions.registry import Action
from ai_system import levels as L
from ai_system import tools as T

MODES = ("manual", "hybrid", "autonomous")
ORIGINS = ("user", "voice", "model", "template", "agent", "untrusted")


def act(**kw):
    return Action("graphics.zz.x", "graphics", "X", **kw)


VIEW = act(effect="view")
DOC = act(effect="document", undo="history")
DOC_NO_UNDO = act(effect="document")
DISK = act(effect="disk")
DESTR = act(effect="destructive")
SHARE = act(effect="view", rules=("share",))
EXTERNAL = act(effect="view", external=True)
PROVIDER = act(effect="document", undo="history", cost="provider")
HARD = act(effect="document", undo="history", approval="confirm")


def lvl(a, mode="autonomous", origin="user", policy=L.DEFAULT_POLICY, trusted=False):
    return L.decide(a, mode, origin, policy, trusted).level


class Fixed(unittest.TestCase):
    def test_lists(self):
        self.assertEqual(L.ALWAYS_CONFIRM, AP.FIXED_RULES)
        self.assertEqual(L.NEVER_RULES, REG.NEVER_RULES)

    def test_fixed_rules_always_confirm_whatever_else(self):
        for a in (SHARE, EXTERNAL, PROVIDER, DESTR):
            for mode, policy, trusted in itertools.product(("hybrid", "autonomous"), L.POLICIES, (False, True)):
                for origin in ("user", "voice", "model", "template", "agent"):
                    self.assertEqual(lvl(a, mode, origin, policy, trusted), L.CONFIRM, (a.rules, mode, policy))

    def test_never(self):
        for a in (act(rules=("license",)), Action("shell.ai.mode.hybrid", "shell", "Modo"),
                  Action("graphics.zz.delete_discards", "graphics", "Borrar"),
                  Action("graphics.zz.api_key", "graphics", "Clave")):
            for mode, origin in itertools.product(MODES, ORIGINS):
                self.assertEqual(lvl(a, mode, origin, "files", True), L.NEVER, a.id)
        self.assertFalse(L.is_never(Action("graphics.brand.apply_palette", "graphics", "Paleta")))   # «pay» no
        REG.load_builtin()
        self.assertFalse([a.id for a in REG.actions() if a.ai and L.is_never(a)])


class Modes(unittest.TestCase):
    def test_manual_and_untrusted_only_consult(self):
        for a in (VIEW, DOC, DISK, SHARE):
            self.assertEqual(lvl(a, mode="manual"), L.CONSULT)
            for mode in MODES:
                self.assertEqual(lvl(a, mode=mode, origin="untrusted"), L.CONSULT)

    def test_autonomous(self):
        self.assertEqual([lvl(a) for a in (VIEW, DOC, DOC_NO_UNDO, DISK, HARD)],
                         [L.EXECUTE, L.EXECUTE, L.CONFIRM, L.CONFIRM, L.CONFIRM])

    def test_hybrid_asks_before_changing(self):
        self.assertEqual(lvl(VIEW, "hybrid"), L.EXECUTE)
        self.assertEqual(lvl(DOC, "hybrid"), L.CONFIRM)
        self.assertEqual(lvl(DOC, "hybrid", trusted=True), L.EXECUTE)      # «Confía en esta tarea»
        self.assertEqual(lvl(DOC_NO_UNDO, "hybrid", trusted=True), L.CONFIRM)

    def test_agent_reads_but_asks_to_change(self):
        self.assertEqual(lvl(VIEW, origin="agent"), L.EXECUTE)
        self.assertEqual(lvl(DOC, origin="agent"), L.CONFIRM)

    def test_policy(self):
        self.assertEqual(lvl(DOC, policy="nothing"), L.CONFIRM)
        self.assertEqual(lvl(VIEW, policy="nothing"), L.EXECUTE)
        self.assertEqual(lvl(DISK, policy="files"), L.EXECUTE)
        self.assertEqual(lvl(DISK, trusted=True), L.EXECUTE)
        self.assertEqual(lvl(DESTR, policy="files", trusted=True), L.CONFIRM)

    def test_never_lower_than_the_action(self):
        """Ninguna combinación da menos que `approval_level` de la acción (salvo disco con permiso expreso)."""
        for a in (VIEW, DOC, DOC_NO_UNDO, DISK, DESTR, SHARE, EXTERNAL, PROVIDER, HARD):
            for mode, origin, policy, trusted in itertools.product(MODES, ORIGINS, L.POLICIES, (False, True)):
                got = lvl(a, mode, origin, policy, trusted)
                if a.approval_level == "confirm" and got == L.EXECUTE:
                    self.assertIs(a, DISK)
                    self.assertTrue(policy == "files" or trusted)


class WithEngine(unittest.TestCase):
    def setUp(self):
        self.h = type("H", (), {"v": 0, "token": lambda s: s.v, "rollback": lambda s, t: setattr(s, "v", t) or True,
                                "describe": lambda s: "doc"})()
        self.ran = []

        def ex(aid, p):
            self.ran.append(aid)
            self.h.v += 1
            return True
        self.eng = T.ToolEngine(execute=ex, history=lambda env: self.h)
        REG.register(Action("graphics.zz.doc", "graphics", "Doc", effect="document", undo="history", ai=True))

    def tearDown(self):
        for k in [k for k in REG._REGISTRY if ".zz." in k]:
            REG._REGISTRY.pop(k)

    def test_hybrid_trust_from_the_card(self):
        t = self.eng.task("hybrid")
        r = self.eng.call(t, "graphics.zz.doc")
        self.assertEqual(r.code, T.NEEDS_APPROVAL)
        view = AP.from_dict(r.approval)
        self.assertTrue(AP.can_trust(view))
        self.eng.answer(AP.response(view, "approve", trust=True))
        self.assertEqual(self.eng.call(t, "graphics.zz.doc", approval_id=r.approval_id).code, T.DONE)
        self.assertEqual(self.eng.call(t, "graphics.zz.doc").code, T.DONE)         # ya confía en esta tarea
        other = self.eng.task("hybrid")
        self.assertEqual(self.eng.call(other, "graphics.zz.doc").code, T.NEEDS_APPROVAL)   # solo en esa
        self.assertEqual(len(self.ran), 2)

    def test_engine_policy(self):
        from ai_system import levels as LV
        self.eng.level_of = LV.level_of("nothing")
        self.assertEqual(self.eng.call(self.eng.task("autonomous"), "graphics.zz.doc").code, T.NEEDS_APPROVAL)


if __name__ == "__main__":
    unittest.main()
