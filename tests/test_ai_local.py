"""La IA en el propio equipo (D-259, D-260), sin arrancar llama-server: transporte y servidor falsos.

- el conector habla el formato de OpenAI de llama-server, sin clave de proveedor y coste 0;
- la comprobación del equipo: solo sí o no; sin poder leer la tarjeta, no;
- el modelo pequeño va paso a paso: solo las herramientas del paso, parámetros comprobados antes de ejecutar, cada
  cambio con los avisos de la comprobación y un tope de intentos;
- el banco puntúa igual a cualquier proveedor.
"""
import tests._qt_env  # noqa: E402,F401

import json
import os
import shutil
import tempfile
import unittest

from PySide6.QtWidgets import QApplication

from ai_system import bench as BN
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import local_api as LA
from ai_system import local_check as LC
from ai_system import providers as PV
from ai_system import small as SM
from tests import test_ai_errand as TE

APP = QApplication.instance() or QApplication([])


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


class Srv:
    """Hace de LlamaServer sin arrancar nada."""
    cfg, url, key = "", "http://127.0.0.1:1", "clave-al-azar"

    def ensure(self):
        pass

    def touch(self):
        pass


def wire(script):
    """Transporte falso: responde con el guion en formato de OpenAI y guarda lo enviado."""
    sent = []

    def fn(url, body, headers, timeout):
        sent.append((url, body, headers))
        t = script.pop(0)
        msg = {"role": "assistant", "content": t.text}
        if t.calls:
            msg["tool_calls"] = [{"id": c.id, "type": "function", "function": {
                "name": c.name, "arguments": c.args if isinstance(c.args, str) else json.dumps(c.args)}}
                for c in t.calls]
        return 200, {"choices": [{"message": msg, "finish_reason": "tool_calls" if t.calls else "stop"}],
                     "usage": {"prompt_tokens": 1000, "completion_tokens": 50}}
    return fn, sent


class LocalTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_connector_openai_format_local_and_free(self):
        fn, sent = wire([PV.Turn(calls=[PV.Call("a1", "brief", {"facts": []})])])
        p = LA.Local(Srv(), self.cfg, transport=fn)
        self.assertTrue(p.local and not p.needs_key and p.small)
        self.assertEqual(p.destination(), "nadie: se queda en tu equipo")
        req = PV.Request(model=p.default_model, system="s", messages=[
            PV.Msg(PV.USER, [PV.Text("hola")]), PV.Msg(PV.ASSISTANT, [PV.Call("c0", "look", {})]),
            PV.Msg(PV.USER, [PV.Result("c0", "{}", False)])], tools=[PV.ToolSpec("brief", "d", {"type": "object"})])
        t = p.send(req)
        url, body, hdr = sent[0]
        self.assertEqual(url, "http://127.0.0.1:1/v1/chat/completions")
        self.assertEqual(hdr["authorization"], "Bearer clave-al-azar")
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user", "assistant", "tool"])
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual((t.stop, t.calls[0].name), (PV.TOOLS, "brief"))
        self.assertEqual(p.price(p.default_model).cost(t.usage), 0.0)

    def test_bad_json_arguments_become_a_clear_error(self):
        fn, _ = wire([PV.Turn(calls=[PV.Call("a1", "brief", "{no es json")])])
        t = LA.Local(Srv(), self.cfg, transport=fn).send(PV.Request(model="m", system="", messages=[]))
        self.assertIn("__invalid_json__", t.calls[0].args)

    def test_server_listens_only_on_loopback_with_a_key_file(self):
        s = LA.LlamaServer(self.cfg, idle=0)
        calls = {}

        class P:
            def __init__(self, args, **kw):
                calls["args"] = args
                keyfile = args[args.index("--api-key-file") + 1]
                with open(keyfile, encoding="ascii") as f:
                    calls["key_in_file"] = f.read().strip()
                calls["keyfile"] = keyfile

            def poll(self):
                return None

            def terminate(self):
                calls["stopped"] = True

            def wait(self, t=None):
                return 0
        os.environ[LA.ENV] = self.cfg
        try:
            for k in ("exe", "model"):
                os.makedirs(os.path.dirname(LA.files(self.cfg)[k]), exist_ok=True)
                open(LA.files(self.cfg)[k], "wb").close()
            import subprocess
            real, subprocess.Popen = subprocess.Popen, P
            s._wait_ready = lambda: None
            try:
                s.ensure()
            finally:
                subprocess.Popen = real
        finally:
            os.environ.pop(LA.ENV, None)
        a = calls["args"]
        self.assertEqual(a[a.index("--host") + 1], "127.0.0.1")
        self.assertNotIn(s.key, a)                                  # la clave nunca en la línea de órdenes
        self.assertEqual(calls["key_in_file"], s.key)
        self.assertFalse(os.path.exists(calls["keyfile"]))           # el archivo se borra en cuanto arranca
        self.assertIn("--no-webui", a)
        self.assertIn("--offline", a)
        s.stop()
        self.assertTrue(calls.get("stopped"))
        self.assertEqual(s.key, "")

    def test_check_is_yes_or_no(self):
        good = [LC.Gpu("AMD Radeon RX 6800", 16.0, 15.2)]
        v = LC.check(self.cfg, gpus=good, ram=32, disk=60)
        self.assertTrue(v.ok)
        self.assertEqual(v.title, "Va a ir bien")
        self.assertIn("provisionales", v.text)
        for gpus, ram, disk, why in (([], 32, 60, "No he podido leer"),
                                     ([LC.Gpu("X", 8.0, None)], 32, 60, "No he podido leer"),
                                     ([LC.Gpu("X", 8.0, 7.5)], 32, 60, "memoria de vídeo"),
                                     (good, 8, 60, "memoria"),
                                     (good, 32, 3, "disco")):
            v = LC.check(self.cfg, gpus=gpus, ram=ram, disk=disk)
            self.assertFalse(v.ok, why)
            self.assertEqual(v.title, "Tu equipo no llega")
            self.assertIn(why, v.text)
            self.assertIn("IA con clave", v.text)

    def test_small_model_goes_step_by_step(self):
        c = TE.call
        script = [
            PV.Turn(stop=PV.TOOLS, calls=[c("graphics__doc__new", size="Instagram cuadrado")]),   # no es del paso
            PV.Turn(stop=PV.TOOLS, calls=[c("brief", facts="mal")]),                              # esquema mal
            PV.Turn(stop=PV.TOOLS, calls=[c("brief", facts=[{"key": "what", "label": "Qué", "value": "Post",
                                                              "source": "said"}])]),
            PV.Turn(stop=PV.TOOLS, calls=[c("propose_ideas", ideas=[{"title": "A", "description": "a"},
                                                                    {"title": "B", "description": "b"}])]),
            PV.Turn(stop=PV.TOOLS, calls=[c("graphics__templates__list")]),
            PV.Turn(stop=PV.TOOLS, calls=[c("graphics__doc__new", size="Instagram cuadrado")]),
            PV.Turn(stop=PV.TOOLS, calls=[c("graphics__el__add_text", text="Hola", role="title")]),
            PV.Turn(stop=PV.TOOLS, calls=[c("finish", summary="Hecho.")]),
        ]
        p = PV.FakeProvider(script)
        p.small = True
        e = ER.new_errand("Un post", [], "graphics", "fake", "fake-1")
        r = EN.make_runner(self.cfg, e, p)
        r.run_here()
        self.assertEqual(r.e.state, ER.CHOOSING)
        self.assertEqual(r.e.bad_calls, 2)
        self.assertEqual({s.name for s in p.requests[0].tools}, set(SM.STAGES[SM.BRIEF]))
        res = [x.text for m in r.e.messages for x in m.parts if isinstance(x, PV.Result)]
        self.assertIn("En este paso no está", res[0])
        self.assertIn("Parámetros mal", res[1])
        self.assertIn("Ahora: Paso 2", p.requests[-1].system)
        r.run_here({"chosen": "A"})
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)
        tools3 = {s.name for s in p.requests[4].tools}
        self.assertIn("graphics__templates__list", tools3)
        self.assertNotIn("graphics__el__add_text", tools3)
        added = [x.text for m in r.e.messages for x in m.parts if isinstance(x, PV.Result)]
        self.assertTrue(any('"check"' in t and "Hola" in t or '"check"' in t for t in added[-3:]))

    def test_small_model_looks_at_three_templates_at_most(self):
        c = TE.call
        tid = next(iter(__import__("graphics_engine").TEMPLATES))
        script = [PV.Turn(stop=PV.TOOLS, calls=[c("graphics__templates__slots", template=tid)])
                  for _ in range(SM.PEEKS + 1)]
        script += [PV.Turn(stop=PV.TOOLS, calls=[c("graphics__doc__new", size="Instagram cuadrado")]),
                   PV.Turn(stop=PV.TOOLS, calls=[c("finish", summary="Hecho.")])]
        p = PV.FakeProvider(script)
        p.small = True
        e = ER.new_errand("Un post", [], "graphics", "fake", "fake-1")
        e.stage = SM.START
        r = EN.make_runner(self.cfg, e, p)
        r.run_here()
        res = [x.text for m in r.e.messages for x in m.parts if isinstance(x, PV.Result)]
        self.assertIn("Ya has mirado 3 plantillas", res[SM.PEEKS])
        self.assertNotIn("Ya has mirado", res[SM.PEEKS - 1])
        self.assertNotIn("graphics__page__use_template", {s.name for s in p.requests[-1].tools})   # ya rellenando

    def test_small_model_gives_up_after_the_cap(self):
        c = TE.call
        p = PV.FakeProvider([PV.Turn(stop=PV.TOOLS, calls=[c("brief", facts=1)]) for _ in range(SM.RETRIES + 2)])
        p.small = True
        r = EN.make_runner(self.cfg, ER.new_errand("x", [], "graphics", "fake", "fake-1"), p)
        r.run_here()
        self.assertEqual(r.e.state, ER.STOPPED)
        self.assertIn("no consigue", r.e.reason)

    def test_schema_errors(self):
        sch = {"type": "object", "required": ["a"], "properties": {
            "a": {"type": "integer", "minimum": 0}, "b": {"type": "string", "enum": ["x", "y"]},
            "c": {"type": "array", "maxItems": 1, "items": {"type": "string"}}}}
        self.assertEqual(SM.schema_errors(sch, {"a": 1, "b": "x", "c": ["z"]}), [])
        errs = SM.schema_errors(sch, {"b": "q", "c": [1, 2]})
        self.assertTrue(any("falta «a»" in x for x in errs))
        self.assertTrue(any("uno de" in x for x in errs))
        self.assertTrue(any("como mucho" in x for x in errs))
        self.assertEqual(SM.schema_errors(sch, {"a": True}), ["a debe ser integer"])

    def test_bench_has_thirty_and_scores_alike(self):
        cases = BN.load()["cases"]
        self.assertEqual(len(cases), 30)
        self.assertEqual(sorted({c["level"] for c in cases}), [1, 2, 3, 4, 5])
        self.assertEqual(BN.score({"state": "awaiting_validation", "ok": True}), 100)
        self.assertEqual(BN.score({"state": "awaiting_validation", "ok": False, "check_warnings": 2,
                                   "bad_calls": 1}), 40 + 13 + 12)
        self.assertEqual(BN.score({"state": "stopped", "ok": False}), 0)


if __name__ == "__main__":
    unittest.main()
