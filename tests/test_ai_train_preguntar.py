"""Preguntar antes de empezar y la ayuda de la mascota (§11 de docs/ia_modelo_pequeno.md). Sin red ni fotos."""
import json
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FONTS)

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication(sys.argv)

import actions as A  # noqa: E402
from ai_system.train import build as B, help_teacher as H, requests as RQ  # noqa: E402

A.load_builtin()


def errands(rows):
    by = {}
    for r in rows:
        by.setdefault(r["errand"], []).append(r)
    return by


class Ask(unittest.TestCase):
    def test_the_case_says_when_to_ask(self):
        s = RQ.make(random.Random(1))
        s.ask = "date"
        self.assertEqual(s.case(1)["expect"]["asked_min"], 1)
        s.ask, s.vague = "never", False
        self.assertEqual(s.case(1)["expect"]["asked_max"], 0)

    def test_missing_date_is_asked_and_a_said_use_is_not(self):
        res = B.generate(10, seed=99, focus={"falta-dato": 5, "sin-preguntar": 5, "vaga": 3})
        got = {"falta-dato": 0, "sin-preguntar": 0}
        for rows in errands(res["examples"]).values():
            tags, last = rows[0]["tags"], rows[-1]["messages"]
            briefs = [json.loads(c["function"]["arguments"]) for m in last if m["role"] == "assistant"
                      for c in m.get("tool_calls") or () if c["function"]["name"] == "brief"]
            asked = any(b.get("questions") for b in briefs)
            if "falta-dato" in tags:
                got["falta-dato"] += 1
                self.assertTrue(asked)
                text = last[1]["content"][0]["text"] if isinstance(last[1]["content"], list) else last[1]["content"]
                self.assertNotRegex(text.split("\n")[1], r"\d")             # en la petición no va la fecha
            if "sin-preguntar" in tags:
                got["sin-preguntar"] += 1
                self.assertFalse(asked)
        self.assertTrue(all(got.values()), got)


class Help(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = H._store()

    def test_answers_only_with_what_the_tool_gave(self):
        res = H.generate(25, seed=3, store=self.store)
        self.assertEqual(res["report"]["errands"], 25)
        for rows in errands(res["examples"]).values():
            first, last = rows
            self.assertEqual(first["messages"][-1]["tool_calls"][0]["function"]["name"], "phootflow_help")
            got = json.loads(last["messages"][-2]["content"])
            self.assertEqual(last["messages"][-1]["content"], H.reply(got))
            self.assertTrue(last["messages"][-1]["content"].startswith(got["text"]))

    def test_made_up_functions_are_not_known(self):
        import assistant_help as AH
        res = H.generate(40, seed=5, store=self.store)
        self.assertGreater(res["report"]["no-lo-sabe"] + res["report"]["dudas"], 0)
        known = [u for u in H.UNKNOWN if AH.ask(u, "", self.store).knows]
        self.assertEqual(known, [], "PhootFlow ya las encuentra: quítalas de UNKNOWN")

    def test_held_out_set_never_overlaps(self):
        train = H.generate(30, seed=11, store=self.store)
        held = H.generate(15, seed=12, apartado=True, store=self.store)
        q = lambda res: {json.loads(r["messages"][2]["tool_calls"][0]["function"]["arguments"])["query"]  # noqa: E731
                         for r in res["examples"] if r["step"] == 0}
        self.assertFalse(q(train) & q(held))


if __name__ == "__main__":
    unittest.main()
