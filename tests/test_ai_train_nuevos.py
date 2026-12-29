"""Ejemplos nuevos del 29-12-2026 (§8 de docs/ia_modelo_pequeno.md): el profesor escribe con graphics.page.write, copia
el dato que llega en la respuesta y hace varias páginas; todo ejecutado con las herramientas de verdad."""
import collections
import os
import random
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from ai_system import exam as X  # noqa: E402
from ai_system.train import build as B  # noqa: E402
from ai_system.train import requests as RQ  # noqa: E402


class NewKindsTest(unittest.TestCase):
    def test_requests(self):
        rng = random.Random(5)
        specs = [RQ.make(rng, {"respuesta": 3.0, "paginas": 4.0, "vaga": 3.0}) for _ in range(300)]
        ans = [s for s in specs if "respuesta" in s.tags]
        pages = [s for s in specs if "paginas" in s.tags]
        self.assertTrue(ans and pages)
        for s in ans:                       # el dato nuevo está en la respuesta y no en la petición
            self.assertIn(s.lines[-1], s.answer)
            self.assertNotIn(s.lines[-1], s.text)
            self.assertIn(s.lines[-1], s.case(1)["expect"]["texts_contain"])
        for s in pages:
            self.assertEqual(s.case(1)["expect"]["pages"], len(s.pages))
            self.assertFalse(any(ch.isdigit() for ch in s.text.split("»")[-1]))   # sin números sueltos al final

    def test_teacher_runs_them(self):
        res = B.generate(8, seed=1229, focus={"respuesta": 3.0, "paginas": 4.0, "vaga": 3.0})
        self.assertEqual(res["report"]["errands"], 8)
        calls = collections.Counter(c["function"]["name"] for r in res["examples"]
                                    for c in r["messages"][-1].get("tool_calls") or ())
        self.assertGreaterEqual(calls["graphics__page__write"], 8)
        self.assertGreater(calls["graphics__page__add"], 0)
        self.assertEqual(calls["finish"], 8)              # una sola vez cada uno: nada rechazado
        for r in res["examples"]:
            if r["step"] == 0:
                self.assertFalse(X.too_close(B._ask(r)))


if __name__ == "__main__":
    unittest.main()


class VisibleTemplateRuleTest(unittest.TestCase):
    """Con el interruptor de graphics_ai_templates encendido, el profesor no elige al azar: pide las plantillas de la
    medida con el título como `query` y toma la primera sin marcos de foto (29-12-2026)."""

    def test_teacher_takes_the_first_without_photos(self):
        import json
        import graphics_ai_templates as AT
        was = AT.ON
        AT.set_on(True)
        self.addCleanup(AT.set_on, was)
        res = B.generate(4, seed=4242)
        self.assertEqual(res["report"]["errands"], 4, res["report"]["rejected"])
        seen = 0
        for r in res["examples"]:
            call = (r["messages"][-1].get("tool_calls") or [None])[0]
            if not call or call["function"]["name"] != "graphics__templates__slots":
                continue
            listed = next(json.loads(m["content"]) for m in reversed(r["messages"])
                          if m.get("role") == "tool" and '"templates"' in str(m.get("content")))
            listed = listed.get("data", listed)
            first = next(t["name"] for t in listed["templates"] if t["photos"] == 0)
            self.assertEqual(json.loads(call["function"]["arguments"])["template"], first)
            seen += 1
        lists = [c for r in res["examples"] for c in r["messages"][-1].get("tool_calls") or ()
                 if c["function"]["name"] == "graphics__templates__list"]
        self.assertEqual(len(lists), 4)
        for c in lists:
            a = json.loads(c["function"]["arguments"])
            self.assertTrue(a["size"] and a["query"])
        self.assertGreater(seen, 0)
