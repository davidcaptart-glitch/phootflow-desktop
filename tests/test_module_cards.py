"""Fichas de módulo y elegir módulo (module_cards): una sola fuente para personas y para la IA."""
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

import derechos as D  # noqa: E402
import entitlements as E  # noqa: E402
import module_cards as M  # noqa: E402
import medir_elegir_modulo as B  # noqa: E402


def ent(*envs):
    return E.Entitlements({D.env_grant(e): None for e in envs})


class Cards(unittest.TestCase):
    def test_no_problems(self):
        self.assertEqual(M.problems(), [])

    def test_every_environment_and_the_rest(self):
        cs = M.cards()
        for env in D.APP_ENVIRONMENTS:
            self.assertEqual(cs[env]["state"], "available", env)
        self.assertEqual(cs["library"]["kind"], "place")
        self.assertIn("sculpt", D.APP_ENVIRONMENTS)

    def test_forms_waits_in_the_exe(self):
        self.assertEqual(M.access("forms")[0], "ok")
        sys.frozen = True                                     # ahí no va su motor: no se ofrece como disponible
        try:
            self.assertEqual(M.access("forms")[0], "soon")
            self.assertEqual(M.access("render")[0], "ok")
            r = M.route("diseñar una carcasa para imprimir en 3d")
            self.assertEqual((r.kind, r.module), ("soon", "forms"))
        finally:
            del sys.frozen

    def test_no_license_in_cards(self):
        for c in M.cards().values():
            self.assertFalse({"license", "licencia", "product", "producto", "price"} & set(c), c["id"])

    def test_doc_is_generated(self):
        import fichas_modulos as F
        with open(F.OUT, encoding="utf-8") as f:
            self.assertEqual(f.read(), F.render(), "Ejecuta python tools/fichas_modulos.py")

    def test_no_qt(self):
        code = "import sys, module_cards as M; M.route('un logo'); print('PySide6' in sys.modules)"
        out = subprocess.run([sys.executable, "-c", code], cwd=HERE, capture_output=True, text=True).stdout
        self.assertEqual(out.strip(), "False")


