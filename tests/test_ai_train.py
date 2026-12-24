"""Ejemplos de entrenamiento (D-362): inventados, validados con el encargo de verdad y separados del examen."""
import json
import random
import unittest

import tests._qt_env  # noqa: F401

from ai_system import exam as X
from ai_system.train import requests as RQ


class Requests(unittest.TestCase):
    def test_same_seed_same_requests(self):
        a = [RQ.make(random.Random(5)).text for _ in range(3)]
        b = [RQ.make(random.Random(5)).text for _ in range(3)]
        self.assertEqual(a, b)

    def test_varied_and_valid_sizes(self):
        import graphics_engine as G
        names = {p[1] for p in G.PRESETS}
        rng = random.Random(1)
        specs = [RQ.make(rng) for _ in range(400)]
        self.assertTrue(all(s.size in names for s in specs))
        self.assertGreater(len({s.size for s in specs}), 15)
        self.assertGreater(sum("faltas" in s.tags for s in specs), 100)
        self.assertGreater(sum(s.vague for s in specs), 20)
        self.assertGreater(sum(bool(s.cannot) for s in specs), 20)
        self.assertGreater(len({s.text for s in specs}), 390)

    def test_typos_leave_quoted_text_alone(self):
        rng = random.Random(3)
        for _ in range(50):
            t = RQ.typo("Haz un cartel con «Fiesta de verano» para el sábado", rng, 3)
            self.assertIn("«Fiesta de verano»", t)

    def test_never_like_the_exam(self):
        """Lo que el generador da casi nunca se parece al examen; y lo que se parece, build lo descarta."""
        rng = random.Random(2)
        close = sum(bool(X.too_close(RQ.make(rng).text)) for _ in range(500))
        self.assertLess(close, 25)

    def test_no_exam_names_in_the_generator(self):
        names = X._exam_index()[1]
        self.assertFalse({X._fold(n) for n in RQ.NAMES} & names)


class Build(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        from ai_system.train import build as B
        cls.B = B
        cls.res = B.generate(3, seed=11)

    def test_kept_errands_are_usable_and_well_formed(self):
        ex = self.res["examples"]
        self.assertEqual(len({r["errand"] for r in ex}), 3)
        for r in ex:
            self.assertEqual(r["messages"][0]["role"], "system")
            last = r["messages"][-1]
            self.assertEqual(last["role"], "assistant")
            self.assertTrue(last.get("tool_calls"))
            names = {t["function"]["name"] for t in r["tools"]}
            for c in last["tool_calls"]:
                self.assertIn(c["function"]["name"], names)          # solo herramientas del paso
                json.loads(c["function"]["arguments"])
        finals = [r for r in ex if r["messages"][-1]["tool_calls"][0]["function"]["name"] == "finish"]
        self.assertEqual(len(finals), 3)

    def test_nothing_private(self):
        raw = json.dumps(self.res["examples"], ensure_ascii=False)
        self.assertNotRegex(raw, r"[A-Za-z]:\\\\|/Users/|AppData|phootflow_")
        self.assertNotIn("image_url", raw)                            # sin imágenes

    def test_none_like_the_exam(self):
        for r in self.res["examples"]:
            if r["step"] == 0:
                ask = next(m for m in r["messages"] if m["role"] == "user")["content"]
                ask = ask if isinstance(ask, str) else " ".join(p.get("text", "") for p in ask)
                self.assertEqual(X.too_close(ask.split("\n", 1)[-1]), "")

    def test_report(self):
        rep = self.res["report"]
        self.assertEqual(rep["errands"], 3)
        self.assertIn("Variedad", self.B.report_md(rep))


if __name__ == "__main__":
    unittest.main()
