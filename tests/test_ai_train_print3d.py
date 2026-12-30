"""El profesor de IMPRESIÓN 3D (D-550, «hacer»): sus encargos salen utilizables con el motor de verdad y no se parecen al
examen."""
import tests._qt_env  # noqa: F401

import random
import unittest

import free_export as FE
from actions import registry as R
from ai_system import exam as X
from ai_system.train import build as B
from ai_system.train import print3d_teacher as P3

R.load_builtin()


class Print3dTeacher(unittest.TestCase):
    def setUp(self):
        self.addCleanup(FE.set_source, None)
        FE.set_source(lambda: None)

    def test_every_kind_comes_out_usable(self):
        res = B.generate(12, seed=3, print3d=1.0, print3d_focus={"pick": 3, "repair": 3, "send": 3})
        self.assertEqual(res["report"]["errands"], 12, res["report"]["rejected"])
        self.assertFalse([k for k in res["report"]["rejected"] if k != "repetida"])
        self.assertGreaterEqual(len([k for k in ("hollow", "lie", "repair", "gap", "pick", "send") if res["report"]["tags"].get(k)]), 4)

    def test_each_step_sees_only_its_past(self):
        res = B.generate(2, seed=4, print3d=1.0)
        by = {}
        for r in res["examples"]:
            by.setdefault(r["errand"], []).append(r)
        for recs in by.values():
            sizes = [len(r["messages"]) for r in recs]
            self.assertEqual(sizes, sorted(set(sizes)), sizes)          # cada paso, más largo que el anterior
            last = recs[-1]["messages"]
            finishes = [m for m in last if any(c["function"]["name"] == "finish" for c in m.get("tool_calls") or ())]
            self.assertEqual(len(finishes), 1)

    def test_nothing_like_the_exam(self):
        rng = random.Random(1)
        close = [s.text for s in (P3.make(rng) for _ in range(200)) if X.too_close(s.text)]
        self.assertLess(len(close), 10, close)                     # `build` descarta las que quedan

    def test_it_never_says_it_prints(self):
        rng = random.Random(2)
        for _ in range(50):
            s = P3.make(rng, {"send": 5})
            if s.kind == "send":
                t = P3.Teacher(s, rng)
                self.assertIn("no lo hago yo", t._summary())


if __name__ == "__main__":
    unittest.main()
