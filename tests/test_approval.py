"""Tarjeta de aprobación común (approval + approval_card): reglas fijas, caducidad, respuestas y la de Academy."""
import os
import time
import unittest

import tests._qt_env  # noqa: E402,F401  (offscreen, fuentes y la salida ordenada de Qt)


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


class HazloPorMi(unittest.TestCase):
    """«Hazlo por mí» de Academy pregunta los pasos asistidos con la tarjeta común."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import tempfile
        from unittest import mock
        import academy.runner as RN
        import actions as A
        from academy.store import Store
        from tests import test_academy_runner as TR
        self.TR, self.RN = TR, RN
        self.store = Store(os.path.join(tempfile.mkdtemp(), "cfg"))
        self.patches = [mock.patch.object(A, "get", TR.FAKE.get), mock.patch.object(RN, "_KNOWN_GRANTS",
                                                                                     RN._KNOWN_GRANTS)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def panel(self, answers):
        from unittest import mock
        from academy.ui.runner_panel import RunnerPanel
        doc = self.TR.FakeDoc()
        host = mock.Mock()
        host.switch.return_value = True

        def execute(aid):
            doc.state += 1
            return True
        p = RunnerPanel(self.store, self.store.save_recipe(self.TR.recipe()), host=host, execute=execute,
                        history=lambda env: doc if env == "graphics" else None)
        self.views = []

        def fake_ask(parent, view, allow_change=True):
            self.views.append((view, allow_change))
            return {"answer": answers.pop(0)} if answers else None
        self.p_ask = mock.patch("approval_card.ask", fake_ask)
        self.p_ask.start()
        self.addCleanup(self.p_ask.stop)
        p.b_done.click()                              # paso manual
        p.run.arm()                                   # el aviso del documento, ya dado
        self.assertTrue(p.apply_step())               # paso automático: no pregunta
        self.assertEqual(self.views, [])
        return p, doc

    def test_aprobar(self):
        p, doc = self.panel(["approve"])
        self.assertTrue(p.apply_step())               # asistido: tarjeta común
        view, allow_change = self.views[0]
        self.assertEqual(view.title, "Texto")
        self.assertFalse(allow_change)
        self.assertEqual(doc.state, 2)
        p.close()

    def test_saltar_y_cerrar(self):
        p, doc = self.panel(["reject"])
        i = p.run.index
        self.assertFalse(p.apply_step())
        self.assertEqual(p.run.index, i + 1)          # «Saltar este paso»: la receta sigue
        self.assertEqual(doc.state, 1)
        p.close()

    def test_cancelar(self):
        p, _doc = self.panel(["cancel_task"])
        self.assertFalse(p.apply_step())
        self.assertEqual(p.run.status, self.RN.CANCELLED)
        p.close()
