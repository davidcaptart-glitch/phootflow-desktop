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

    def test_held_out_never_overlaps(self):
        tr = {(b["type"], b["base"]) for b in K.bank() if not K.held(b["type"] + ":" + b["base"])}
        ho = {(b["type"], b["base"]) for b in K.bank() if K.held(b["type"] + ":" + b["base"])}
        self.assertFalse(tr & ho)
        self.assertTrue(ho)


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
