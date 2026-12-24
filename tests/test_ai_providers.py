"""Proveedores de IA (D-250): contrato común, conectores con un transporte falso (nunca red), clave y tope de gasto."""
import json
import os
import shutil
import tempfile
import unittest

from ai_system import anthropic_api as AA
from ai_system import budget as BU
from ai_system import keys as K
from ai_system import openai_api as OA
from ai_system import providers as PV

KEY = "sk-ant-PRUEBA-NO-ES-UNA-CLAVE-1234567890abcdef"


class FakeHTTP:
    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []

    def __call__(self, url, body, headers, timeout):
        self.sent.append((url, json.loads(json.dumps(body)), dict(headers)))
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _req(tools=True, image=False):
    parts = [PV.Text("Haz un cartel")]
    if image:
        parts.append(PV.Image(b"\x89PNG fake", 10, 10))
    return PV.Request(model="claude-opus-5-6", system="Eres la IA de PhootFlow.", messages=[PV.Msg(PV.USER, parts)],
                      tools=[PV.ToolSpec("graphics__doc__read", "Leer", {"type": "object", "properties": {}})]
                      if tools else [], max_output=2000, effort="medium")


class AnthropicTests(unittest.TestCase):
    def test_body_headers_and_tool_turn(self):
        ok = {"content": [{"type": "thinking", "thinking": "", "signature": "s"},
                          {"type": "text", "text": "Voy."},
                          {"type": "tool_use", "id": "toolu_1", "name": "graphics__doc__read", "input": {}}],
              "stop_reason": "tool_use", "model": "claude-opus-5-6",
              "usage": {"input_tokens": 100, "output_tokens": 20, "cache_creation_input_tokens": 600,
                        "cache_read_input_tokens": 0}}
        http = FakeHTTP([(200, {}, ok)])
        p = AA.Anthropic(lambda: KEY, transport=http, sleep=lambda s: None)
        t = p.send(_req(image=True))
        url, body, hdr = http.sent[0]
        self.assertEqual(hdr["anthropic-version"], "2026-10-21")
        self.assertEqual(hdr["authorization"], "Bearer " + KEY)
        self.assertNotIn("origin", hdr)
        self.assertNotIn("temperature", body)
        self.assertEqual(body["fallbacks"], "default")
        self.assertEqual(hdr["anthropic-beta"], AA.FALLBACK_BETA)
        self.assertEqual(body["output_config"], {"effort": "medium"})
        self.assertEqual(body["messages"][0]["content"][1]["source"]["media_type"], "image/png")
        self.assertEqual(t.stop, PV.TOOLS)
        self.assertEqual(t.calls[0].name, "graphics__doc__read")
        self.assertEqual(t.usage.cache_write, 600)
        # el turno vuelve tal cual (con el pensamiento) y el resultado va primero, con imagen
        req = _req()
        req.messages += [PV.Msg(PV.ASSISTANT, [t.raw]),
                         PV.Msg(PV.USER, [PV.Text("y esto"), PV.Result("toolu_1", "{}", image=PV.Image(b"x"))])]
        msgs = p.body(req)["messages"]
        self.assertEqual(msgs[1]["content"][0]["type"], "thinking")
        self.assertEqual(msgs[2]["content"][0]["type"], "tool_result")
        self.assertEqual(msgs[2]["content"][0]["content"][1]["type"], "image")

    def test_retries_and_errors_never_show_key(self):
        slept = []
        busy = (529, {"retry-after": "1"}, {"type": "error", "error": {"type": "overloaded_error", "message": "x"}})
        http = FakeHTTP([busy, busy, busy])
        p = AA.Anthropic(lambda: KEY, transport=http, sleep=slept.append)
        with self.assertRaises(PV.ProviderError) as cm:
            p.send(_req())
        self.assertEqual(cm.exception.kind, PV.OVERLOADED)
        self.assertEqual(len(http.sent), 3)                 # 1 + 2 reintentos
        self.assertEqual(slept, [1.0, 1.0])
        self.assertNotIn(KEY, str(cm.exception))
        cap = (429, {}, {"type": "error", "error": {"type": "rate_limit_error",
                                                    "details": {"error_code": "enforced_spend_limit_reached"}}})
        http = FakeHTTP([cap])
        with self.assertRaises(PV.ProviderError):
            AA.Anthropic(lambda: KEY, transport=http, sleep=slept.append).send(_req())
        self.assertEqual(len(http.sent), 1)                 # tope de gasto: no se reintenta
        http = FakeHTTP([(401, {}, {"error": {"type": "authentication_error"}})])
        with self.assertRaises(PV.ProviderError) as cm:
            AA.Anthropic(lambda: KEY, transport=http).send(_req())
        self.assertEqual(cm.exception.kind, PV.AUTH)

    def test_schema_failure_runs_nothing(self):
        r = {"content": [{"type": "tool_use", "id": "t", "name": "x", "input": {}}],
             "stop_reason": "schema_enforcement_failed", "usage": {}}
        t = AA.Anthropic(lambda: KEY, transport=FakeHTTP([(200, {}, r)])).send(_req())
        self.assertEqual(t.calls, [])

    def test_count_tokens(self):
        http = FakeHTTP([(200, {}, {"input_tokens": 1234})])
        n = AA.Anthropic(lambda: KEY, transport=http).count_tokens(_req())
        self.assertEqual(n, 1234)
        self.assertNotIn("max_tokens", http.sent[0][1])
        self.assertTrue(http.sent[0][0].endswith("/count_tokens"))

    def test_no_key_no_call(self):
        http = FakeHTTP([])
        with self.assertRaises(PV.ProviderError):
            AA.Anthropic(lambda: "", transport=http).send(_req())
        self.assertEqual(http.sent, [])


