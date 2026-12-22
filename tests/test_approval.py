"""Tarjeta de aprobación común (approval + approval_card): reglas fijas, caducidad, respuestas y la de Academy."""
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def view(**k):
    import approval as AP
    d = {"id": "a1", "task_id": "t1", "step_id": "s2", "title": "Mover 3 fotos a Descartadas",
         "summary": "Tienen los ojos cerrados", "changes": ["IMG_1.ARW", "IMG_2.ARW"], "reversible": True}
    d.update(k)
    return AP.from_dict(d)


class Motor(unittest.TestCase):
    def test_limpia(self):
        import approval as AP
        v = AP.from_dict({"id": "x", "task_id": "t", "title": "T", "scope": "raro", "level": "??",
                          "cost_estimate_eur": "0,5", "rules": ["delete", "inventada"]})
        self.assertEqual((v.scope, v.level, v.cost_estimate_eur, v.rules), ("step", "confirm", None, ["delete"]))
        self.assertFalse(v.reversible)                        # sin decirlo, no se supone que se deshace
        self.assertGreater(v.expires, time.time() + 23 * 3600)

    def test_confia_nunca_con_reglas_fijas(self):
        import approval as AP
        self.assertTrue(AP.can_trust(view()))
        self.assertFalse(AP.can_trust(view(external=True)))
        self.assertFalse(AP.can_trust(view(cost_estimate_eur=0.02)))
        for r in AP.FIXED_RULES:
            self.assertFalse(AP.can_trust(view(rules=[r])), r)
        self.assertFalse(AP.can_trust(view(task_id="")))
        r = AP.response(view(external=True), "approve", trust=True)
        self.assertNotIn("scope", r)
        self.assertEqual(AP.response(view(), "approve", trust=True)["scope"], "task_trust")

    def test_caducada_no_se_aprueba(self):
        import approval as AP
        v = view(expires=time.time() - 1)
        self.assertTrue(AP.expired(v))
        with self.assertRaises(ValueError):
            AP.response(v, "approve")
        self.assertEqual(AP.response(v, "reject")["answer"], "reject")

    def test_cambiar(self):
        import approval as AP
        r = AP.response(view(), "change", "solo dos", {"n": 2})
        self.assertEqual((r["text"], r["params"]), ("solo dos", {"n": 2}))
        with self.assertRaises(ValueError):
            AP.response(view(), "otra")

    def test_paso_de_receta(self):
        import approval as AP
        from actions import registry as R
        R.load_builtin()
        a = next(x for x in R.actions("graphics") if x.undo == "history")
        v = AP.from_recipe_step({"id": "receta"}, {"env": "graphics", "action": a.id, "params": {"n": 1}}, 3)
        self.assertEqual((v.title, v.reversible, v.step_id, v.changes), (a.name, True, "3", ["n: 1"]))
        self.assertTrue(v.why)


class Tarjeta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_botones(self):
        import approval_card as AC
        c = AC.ApprovalCard(view())
        got = []
        c.answered.connect(got.append)
        self.assertFalse(c.trust.isHidden())
        c.trust.setChecked(True)
        c.b_approve.click()
        self.assertEqual(got[0]["answer"], "approve")
        self.assertEqual(got[0]["scope"], "task_trust")
        self.assertFalse(c.b_skip.isEnabled())

    def test_sin_confia_y_saltar(self):
        import approval_card as AC
        c = AC.ApprovalCard(view(external=True, why="Sube las fotos a Drive"))
        self.assertTrue(c.trust.isHidden())
        got = []
        c.answered.connect(got.append)
        c.b_skip.click()
        self.assertEqual(got[0]["answer"], "reject")

    def test_cambiar_y_caducada(self):
        import approval_card as AC
        c = AC.ApprovalCard(view())
        got = []
        c.answered.connect(got.append)
        c.b_change.click()
        self.assertFalse(c.change_box.isHidden())
        c.change_box.setText("Solo la primera")
        c.change_box.returnPressed.emit()
        self.assertEqual((got[0]["answer"], got[0]["text"]), ("change", "Solo la primera"))
        c2 = AC.ApprovalCard(view(expires=time.time() - 5))
        self.assertFalse(c2.b_approve.isEnabled())
        self.assertTrue(c2.b_cancel.isEnabled())


if __name__ == "__main__":
    unittest.main()