class Route(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(M.route("quiero hacer las invitaciones de la comunión").module, "graphics")
        self.assertEqual(M.route("revelar este RAW").module, "studio")
        self.assertEqual(M.route("quitar los granitos de la cara").module, "edits")

    def test_typos(self):
        self.assertEqual(M.route("kiero aser las imbitaciones").module, "graphics")
        self.assertEqual(M.route("maketar un albun").module, "flow")
        self.assertEqual(M.phon("orizonte"), M.phon("horizonte"))

    def test_plan_in_order(self):
        r = M.route("edita las fotos de la boda y luego haz el álbum")
        self.assertEqual(r.kind, "plan")
        self.assertEqual(r.modules(), ["events", "flow"])
        self.assertEqual(M.route("diseña un logo y luego ponlo en una camiseta").modules(), ["vector", "fashion"])

    def test_ask_one_short_question(self):
        r = M.route("editar una foto")
        self.assertEqual(r.kind, "ask")
        self.assertEqual(sorted(o.module for o in r.options), ["edits", "studio"])
        self.assertLessEqual(len(r.question), 80)
        self.assertEqual(r.module, "")

    def test_context_resolves_vague(self):
        self.assertEqual(M.route("quita el fondo", {"module": "edits"}).module, "edits")
        self.assertEqual(M.route("mejóralo", {"module": "studio"}).module, "studio")

    def test_out(self):
        r = M.route("quiero editar un vídeo de la boda")
        self.assertEqual(r.kind, "out")
        self.assertEqual(r.module, "")
        self.assertTrue(r.message)

    def soon(self, module):
        """Hoy están todos: se finge que uno aún no ha llegado."""
        c = M.card(module)
        old, c["state"] = c["state"], "soon"
        self.addCleanup(c.__setitem__, "state", old)

    def test_soon_never_available(self):
        self.assertEqual(M.route("esculpir una figura como en zbrush").module, "sculpt")
        self.soon("sculpt")
        r = M.route("esculpir una figura como en zbrush")
        self.assertEqual((r.kind, r.module), ("soon", "sculpt"))
        self.assertTrue(all(a.state == "ok" and M.card(a.module)["state"] == "available" for a in r.alternatives))
        for it in B.items():
            got = M.route(it["q"], it.get("ctx"), B.ent_for(it.get("envs")))
            if got.kind in ("module",):
                self.assertEqual(M.card(got.module)["state"], "available", it["q"])
            for s in got.steps:
                if (M.card(s.module) or {}).get("state") == "soon":
                    self.assertEqual(s.state, "soon", it["q"])

    def test_locked_gives_alternative(self):
        r = M.route("un logo para mi marca", ent=ent("events", "studio", "edits"))
        self.assertEqual((r.kind, r.module), ("locked", "vector"))
        self.assertIn("vector", r.message.lower())
        self.assertTrue(all(a.state == "ok" for a in r.alternatives))
        self.assertEqual(M.route("buscar las fotos del club", ent=ent()).module, "library")

    def test_never_executes(self):
        r = M.route("borra todas las fotos descartadas de la sesión")
        self.assertIn(r.kind, ("module", "ask", "plan"))
        self.assertFalse(hasattr(r, "run"))

    def test_battery(self):
        res = B.measure()
        self.assertGreaterEqual(len(B.items()), 120)
        self.assertGreaterEqual(res["rate"], 0.93, res["fails"])
        blind = B.measure(new=2)                 # la tanda escrita a ciegas: que no empeore
        self.assertGreaterEqual(blind["rate"], 0.8, blind["fails"])


class Model(unittest.TestCase):
    def test_request_has_cards_and_no_paths(self):
        req = M.model_request("un logo", {"module": "vector", "folder": r"C:\Clientes\Ana"})
        self.assertEqual({c["id"] for c in req["cards"]}, set(M.cards()))
        self.assertNotIn("Clientes", json.dumps(req))
        self.assertNotIn("signals", req["cards"][0])

    def test_answer_is_checked(self):
        self.assertIsNone(M.from_model({"kind": "module", "steps": [{"module": "photoshop"}]}))
        self.assertIsNone(M.from_model({"kind": "ask", "question": "¿?", "options": [{"module": "studio",
                                                                                      "label": "a"}]}))
        self.assertIsNone(M.from_model("no es json"))
        c = M.card("sculpt")
        old, c["state"] = c["state"], "soon"
        self.addCleanup(c.__setitem__, "state", old)
        r = M.from_model('{"kind": "module", "steps": [{"module": "sculpt"}], "confidence": 7}')
        self.assertEqual((r.kind, r.source, r.confidence), ("soon", "modelo", 1.0))
        r = M.from_model({"kind": "plan", "steps": [{"module": "vector"}, {"module": "fashion"}]},
                         ent=ent("vector"))
        self.assertEqual([s.state for s in r.steps], ["ok", "lock"])

    def test_model_failure_falls_back(self):
        def boom(_req):
            raise RuntimeError("sin red")
        r = M.route("revelar este raw", model=boom)
        self.assertEqual((r.module, r.source), ("studio", "reglas"))
        r = M.route("revelar este raw", model=lambda req: {"kind": "module", "steps": [{"module": "edits"}]})
        self.assertEqual((r.module, r.source), ("edits", "modelo"))



class Comparison(unittest.TestCase):
    def test_four_modules(self):
        c = M.comparison()
        self.assertEqual([r["module"] for r in c["rows"]], ["studio", "edits", "vector", "graphics"])
        self.assertIn("Edits la transforma", c["line"])
        for r in c["rows"]:
            for k in c["columns"]:
                self.assertTrue(r[k], (r["module"], k))
        self.assertEqual(next(r for r in c["rows"] if r["module"] == "edits")["like"], "Photoshop")

    def test_pixels_said_plainly(self):
        e, v = M.card("edits"), M.card("vector")
        self.assertIn("píxeles", e["purpose"])
        self.assertTrue(any(x["use"] == "vector" for x in e["not_when"]))
        self.assertTrue(any(x["use"] == "edits" for x in v["not_when"]))
        self.assertIsNotNone(M.confusion("edits", "vector"))

    def test_edits_words(self):
        for q in ("hacer un montaje con dos fotos", "trabajar la foto por capas", "pintar sobre la foto",
                  "mezclar fotos", "recortar y pegar a alguien en otra foto"):
            self.assertEqual(M.route(q).module, "edits", q)
        for q in ("un logo para la tienda", "un dibujo que se amplíe sin perder nitidez"):
            self.assertEqual(M.route(q).module, "vector", q)


class Carteleria(unittest.TestCase):
    def test_flow_makes_and_graphics_designs(self):
        self.assertEqual(M.route("un cartel para el concierto").module, "graphics")
        for q in ("una lona de 3×1", "un roll-up para la feria", "rotular el escaparate"):
            self.assertEqual(M.route(q).module, "flow", q)
        self.assertIn("cartelería", M.card("flow")["tagline"])
        self.assertIn("imprenta", M.confusion("graphics", "flow")["question"])

    def test_van_goes_to_signage_or_says_why(self):
        r = M.route("rotular la furgoneta")
        self.assertEqual((r.kind, r.module), ("workspace", "ws:signage"))
        self.assertEqual(r.steps[0].state, "ok")              # sin derechos: abierto
        none = E.Entitlements({D.env_grant("flow"): None})
        r = M.route("rotular la furgoneta", ent=none)
        self.assertEqual(r.steps[0].state, "lock")
        self.assertTrue(r.message)
        self.assertEqual([a.module for a in r.alternatives], ["flow"])
        self.assertTrue(M.describe(r).startswith("ws:signage"))

if __name__ == "__main__":
    unittest.main()
