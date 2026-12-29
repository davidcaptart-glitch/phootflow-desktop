"""Práctica de noche (ai_system/train/practice.py): se guarda lo que el propio modelo hace bien; si no, el profesor
de PhootFlow. Sin modelo de verdad: el «modelo» es un proveedor falso."""
import os
import random
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from ai_system import providers as PV  # noqa: E402
from ai_system.train import practice as PR  # noqa: E402
from ai_system.train import requests as RQ  # noqa: E402
from ai_system.train import teacher as TC  # noqa: E402


def small(fn):
    p = PV.FakeProvider(fn=fn)
    p.small = True
    p.id, p.default_model = "local", "pc"
    p.models = {"pc": PV.Price(0.0, 0.0, 0.0, 0.0, "en tu equipo")}
    return p


class PracticeTest(unittest.TestCase):
    def test_own_success_is_kept_as_own(self):
        spec = RQ.make(random.Random(7))
        teacher = TC.Teacher(spec, random.Random(1))      # un «modelo» que hace lo mismo que el profesor
        real = RQ.make
        RQ.make = lambda r, focus=None: spec
        try:
            res = PR.practice(1, small(teacher), seed=7, attempts=2)
        finally:
            RQ.make = real
        self.assertEqual(res["report"]["errands"], 1)
        self.assertEqual({r["source"] for r in res["examples"]}, {"propio"})
        self.assertEqual(res["report"]["first_success_at"], {"1": 1})

    def test_failures_are_fixed_by_the_teacher(self):
        tries = []

        def fn(req):                       # un «modelo» que nunca hace nada útil
            tries.append(1)
            return PV.Turn(text="No sé.")
        res = PR.practice(1, small(fn), seed=11, attempts=2)
        self.assertEqual(res["report"]["errands"], 1)
        self.assertEqual({r["source"] for r in res["examples"]}, {"profesor"})
        self.assertTrue(tries)
        self.assertFalse(any("AppData" in str(r) for r in res["examples"]))

    def test_per_night(self):
        self.assertGreater(PR.per_night(7), PR.per_night(7, success=0.0))
        self.assertEqual(PR.per_night(1, attempts=1, seconds=60), 60)


if __name__ == "__main__":
    unittest.main()
