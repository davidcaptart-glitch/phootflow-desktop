"""Motor de herramientas de la IA (`ai_system.tools`), sin Qt: cada rechazo de los pasos 1–9, aprobaciones que solo
da la persona, punto de control y «Deshacer lo de la IA». Con la vista real: `test_ai_tools_views.py`."""
import unittest

import approval as AP
import actions as A
from actions import registry as REG
from actions.registry import Action
from ai_system import tools as T


class FakeHistory:
    """Un documento que es un número: cada acción lo cambia (o no)."""
    def __init__(self, value=0):
        self.value = value

    def token(self):
        return self.value

    def rollback(self, tok):
        self.value = tok
        return True

    def describe(self):
        return "Diseño de prueba"


class FakeEnt:
    def __init__(self, allowed=()):
        self.ok = set(allowed)

    def allowed(self, code):
        return code in self.ok


def reg(aid, **kw):
    a = Action("graphics.zz." + aid, "graphics", kw.pop("name", aid.capitalize()), **kw)
    return A.register(a)


class Base(unittest.TestCase):
    def setUp(self):
        self.h = FakeHistory()
        self.ran = []
        self.audit = []
        self.effects = {}

        def execute(aid, params):
            self.ran.append(aid)
            self.h.value += self.effects.get(aid, 1)
            return True
        self.eng = T.ToolEngine(execute=execute, history=lambda env: self.h,
                                audit=lambda e, d: self.audit.append((e, d)))
        reg("group", effect="document", undo="history", ai=True)
        reg("zoom", effect="view", ai=True)
        reg("mark", effect="document", ai=True)                         # sin Ctrl+Z → CONFIRM
        reg("share", effect="view", ai=True, rules=("share",))
        reg("closed", effect="document", undo="history")                 # sin ai
        reg("lic", effect="view", rules=("license",))                    # de «nunca»
        reg("withp", effect="document", undo="history", ai=True,
            params={"n": {"type": "int", "min": 1, "max": 5, "required": True}})

    def tearDown(self):
        for k in [k for k in REG._REGISTRY if ".zz." in k]:
            REG._REGISTRY.pop(k)


class Steps(Base):
    def test_execute_and_checkpoint(self):
        t = self.eng.task("autonomous")
        r = self.eng.call(t, "graphics.zz.group")
        self.assertEqual((r.ok, r.code, r.level, r.changed), (True, T.DONE, "execute", True))
        self.assertEqual(t.checkpoints, {"graphics": 0})
        self.eng.call(t, "graphics.zz.group")
        self.assertEqual((self.h.value, t.checkpoints), (2, {"graphics": 0}))     # el primer punto se queda

    def test_view_executes(self):
        r = self.eng.call(self.eng.task("autonomous"), "graphics.zz.zoom")
        self.assertEqual((r.code, r.changed), (T.DONE, False))

    def test_rejections_do_not_run(self):
        t = self.eng.task("autonomous")
        cases = {"graphics.zz.nope": T.UNKNOWN, "graphics.zz.closed": T.NOT_AI, "graphics.zz.lic": T.NEVER_CODE}
        for tool, code in cases.items():
            self.assertEqual(self.eng.call(t, tool).code, code, tool)
        self.assertEqual(self.eng.call(t, "graphics.zz.group", {"x": 1}).code, T.INVALID)
        self.assertEqual(self.eng.call(t, "graphics.zz.withp", {}).code, T.INVALID)
        self.assertEqual(self.ran, [])
        self.assertEqual(self.eng.call(t, "graphics.zz.withp", {"n": 2}).code, T.DONE)
        self.assertEqual(self.ran, ["graphics.zz.withp"])

    def test_never_even_if_marked(self):
        # una acción de «nunca» no se puede registrar con ai=True; si alguien la cuela, el motor la para igual
        a = Action("graphics.zz.pay", "graphics", "Pagar", rules=("payment",))
        REG._REGISTRY[a.id] = Action(a.id, a.env, a.name, rules=("payment",), ai=True)
        self.assertEqual(self.eng.call(self.eng.task("autonomous"), a.id).code, T.NEVER_CODE)
        self.assertEqual(self.ran, [])

    def test_blocked_by_licence(self):
        self.eng.ent = FakeEnt(allowed=())
        r = self.eng.call(self.eng.task("autonomous"), "graphics.zz.group")
        self.assertEqual(r.code, T.BLOCKED)
        self.assertIn("licencia", r.message)
        self.assertEqual(self.ran, [])

    def test_collab_denied(self):
        self.eng.collab = lambda a, t: (False, "Solo puedes comentar")
        r = self.eng.call(self.eng.task("autonomous"), "graphics.zz.group")
        self.assertEqual((r.code, r.message), (T.DENIED, "Solo puedes comentar"))
        self.assertEqual(self.ran, [])

    def test_manual_and_untrusted_only_consult(self):
        for t in (self.eng.task("manual"), self.eng.task("autonomous", origin="untrusted")):
            r = self.eng.call(t, "graphics.zz.zoom")
            self.assertEqual((r.code, r.level), (T.CONSULT_ONLY, "consult"))
        self.assertEqual(self.ran, [])

    def test_no_change_is_not_done(self):
        self.effects["graphics.zz.group"] = 0
        r = self.eng.call(self.eng.task("autonomous"), "graphics.zz.group")
        self.assertEqual((r.ok, r.code), (False, T.NO_CHANGE))

    def test_no_document_and_unavailable(self):
        self.h.value = None
        self.assertEqual(self.eng.call(self.eng.task("autonomous"), "graphics.zz.group").code, T.NO_DOCUMENT)
        self.h.value = 0
        self.eng._execute = lambda aid, p: False
        self.assertEqual(self.eng.call(self.eng.task("autonomous"), "graphics.zz.group").code, T.UNAVAILABLE)

        def boom(aid, p):
            raise RuntimeError("roto")
        self.eng._execute = boom
        self.assertEqual(self.eng.call(self.eng.task("autonomous"), "graphics.zz.group").code, T.FAILED)


