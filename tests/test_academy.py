"""ACADEMY B1: modelo de tutoriales, fuentes y categorías, y el almacén con «Mi aprendizaje». Sin Qt ni red."""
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
from academy import store as S  # noqa: E402


def _tut(title="Máscara de capa en Edits", **kw):
    kw.setdefault("summary", "Cómo aislar una zona.")
    return M.new_tutorial(title, **kw)


class Model(unittest.TestCase):
    def test_ids(self):
        a, b = M.make_id("Máscara de capa"), M.make_id("Máscara de capa")
        self.assertTrue(a.startswith("mascara-de-capa-"))
        self.assertNotEqual(a, b)
        self.assertEqual(M.slug("¡¡!!"), "tutorial")

    def test_platforms(self):
        self.assertEqual(M.platform_for("https://www.youtube.com/watch?v=x"), "youtube")
        self.assertEqual(M.platform_for("https://youtu.be/x"), "youtube")
        self.assertEqual(M.platform_for("https://www.instagram.com/reel/abc/"), "instagram")
        self.assertEqual(M.platform_for("https://notyoutube.com/x"), "web")
        self.assertEqual(M.new_source("https://www.instagram.com/reel/abc/")["embed"], "link_only")
        self.assertEqual(M.new_source("https://youtu.be/x")["embed"], "allowed")
        self.assertFalse(M.valid_url("javascript:alert(1)"))
        self.assertFalse(M.valid_url("file:///C:/x"))

    def test_clean_coerces_and_keeps_unknown(self):
        t = M.clean_tutorial({"id": "x-1", "title": "  T  ", "level": "experto", "minutes": "10", "premium": 1,
                              "envs": "edits", "actions": ["a", "a", 3, " "], "futuro": {"k": 1},
                              "sources": [{"url": "https://youtu.be/x", "duration": -4, "embed": "raro"}, "nada"]})
        self.assertEqual(t["title"], "T")
        self.assertEqual(t["level"], "inicial")
        self.assertIsNone(t["minutes"])
        self.assertIs(t["premium"], True)
        self.assertEqual(t["envs"], ["edits"])
        self.assertEqual(t["actions"], ["a"])
        self.assertEqual(t["futuro"], {"k": 1})            # una versión futura no pierde sus claves
        self.assertEqual(len(t["sources"]), 1)
        self.assertIsNone(t["sources"][0]["duration"])
        self.assertEqual(t["sources"][0]["embed"], "allowed")
        self.assertEqual(t["schema"], M.SCHEMA)

    def test_validate(self):
        cats = {"fotografia": {}}
        t = _tut(envs=["edits", "photoshop"], categories=["fotografia", "cocina"], workspaces=["nada"],
                 actions=["graphics.object.group", "edits.inventada"],
                 sources=[M.new_source("https://youtu.be/x"), {"url": "ftp://x", "title": "a"}])
        p = M.validate(t, categories=cats, workspaces={"tattoo"},
                       action_exists=lambda a: a == "graphics.object.group")
        self.assertIn("entorno desconocido: photoshop", p)
        self.assertIn("categoría desconocida: cocina", p)
        self.assertIn("workspace desconocido: nada", p)
        self.assertIn("acción desconocida: edits.inventada", p)
        self.assertTrue(any(x.startswith("fuente sin autor") for x in p))   # atribución obligatoria
        self.assertTrue(any(x.startswith("URL no válida") for x in p))
        self.assertEqual(M.validate(_tut()), [])
        self.assertIn("sin contenido: ni resumen, ni guía, ni fuente", M.validate(M.new_tutorial("Vacío")))

    def test_categories_tree(self):
        c = M.clean_categories([{"id": "a", "name": "A"}, {"id": "a.b", "name": "B", "parent": "a"},
                                {"id": "a.b.c", "name": "C", "parent": "a.b"}, {"id": "x", "name": "X", "parent": "y"},
                                {"id": "p", "name": "P", "parent": "q"}, {"id": "q", "name": "Q", "parent": "p"},
                                {"id": "MAL", "name": "?"}, {"name": "sin id"}])
        self.assertNotIn("MAL", c)
        self.assertIsNone(c["x"]["parent"])                  # padre desconocido → raíz
        self.assertTrue(c["p"]["parent"] is None or c["q"]["parent"] is None)   # sin ciclos
        self.assertEqual(M.descendants(c, "a"), {"a", "a.b", "a.b.c"})
        self.assertEqual([k["id"] for k in M.children(c, "a")], ["a.b"])

    def test_search_and_related(self):
        cats = M.clean_categories([{"id": "fotografia", "name": "F"},
                                   {"id": "fotografia.retrato", "name": "R", "parent": "fotografia"}])
        a = _tut("Retrato cinematográfico", envs=["studio"], categories=["fotografia.retrato"],
                 techniques=["gradación"], programs=["Lightroom"], level="intermedio")
        b = _tut("Logo con pluma", envs=["vector"], actions=["vector.tool.pen"], premium=True)
        c = _tut("Gradación de color en retratos", envs=["studio"], techniques=["gradación"])
        ts = [a, b, c]
        self.assertEqual(M.search(ts, category="fotografia", categories=cats), [a])   # incluye subcategorías
        self.assertEqual(M.search(ts, env="vector"), [b])
        self.assertEqual(M.search(ts, program="lightroom"), [a])
        self.assertEqual(M.search(ts, free_only=True), [a, c])
        self.assertEqual(M.search(ts, level="intermedio"), [a])
        self.assertEqual(M.search(ts, text="gradacion"), [c, a])    # sin acentos; en el título primero
        self.assertEqual(M.related(a, ts), [c])


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.builtin = os.path.join(self.dir, "assets")
        os.makedirs(os.path.join(self.builtin, "tutoriales"))
        shutil.copy(os.path.join(S.ASSETS, "categorias.json"), self.builtin)
        inc = _tut("Incluido", id="incluido-1")
        with open(os.path.join(self.builtin, "tutoriales", "incluido-1.json"), "w", encoding="utf-8") as f:
            json.dump(inc, f)
        self.s = S.Store(os.path.join(self.dir, "cfg"), builtin_dir=self.builtin)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_real_categories_file(self):
        cats = S.Store(self.dir).categories()
        for cid in ("fotografia", "diseno_grafico", "diseno_vectorial", "ilustracion", "tatuaje", "moda",
                    "rotulacion", "fotografia.producto", "fotografia.inmobiliaria", "fotografia.gastronomia",
                    "fotografia.deporte", "branding", "produccion.dtf", "produccion.grabado"):
            self.assertIn(cid, cats)

    def test_save_override_delete(self):
        self.assertEqual(self.s.get("incluido-1")["origin"], "incluida")
        t = dict(self.s.get("incluido-1"), summary="Cambiado")
        saved = self.s.save(t)
        self.assertEqual(saved["origin"], "propia")
        self.assertEqual(saved["version"], 2)
        self.assertEqual(self.s.get("incluido-1")["summary"], "Cambiado")
        self.assertEqual(self.s.save(saved)["version"], 2)     # sin cambios no sube
        self.assertTrue(self.s.delete("incluido-1"))
        self.assertEqual(self.s.get("incluido-1")["origin"], "incluida")   # vuelve la incluida
        self.assertFalse(self.s.delete("incluido-1"))          # las incluidas no se borran
        with self.assertRaises(ValueError):
            self.s.save({"title": " "})

    def test_duplicate_export_import(self):
        d = self.s.duplicate("incluido-1")
        self.assertNotEqual(d["id"], "incluido-1")
        self.assertTrue(d["title"].endswith("(copia)"))
        path = self.s.export(d["id"], os.path.join(self.dir, "x" + S.FILE_EXT))
        imp = self.s.import_file(path)                           # mismo id ya existe → otro id
        self.assertNotEqual(imp["id"], d["id"])
        self.assertEqual(imp["origin"], "importada")
        bad = os.path.join(self.dir, "bad.pftutorial")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"id": "../../fuera", "title": "Malo", "summary": "x"}, f)
        imp2 = self.s.import_file(bad)                           # id peligroso → id nuevo
        self.assertNotIn("/", imp2["id"])
        self.assertTrue(os.path.isfile(os.path.join(self.s.user_tutorials_dir, imp2["id"] + ".json")))
        with open(bad, "w", encoding="utf-8") as f:
            json.dump([1, 2], f)
        with self.assertRaises(ValueError):
            self.s.import_file(bad)

    def test_damaged_files_set_aside(self):
        os.makedirs(self.s.user_tutorials_dir)
        p = os.path.join(self.s.user_tutorials_dir, "roto.json")
        with open(p, "w", encoding="utf-8") as f:
            f.write("{no es json")
        self.assertEqual([t["id"] for t in self.s.tutorials()], ["incluido-1"])
        self.assertFalse(os.path.exists(p))
        self.assertTrue(any(n.startswith("roto.json.dañado") for n in os.listdir(self.s.user_tutorials_dir)))

    def test_user_categories(self):
        self.s.add_category("fotografia.nocturna", "Nocturna", parent="fotografia")
        self.assertEqual(self.s.categories()["fotografia.nocturna"]["parent"], "fotografia")
        with self.assertRaises(ValueError):
            self.s.add_category("x", "X", parent="no_existe")
        with self.assertRaises(ValueError):
            self.s.add_category("Mal Id", "X")

    def test_learning(self):
        tid = "incluido-1"
        self.s.set_favorite(tid)
        self.s.set_later(tid)
        self.assertEqual([t["id"] for t in self.s.favorites()], [tid])
        self.assertEqual([t["id"] for t in self.s.later()], [tid])
        self.s.mark_opened(tid, 0.5)
        self.s.mark_opened(tid, 0.2)                             # el progreso no baja
        b = self.s.learning()[tid]
        self.assertEqual(b["progress"], 0.5)
        self.assertFalse(b["seen"])
        self.s.mark_opened(tid, 1.0)
        self.assertTrue(self.s.learning()[tid]["seen"])
        self.assertEqual([t["id"] for t in self.s.history()], [tid])
        self.s.set_favorite("ya-no-existe")                      # se guarda, pero no sale en las listas
        self.assertIn("ya-no-existe", self.s.learning())
        self.assertEqual(len(self.s.favorites()), 1)

    def test_history_is_bounded(self):
        for i in range(S.HISTORY + 5):
            self.s.mark_opened(f"t{i}")
        self.s.set_favorite("t0")                                # los favoritos no se olvidan
        items = self.s.learning()
        self.assertLessEqual(len(items), S.HISTORY + 1)
        self.assertIn("t0", items)

    def test_problems_use_real_registries(self):
        t = _tut(actions=["graphics.object.group", "graphics.inventada"], workspaces=["tattoo"],
                 categories=["tatuaje"])
        p = self.s.problems(t)
        self.assertEqual(p, ["acción desconocida: graphics.inventada"])

    def test_no_qt(self):
        code = ("import sys; sys.path.insert(0, r'%s'); import academy.store as S; "
                "S.Store(r'%s').problems({'id': 'a', 'title': 't', 'summary': 's', 'envs': [], 'categories': [],"
                " 'workspaces': [], 'actions': ['x.y'], 'sources': []}); "
                "print(any(m.startswith('PySide6') for m in sys.modules))") % (ROOT, self.dir)
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip(), "False", out.stderr)


if __name__ == "__main__":
    unittest.main()