class OpenAITests(unittest.TestCase):
    def test_round_trip(self):
        out = {"status": "completed", "model": "gpt-6.3-astra",
               "output": [{"type": "reasoning", "id": "rs_1", "encrypted_content": "e"},
                          {"type": "function_call", "call_id": "c1", "name": "graphics__doc__read",
                           "arguments": "{\"page\": 0}"}],
               "usage": {"input_tokens": 500, "output_tokens": 40,
                         "input_tokens_details": {"cached_tokens": 300}}}
        http = FakeHTTP([(200, {}, out)])
        p = OA.OpenAI(lambda: "sk-x", transport=http)
        req = _req(image=True)
        req.model = "gpt-6.3-astra"
        t = p.send(req)
        _url, body, hdr = http.sent[0]
        self.assertIs(body["store"], False)
        self.assertIn("reasoning.encrypted_content", body["include"])
        self.assertTrue(body["input"][0]["content"][1]["image_url"].startswith("data:image/png;base64,"))
        self.assertEqual(t.calls[0].args, {"page": 0})
        self.assertEqual(t.stop, PV.TOOLS)
        self.assertEqual((t.usage.input, t.usage.cache_read), (200, 300))
        req.messages += [PV.Msg(PV.ASSISTANT, [t.raw]), PV.Msg(PV.USER, [PV.Result("c1", "{}", True)])]
        items = p.body(req)["input"]
        self.assertEqual([i.get("type") for i in items[1:]], ["reasoning", "function_call", "function_call_output"])
        self.assertTrue(items[-1]["output"][0]["text"].startswith("ERROR"))

    def test_quota_not_retried(self):
        http = FakeHTTP([(429, {}, {"error": {"code": "insufficient_quota"}})])
        with self.assertRaises(PV.ProviderError):
            OA.OpenAI(lambda: "sk-x", transport=http, sleep=lambda s: None).send(_req())
        self.assertEqual(len(http.sent), 1)


