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

    def test_each_example_goes_to_its_own_card(self):
        # D-550: la IA aprende de los ejemplos de cada ficha; uno que route lleva a otra ficha le enseña lo contrario.
        for m, c in M.cards().items():
            for e in c.get("examples", []):
                r = M.route(e)
                if r.kind != "soon":
                    self.assertEqual(r.module, m, e)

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


class Spaces(unittest.TestCase):
    PHOTO = ("celebration", "portrait", "nightlife", "sports", "product", "real-estate", "food")

    def test_cards_and_examples(self):
        import modules_help as H
        import workspaces.registry as R
        known = {w.id for w in R.all_workspaces()}
        self.assertEqual(set(M.spaces()), {"ws:" + i for i in self.PHOTO})
        for t, c in M.spaces().items():
            self.assertIn(t[3:], known)
            self.assertNotIn(t, M.cards())                    # ni puntúan ni van al modelo
            self.assertEqual(H.tutorial_of(t)["id"], c["guide"])
            self.assertEqual(H.entry(t).state, "ok")
            self.assertNotIn("caras", json.dumps(c, ensure_ascii=False).lower())
            for q in c["examples"]:
                self.assertEqual(M.route(q).module, t, q)

    def test_welcome_and_help_offer_the_space_and_the_module(self):
        import modules_help as H
        import shell_welcome as SW
        hits = SW.search("quiero un álbum de boda", spaces=())
        self.assertEqual([(h.kind, h.id) for h in hits[:2]], [("space", "ws:celebration"), ("intent", "album")])
        none = E.Entitlements({D.env_grant("flow"): None})    # sin el espacio: delante lo que sí puede abrir
        hits = SW.search("quiero un álbum de boda", ent=none)
        self.assertEqual((hits[0].id, hits[0].state), ("album", "ok"))
        self.assertIn(("ws:celebration", "lock"), [(h.id, h.state) for h in hits])
        lit = H.lit("quiero un álbum de boda")
        self.assertEqual(lit.modules, ["flow"])
        self.assertIn("Celebration Studio", lit.reason)

    def test_ai_still_takes_the_module(self):
        """La IA no trabaja en los espacios: un álbum de boda sigue siendo un encargo para Flow."""
        from ai_system import entry as EN
        q = "quiero un álbum de boda"
        self.assertEqual(EN.scope(M.route(q), q), ("flow", ""))
        self.assertEqual(EN.scope(M.route("fotos para mi tienda"), "fotos para mi tienda")[0], "")

    def test_ai_in_the_spaces(self):
        """Un espacio se reconoce y la IA solo lo hace en el módulo de al lado si allí sale bien, diciendo lo que le
        falta (el rótulo, sin la plantilla del vehículo; el tatuaje en VECTOR, sin la piel ni el stencil, D-381). Una
        plancha DTF, un grabado, un manual de marca o las fotos de un piso no los hace a medias en otro módulo; una
        pieza para esos negocios sí es de Graphics."""
        from ai_system import entry as EN
        q = "un rótulo para la furgoneta"
        r = M.route(q)
        self.assertEqual(r.module, "ws:signage")
        mod, rest = EN.scope(r, q)
        self.assertEqual(mod, "flow")
        self.assertIn("plantilla del vehículo", rest)
        self.assertIn("SIGNAGE", rest)
        q = "un tatuaje para el brazo"
        self.assertEqual(M.route(q).module, "ws:tattoo")
        mod, rest = EN.scope(M.route(q), q)
        self.assertEqual(mod, "vector")
        self.assertIn("TATTOO STUDIO", rest)
        for q in ("preparar la plancha de DTF", "grabar con láser el logo en madera",
                  "un manual de marca para la cafetería", "las fotos del piso para la inmobiliaria"):
            self.assertEqual(M.route(q).kind, "workspace", q)
            self.assertEqual(EN.scope(M.route(q), q), ("", ""), q)
        for q in ("un flyer para mi estudio de tatuaje", "un cartel para la inmobiliaria"):
            self.assertEqual(EN.scope(M.route(q), q)[0], "graphics", q)
        import json
        import os
        with open(os.path.join(M.DIR, "elegir.json"),
                  encoding="utf-8") as f:
            ids = {w["id"] for w in json.load(f)["workspaces"]}
        from workspaces import registry as WR
        WR.load_builtin()
        self.assertEqual(ids, {w.id for w in WR.all_workspaces()})      # todos los espacios que existen, y solo esos

    def test_ai_says_in_plain_words_what_it_does_not_do(self):
        """Lo que la IA aún no hace se dice en llano, también lo nuevo (FORMS, SCULPT, RENDER, los espacios), y lo que
        PhootFlow no hace se avisa aunque venga junto a otra cosa."""
        from ai_system import entry as EN
        q = "diseña el cartel y luego renderízalo en 3D"
        self.assertEqual(EN.scope(M.route(q), q), ("graphics", "verlo en 3D"))
        for m in ("forms", "sculpt", "render"):
            self.assertNotIn(m, EN.other_task(m).lower(), m)
        self.assertIn("SIGNAGE", EN.other_task("ws:signage").upper())
        q = "un flyer y luego mándalo por correo"                 # «mándalo» no es «mandala» (VECTOR)
        self.assertEqual(M.route(q).modules(), ["graphics"])
        self.assertIn("correos", M.out_of_scope(q))
        self.assertEqual(M.out_of_scope("un cartel para la fiesta"), "")
        self.assertFalse(M._tok_ok("modelo", "modela"))
        self.assertTrue(M._tok_ok("invitacion", "imbitasion"))


if __name__ == "__main__":
    unittest.main()
