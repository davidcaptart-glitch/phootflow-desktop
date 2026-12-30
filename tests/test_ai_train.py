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


class FlowTeacher(unittest.TestCase):
    """FLOW (examen del PC del 24-12-2026: bucles, vueltas agotadas y sin flow.data.merge): encargos enteros por sus
    pasos, saliendo de un error a propósito que no se enseña, y terminando en cuanto no hay errores."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        from ai_system.train import build as B
        from ai_system.train import flow_teacher as FT
        cls.FT = FT
        cls.res = B.generate(9, seed=3, flow=1.0, flow_focus={"slip": 3.0})

    def test_flow_errands_through_the_flow_stages(self):
        ex = self.res["examples"]
        self.assertEqual(len({r["errand"] for r in ex}), 9)
        used = {c["function"]["name"] for r in ex for m in r["messages"] for c in m.get("tool_calls") or ()}
        self.assertTrue({"flow__doc__new", "flow__text__add", "finish"} <= used)
        self.assertFalse({u for u in used if u.startswith("graphics__")})
        for r in ex:
            names = {t["function"]["name"] for t in r["tools"]}
            self.assertLessEqual(len(names), 20, "por pasos: nunca las 47 herramientas de Flow a la vez")

    def test_slips_are_seen_but_not_taught(self):
        ex = self.res["examples"]
        quiet = [m for r in ex for m in r["messages"] if m.get("pf_quiet")]
        self.assertTrue(quiet, "con slip reforzado tiene que haber alguna equivocación a propósito")
        last = {}
        for r in ex:
            last[r["errand"]] = r                               # el último paso lleva la conversación entera
        for r in last.values():                                 # cada equivocación va seguida de su arreglo
            msgs = [m for m in r["messages"] if m["role"] == "assistant"]
            for i, m in enumerate(msgs):
                if m.get("pf_quiet"):
                    self.assertTrue(any(not x.get("pf_quiet") for x in msgs[i + 1:]))
            self.assertFalse(msgs[-1].get("pf_quiet"))
            self.assertEqual(msgs[-1]["tool_calls"][0]["function"]["name"], "finish")

    def test_varied_and_never_like_the_exam(self):
        rng = random.Random(4)
        specs = [self.FT.make(rng) for _ in range(400)]
        self.assertEqual(sum(bool(X.too_close(s.text)) for s in specs), 0)
        self.assertTrue({"doc", "merge", "sign"} <= {s.kind for s in specs})
        self.assertGreater(sum(s.slip for s in specs), 40)
        self.assertGreater(sum(bool(s.campaign) for s in specs), 20)


class VectorTeacher(unittest.TestCase):
    """VECTOR (D-381): logo, sello, icono, tatuaje de línea y dibujo para estampar, por sus pasos."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        from ai_system.train import build as B
        from ai_system.train import vector_teacher as VT
        cls.VT = VT
        cls.res = B.generate(8, seed=5, vector=1.0, vector_focus={"slip": 3.0, "tattoo": 2.0})

    def test_vector_errands_compose_with_pieces(self):
        ex = self.res["examples"]
        self.assertEqual(len({r["errand"] for r in ex}), 8)
        used = [c["function"] for r in ex for m in r["messages"] for c in m.get("tool_calls") or ()]
        names = {f["name"] for f in used}
        self.assertTrue({"vector__doc__new", "vector__add__piece", "finish"} <= names)
        self.assertFalse({u for u in names if u.startswith(("graphics__", "flow__"))})
        for f in used:                                          # lo que se tatúa o estampa, en mm y sin fondo
            if f["name"] == "vector__doc__new":
                a = json.loads(f["arguments"])
                if a["unit"] == "mm":
                    self.assertEqual(a["background"], "none")

    def test_slips_are_fixed_and_not_taught(self):
        last = {}
        for r in self.res["examples"]:
            last[r["errand"]] = r
        quiet = 0
        for r in last.values():
            msgs = [m for m in r["messages"] if m["role"] == "assistant"]
            quiet += sum(1 for m in msgs if m.get("pf_quiet"))
            self.assertFalse(msgs[-1].get("pf_quiet"))
            self.assertEqual(msgs[-1]["tool_calls"][0]["function"]["name"], "finish")
        self.assertGreater(quiet, 0)

    def test_varied_and_never_like_the_exam(self):
        rng = random.Random(6)
        specs = [self.VT.make(rng) for _ in range(400)]
        self.assertEqual(sum(bool(X.too_close(s.text)) for s in specs), 0)
        self.assertEqual({s.kind for s in specs}, {"logo", "seal", "icon", "tattoo", "tee", "mandala", "badge", "vinyl"})
        self.assertFalse([s.text for s in specs if " de el " in s.text])


