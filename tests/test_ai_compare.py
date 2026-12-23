"""Comparador de niveles del motor (D-263, IAChat7): qué niveles se ofrecen, repetir con las mismas respuestas y la
misma idea, «Te pregunta algo distinto», quedarse con uno y recuperar lo apartado. Sin red."""
import tests._qt_env  # noqa: E402,F401

import os
import shutil
import tempfile
import unittest

from PIL import Image
from PySide6.QtWidgets import QApplication

import ai_attachments as AA
import ai_order as AO
from ai_system import anthropic_api as AN
from ai_system import budget as BU
from ai_system import deepseek_api as DS
from ai_system import entry as EN
from ai_system import keys as KY
from ai_system import openai_api as OA
from ai_system import order_service as OS
from ai_system import providers as PV
from ai_system import tiers as TI
from tests import test_ai_errand as TE
from tests.test_ai_deepseek import ACK, Fake
from tests.test_ai_order_service import Settings, poster_script, wait

APP = QApplication.instance() or QApplication([])


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


def other_question():
    """Como el cartel, pero pregunta otra cosa."""
    sc = poster_script()
    q = sc[1].calls[0].args
    q["questions"] = [{"id": "tone", "text": "¿El fondo, con tu foto entera o solo una parte?",
                       "options": [{"value": "all", "label": "Entera"}, {"value": "part", "label": "Una parte"}]}]
    return sc


class Local(PV.FakeProvider):
    id = "local"
    local, needs_key = True, False


