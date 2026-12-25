"""El ciclo diario del modelo propio (D-362): qué se refuerza, el juego apartado y el registro."""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401

from ai_system import exam as X
from ai_system.train import daily as D


class Focus(unittest.TestCase):
    def test_from_exam_uses_types_never_texts(self):
        g = X.cases("graphics")
        vague = next(c for c in g if c["expect"].get("asked_min"))
        cannot = next(c for c in g if c["expect"].get("says_cannot"))
        ok = g[0]
        rep = {"cases": [{"id": vague["id"], "usable": False}, {"id": cannot["id"], "usable": False},
                         {"id": ok["id"], "usable": True}]}
        f = D.focus_from_exam(rep)
        self.assertGreater(f["vaga"], 1)
        self.assertGreater(f["no-puede"], 1)
        self.assertTrue(all(isinstance(v, float) for v in f.values()))
        self.assertFalse(any(vague["text"][:15] in k for k in f))

    def test_from_kaggle_boosts_the_weak(self):
        f = D.focus_from_kaggle({"apartado": {"by_tag": {"vaga": 0.4, "faltas": 0.9, "Póster A3": 0.8}}})
        self.assertIn("vaga", f)
        self.assertNotIn("faltas", f)
        self.assertEqual(D.focus_from_kaggle({}), {})

    def test_focus_changes_the_mix(self):
        import random
        from ai_system.train import requests as RQ
        base = sum(RQ.make(random.Random(i)).vague for i in range(300))
        more = sum(RQ.make(random.Random(i), {"vaga": 3.0}).vague for i in range(300))
        self.assertGreater(more, base * 1.8)


class Log(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def rep(self, day, kept, after):
        return {"day": day, "mode": "dia", "train_new_turns": 1300, "train_turns": 1700, "hours": 3.7,
                "best_before": 0.5, "apartado": {"score": after}, "kept": kept, "lora_mb": 40}

    def test_record_and_stall(self):
        D.record(self.cfg, self.rep("2026-12-24", True, 0.6))
        self.assertEqual(D.advice(D.log(self.cfg)), "")
        D.record(self.cfg, self.rep("2026-12-25", False, 0.58))
        self.assertEqual(D.advice(D.log(self.cfg)), "")
        D.record(self.cfg, self.rep("2026-12-26", False, 0.55))
        self.assertIn("sin mejorar", D.advice(D.log(self.cfg)))
        self.assertIn("| 2026-12-26 |", D.table_md(D.log(self.cfg)))

    def test_same_day_twice_keeps_one_row(self):
        D.record(self.cfg, self.rep("2026-12-24", True, 0.6))
        D.record(self.cfg, self.rep("2026-12-24", True, 0.7))
        self.assertEqual(len(D.log(self.cfg)), 1)
        self.assertEqual(D.log(self.cfg)[0]["after"], 0.7)

    def test_paired_comparison_is_kept(self):
        """Desde el 25-12-2026 el cuaderno mide las dos versiones el mismo día: la comparación caso a caso se apunta."""
        r = self.rep("2026-12-26", False, 0.74)
        r["apartado"]["score_40"] = 0.73
        r["comparacion"] = {"diferencia": -0.02, "error": 0.03, "margen_95": 0.06, "clara": False}
        D.record(self.cfg, r)
        row = D.log(self.cfg)[0]
        self.assertEqual(row["comparison"]["margen_95"], 0.06)
        self.assertEqual(row["after_40"], 0.73)


class Prepare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        cls.cfg = tempfile.mkdtemp()
        with mock.patch.object(D, "APARTADO_N", 2):
            cls.a = D.prepare(cls.cfg, "2026-12-24", n=2)
            cls.b = D.prepare(cls.cfg, "2026-12-25", n=2)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.cfg, ignore_errors=True)

    def test_files_to_upload(self):
        self.assertEqual(self.b["files"], ["apartado.jsonl", "entrenar-2026-12-24.jsonl", "entrenar-2026-12-25.jsonl"])
        self.assertEqual(self.a["new"], 2)
        import zipfile
        with zipfile.ZipFile(self.b["zip"]) as z:
            self.assertEqual(sorted(z.namelist()), self.b["files"])

    def test_held_out_is_fixed_and_never_trained(self):
        up = os.path.join(D.folder(self.cfg), "subir")
        held = set(D.asks(D._read_jsonl(os.path.join(up, "apartado.jsonl"))))
        train = [a for f in ("entrenar-2026-12-24.jsonl", "entrenar-2026-12-25.jsonl")
                 for a in D.asks(D._read_jsonl(os.path.join(up, f)))]
        self.assertFalse(held & set(train))
        self.assertEqual(len(train), len(set(train)))                  # un día no repite otro
        for a in list(held) + train:
            self.assertEqual(X.too_close(a), "")

    def test_rows_are_json(self):
        up = os.path.join(D.folder(self.cfg), "subir")
        with open(os.path.join(up, "entrenar-2026-12-25.jsonl"), encoding="utf-8") as f:
            for line in f:
                self.assertIn("messages", json.loads(line))


class Options(unittest.TestCase):
    """`tools/ciclo_ia.py` no hace nada con una opción que no conoce (un «--help» regeneró una vez el día con 40)."""

    def test_unknown_or_incomplete_is_refused_before_anything(self):
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        import ciclo_ia as C
        for bad in (["preparar", "--help"], ["preparar", "--n"], ["preparar", "--n", "x"], ["apuntar"],
                    ["borrar"], ["preparar", "suelto"], ["apuntar", "i.json", "--examen"]):
            with self.subTest(bad=bad):
                self.assertTrue(C.check_args(["ciclo_ia.py", *bad]))
                with mock.patch.object(D, "prepare") as prep, mock.patch("builtins.print"):
                    self.assertEqual(C.main(["ciclo_ia.py", *bad]), 2)
                prep.assert_not_called()
        for good in (["preparar", "--desde", "i.json", "--dia", "2026-12-26", "--n", "150"], ["estado"], [],
                     ["apuntar", "i.json", "--examen", "e.json"]):
            self.assertEqual(C.check_args(["ciclo_ia.py", *good]), "", good)


if __name__ == "__main__":
    unittest.main()
