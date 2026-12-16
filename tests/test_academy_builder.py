"""ACADEMY C2: editor de recetas (offscreen)."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from academy import recipe as R  # noqa: E402
from academy import store as S  # noqa: E402
from academy.ui import builder as B  # noqa: E402
from actions.registry import Action  # noqa: E402

app = QApplication.instance() or QApplication([])


class Editor(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.store = S.Store(os.path.join(self.d, "cfg"))

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def pick(self, dlg, aid):
        for i in range(dlg.l_action.count()):
            if dlg.l_action.item(i).data(B.ROLE) == aid:
                dlg.l_action.setCurrentRow(i)
                return
        self.fail(f"{aid} no está en la lista")

    def test_new_recipe_flow(self):
        dlg = B.RecipeEditor(self.store)
        self.assertFalse(dlg.b_save.isEnabled())                       # sin nombre
        self.assertFalse(dlg.save(confirm=False))
        dlg.e_name.setText("Agrupar y exportar")
        dlg.add_step()
        dlg.e_text.setPlainText("Elige los elementos y agrúpalos.")
        dlg.c_env.setCurrentIndex(dlg.c_env.findData("graphics"))
        dlg.q_action.setText("agrupar")
        self.pick(dlg, "graphics.object.group")
        dlg._set_kind(R.AUTOMATED)
        self.assertIn("Se hará como: Automático", dlg.effective.text())
        dlg.add_step()
        self.assertEqual(dlg.steps[1]["env"], "graphics")               # hereda el entorno del anterior
        dlg.q_action.setText("exportar")
        self.pick(dlg, "graphics.file.export")
        dlg._set_kind(R.AUTOMATED)
        self.assertIn("Asistido", dlg.effective.text())                # escribe en disco: se rebaja
        self.assertIn("escribe en disco", dlg.effective.text())
        self.assertIn("(rebajado)", dlg.lst.item(1).text())
        dlg.move_step(-1)
        self.assertEqual([s["action"] for s in dlg.steps], ["graphics.file.export", "graphics.object.group"])
        self.assertTrue(dlg.save(confirm=False))
        saved = self.store.get_recipe(dlg.saved["id"])
        self.assertEqual(saved["name"], "Agrupar y exportar")
        self.assertEqual([p["kind"] for p in R.plan(saved)], ["assisted", "automated"])
        self.assertEqual(self.store.recipe_problems(saved), [])

    def test_env_change_drops_foreign_action_and_no_action_is_manual(self):
        dlg = B.RecipeEditor(self.store, R.new_recipe("X", steps=[R.new_step(
            R.AUTOMATED, env="graphics", action="graphics.object.group")]))
        dlg.c_env.setCurrentIndex(dlg.c_env.findData("vector"))
        self.assertIsNone(dlg.steps[0]["action"])
        dlg.c_env.setCurrentIndex(dlg.c_env.findData("graphics"))
        self.pick(dlg, "graphics.object.group")
        self.pick(dlg, None)                                            # «Sin acción»
        self.assertEqual(dlg.steps[0]["kind"], R.MANUAL)

    def test_keeps_unknown_and_warns(self):
        r = R.new_recipe("De otra versión", futuro=[1], tutorials=["events-sesion-completa"], steps=[
            R.new_step(R.AUTOMATED, env="graphics", action="graphics.de.mañana", params={"x": 1}, extra="sí",
                       text_md="Algo nuevo")])
        r = self.store.save_recipe(r)
        dlg = B.RecipeEditor(self.store, r)
        self.assertIn("no existe en esta versión", dlg.unknown_action.text())
        self.assertIn("acción desconocida", dlg.problems_lab.text())
        self.assertTrue(dlg.b_save.isEnabled())                         # avisa, no bloquea
        self.assertIn("Manual", dlg.effective.text())
        dlg.e_desc.setText("Cambiada")
        with mock.patch.object(B.QMessageBox, "question", return_value=B.QMessageBox.No):
            self.assertFalse(dlg.save())
        with mock.patch.object(B.QMessageBox, "question", return_value=B.QMessageBox.Yes):
            self.assertTrue(dlg.save())
        out = self.store.get_recipe(r["id"])
        self.assertEqual(out["futuro"], [1])
        self.assertEqual(out["steps"][0]["extra"], "sí")
        self.assertEqual(out["steps"][0]["params"], {"x": 1})
        self.assertEqual(out["tutorials"], ["events-sesion-completa"])
        self.assertEqual(out["version"], 2)

    def test_steps_buttons_and_tutorials(self):
        dlg = B.RecipeEditor(self.store)
        dlg.e_name.setText("Pasos")
        for _ in range(3):
            dlg.add_step()
        dlg.lst.setCurrentRow(0)
        dlg.e_text.setPlainText("primero")
        dlg.dup_step()
        self.assertEqual(len(dlg.steps), 4)
        self.assertEqual(dlg.steps[1]["text_md"], "primero")
        self.assertEqual(len({s["id"] for s in dlg.steps}), 4)
        dlg.remove_step()
        self.assertEqual(len(dlg.steps), 3)
        i = dlg.tut.findData("graphics-primer-diseno")
        dlg.tut.activated.emit(i)
        self.assertEqual(dlg.tutorials, ["graphics-primer-diseno"])
        dlg.tut.activated.emit(i)
        self.assertEqual(dlg.tutorials, ["graphics-primer-diseno"])     # sin repetir
        for _ in range(3):
            dlg.lst.setCurrentRow(0)
            dlg.remove_step()
        self.assertEqual(dlg.steps, [])
        self.assertFalse(dlg.e_text.isEnabled())
        self.assertIn("sin pasos", dlg.problems_lab.text())

    def test_params_form(self):
        a = Action("vector.x.trace", "vector", "Calcar", params={
            "detail": {"type": "int", "min": 1, "max": 10, "default": 4},
            "amount": {"type": "number", "min": 0, "max": 1},
            "mode": {"type": "choice", "choices": ["color", "bn"]},
            "smooth": {"type": "bool"}, "name": {"type": "str", "label": "Nombre"}})
        f = B.ParamsForm()
        f.set_action(a, {"mode": "bn", "otro": 7})
        v = f.values()
        self.assertEqual((v["detail"], v["mode"], v["smooth"], v["name"], v["otro"]), (4, "bn", False, "", 7))
        f.fields["detail"][1].setValue(50)
        self.assertEqual(f.values()["detail"], 10)                      # dentro del esquema
        self.assertEqual(R.check_params(a, {k: x for k, x in f.values().items() if k != "otro"}), [])

    def test_shell_entry(self):
        import app as A

        class FakeShell(QWidget):
            new_recipe = A.Shell.new_recipe
        with mock.patch.object(A, "CFG_DIR", os.path.join(self.d, "cfg")), \
                mock.patch.object(B.RecipeEditor, "exec", return_value=0):
            self.assertIsNone(FakeShell().new_recipe())


if __name__ == "__main__":
    unittest.main()
