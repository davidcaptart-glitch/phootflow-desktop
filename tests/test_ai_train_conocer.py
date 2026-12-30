"""«Conocer» PhootFlow con la licencia (D-550): el profesor, las cadenas entre módulos y la nota del examen. Sin red."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ai_system.train import know_teacher as K  # noqa: E402


def tool_results(rows):
    return [json.loads(m["content"]) for m in rows[1]["messages"] if m["role"] == "tool"]


class Know(unittest.TestCase):
    def test_every_chain_goes_where_it_should_with_every_license(self):
        for lic in K.LICENSES:
            for i, (text, steps) in enumerate(K.CHAINS):
                rows = K.chain_rows(i, text, steps, K.ent_of(K.LICENSES[lic]), lic)
                self.assertIsNotNone(rows, (lic, text))
                self.assertEqual(K.grade(rows[1]["messages"][-1]["content"], tool_results(rows)), [], (lic, text))

    def test_the_license_decides_not_the_model(self):
        r = K.lookup_for("estampar el logo en una camiseta", "where", K.ent_of(["PF-DES"]))
        self.assertFalse(r["open"])
        self.assertTrue(K.lookup_for("estampar el logo en una camiseta", "where", K.ent_of(["PF-ALL"]))["open"])

    def test_grade_fails_promising_or_denying(self):
        rows = K.chain_rows(1, *K.CHAINS[0], K.ent_of(["PF-DES"]), "design")
        res = tool_results(rows)
        self.assertTrue(K.grade("1. en Vector.\n2. en Fashion.\n3. en DTF PRODUCTION.", res))           # promete
        self.assertTrue(K.grade("1. en Vector. No está en lo que tienes abierto.", res))              # niega

    def test_planned_is_never_offered_as_done(self):
        n = 0
        for b in K.bank():
            if b["type"] == "planned":
                r = K.lookup(K._question(__import__("random").Random(1), b)[1], "space")
                if r.get("name") == b["space"]:                       # las que el profesor no lleva a su sitio no salen
                    n += 1
                    self.assertIn("todavía no se puede usar", K.reply(r))
        self.assertGreater(n, 3)

    def test_no_old_product_names_in_what_is_learned(self):
        res = K.generate(60, seed=9)
        self.assertNotRegex(json.dumps(res["examples"], ensure_ascii=False),
                            r"PHOOTFLOW (PHOTOGRAPHY|DESIGN|CREATIVE|FASHION SUITE|COMPLETE)")

    def test_a_closed_space_says_what_you_can_do_with_what_you_have(self):
        r = K.lookup_for("las fotos de la casa salen con las ventanas quemadas", "space", K.ent_of(["PF-PHO"]))
        text = K.reply(r)
        self.assertIn("Studio", text)
        self.assertIn("HDR", text)
        self.assertNotIn("no lo puedo hacer", text)

    def test_meanwhile_depends_on_what_is_asked_and_what_is_open(self):
        text = K.reply(K.lookup_for("hago reformas y quiero enseñar cómo quedaría la cocina", "space", None))
        self.assertIn("Forms", text)
        self.assertIn("Render", text)
        self.assertNotIn("Flow", text)
        r = K.lookup_for("Diseño bolsos de piel, ¿tenéis algo para eso?", "space", K.ent_of(["PF-PHO"]))
        self.assertNotIn("Vector", K.reply(r))                     # Vector no está en Photography: no se ofrece

    def test_a_chain_sounds_like_a_person(self):
        rows = K.chain_rows(1, *K.CHAINS[4], K.ent_of(["PF-CRV"]), "creative")
        text = rows[-1]["messages"][-1]["content"]
        self.assertTrue(text.startswith("Puedo dibujarte el escudo ahora"), text)
        self.assertNotIn("lo que te digo", text)

    def test_how_it_is_done_not_what_was_asked(self):
        text = K.reply(K.lookup("Quiero pintar unas luces sobre la foto en una capa aparte.", "where"))
        self.assertIn("capa de pintura", text)

    def test_after_forms_comes_render_and_printing(self):
        text = K.reply(K.lookup("Forms", "next"))
        for name in ("Render", "IMPRESIÓN 3D", "STL"):
            self.assertIn(name, text)

    def test_every_hand_written_answer_comes_out(self):
        import module_cards as MC
        for m, rows in K.WHERE_ASK.items():
            for q, how in rows:
                r = MC.route(q)
                if r.kind == "module" and r.module == m:
                    tail = how.split(": ", 1)[-1] if how.startswith("En ") else how       # sin «En X, …» delante
                    self.assertIn(tail[-40:], K.reply(K.lookup(q, "where")))

    def test_the_exam_never_shows_up_in_training(self):
        exam = K.generate(0, apartado=True)["examples"]
        ask = {e["messages"][1]["content"].split("\n")[-1] for e in exam}
        train = K.generate(400, seed=5)["examples"]
        for e in train:
            q = e["messages"][1]["content"].split("\n")[-1]
            self.assertFalse(any(K.near(q, x) for x in ask), q)
        chains = {t for t, _s in __import__("ai_system.train.know_exam", fromlist=["CHAINS"]).CHAINS}
        self.assertFalse(chains & {t for t, _s in K.CHAINS})

    def test_the_exam_is_big_and_even(self):
        from ai_system.train import know_exam as X
        self.assertTrue(all(len(q) >= 4 for q in X.WHERE.values()))
        self.assertEqual(set(X.SPACE), {s["id"] for s in K._spaces()})
        self.assertTrue(all(len(q) >= 2 for q in X.SPACE.values()))
        rep = K.generate(0, apartado=True)["report"]
        self.assertGreaterEqual(rep["errands"], 110)

    def test_the_teacher_gets_every_exam_question_right(self):
        sp = {s["id"]: s["name"] for s in K._spaces()}
        for b in K.exam_bank():
            r = K.lookup(b["base"], b["about"])
            if b["type"] == "where":
                self.assertEqual(r.get("target"), b["want"], b["base"])
            elif b["type"] in ("space", "planned"):
                self.assertEqual(r.get("name"), sp[b["group"]], b["base"])
            else:
                self.assertEqual(r["kind"], b["type"], b["base"])


class OpenNote(unittest.TestCase):
    """El encargo dice a la IA qué tiene abierto la persona (D-550); el acceso lo sigue decidiendo el programa."""

    def test_says_what_is_open_and_nothing_else(self):
        from ai_system import entry as EN
        note = EN.open_note(K.ent_of(["PF-PHO"]))
        listed = note.split("PhootFlow: ", 1)[1].split(". ", 1)[0].split(", ")
        for name in ("Events", "Studio", "Edits", "PORTRAIT STUDIO"):
            self.assertIn(name, listed)
        for name in ("Graphics", "Vector", "Flow", "Fashion", "DTF PRODUCTION"):
            self.assertNotIn(name, listed)
        self.assertNotRegex(note, r"€|\$|\d+[.,]\d+")                     # ninguna cifra de dinero
        self.assertEqual(EN.open_note(None), "")                    # pruebas y examen: como siempre

    def test_runner_gets_it_and_the_gate_still_decides(self):
        import shutil
        import tempfile
        from ai_system import budget as BU, entry as EN, errand as ER, providers as PV
        cfg = tempfile.mkdtemp()
        try:
            BU.Budget(cfg).set_limits(1.0, 10.0)
            prov = PV.FakeProvider(fn=lambda req: None)
            e = ER.new_errand("Un cartel", [], "graphics", prov.id, prov.default_model)
            r = EN.make_runner(cfg, e, prov, ent=K.ent_of(["PF-DES"]))
            self.assertIn("Lo que la persona tiene abierto en PhootFlow: Graphics, Vector", r.system)
            self.assertNotIn("tiene abierto", EN.make_runner(cfg, e, prov).system)
            e2 = ER.new_errand("Un cartel", [], "graphics", prov.id, prov.default_model)
            with self.assertRaises(PermissionError):                 # sin Graphics, ni empieza
                EN.make_runner(cfg, e2, prov, ent=K.ent_of(["PF-PHO"]))
        finally:
            shutil.rmtree(cfg, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
