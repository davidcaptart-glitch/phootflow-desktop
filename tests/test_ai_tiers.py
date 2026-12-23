"""Niveles de la IA (Económico de partida), el salto de precio por tokens, el comparador, el coste medido y el
contrato para un modelo local. Sin red."""
import tests._qt_env  # noqa: E402,F401

import os
import shutil
import tempfile
import time
import unittest

from PySide6.QtWidgets import QApplication

import ai_order as AO
from ai_system import anthropic_api as AN
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import keys as KY
from ai_system import order_service as OS
from ai_system import providers as PV
from ai_system import tiers as TI
from tests import test_ai_errand as TE
from tests.test_ai_order_service import Settings, poster_script, wait

APP = QApplication.instance() or QApplication([])


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


class Like(PV.FakeProvider):
    """El proveedor falso con los modelos y el salto de precio de Anthropic."""
    id = "anthropic"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.models = dict(AN.PRICES)
        self.long = dict(AN.LONG)
        self.default_model = "claude-opus-5-6"


class Local(PV.FakeProvider):
    """Cómo sería uno en el propio equipo: sin clave, sin coste, sin ver imágenes."""
    id = "local"
    local, needs_key, vision = True, False, False

    def destination(self):
        return "nadie: se queda en tu equipo"


class Tiers(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)
        os.environ[EN.TRIAL_ENV] = "1"
        self.s = Settings({EN.TRIAL_KEY: True})

    def tearDown(self):
        os.environ.pop(EN.TRIAL_ENV, None)
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_cheap_by_default_and_names(self):
        self.assertEqual(TI.get(Settings()), TI.CHEAP)
        self.assertEqual(TI.model_for("anthropic", TI.CHEAP), "claude-haiku-5-5")
        self.assertEqual(TI.model_for("openai", TI.CHEAP), "gpt-6-luna")
        s = EN.begin(self.cfg, "Un cartel para la fiesta", (), self.s, provider=Like(), battery_ok=lambda m: True)
        self.assertEqual((s.errand.model, s.errand.tier), ("claude-haiku-5-5", TI.CHEAP))
        name, small = TI.label("anthropic", TI.CHEAP, AN.PRICES)
        self.assertEqual(name, "Económico")
        self.assertIn("0,1 / 0,5 US$", small)

    def test_stays_below_haikus_price_jump(self):
        prov = Like([PV.Turn(text="Listo.", stop=PV.END)], tokens=None)
        e = ER.new_errand("x", [], "graphics", "anthropic", "claude-haiku-5-5")
        r = EN.make_runner(self.cfg, e, prov)
        big = b"\x89PNG" + b"0" * 120_000                         # imágenes que pesan
        e.messages = [PV.Msg(PV.USER, [PV.Text("encargo")])]
        for i in range(60):                                       # ≈ 100 000 tokens de imágenes
            e.messages.append(PV.Msg(PV.ASSISTANT, [PV.Call(f"c{i}", "look", {})]))
            e.messages.append(PV.Msg(PV.USER, [PV.Result(f"c{i}", "{}", False, PV.Image(big, 768, 768))]))
        r.run_here("sigue")
        imgs = [p for m in prov.requests[-1].messages for p in m.parts if isinstance(p, PV.Result) and p.image]
        self.assertEqual(len(imgs), 1)                            # solo la última miniatura
        self.assertLess(PV.rough_tokens(prov.requests[-1]), 100_000)

    @unittest.skipUnless(KY.available(), "sin DPAPI")
    def test_compare_and_measured_cost(self):
        KY.Keys(self.cfg).set("anthropic", "sk-ant-PRUEBA-NO-ES-UNA-CLAVE-123456")
        def billed():
            sc = poster_script()
            for t in sc:
                t.usage = PV.Usage(20_000, 1_000, 0, 0)
            return sc
        provs = [Like(billed()), Like(billed())]
        svc = OS.Service(self.cfg, self.s, provider_fn=lambda s, c: provs[0] if provs[0].script else provs[1],
                         battery_ok=lambda m: True)
        o = svc.start("Un cartel para la fiesta de Nochevieja de la sala")
        wait(o, AO.ASKING)
        o.send("answer", values={"hour": "23:00"})
        wait(o, AO.CHOOSING)
        o.send("choose", idea="1")
        self.assertTrue(wait(o, AO.DONE))
        title, small = o.state.delivery.cost                      # medido, aparte de las líneas
        self.assertTrue(title.startswith("Ha costado") and title.endswith("con Económico"))
        self.assertIn("claude-haiku-5-5 · ", small)
        self.assertIn("pasos", small)
        self.assertNotIn("Ha costado", " ".join(o.state.delivery.lines))
        o2 = svc.compare(o, TI.BALANCED)                           # el mismo encargo, como encargo nuevo
        self.assertEqual(o2.r.e.text, o.r.e.text)
        self.assertEqual(o2.r.e.model, "claude-sonnet-5-6")
        self.assertTrue(wait(o2, AO.DONE))                          # las mismas respuestas y la misma idea, solas
        self.assertEqual((o.state.compare_of, o2.state.compare_of), (o.r.e.id, o.r.e.id))
        rows = svc.comparison(o)
        self.assertEqual([r["tier"] for r in rows], ["Económico", "Equilibrado"])
        self.assertTrue(all(r["steps"] > 0 and "US$" in r["spent"] for r in rows))
        self.assertGreater(rows[1]["spent_value"], rows[0]["spent_value"])   # Equilibrado cuesta más, medido
        av = BU.Budget(self.cfg).averages()
        self.assertEqual(set(av), {TI.CHEAP, TI.BALANCED})
        self.assertEqual(av[TI.CHEAP]["n"], 1)

    def test_local_model_contract(self):
        p = Local([PV.Turn(stop=PV.TOOLS, calls=[TE.call("graphics__doc__new", size="Instagram cuadrado"),
                                                  TE.call("look")]),
                   PV.Turn(text="Hecho.", stop=PV.END)], price=PV.Price(0, 0, source="en tu equipo"))
        self.assertFalse(p.needs_key)
        e = ER.new_errand("x", [], "graphics", "local", "fake-1")
        r = EN.make_runner(self.cfg, e, p)
        r.run_here()
        imgs = [x for q in p.requests for m in q.messages for x in m.parts
                if isinstance(x, PV.Result) and x.image is not None]
        self.assertEqual(imgs, [])                                 # no ve imágenes: no se le mandan
        self.assertEqual(r.e.spent, 0.0)
        class NoTools(Local):
            tools = False
        s = EN.begin(self.cfg, "Un cartel para la fiesta", (), self.s, provider=NoTools(), battery_ok=lambda m: True)
        self.assertFalse(s.ok)
        self.assertIn("herramientas", s.reason)


if __name__ == "__main__":
    unittest.main()
