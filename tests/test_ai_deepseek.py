"""DeepSeek como tercer proveedor, solo pruebas y sin datos de clientes (D-258). Sin red: transporte falso.

Lo que se comprueba en la puerta de salida, no solo en la ventana: nada de fotos, miniaturas, logotipos, adjuntos ni
marca; el aviso antes de la primera vez; el precio de punta; y el comparador con Haiku, Luna, DeepSeek flash y pro.
"""
import tests._qt_env  # noqa: E402,F401

import json
import os
import shutil
import tempfile
import unittest

from PySide6.QtWidgets import QApplication

import ai_order as AO
from ai_system import anthropic_api as AN
from ai_system import budget as BU
from ai_system import deepseek_api as DS
from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import keys as KY
from ai_system import openai_api as OA
from ai_system import order_service as OS
from ai_system import providers as PV
from ai_system import tiers as TI
from tests import test_ai_errand as TE
from tests.test_ai_order_service import Settings, poster_script, wait

APP = QApplication.instance() or QApplication([])
ACK = {EN.TRIAL_KEY: True, EN.NOTICE_KEY + "deepseek": True}


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


def as_anthropic(turn: PV.Turn) -> dict:
    """Un turno del guion escrito como respondería la API (formato de Anthropic)."""
    content = ([{"type": "text", "text": turn.text}] if turn.text else []) + [
        {"type": "tool_use", "id": c.id, "name": c.name, "input": c.args} for c in turn.calls]
    return {"content": content, "stop_reason": "tool_use" if turn.calls else "end_turn", "model": "deepseek-flash",
            "usage": {"input_tokens": 9000, "output_tokens": 400, "cache_read_input_tokens": 20000,
                      "cache_creation_input_tokens": 0}}


class Wire:
    """Transporte falso: guarda lo que habría salido del equipo y responde con el guion."""

    def __init__(self, script):
        self.script = list(script)
        self.sent = []

    def __call__(self, url, body, headers, timeout):
        self.sent.append((url, json.loads(json.dumps(body)), dict(headers)))
        return 200, {}, as_anthropic(self.script.pop(0))


class Fake(PV.FakeProvider):
    def __init__(self, pid, prices, restricted=False, *a, **k):
        super().__init__(*a, **k)
        self.id = pid
        self.models = dict(prices)
        self.default_model = next(iter(prices))
        if restricted:
            self.restricted, self.vision, self.test_only, self.notice = True, False, True, DS.NOTICE


class DeepSeekTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)
        os.environ[EN.TRIAL_ENV] = "1"

    def tearDown(self):
        os.environ.pop(EN.TRIAL_ENV, None)
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_connector_speaks_the_documented_subset(self):
        wire = Wire([PV.Turn(text="Hola.", stop=PV.END)])
        p = DS.DeepSeek(lambda: "sk-PRUEBA-NO-ES-UNA-CLAVE", transport=wire)
        req = PV.Request(model="deepseek-flash", system="s", messages=[PV.Msg(PV.USER, [PV.Text("hola")])],
                         tools=[], max_output=100, effort="medium", cache=True)
        t = p.send(req)
        url, body, hdr = wire.sent[0]
        self.assertEqual(url, "https://api.deepseek.com/anthropic/v1/messages")
        self.assertNotIn("fallbacks", body)
        self.assertNotIn("cache_control", body)
        self.assertNotIn("anthropic-beta", hdr)
        self.assertEqual(hdr["authorization"], "Bearer sk-PRUEBA-NO-ES-UNA-CLAVE")
        self.assertIsNone(p.count_tokens(req))                    # no está documentado: no se usa
        # precio de punta: 9000 × 0,30 + 400 × 1,20 + 20000 × 0,006 por millón
        self.assertAlmostEqual(p.price("deepseek-flash").cost(t.usage), (9000 * .3 + 400 * 1.2 + 20000 * .006) / 1e6)
        self.assertTrue(p.test_only and p.restricted and not p.vision)
        self.assertIn("China", p.destination())

    def test_notice_first_and_no_attachments(self):
        p = DS.DeepSeek(lambda: "k")
        s = EN.begin(self.cfg, "Un cartel para la fiesta", (), Settings({EN.TRIAL_KEY: True}), provider=p,
                     battery_ok=lambda m: True)
        self.assertFalse(s.ok)
        self.assertIn("aviso", s.reason)
        s = EN.begin(self.cfg, "Un cartel para la fiesta", ["C:/fotos/novios.jpg"], Settings(ACK), provider=p,
                     battery_ok=lambda m: True)
        self.assertFalse(s.ok)                                    # se dice y se ofrece otro; nada recortado
        self.assertIn("Elige otro proveedor", s.reason)
        s = EN.begin(self.cfg, "Un cartel para la fiesta", (), Settings(ACK), provider=p, battery_ok=lambda m: True)
        self.assertTrue(s.ok)
        self.assertEqual(s.errand.model, "deepseek-flash")          # Económico

    def test_only_text_leaves_and_no_photo_or_brand(self):
        c = TE.call
        script = [PV.Turn(stop=PV.TOOLS, calls=[c("graphics__doc__new", size="Instagram cuadrado"), c("look"),
                                                c("graphics__el__add_photo", source="boda.jpg")]),
                  PV.Turn(text="Hecho.", stop=PV.END)]
        wire = Wire(script)
        p = DS.DeepSeek(lambda: "k", transport=wire)
        e = ER.new_errand("x", [], "graphics", "deepseek", "deepseek-flash")
        r = EN.make_runner(self.cfg, e, p)
        self.assertEqual(r.host.brand, {})                        # sin marca ni logotipos
        r.run_here("Un cartel inventado")
        blob = json.dumps([b for _u, b, _h in wire.sent], ensure_ascii=False)
        self.assertNotIn('"type": "image"', blob)                 # ni miniaturas
        res = [x for m in wire.sent[-1][1]["messages"] for x in m["content"] if x.get("type") == "tool_result"]
        texts = " ".join(x["content"][0]["text"] for x in res)
        self.assertIn("no ve imágenes", texts)
        self.assertIn("no se usan fotos", texts)

    def test_the_gate_stops_an_image_before_it_leaves(self):
        wire = Wire([PV.Turn(text="no debería llegar", stop=PV.END)])
        p = DS.DeepSeek(lambda: "k", transport=wire)
        e = ER.new_errand("x", [], "graphics", "deepseek", "deepseek-flash")
        r = EN.make_runner(self.cfg, e, p)
        e.messages = [PV.Msg(PV.USER, [PV.Text("hola"), PV.Image(b"\x89PNG", 1, 1)])]
        r.run_here("sigue")
        self.assertEqual(wire.sent, [])                           # no ha salido nada
        self.assertEqual(r.e.state, ER.STOPPED)
        self.assertIn("imagen", r.e.reason)
        e.messages = [PV.Msg(PV.USER, [PV.Text("hola")])]
        e.attachments = [{"id": "adj1"}]
        r.run_here("sigue")
        self.assertEqual(wire.sent, [])

    @unittest.skipUnless(KY.available(), "sin DPAPI")
    def test_compare_haiku_luna_flash_pro(self):
        """El mismo encargo inventado por Haiku, Luna, DeepSeek flash y DeepSeek pro, lado a lado."""
        def billed():
            sc = poster_script()
            for t in sc:
                t.usage = PV.Usage(20_000, 1_000, 0, 0)
            return sc
        provs = {"anthropic": lambda: Fake("anthropic", AN.PRICES, False, billed()),
                 "openai": lambda: Fake("openai", OA.PRICES, False, billed()),
                 "deepseek": lambda: Fake("deepseek", DS.PRICES, True, billed())}
        st = Settings(dict(ACK, **{EN.PROVIDER_KEY: "anthropic"}))
        svc = OS.Service(self.cfg, st, provider_fn=lambda s, c: provs["anthropic"](),
                         provider_of=lambda pid, c: provs[pid](), battery_ok=lambda m: True)

        def through(o):
            self.assertTrue(wait(o, AO.ASKING))
            o.send("answer", values={"hour": "23:00"})
            self.assertTrue(wait(o, AO.CHOOSING))
            o.send("choose", idea="1")
            self.assertTrue(wait(o, AO.DONE))

        o = svc.start("Un cartel inventado para una fiesta de Nochevieja")
        through(o)
        for tier, pid in ((TI.CHEAP, "openai"), (TI.CHEAP, "deepseek"), (TI.BALANCED, "deepseek")):
            through(svc.compare(o, tier, pid))
        rows = svc.comparison(o)
        self.assertEqual([r["model"] for r in rows],
                         ["claude-haiku-5-5", "gpt-6-luna", "deepseek-flash", "deepseek-v4-pro"])
        self.assertTrue(all(r["steps"] > 0 and r["spent_value"] > 0 for r in rows))
        self.assertTrue(all(r["piece"] == "doc" for r in rows))

    def test_ajustes_shows_the_notice(self):
        from PySide6.QtCore import QSettings
        import app_settings_ui as AJ
        from ai_system import trial_ui as TU
        s = QSettings(os.path.join(self.cfg, "s.ini"), QSettings.IniFormat)
        s.setValue(EN.PROVIDER_KEY, "deepseek")
        page = AJ.Page("ai")
        TU.build_group(page, s, self.cfg, AJ)
        row = [r for r in page.rows() if r.key == "ai_trial_notice"][0]
        self.assertFalse(row.isHidden())
        self.assertFalse(EN.notice_ok(s, DS.DeepSeek(lambda: "")))
        row.control.layout().itemAt(1).widget().setChecked(True)
        self.assertTrue(EN.notice_ok(s, DS.DeepSeek(lambda: "")))


if __name__ == "__main__":
    unittest.main()
