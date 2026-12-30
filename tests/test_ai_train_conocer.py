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
        for b in K.bank():
            if b["type"] == "planned":
                text = K.reply(K.lookup(K._question(__import__("random").Random(1), b)[1], "space"))
                self.assertIn("todavía no se puede usar", text)

    def test_held_out_never_overlaps(self):
        tr = {(b["type"], b["base"]) for b in K.bank() if not K.held(b["type"] + ":" + b["base"])}
        ho = {(b["type"], b["base"]) for b in K.bank() if K.held(b["type"] + ":" + b["base"])}
        self.assertFalse(tr & ho)
        self.assertTrue(ho)


if __name__ == "__main__":
    unittest.main()