class KeysAndBudget(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    @unittest.skipUnless(K.available(), "sin DPAPI")
    def test_key_encrypted_masked_scrubbed(self):
        k = K.Keys(self.cfg)
        k.set("anthropic", KEY)
        with open(os.path.join(self.cfg, "ia", "claves.bin"), "rb") as f:
            self.assertNotIn(KEY.encode(), f.read())                # nunca en claro en el disco
        self.assertEqual(k.get("anthropic"), KEY)
        self.assertNotIn(KEY[5:-4], k.masked("anthropic"))
        self.assertEqual(k.scrub(f"fallo con {KEY} y sk-otra1234567890"), "fallo con [clave] y [clave]")
        with self.assertRaises(ValueError):
            k.set("anthropic", "con espacio")
        k.remove("anthropic")
        self.assertFalse(k.has("anthropic"))

    def test_budget(self):
        now = [1_800_000_000.0]
        b = BU.Budget(self.cfg, clock=lambda: now[0])
        self.assertFalse(b.allow(0, 0.01)[0])                       # sin topes no se llama a nadie
        b.set_limits(0.50, 5.0)
        price = AA.PRICES["claude-opus-5-6"]
        est = BU.estimate(price, 10_000, 2_000)                     # 0,04 + 0,04
        self.assertAlmostEqual(est, 0.08)
        self.assertTrue(b.allow(0.0, est)[0])
        ok, why = b.allow(0.45, est)
        self.assertFalse(ok)
        self.assertIn("tope", why)
        b.record(4.95)
        self.assertFalse(b.allow(0.0, est)[0])                      # el mes
        self.assertEqual(BU.estimate(None, 1, 1), float("inf"))
        self.assertFalse(b.allow(0, float("inf"))[0])
        cost = price.cost(PV.Usage(1000, 100, 600, 0))
        self.assertAlmostEqual(cost, (4000 + 2000 + 3000) / 1e6)

    def test_budget_two_orders_at_once(self):
        """Dos encargos (el comparador) apuntan gasto mientras la ventana lo lee: no se pierde ninguna suma y nadie se
        para por «Acceso denegado» (Windows no deja sustituir un archivo que otro hilo está leyendo)."""
        import threading
        b = BU.Budget(self.cfg)
        b.set_limits(1.0, 100.0)
        errors, stop = [], threading.Event()

        def write():
            try:
                for _ in range(60):
                    BU.Budget(self.cfg).record(0.01)
            except Exception as e:      # noqa: BLE001
                errors.append(e)

        def read():
            while not stop.is_set():
                try:
                    with open(b.path, encoding="utf-8") as f:   # como otro proceso que lo lee sin el candado
                        f.read()
                    BU.Budget(self.cfg).spent_month()
                except OSError:
                    pass
        readers = [threading.Thread(target=read) for _ in range(2)]
        writers = [threading.Thread(target=write) for _ in range(3)]
        for t in readers + writers:
            t.start()
        for t in writers:
            t.join()
        stop.set()
        for t in readers:
            t.join()
        self.assertEqual(errors, [])
        self.assertAlmostEqual(b.spent_month(), 1.8, places=6)
        self.assertEqual([n for n in os.listdir(os.path.dirname(b.path)) if n.endswith(".tmp")], [])

    def test_saving_while_someone_reads_it(self):
        """LIBRARY o GRAPHICS leen el diseño justo cuando el encargo lo guarda: espera y lo guarda (antes, en Windows,
        «Acceso denegado» paraba el encargo)."""
        import threading
        from ai_system import graphics_host as GH
        p = os.path.join(self.cfg, "d.json")
        GH.write_json(p, {"v": 1})
        f = open(p, encoding="utf-8")
        threading.Timer(0.2, f.close).start()
        GH.write_json(p, {"v": 2})
        f.close()
        with open(p, encoding="utf-8") as g:
            self.assertEqual(json.load(g), {"v": 2})
        self.assertEqual([n for n in os.listdir(self.cfg) if n.endswith(".tmp")], [])

    def test_haiku_long_price(self):
        p = AA.Anthropic(lambda: KEY)
        self.assertEqual(p.price_for("claude-haiku-5-5", 150_000).input, 0.50)
        self.assertEqual(p.price_for("claude-haiku-5-5", 1000).input, 0.10)


if __name__ == "__main__":
    unittest.main()
