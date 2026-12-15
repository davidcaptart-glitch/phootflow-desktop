"""ACADEMY C1: recetas (formato, validación contra el registro, reglas de seguridad, versiones, .pfrecipe)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from academy import model as M  # noqa: E402
from academy import recipe as R  # noqa: E402
from academy import store as S  # noqa: E402
from actions.registry import Action  # noqa: E402

FAKE = {
    "graphics.object.group": Action("graphics.object.group", "graphics", "Agrupar", effect="document",
                                    undo="history"),
    "graphics.view.fit": Action("graphics.view.fit", "graphics", "Encajar", effect="view"),
    "graphics.file.export": Action("graphics.file.export", "graphics", "Exportar", effect="disk"),
    "graphics.edit.raw": Action("graphics.edit.raw", "graphics", "Sin deshacer", effect="document"),
    "graphics.gesture.alt_drag": Action("graphics.gesture.alt_drag", "graphics", "Duplicar", kind="gesture"),
    "vector.ai.trace": Action("vector.ai.trace", "vector", "Calcar", effect="document", undo="history",
                              grant="ai.vectorization",
                              params={"detail": {"type": "int", "min": 1, "max": 10, "required": True},
                                      "mode": {"type": "choice", "choices": ["color", "bn"]},
                                      "smooth": {"type": "bool"}}),
    "shell.palette": Action("shell.palette", "shell", "Paleta"),
}
look = FAKE.get


def steps(*specs):
    return [R.new_step(k, env=e, action=a, **{"text_md": "Hazlo", **kw}) for k, e, a, kw in specs]


class Model(unittest.TestCase):
    def test_clean_keeps_unknown_and_assigns_step_ids(self):
        r = R.clean_recipe({"id": "mi-receta", "name": " Logo ", "futuro": {"x": 1}, "origin": "rara",
                            "steps": [{"kind": "volar", "text_md": "a"}, "no es un paso",
                                      {"id": "p2", "text_md": "b"}, {"id": "p2", "text_md": "c", "otra": 1}]})
        self.assertEqual((r["name"], r["origin"], r["futuro"]), ("Logo", "propia", {"x": 1}))
        self.assertEqual([s["kind"] for s in r["steps"]], ["manual"] * 3)
        ids = [s["id"] for s in r["steps"]]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(ids[1], "p2")
        self.assertEqual(r["steps"][2]["otra"], 1)
        self.assertEqual(R.clean_recipe(r), r)          # estable

    def test_validate(self):
        r = R.new_recipe("Logo", workspaces=["tattoo", "nada"], tutorials=["t1", "t9"], steps=steps(
            ("manual", "graphics", None, {}),
            ("automated", "graphics", "graphics.object.group", {}),
            ("assisted", "vector", "graphics.view.fit", {}),
            ("automated", "vector", "vector.ai.trace", {"params": {"detail": 20, "mode": "sepia", "x": 1}}),
            ("automated", "graphics", "graphics.no.existe", {}),
            ("assisted", "graphics", None, {}),
            ("manual", "luna", None, {"text_md": ""})))
        p = R.validate(r, lookup=look, workspaces={"tattoo"}, tutorials={"t1"})
        txt = "\n".join(p)
        for want in ("workspace desconocido: nada", "tutorial desconocido: t9", "paso 3: la acción graphics.view.fit es de graphics",
                     "paso 4: detail: mayor que 10", "paso 4: mode: valor no permitido", "paso 4: parámetro desconocido: x",
                     "paso 5: acción desconocida graphics.no.existe", "paso 6: un paso assisted necesita una acción",
                     "paso 7: entorno desconocido", "paso 7: sin texto ni acción"):
            self.assertIn(want, txt)
        self.assertNotIn("paso 1", txt)
        self.assertNotIn("paso 2", txt)
        self.assertIn("sin pasos", R.validate(R.new_recipe("Vacía"), lookup=look))

    def test_params(self):
        a = FAKE["vector.ai.trace"]
        self.assertEqual(R.check_params(a, {"detail": 3, "mode": "bn", "smooth": True}), [])
        self.assertIn("falta el parámetro detail", R.check_params(a, {}))
        self.assertTrue(R.check_params(a, {"detail": 2.5}))
        self.assertTrue(R.check_params(a, {"detail": True}))
        self.assertTrue(R.check_params(a, {"detail": 2, "smooth": "sí"}))

    def test_safety_rules(self):
        k = lambda kind, aid, trusted=True: R.effective_kind({"kind": kind, "action": aid}, look(aid), trusted)[0]
        self.assertEqual(k("automated", "graphics.object.group"), "automated")
        self.assertEqual(k("automated", "graphics.view.fit"), "automated")
        self.assertEqual(k("automated", "graphics.file.export"), "assisted")       # escribe en disco
        self.assertEqual(k("automated", "graphics.edit.raw"), "assisted")          # sin deshacer
        self.assertEqual(k("automated", "graphics.object.group", False), "assisted")   # sin revisar
        self.assertEqual(k("automated", "graphics.gesture.alt_drag"), "manual")
        self.assertEqual(k("automated", "graphics.no.existe"), "manual")
        self.assertEqual(k("assisted", "graphics.file.export"), "assisted")
        self.assertEqual(k("manual", "graphics.object.group"), "manual")
        r = R.new_recipe("X", steps=steps(("automated", "graphics", "graphics.object.group", {"confirm": True})))
        self.assertEqual(R.plan(r, look)[0]["kind"], "assisted")
        imp = {**r, "origin": "importada", "reviewed": False}
        imp["steps"][0]["confirm"] = False
        self.assertFalse(R.trusted(imp))
        self.assertEqual(R.plan(imp, look)[0]["kind"], "assisted")
        self.assertTrue(R.trusted({**imp, "reviewed": True}))

    def test_grants_envs_version(self):
        r = R.new_recipe("X", workspaces=["tattoo"], requires={"grants": ["academy.runner"], "min_version": "0.5"},
                         steps=steps(("automated", "vector", "vector.ai.trace", {"params": {"detail": 2}}),
                                     ("manual", "graphics", None, {}), ("manual", "ws:dtf", None, {})))
        self.assertEqual(R.envs_of(r), ["vector", "graphics", "ws:dtf"])
        self.assertEqual(R.required_grants(r, look), ["academy.runner", "environment.vector.access",
                                                      "environment.graphics.access", "workspace.dtf.access",
                                                      "workspace.tattoo.access", "ai.vectorization"])
        self.assertTrue(R.too_new(r, "0.4.0"))
        self.assertFalse(R.too_new(r, "0.5.1"))
        self.assertFalse(R.too_new(R.new_recipe("Y"), "0.1"))

    def test_real_registry(self):
        r = R.new_recipe("Real", steps=steps(("automated", "graphics", "graphics.object.group", {}),
                                             ("assisted", "graphics", "graphics.file.export", {})))
        self.assertEqual(R.validate(r), [])
        self.assertEqual([x["kind"] for x in R.plan(r)], ["automated", "assisted"])

    def test_no_qt(self):
        code = ("import sys; import academy.recipe, academy.store; "
                "print(any(m.startswith('PySide6') for m in sys.modules))")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "False", out.stderr)


class Store(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        b = os.path.join(self.d, "assets")
        os.makedirs(os.path.join(b, "recetas"))
        inc = R.new_recipe("Incluida", id="inc", steps=steps(("manual", "graphics", None, {})))
        with open(os.path.join(b, "recetas", "inc.json"), "w", encoding="utf-8") as f:
            json.dump({**inc, "origin": "importada", "reviewed": False}, f)     # lo que diga el archivo no manda
        self.st = S.Store(os.path.join(self.d, "cfg"), builtin_dir=b)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_builtin_and_override(self):
        inc = self.st.get_recipe("inc")
        self.assertEqual((inc["origin"], inc["reviewed"]), ("incluida", True))
        self.assertFalse(self.st.delete_recipe("inc"))
        mine = self.st.save_recipe({**inc, "name": "Incluida cambiada"})
        self.assertEqual((mine["origin"], mine["version"]), ("propia", 2))
        self.assertEqual(self.st.get_recipe("inc")["name"], "Incluida cambiada")
        self.assertTrue(self.st.delete_recipe("inc"))
        self.assertEqual(self.st.get_recipe("inc")["name"], "Incluida")

    def test_versions(self):
        r = self.st.save_recipe(R.new_recipe("Mía", steps=steps(("manual", "graphics", None, {}))))
        self.assertEqual(self.st.save_recipe(r)["version"], 1)                  # sin cambios, misma versión
        self.assertEqual(self.st.recipe_versions(r["id"]), [])
        for i in range(S.VERSIONS + 3):
            r = self.st.save_recipe({**r, "description": f"cambio {i}"})
        self.assertEqual(r["version"], S.VERSIONS + 4)
        vs = self.st.recipe_versions(r["id"])
        self.assertEqual(len(vs), S.VERSIONS)
        self.assertEqual(vs[-1], r["version"] - 1)
        oldest = self.st.recipe_version(r["id"], vs[0])
        back = self.st.restore_recipe_version(r["id"], vs[0])
        self.assertEqual(back["description"], oldest["description"])
        self.assertEqual(back["version"], r["version"] + 1)
        self.assertEqual(len(self.st.recipe_versions(r["id"])), S.VERSIONS)     # la actual se guardó, sin pasarse
        self.assertEqual(self.st.recipe_version(r["id"], r["version"])["description"], r["description"])

    def test_duplicate_export_import(self):
        r = self.st.save_recipe(R.new_recipe("Logo", steps=steps(("automated", "graphics",
                                                                   "graphics.object.group", {}))))
        dup = self.st.duplicate_recipe(r["id"])
        self.assertNotEqual(dup["id"], r["id"])
        self.assertEqual((dup["name"], dup["origin"], dup["version"]), ("Logo (copia)", "propia", 1))
        path = os.path.join(self.d, "logo" + S.RECIPE_EXT)
        self.st.export_recipe(r["id"], path)
        with open(path, encoding="utf-8") as f:
            self.assertNotIn("reviewed", json.load(f))                          # la confianza no viaja
        imp = self.st.import_recipe(path)
        self.assertNotEqual(imp["id"], r["id"])                                  # no pisa
        self.assertEqual((imp["origin"], imp["reviewed"], imp["version"]), ("importada", False, 1))
        self.assertEqual(R.plan(imp, look)[0]["kind"], "assisted")
        self.assertFalse(R.trusted(self.st.get_recipe(self.st.duplicate_recipe(imp["id"])["id"])))
        self.assertEqual(R.plan(self.st.set_reviewed(imp["id"]), look)[0]["kind"], "automated")

    def test_import_rejects(self):
        bad = os.path.join(self.d, "malo.pfrecipe")
        for data in ({"name": "Sin pasos"}, {"steps": []}, ["lista"]):
            with open(bad, "w", encoding="utf-8") as f:
                json.dump(data, f)
            with self.assertRaises(ValueError):
                self.st.import_recipe(bad)
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"id": "../../fuera", "name": "Ruta", "steps": [{"text_md": "a"}]}, f)
        r = self.st.import_recipe(bad)
        self.assertNotIn("..", r["id"])
        self.assertTrue(os.path.isfile(os.path.join(self.st.user_recipes_dir, r["id"], "receta.json")))
        with self.assertRaises(ValueError):
            self.st.save_recipe(R.new_recipe("X", id="../x"))
        self.assertFalse(self.st.is_user_recipe("../x"))
        self.assertFalse(self.st.delete_recipe("..\\cfg"))

    def test_damaged_and_links(self):
        r = self.st.save_recipe(R.new_recipe("Ligada", tutorials=["tut-a"], steps=steps(("manual", "", None, {}))))
        self.assertEqual([x["id"] for x in self.st.recipes_for("tut-a")], [r["id"]])
        with open(os.path.join(self.st.user_recipes_dir, r["id"], "receta.json"), "w", encoding="utf-8") as f:
            f.write("{roto")
        self.st._rcache = None
        self.assertIsNone(self.st.get_recipe(r["id"]))
        self.assertEqual([x["id"] for x in self.st.recipes()], ["inc"])

    def test_problems_with_real_data(self):
        r = R.new_recipe("Real", tutorials=["events-sesion-completa", "no-existe"], workspaces=["tattoo"],
                         steps=steps(("automated", "graphics", "graphics.object.group", {})))
        st = S.Store(os.path.join(self.d, "cfg2"))
        self.assertEqual(st.recipe_problems(r), ["tutorial desconocido: no-existe"])
        t = M.new_tutorial("Con receta", summary="x", recipes=["inc", "falta"])
        self.assertEqual(self.st.problems(t), ["receta desconocida: falta"])


if __name__ == "__main__":
    unittest.main()
