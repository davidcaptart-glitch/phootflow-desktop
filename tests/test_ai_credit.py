"""Sin saldo y tope de la consola del proveedor: cada conector lo reconoce con los códigos de su documentación oficial
(leída el 23/12/2026) y el encargo lo dice así, no como «La clave no vale» ni «Sin conexión». Sin red."""
import tests._qt_env  # noqa: E402,F401

import os
import shutil
import tempfile
import unittest

import ai_order as AO
from ai_system import anthropic_api as AN
from ai_system import budget as BU
from ai_system import deepseek_api as DS
from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import openai_api as OA
from ai_system import order_service as OS
from ai_system import providers as PV
from tests import test_ai_errand as TE


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


class Answer:
    def __init__(self, status, error):
        self.status, self.error, self.calls = status, error, 0

    def __call__(self, url, body, headers, timeout):
        self.calls += 1
        return self.status, {}, {"error": self.error}


REQ = PV.Request(model="", system="s", messages=[PV.Msg(PV.USER, [PV.Text("hola")])], tools=[], max_output=10)


def kind_of(p, model):
    try:
        p.send(PV.Request(**dict(REQ.__dict__, model=model)))
    except PV.ProviderError as e:
        return e.kind
    return None


class ConnectorTests(unittest.TestCase):
    def test_anthropic(self):
        w = Answer(402, {"type": "billing_error", "message": "x"})
        self.assertEqual(kind_of(AN.Anthropic(lambda: "k", transport=w), "claude-haiku-5-5"), PV.CREDIT)
        self.assertEqual(w.calls, 1)                              # no se reintenta
        w = Answer(429, {"type": "rate_limit_error", "details": {"error_code": "enforced_spend_limit_reached"}})
        self.assertEqual(kind_of(AN.Anthropic(lambda: "k", transport=w), "claude-haiku-5-5"), PV.SPEND)
        self.assertEqual(w.calls, 1)
        w = Answer(401, {"type": "authentication_error"})
        self.assertEqual(kind_of(AN.Anthropic(lambda: "k", transport=w), "claude-haiku-5-5"), PV.AUTH)

    def test_openai(self):
        w = Answer(429, {"type": "insufficient_quota", "code": "credit_balance_exhausted"})
        self.assertEqual(kind_of(OA.OpenAI(lambda: "k", transport=w), "gpt-6-luna"), PV.CREDIT)
        self.assertEqual(w.calls, 1)
        w = Answer(429, {"type": "insufficient_quota", "code": "project_spend_limit_exceeded"})
        self.assertEqual(kind_of(OA.OpenAI(lambda: "k", transport=w), "gpt-6-luna"), PV.SPEND)

    def test_deepseek(self):
        w = Answer(402, {"message": "Insufficient Balance"})
        self.assertEqual(kind_of(DS.DeepSeek(lambda: "k", transport=w), "deepseek-flash"), PV.CREDIT)


class Boom(PV.FakeProvider):
    id, name = "openai", "OpenAI"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.models = dict(OA.PRICES)

    def send(self, req, *a, **k):
        raise PV.ProviderError(PV.CREDIT, "credit_balance_exhausted", status=429)


class ProblemTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_window_gets_credit_problem(self):
        p = Boom([])
        e = ER.new_errand("Un cartel", [], "graphics", "openai", "gpt-6-luna")
        r = EN.make_runner(self.cfg, e, p)
        r.run_here()
        self.assertEqual(e.problem, "credit")
        svc = OS.Service(self.cfg, None)
        o = OS.EngineOrder(svc, r)
        pr = o.state.problem
        self.assertEqual(o.state.phase, AO.PROBLEM)
        self.assertEqual(pr.kind, "credit")
        self.assertEqual(pr.title, "Te has quedado sin crédito en OpenAI")
        self.assertEqual(pr.left, "Lo hecho está guardado.")
        self.assertEqual([a[0] for a in pr.actions], ["resume", "undo"])
        if "url" in AO.Problem.__dataclass_fields__:
            self.assertEqual(pr.url, PV.BILLING["openai"])


if __name__ == "__main__":
    unittest.main()