class VectorNewKinds(unittest.TestCase):
    """Mandala, insignia y vinilo de corte: cada uno sale entero y sin que el encargo pida datos que no son datos."""

    def test_mandala_badge_and_vinyl(self):
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        from ai_system.train import build as B
        res = B.generate(6, seed=12, vector=1.0, vector_focus={"mandala": 9, "badge": 9, "vinyl": 9, "slip": 0.2})
        self.assertEqual(res["report"]["errands"], 6, res["report"]["rejected"])
        last = {}
        for r in res["examples"]:
            last[r["errand"]] = r
        calls = {}
        for r in last.values():
            kind = next((t for t in r["tags"] if t in ("mandala", "badge", "vinyl")), "otro")
            names = [c["function"]["name"] for m in r["messages"] for c in m.get("tool_calls") or ()]
            calls.setdefault(kind, set()).update(names)
            self.assertFalse([m for m in r["messages"] if m["role"] == "tool" and "Aún no" in str(m["content"])])
        self.assertIn("vector__el__radial_repeat", calls.get("mandala", {"vector__el__radial_repeat"}))
        self.assertIn("vector__add__polygon", calls.get("badge", {"vector__add__polygon"}))
        self.assertIn("vector__el__combine", calls.get("vinyl", {"vector__el__combine"}))
        self.assertGreaterEqual(len(calls), 2)


class Mix(unittest.TestCase):
    def test_the_day_mixes_the_three_modules(self):
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        from ai_system.train import build as B
        res = B.generate(10, seed=8, flow=0.3, vector=0.3)
        mods = {k for k in res["report"]["tags"] if k.startswith("módulo ")}
        self.assertEqual(mods, {"módulo graphics", "módulo flow", "módulo vector"})


class FlowEngineForTheAi(unittest.TestCase):
    """Tres trampas de FLOW que dejaban al modelo pequeño atascado en el examen."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        import temporales as T
        cls.T = T
        cls.dir = T.carpeta("phootflow-flowai-")

    @classmethod
    def tearDownClass(cls):
        cls.T.quitar(cls.dir)

    def host(self):
        from ai_system import flow_host as FH
        return FH.Host(self.dir)

    def test_check_names_flow_tools_not_graphics_ones(self):
        h = self.host()
        h.call("flow.doc.new", {"preset": "Revista A4", "pages": 2, "name": "x"})
        h.call("flow.text.add", {"text": "Uno", "style": "titulo", "page": 0})
        h.call("flow.text.add", {"text": "Dos", "page": 0})
        texts = " ".join(i["text"] for i in h.call("flow.doc.check", {}).value["issues"])
        self.assertIn("flow.el.set_box", texts)
        self.assertNotIn("graphics.", texts)

    def test_sheet_written_in_one_line(self):
        h = self.host()
        h.call("flow.doc.new", {"preset": "Fanzine A5", "pages": 1, "name": "x"})
        h.call("flow.text.add", {"text": "{{Sabor}}", "page": 0, "x": 10, "y": 30, "w": 120})
        r = h.call("flow.data.merge", {"data": "Sabor;Peso / Fresa;250 g / Higo;300 g"})
        self.assertTrue(r.ok, getattr(r, "text", ""))
        self.assertEqual(r.value["records"], 2)

    def test_new_document_answer_is_short(self):
        """Crear un álbum de 24 páginas devolvía el documento entero (≈ 5 300 caracteres): ahora lo justo para
        escribir, y lo demás con flow.doc.read."""
        h = self.host()
        r = h.call("flow.doc.new", {"preset": "Álbum 30×30 cm", "pages": 24, "name": "x"})
        doc = r.value["document"]
        self.assertLess(len(json.dumps(r.value, ensure_ascii=False)), 1000)
        self.assertEqual((doc["pages"], doc["unit"], doc["width"], doc["height"]), (24, "mm", 300.0, 300.0))
        self.assertIn("titulo", doc["styles"]["para"])
        t = self.host()
        tpl = t.call("flow.doc.new", {"template": "album_boda", "name": "y"}).value["document"]
        self.assertTrue(tpl.get("with_content"), "lo que trae la plantilla sí se ve")

    def test_print_presets_are_born_with_bleed(self):
        import flow_model as FM
        for p in FM.PRESETS:
            if p[4] != "mm":
                continue
            h = self.host()
            h.call("flow.doc.new", {"preset": p[0], "pages": 1, "name": "x"})
            errs = [i["text"] for i in h.call("flow.doc.check", {}).value["issues"] if i["severity"] == "error"]
            self.assertEqual(errs, [], p[0])


if __name__ == "__main__":
    unittest.main()