@unittest.skipUnless(KY.available(), "sin DPAPI")
class CompareTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)
        os.environ[EN.TRIAL_ENV] = "1"
        self.scripts = {}
        self.provs = {"anthropic": lambda: Fake("anthropic", AN.PRICES, False, self.scripts.get("anthropic",
                                                                                               poster_script)()),
                      "openai": lambda: Fake("openai", OA.PRICES, False, self.scripts.get("openai", poster_script)()),
                      "deepseek": lambda: Fake("deepseek", DS.PRICES, True, poster_script()),
                      "local": lambda: Local(poster_script(), price=PV.Price(0, 0))}
        self.have = {"anthropic", "openai"}
        self.st = Settings(dict(ACK, **{EN.PROVIDER_KEY: "anthropic"}))
        self.local = False
        self.svc = OS.Service(self.cfg, self.st, provider_fn=lambda s, c: self.provs["anthropic"](),
                              provider_of=lambda pid, c: self.provs[pid]() if pid in self.have else None,
                              battery_ok=lambda m: True, local_ok=lambda: self.local)

    def tearDown(self):
        os.environ.pop(EN.TRIAL_ENV, None)
        shutil.rmtree(self.cfg, ignore_errors=True)

    def first(self):
        o = self.svc.start("Un cartel inventado para una fiesta de Nochevieja")
        self.assertTrue(wait(o, AO.ASKING))
        o.send("answer", values={"hour": "22:00"})
        self.assertTrue(wait(o, AO.CHOOSING))
        o.send("choose", idea="2")
        self.assertTrue(wait(o, AO.DONE))
        return o

    def test_levels_offered(self):
        self.assertEqual(self.svc.tier(), "anthropic:cheap")
        ids = [x.id for x in self.svc.tiers()]
        self.assertEqual(ids[:3], ["anthropic:cheap", "anthropic:balanced", "anthropic:best"])
        self.assertIn("openai:cheap", ids)
        self.assertNotIn("deepseek:cheap", ids)                    # sin su clave
        self.assertNotIn("local:cheap", ids)                       # sin instalar o el equipo no llega
        cheap, best = self.svc.tiers()[0], self.svc.tiers()[2]
        self.assertEqual((cheap.name, cheap.ratio, cheap.model), ("Económico", 1.0, "claude-haiku-5-5"))
        self.assertIn("0,1 / 0,5 US$ por millón de tokens", cheap.small)
        self.assertEqual(best.warn, TI.NOTES["claude-opus-5-6"])
        self.assertGreater(best.ratio, 30)                         # Opus, unas 40 veces Haiku en un paso típico
        self.assertIn("Vuelve a salir lo mismo a ", best.out)
        self.assertIn("cuenta en tu tope", best.out)
        self.have |= {"deepseek", "local"}
        self.local = True
        lv = {x.id: x for x in self.svc.tiers()}
        self.assertEqual((lv["local:cheap"].tag, lv["local:cheap"].ratio), ("gratis", 0.0))
        self.assertIn("No sale nada", lv["local:cheap"].out)
        self.assertEqual(lv["deepseek:cheap"].tag, "solo pruebas")
        self.assertIn("deepseek:balanced", lv)
        self.assertNotIn("deepseek:best", lv)                      # el mismo modelo que «pro»
        st = Settings(dict(ACK, **{EN.PROVIDER_KEY: "anthropic", EN.NOTICE_KEY + "deepseek": False}))
        self.svc.settings = st
        self.assertNotIn("deepseek:cheap", [x.id for x in self.svc.tiers()])   # sin leer el aviso

    def test_deepseek_disabled_with_attachments(self):
        self.have.add("deepseek")
        p = os.path.join(self.cfg, "foto.png")
        Image.new("RGB", (64, 48), (200, 30, 30)).save(p)
        a = AA.read(p, self.cfg)
        lv = {x.id: x for x in self.svc.tiers([a])}
        self.assertFalse(lv["deepseek:cheap"].can)
        self.assertTrue(lv["deepseek:cheap"].why)
        self.assertIn("1 foto reducida", lv["anthropic:balanced"].out)

    def test_repeat_with_same_answers_and_idea(self):
        o = self.first()
        o2 = self.svc.compare(o, "openai:cheap")
        self.assertTrue(wait(o2, AO.DONE))
        msgs = [m.text for m in o2.state.log if m.who == "me"]
        self.assertIn("La misma idea que en el primero: «Cuenta atrás»", msgs)
        self.assertEqual(o2.r.e.model, "gpt-6-luna")
        self.assertEqual(o.state.compare_of, o.r.e.id)
        self.assertEqual(o2.state.compare_of, o.r.e.id)
        left = [x.id for x in self.svc.tiers(order=o)]
        self.assertNotIn("anthropic:cheap", left)
        self.assertNotIn("openai:cheap", left)
        self.assertIn("anthropic:balanced", left)
        rows = self.svc.comparison(o)
        self.assertEqual([r["model"] for r in rows], ["claude-haiku-5-5", "gpt-6-luna"])
        self.assertFalse(any(r["restore"] for r in rows))

    def test_asks_something_different(self):
        o = self.first()
        self.scripts["openai"] = other_question
        o2 = self.svc.compare(o, "openai:cheap")
        self.assertTrue(wait(o2, AO.ASKING))
        self.assertTrue(o2.r.e.differs)
        self.assertEqual([q.id for q in o2.state.questions], ["tone"])
        self.assertIn("Te pregunta algo distinto", " ".join(m.text for m in o2.state.log))
        o2.send("answer", values={"tone": "all"})                 # contesta la persona y sigue
        self.assertTrue(wait(o2, AO.CHOOSING))

    def test_keep_one_then_restore_the_other(self):
        o = self.first()
        o2 = self.svc.compare(o, "anthropic:balanced")
        self.assertTrue(wait(o2, AO.DONE))
        o.send("keep")
        self.assertTrue(wait(o, AO.KEPT))
        self.svc.discard_others(o)
        self.assertTrue(wait(o2, AO.UNDONE))
        row = [r for r in self.svc.comparison(o) if r["id"] == o2.r.e.id][0]
        self.assertEqual(row["phase"], AO.UNDONE)
        self.assertTrue(row["restore"])
        o2.send("restore")
        self.assertTrue(wait(o2, AO.DONE))                         # como estaba, sin gastar
        self.assertTrue(o2.state.pieces)
        self.assertIsNotNone(o2.preview("doc", 128))

    def test_unknown_level_says_why(self):
        o = self.first()
        with self.assertRaises(ValueError):
            self.svc.compare(o, "deepseek:cheap")                  # sin su clave


if __name__ == "__main__":
    unittest.main()
