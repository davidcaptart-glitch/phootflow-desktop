"""Llamadas del modelo local obligadas por el esquema (ai_system/tool_grammar.py), sin arrancar llama-server."""
import shutil
import tempfile
import unittest

from ai_system import budget as BU
from ai_system import local_api as LA
from ai_system import providers as PV
from ai_system import tool_grammar as TG

SCHEMA = {"type": "object", "properties": {
    "text": {"type": "string"}, "x": {"type": "number"}, "n": {"type": "integer"},
    "role": {"type": "string", "enum": ["title", "body"]}, "bold": {"type": "boolean"},
    "tags": {"type": "array", "items": {"type": "string"}}}, "required": ["text", "x"]}
TOOLS = [PV.ToolSpec("graphics__el__add_text", "Añade un texto", SCHEMA),
         PV.ToolSpec("graphics__doc__check", "Comprueba", {"type": "object", "properties": {}})]


class GrammarTests(unittest.TestCase):
    def test_grammar_names_tools_params_and_types(self):
        g = TG.grammar(TOOLS)
        self.assertIn('"<function=" "graphics__el__add_text"', g)
        self.assertIn('"<function=" "graphics__doc__check" ">\\n"  "</function>\\n"', g)
        self.assertIn('( "title" | "body" )', g)                       # el enum, nada más
        self.assertIn('"<parameter=" "x" ">\\n" ( json-number )', g)
        self.assertIn('"<parameter=" "n" ">\\n" ( int-value )', g)
        self.assertIn('"<parameter=" "bold" ">\\n" ( bool-value )', g)
        self.assertIn('"<parameter=" "tags" ">\\n" ( json-array )', g)
        self.assertTrue(g.startswith(f"root ::= [^<]{{0,{TG.PREFIX}}} call"))
        for line in g.strip().splitlines():                               # cada regla, definida una vez
            self.assertIn("::=", line)
        names = [l.split("::=")[0].strip() for l in g.strip().splitlines()]
        self.assertEqual(len(names), len(set(names)))

    def test_parse_reads_what_the_template_writes(self):
        out = ("Pongo el título.\n\n<tool_call>\n<function=graphics__el__add_text>\n<parameter=text>\nHola\nmundo\n"
               "</parameter>\n<parameter=x>\n10.5\n</parameter>\n<parameter=n>\n3\n</parameter>\n<parameter=role>\n"
               "title\n</parameter>\n<parameter=bold>\nTrue\n</parameter>\n<parameter=tags>\n[\"a\", \"b\"]\n"
               "</parameter>\n</function>\n</tool_call>\n<tool_call>\n<function=graphics__doc__check>\n</function>\n"
               "</tool_call>")
        text, calls = TG.parse(out, TOOLS)
        self.assertEqual(text, "Pongo el título.")
        self.assertEqual(calls[0], ("graphics__el__add_text", {"text": "Hola\nmundo", "x": 10.5, "n": 3,
                                                               "role": "title", "bold": True, "tags": ["a", "b"]}))
        self.assertEqual(calls[1], ("graphics__doc__check", {}))

    def test_a_text_that_looks_like_a_number_stays_text(self):
        out = "<tool_call>\n<function=graphics__el__add_text>\n<parameter=text>\n2026\n</parameter>\n</function>\n</tool_call>"
        self.assertEqual(TG.parse(out, TOOLS)[1][0][1], {"text": "2026"})


class Srv:
    url, key, cfg = "http://127.0.0.1:1", "clave", ""

    def ensure(self):
        pass

    def touch(self):
        pass


class LocalGrammarTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def req(self, parts=None):
        return PV.Request(model="m", system="s", messages=[PV.Msg(PV.USER, parts or [PV.Text("hola")])],
                          tools=TOOLS, max_output=300)

    def test_template_then_completion_with_grammar(self):
        sent = []

        def fn(url, body, headers, timeout):
            sent.append((url, body))
            if url.endswith("/apply-template"):
                return 200, {"prompt": "<|im_start|>user\nhola<|im_end|>\n<|im_start|>assistant\n"}
            return 200, {"content": "<tool_call>\n<function=graphics__doc__check>\n</function>\n</tool_call>",
                         "stop_type": "eos", "tokens_evaluated": 900, "tokens_predicted": 12}
        p = LA.Local(Srv(), self.cfg, transport=fn, grammar=True)
        t = p.send(self.req())
        self.assertEqual([u.rsplit("/", 1)[1] for u, _ in sent], ["apply-template", "completion"])
        self.assertEqual(sent[0][1]["tools"][0]["function"]["name"], "graphics__el__add_text")
        self.assertIn("root ::=", sent[1][1]["grammar"])
        self.assertEqual(sent[1][1]["n_predict"], 300)
        self.assertEqual((t.stop, t.calls[0].name, t.calls[0].args), (PV.TOOLS, "graphics__doc__check", {}))
        self.assertEqual((t.usage.input, t.usage.output), (900, 12))
        self.assertEqual((p.grammar_used, p.grammar_fallbacks), (1, 0))

    def test_without_template_goes_the_usual_way(self):
        sent = []

        def fn(url, body, headers, timeout):
            sent.append(url)
            if url.endswith("/apply-template"):
                return 404, {}
            return 200, {"choices": [{"message": {"content": "", "tool_calls": [{"id": "a", "type": "function",
                         "function": {"name": "graphics__doc__check", "arguments": "{}"}}]},
                         "finish_reason": "tool_calls"}], "usage": {}}
        p = LA.Local(Srv(), self.cfg, transport=fn, grammar=True)
        t = p.send(self.req())
        self.assertEqual([u.rsplit("/", 1)[1] for u in sent], ["apply-template", "completions"])
        self.assertEqual(t.calls[0].name, "graphics__doc__check")
        self.assertEqual(p.grammar_fallbacks, 1)

    def test_with_images_or_off_no_grammar(self):
        sent = []

        def fn(url, body, headers, timeout):
            sent.append(url)
            return 200, {"choices": [{"message": {"content": "vale"}, "finish_reason": "stop"}], "usage": {}}
        LA.Local(Srv(), self.cfg, transport=fn, grammar=True).send(self.req([PV.Image(b"png")]))
        LA.Local(Srv(), self.cfg, transport=fn).send(self.req())          # transporte de pruebas: apagada
        self.assertEqual(sent, ["http://127.0.0.1:1/v1/chat/completions"] * 2)

    def test_on_by_default_with_the_real_server(self):
        self.assertTrue(LA.Local(Srv(), self.cfg).grammar)
        self.assertFalse(LA.Local(Srv(), self.cfg, grammar=False).grammar)


if __name__ == "__main__":
    unittest.main()