class Approvals(Base):
    def ask(self, tool="graphics.zz.mark", task=None):
        t = task or self.eng.task("autonomous")
        r = self.eng.call(t, tool)
        self.assertEqual(r.code, T.NEEDS_APPROVAL)
        self.assertEqual(self.ran, [])
        return t, r

    def test_user_click_approves_once(self):
        t, r = self.ask()
        view = AP.from_dict(r.approval)
        self.assertEqual((view.level, view.action_id, view.reversible), ("confirm", "graphics.zz.mark", False))
        self.assertEqual(self.eng.answer(AP.response(view, "approve")), (True, ""))
        ok = self.eng.call(t, "graphics.zz.mark", approval_id=r.approval_id)
        self.assertEqual(ok.code, T.DONE)
        again = self.eng.call(t, "graphics.zz.mark", approval_id=r.approval_id)
        self.assertEqual(again.code, T.REJECTED)                 # una aprobación vale una vez
        self.assertEqual(self.ran, ["graphics.zz.mark"])

    def test_agent_or_model_never_approves(self):
        t, r = self.ask()
        resp = AP.response(AP.from_dict(r.approval), "approve")
        for by in ("agent", "model", "template"):
            ok, why = self.eng.answer(resp, by=by)
            self.assertFalse(ok, by)
        self.assertEqual(self.eng.call(t, "graphics.zz.mark", approval_id=r.approval_id).code, T.REJECTED)
        self.assertEqual(self.ran, [])

    def test_voice_only_without_fixed_rules_and_not_handsfree(self):
        t, r = self.ask("graphics.zz.share")
        resp = AP.response(AP.from_dict(r.approval), "approve")
        self.assertFalse(self.eng.answer(resp, via="voice")[0])               # compartir: siempre un clic
        t2, r2 = self.ask("graphics.zz.mark")
        resp2 = AP.response(AP.from_dict(r2.approval), "approve")
        self.assertFalse(self.eng.answer(resp2, via="voice", handsfree=True)[0])
        self.assertTrue(self.eng.answer(resp2, via="voice")[0])
        self.assertTrue(self.eng.answer(resp, via="click")[0])

    def test_approval_bound_to_tool_task_and_params(self):
        t, r = self.ask()
        self.eng.answer(AP.response(AP.from_dict(r.approval), "approve"))
        other = self.eng.task("autonomous")
        self.assertEqual(self.eng.call(other, "graphics.zz.mark", approval_id=r.approval_id).code, T.REJECTED)
        self.assertEqual(self.eng.call(t, "graphics.zz.share", approval_id=r.approval_id).code, T.REJECTED)
        self.assertEqual(self.ran, [])

    def test_reject_and_expiry(self):
        t, r = self.ask()
        self.eng.answer(AP.response(AP.from_dict(r.approval), "reject"))
        self.assertEqual(self.eng.call(t, "graphics.zz.mark", approval_id=r.approval_id).code, T.REJECTED)
        t2, r2 = self.ask()
        self.eng.clock = lambda: 10 ** 12                         # mucho después: caducada
        self.assertFalse(self.eng.answer(AP.response(AP.from_dict(r2.approval), "approve"))[0])
        self.assertEqual(self.ran, [])


class UndoAndAudit(Base):
    def test_undo_returns_to_checkpoint(self):
        self.h.value = 7
        t = self.eng.task("autonomous")
        for _ in range(3):
            self.eng.call(t, "graphics.zz.group")
        self.assertEqual(self.h.value, 10)
        self.assertEqual(self.eng.undo(t), [("graphics", True)])
        self.assertEqual((self.h.value, t.checkpoints), (7, {}))

    def test_audit_has_ids_and_facts_only(self):
        t = self.eng.task("autonomous")
        self.eng.call(t, "graphics.zz.group")
        self.eng.call(t, "graphics.zz.withp", {"n": 9})          # valor fuera de rango: no se guarda el valor
        tool_events = [d for e, d in self.audit if e == "tool"]
        self.assertEqual([d["code"] for d in tool_events], [T.DONE, T.INVALID])
        self.assertEqual(tool_events[1]["params"], ["n"])
        self.assertNotIn("9", str(tool_events[1]["params"]))
        self.assertEqual(tool_events[1]["phash"], T.params_hash({"n": 9}))

    def test_tools_listing(self):
        names = {d["id"]: d for d in self.eng.tools(envs={"graphics"})}
        self.assertIn("graphics.zz.group", names)
        self.assertNotIn("graphics.zz.closed", names)
        self.assertNotIn("graphics.zz.lic", names)
        self.assertEqual(names["graphics.zz.withp"]["parameters"]["required"], ["n"])
        self.eng.ent = FakeEnt(allowed=())
        self.assertFalse([d for d in self.eng.tools(envs={"graphics"}) if d["id"].startswith("graphics.zz.")])


if __name__ == "__main__":
    unittest.main()
