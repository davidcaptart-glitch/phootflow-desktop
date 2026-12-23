"""PRODUCT STUDIO, fase 1: proyecto, productos, fotos, perfiles de categoría, registro y vista (sin fotos reales)."""
import os
import shutil
import tempfile
import time
import unittest

import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import product.model as PM  # noqa: E402
import product.profiles as PP  # noqa: E402
import product.store as PS  # noqa: E402
import product.thumbs as PT  # noqa: E402
from workspaces import registry as R  # noqa: E402


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        self.folder = os.path.join(self.dir, "Proyecto fotos")
        self.src = os.path.join(self.dir, "tarjeta")
        os.makedirs(self.src)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def photo(self, name: str, color=(200, 30, 30), size=(64, 48)) -> str:
        p = os.path.join(self.src, name)
        Image.new("RGB", size, color).save(p)
        return p


class TestModel(Tmp):
    def test_new_and_normalize(self):
        doc = PM.new_project("Cosmética otoño", "cosmetica", self.folder)
        self.assertEqual(doc["format"], PM.FORMAT)
        self.assertEqual(doc["category"], "cosmetica")
        self.assertEqual(doc["folder"], os.path.abspath(self.folder))
        with self.assertRaises(ValueError):
            PM.normalize({"format": "otra-cosa"})
        with self.assertRaises(ValueError):
            PM.normalize({"format": PM.FORMAT, "version": PM.VERSION + 1})
        # basura: sin inventar productos ni romper
        d = PM.normalize({"name": "", "products": [None, {"name": "A", "images": [{"asset": "zzz"}]}, 3],
                          "assets": {"x": {"path": ""}}})
        self.assertEqual(d["name"], "Proyecto sin título")
        self.assertEqual(len(d["products"]), 1)
        self.assertEqual(d["products"][0]["images"], [])   # su ficha no existe
        self.assertEqual(d["assets"], {})

    def test_products_attributes_variants(self):
        doc = PM.new_project("P", folder=self.folder)
        p = PM.add_product(doc, "Sérum 30 ml", "SR-30")
        PM.set_product(doc, p["id"], attributes=[["Capacidad", "30 ml"], ["", "x"], ["capacidad", "dup"]],
                       tags=["piel", " ", "noche"])
        self.assertEqual(p["attributes"], [["Capacidad", "30 ml"]])
        self.assertEqual(p["tags"], ["piel", "noche"])
        v = PM.add_variant(doc, p["id"], "Rosa", [["Color", "Rosa"]])
        self.assertEqual(PM.effective_category(doc, p), "otros")
        PM.set_product(doc, p["id"], category="joyeria")
        self.assertEqual(PM.effective_category(doc, p), "joyeria")
        rows = PM.products_table(doc)
        self.assertEqual(rows[0]["Variante"], "Rosa")
        self.assertEqual(rows[0]["Color"], "Rosa")
        self.assertEqual(rows[0]["Capacidad"], "30 ml")
        PM.remove_variant(doc, p["id"], v["id"])
        self.assertEqual(PM.products_table(doc)[0]["Variante"], "")

    def test_import_copies_without_touching_the_source(self):
        doc = PM.new_project("P", folder=self.folder)
        p = PM.add_product(doc, "Reloj / acero")
        a, b = self.photo("a.jpg"), self.photo("b.png", (10, 10, 200))
        before = os.stat(a).st_mtime, os.path.getsize(a)
        new = PM.import_photos(doc, p["id"], [a, b, a, os.path.join(self.src, "no.txt")])
        self.assertEqual(len(new), 2)
        self.assertTrue(os.path.isfile(a))   # el original sigue donde estaba, igual
        self.assertEqual((os.stat(a).st_mtime, os.path.getsize(a)), before)
        dst = PM.image_path(doc, new[0])
        self.assertTrue(dst.startswith(os.path.join(os.path.abspath(self.folder), PM.ORIGINALS)))
        self.assertIn("Reloj acero", dst)   # nombre de carpeta seguro
        self.assertEqual([im["role"] for im in p["images"]], ["principal", "secundaria"])
        self.assertEqual(doc["assets"][new[0]["asset"]]["source"], os.path.abspath(a))
        # volver a importar la misma foto no duplica ni crea «a (2).jpg»
        self.assertEqual(PM.import_photos(doc, p["id"], [a]), [])
        self.assertEqual(sorted(os.listdir(os.path.dirname(dst))), ["a.jpg", "b.png"])
        # otra foto con el mismo nombre no pisa la que hay
        os.remove(a)
        a2 = self.photo("a.jpg", (0, 255, 0), (80, 40))
        n2 = PM.import_photos(doc, p["id"], [a2])
        self.assertTrue(PM.image_path(doc, n2[0]).endswith("a (2).jpg"))

    def test_roles_origins_links_rebase(self):
        doc = PM.new_project("P", folder=self.folder)
        p = PM.add_product(doc, "Botella")
        i1, i2 = PM.import_photos(doc, p["id"], [self.photo("1.jpg"), self.photo("2.jpg")])
        PM.set_image(doc, p["id"], i2["id"], role="principal", origin="generated")
        self.assertEqual(PM.image(doc, p["id"], i1["id"])["role"], "secundaria")   # una sola principal
        self.assertFalse(PM.is_documentary(i2))
        self.assertEqual(PM.summary(doc)["generated"], 1)
        self.assertEqual(set(PM.links(doc).values()), {"ok"})
        path = PM.image_path(doc, i1)
        os.utime(path, (time.time() + 20, time.time() + 20))
        self.assertEqual(PM.links(doc)[i1["id"]], "modified")
        PM.accept_change(doc, p["id"], i1["id"])
        self.assertEqual(PM.links(doc)[i1["id"]], "ok")
        # la carpeta de fotos se mueve: las de dentro se vuelven a encontrar por su ruta relativa
        moved = os.path.join(self.dir, "movida")
        shutil.move(self.folder, moved)
        self.assertEqual(PM.links(doc)[i1["id"]], "missing")
        self.assertEqual(PM.rebase(doc, moved), 2)
        self.assertEqual(doc["folder"], os.path.abspath(moved))
        self.assertEqual(set(PM.links(doc).values()), {"ok"})
        # quitar la foto no borra el archivo y su ficha se va
        PM.remove_image(doc, p["id"], i1["id"])
        self.assertTrue(os.path.isfile(PM.image_path(doc, i2)))
        self.assertNotIn(i1["asset"], doc["assets"])

    def test_edit_state_and_pipeline(self):
        doc = PM.new_project("P", folder=self.folder)
        self.assertEqual(PM.pipeline(doc)[0]["state"], "next")
        p = PM.add_product(doc, "Zapatilla")
        steps = {s["key"]: s["state"] for s in PM.pipeline(doc)}
        self.assertEqual((steps["products"], steps["photos"]), ("done", "next"))
        self.assertEqual((steps["scene"], steps["light"]), ("todo", "unavailable"))
        im = PM.import_photos(doc, p["id"], [self.photo("z.jpg")])[0]
        path = PM.image_path(doc, im)
        self.assertEqual(PM.edit_state(path), {"studio": False, "edits": False})
        sd = os.path.join(os.path.dirname(path), ".phootflow", "studio")
        os.makedirs(sd)
        with open(os.path.join(sd, "z.jpg.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        self.assertTrue(PM.edit_state(path)["studio"])
        self.assertEqual({s["key"]: s["state"] for s in PM.pipeline(doc)}["edit"], "done")


class TestStore(Tmp):
    def test_save_load_versions_trash(self):
        doc = PS.create(self.cfg, "Catálogo", self.folder, "relojeria", brand="Marca", client="Cliente")
        self.assertTrue(os.path.isdir(self.folder))
        p = PM.add_product(doc, "Reloj")
        PM.import_photos(doc, p["id"], [self.photo("r.jpg")])
        PS.STORE.save(self.cfg, doc)
        back = PS.STORE.load(self.cfg, doc["id"])
        self.assertEqual(back["products"][0]["name"], "Reloj")
        self.assertEqual(back["brand"], "Marca")
        lst = PS.STORE.list_projects(self.cfg)
        self.assertEqual((lst[0]["products"], lst[0]["images"]), (1, 1))
        PS.STORE.snapshot(self.cfg, doc, "antes")
        self.assertTrue(PS.STORE.versions(self.cfg, doc["id"]))
        # recuperación tras un cierre inesperado
        doc["notes"] = "sin guardar"
        PS.STORE.autosave(self.cfg, doc)
        os.utime(PS.STORE.path_of(self.cfg, doc["id"]) + ".autosave", (time.time() + 5, time.time() + 5))
        self.assertEqual(PS.STORE.recovery(self.cfg, doc["id"])["notes"], "sin guardar")
        # copia: comparte la carpeta de fotos, sin duplicarlas
        cp = PS.duplicate(self.cfg, back)
        self.assertNotEqual(cp["id"], back["id"])
        self.assertEqual(cp["folder"], back["folder"])
        # papelera: el proyecto se va y vuelve; las fotos no se tocan
        PS.STORE.delete(self.cfg, doc["id"])
        self.assertTrue(os.path.isfile(PM.image_path(back, back["products"][0]["images"][0])))
        trash = PS.STORE.deleted_projects(self.cfg)
        self.assertEqual(trash[0]["name"], "Catálogo")
        PS.STORE.restore_deleted(self.cfg, trash[0]["folder"])
        self.assertEqual(PS.STORE.load(self.cfg, doc["id"])["name"], "Catálogo")

    def test_thumbnail(self):
        doc = PM.new_project("P", folder=self.folder)
        p = PM.add_product(doc, "X")
        im = PM.import_photos(doc, p["id"], [self.photo("t.jpg", size=(400, 300))])[0]
        t = PT.thumbnail(self.cfg, doc["assets"][im["asset"]])
        self.assertTrue(t and os.path.isfile(t))
        with Image.open(t) as th:
            self.assertLessEqual(max(th.size), PT.SIDE)


class TestProfiles(Tmp):
    def test_builtin(self):
        ps = PP.all_profiles(self.cfg)
        self.assertEqual(len(ps), 20)
        for pid in ("cosmetica", "perfumeria", "joyeria", "relojeria", "electronica", "alimentacion", "bebidas",
                    "calzado", "moda", "accesorios", "mobiliario", "decoracion", "herramientas", "maquinaria",
                    "industrial", "automocion", "deportes", "juguetes", "sanitarios", "otros"):
            self.assertIn(pid, ps)
            p = ps[pid]
            self.assertEqual(PP.validate(p), [], pid)
            self.assertTrue(p["ratios"] and p["shots"])
            self.assertIn(p["preflight"]["background"], PP.BACKGROUNDS)
            self.assertLessEqual(p["preflight"]["fill_min"], p["preflight"]["fill_max"])
        self.assertEqual(PP.get(self.cfg, "no-existe")["id"], PP.DEFAULT)

    def test_user_override_keeps_unknown_and_restores(self):
        p = dict(PP.get(self.cfg, "joyeria"), ratios=[[1, 1], [0, 3], "x"], futuro={"a": 1})
        PP.save_user(self.cfg, p)
        got = PP.get(self.cfg, "joyeria")
        self.assertEqual(got["origin"], "modificada")
        self.assertEqual(got["ratios"], [[1, 1]])
        self.assertEqual(got["futuro"], {"a": 1})
        self.assertIn("Clave desconocida: futuro", PP.validate(got))
        PP.save_user(self.cfg, {"id": "vinos", "name": "Vinos", "shots": ["principal", "inventado"]})
        self.assertEqual(PP.get(self.cfg, "vinos")["origin"], "propia")
        self.assertEqual(PP.get(self.cfg, "vinos")["shots"], ["principal"])
        self.assertTrue(PP.delete_user(self.cfg, "joyeria"))
        self.assertEqual(PP.get(self.cfg, "joyeria")["origin"], "incluida")
        with self.assertRaises(ValueError):
            PP.clean({"id": "Mal Id"})


class TestWorkspace(unittest.TestCase):
    def test_registered_and_gated(self):
        w = R.get("product")
        self.assertIsNotNone(w)
        self.assertEqual((w.code, w.grant, w.status), ("WS-PRODUCT", D.WS_PRODUCT_ACCESS, R.DEVELOPMENT))
        self.assertEqual(w.requires, ("studio", "edits"))
        self.assertTrue(w.functional)
        self.assertIn(w, R.all_workspaces())
        self.assertFalse(R.access(w, EN.Entitlements({})).ok)
        self.assertTrue(R.access(w, EN.Entitlements(None)).ok)   # token v1 = todo
        only_ws = R.access(w, EN.Entitlements({D.WS_PRODUCT_ACCESS: None}))
        self.assertFalse(only_ws.ok)   # sin Studio ni Edits no se entra
        self.assertIn("STUDIO", only_ws.message)

    def test_catalog_rule(self):
        # complemento de PHOTOGRAPHY, incluido en COMPLETE; aún no se vende
        cat = D.catalog_v1()
        oferta = D.workspace_offer(cat, "WS-PRODUCT")
        self.assertEqual(oferta, {"PF-PHO": "opcional", "PF-ALL": "incluido"})
        row = cat["productos"]["WS-PRODUCT"]
        self.assertFalse(row["vendible"])
        self.assertEqual(row["requiere"], [D.STUDIO, D.EDITS])
        self.assertIn(D.WS_PRODUCT_ACCESS, D.current_composition(cat, "PF-ALL")["derechos"])
        self.assertNotIn(D.WS_PRODUCT_ACCESS, D.current_composition(cat, "PF-PHO")["derechos"])
        self.assertNotIn("product", D.ENVIRONMENTS)


class TestView(Tmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        import product.view as PV
        self.opened = []

        class Host:
            def open_from_flow(host, env, path):
                self.opened.append((env, path))

        self.v = PV.ProductView(self.cfg, Host())
        self.v.qs = QSettings(os.path.join(self.dir, "p.ini"), QSettings.IniFormat)

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_empty_state(self):
        self.assertIsNone(self.v.doc)
        self.assertFalse(self.v.b_new_prod.isEnabled())
        self.assertEqual(self.v.c_list.count(), 20)
        from PySide6.QtCore import Qt
        self.assertFalse(self.v.nav.item(6).flags() & Qt.ItemIsEnabled)   # la primera planificada

    def test_built_with_kit(self):
        """Kit común de los workspaces (docs/estilo_comun.md §2): Panel primero, lo planificado con candado."""
        from PySide6.QtCore import Qt
        import workspaces.view_kit as VK
        from workspaces import registry as R
        f = self.v.frame
        self.assertIsInstance(f, VK.WorkspaceFrame)
        self.assertEqual(f.keys()[:6], ["panel", "products", "cutout", "scene", "shop", "categories"])
        planned = [w for w, _, st in R.get("product").workflows if st == "planned"]
        self.assertTrue(planned)
        self.assertEqual(f.keys()[6:], planned)
        self.assertNotIn("cutout", planned)
        self.assertTrue(all(f.is_locked(k) for k in planned))
        self.assertEqual(f.current(), "panel")
        self.assertFalse(self.v.nav.item(1).flags() & Qt.ItemIsEnabled)   # sin proyecto, Productos apagado
        self.v.show_section("categories")
        self.assertEqual(f.current(), "categories")
        self.v.show_section("virtual_light")                               # bloqueada: al Panel
        self.assertEqual(f.current(), "panel")
        self.assertEqual(self.v.name.objectName(), "wsTitle")
        doc = PS.create(self.cfg, "Relojes", self.folder, "relojeria")
        self.v.open_project(doc["id"])
        self.assertTrue(self.v.nav.item(1).flags() & Qt.ItemIsEnabled)
        self.v.show_section("products")
        self.assertEqual(f.current(), "products")

    def test_no_own_styles(self):
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "product", "view.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("setStyleSheet", src)
        self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}\b", src))
        self.assertNotRegex(src, r"\bprd(Bar|Nav|Name|Title|Sub|Warn|Empty)\b")

    def test_full_flow(self):
        doc = PS.create(self.cfg, "Perfumes", self.folder, "perfumeria")
        self.v.open_project(doc["id"])
        self.assertEqual(self.v.name.text(), "Perfumes")
        p = PM.add_product(self.v.doc, "Eau de parfum")
        self.v._changed("Nuevo producto")
        self.v._refresh_products(select=p["id"])
        PM.import_photos(self.v.doc, p["id"], [self.photo("f.jpg"), self.photo("d.jpg")])
        self.v._changed("Importar fotos")
        self.v._refresh_images()
        self.assertEqual(self.v.im_list.count(), 2)
        self.v.im_list.setCurrentRow(1)
        self.v._set_image(role="detalle", angle="tapón")
        self.assertEqual(self.v.doc["products"][0]["images"][1]["role"], "detalle")
        self.v._set_product(sku="EDP-50")
        self.v.open_image("edits")
        self.assertEqual(self.opened[-1][0], "edits")
        self.assertTrue(os.path.isfile(self.opened[-1][1]))   # abrir guarda antes
        saved = PS.STORE.load(self.cfg, doc["id"])
        self.assertEqual(saved["products"][0]["sku"], "EDP-50")
        self.assertEqual(saved["products"][0]["images"][1]["angle"], "tapón")
        self.v.undo()
        self.assertEqual(self.v.doc["products"][0]["sku"], "")
        self.v._set_field("brand", "Maison")
        self.v.save_now()
        self.assertEqual(PS.STORE.load(self.cfg, doc["id"])["brand"], "Maison")
        self.assertEqual([s["state"] for s in PM.pipeline(self.v.doc)][:2], ["done", "done"])


if __name__ == "__main__":
    unittest.main()
