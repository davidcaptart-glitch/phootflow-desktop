"""Pruebas de los proveedores (local y carpeta sincronizada) y de la configuración de almacenamiento."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import config as C  # noqa: E402
from storage import providers as P  # noqa: E402


def _write(path, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def _read(path) -> bytes:
    with open(path, "rb") as f:
        return f.read()


class PathsTest(unittest.TestCase):
    def test_clean_path(self):
        self.assertEqual(P.clean_path("a\\b//c/./d"), "a/b/c/d")
        self.assertEqual(P.clean_path(""), "")
        for bad in ("/abs", "C:/x", "c:x", "a/../b", "..", "a/b?c", "a/con. ", "x/y "):
            with self.assertRaises(P.PathError, msg=bad):
                P.clean_path(bad)
        self.assertEqual(P.join("a", "", "b/c", "d.jpg"), "a/b/c/d.jpg")


class LocalProviderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "raiz")
        os.makedirs(self.root)
        self.trashed = []
        self.prov = P.LocalProvider.at(self.root, trash=self.trashed.extend)
        self.src = _write(os.path.join(self.tmp, "fuera", "foto.jpg"), b"contenido A")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_write_never_overwrites_silently(self):
        e = self.prov.write_from(self.src, "Clientes/Ana/foto.jpg")
        self.assertEqual((e.path, e.name, e.is_dir, e.size), ("Clientes/Ana/foto.jpg", "foto.jpg", False, 11))
        dst = os.path.join(self.root, "Clientes", "Ana", "foto.jpg")
        self.assertEqual(os.path.getmtime(dst), os.path.getmtime(self.src))     # conserva la fecha
        # mismo contenido: no hace nada
        self.prov.write_from(self.src, "Clientes/Ana/foto.jpg")
        other = _write(os.path.join(self.tmp, "fuera", "otra.jpg"), b"contenido B")
        with self.assertRaises(P.Conflict) as cm:
            self.prov.write_from(other, "Clientes/Ana/foto.jpg")
        self.assertEqual(cm.exception.path, "Clientes/Ana/foto.jpg")
        self.assertEqual(_read(dst), b"contenido A")
        self.prov.write_from(other, "Clientes/Ana/foto.jpg", overwrite=True)
        self.assertEqual(_read(dst), b"contenido B")
        self.assertFalse(os.path.exists(dst + ".part"))

    def test_stays_inside_root(self):
        for bad in ("../fuera/foto.jpg", "/x", "C:/Windows"):
            with self.assertRaises(P.PathError):
                self.prov.write_from(self.src, bad)
        with self.assertRaises(P.PathError):
            self.prov.trash("")

    def test_list_stat_mkdir_move_rename(self):
        self.prov.mkdir("B/sub")
        self.prov.write_from(self.src, "a.jpg")
        _write(os.path.join(self.root, ".phootflow", "x.json"), b"{}")     # oculta: no se lista
        names = [(e.name, e.is_dir) for e in self.prov.list("")]
        self.assertEqual(names, [("B", True), ("a.jpg", False)])
        self.assertIsNone(self.prov.stat("no.jpg"))
        with self.assertRaises(P.NotFound):
            self.prov.list("no")
        e = self.prov.move("a.jpg", "B/sub/b.jpg")
        self.assertEqual(e.path, "B/sub/b.jpg")
        self.prov.write_from(self.src, "c.jpg")
        with self.assertRaises(P.Conflict):
            self.prov.move("c.jpg", "B/sub/b.jpg")
        self.assertEqual(self.prov.rename("B/sub/b.jpg", "final.jpg").path, "B/sub/final.jpg")
        self.assertEqual(self.prov.rename("c.jpg", "C.jpg").name, "C.jpg")      # solo mayúsculas
        with self.assertRaises(P.Conflict):
            self.prov.mkdir("C.jpg")

    def test_read_trash_quota_caps(self):
        self.prov.write_from(self.src, "x/a.jpg")
        out = self.prov.read_to("x/a.jpg", os.path.join(self.tmp, "bajada", "a.jpg"))
        self.assertEqual(_read(out), b"contenido A")
        self.assertEqual(self.prov.local_path("x/a.jpg"), os.path.join(self.root, "x", "a.jpg"))
        self.prov.trash("x/a.jpg")
        self.assertEqual(self.trashed, [os.path.join(self.root, "x", "a.jpg")])
        with self.assertRaises(P.NotFound):
            self.prov.trash("no.jpg")
        q = self.prov.quota()
        self.assertGreater(q.total, 0)
        self.assertFalse(self.prov.can("delete"))
        with self.assertRaises(P.Unsupported):
            self.prov.delete("x")
        self.assertEqual(self.prov.describe()["provider"], "local")

    def test_make(self):
        s = P.make({"id": "od", "provider": "synced", "root": self.root, "extra": {"client": "onedrive"}})
        self.assertIsInstance(s, P.SyncedFolderProvider)
        self.assertEqual(s.describe()["client"], "onedrive")
        self.assertIsNone(s.quota())
        with self.assertRaises(P.Unsupported):
            P.make({"id": "x", "provider": "ftp"})
        with self.assertRaises(P.PathError):
            P.make({"id": "x", "provider": "local"})


class DetectTest(unittest.TestCase):
    def test_detect(self):
        tmp = tempfile.mkdtemp()
        try:
            od = os.path.join(tmp, "OneDrive")
            db = os.path.join(tmp, "Dropbox")
            g = os.path.join(tmp, "G")
            for d in (od, db, os.path.join(g, "Mi unidad")):
                os.makedirs(d)
            _write(os.path.join(tmp, "appdata", "Dropbox", "info.json"),
                   json.dumps({"personal": {"path": db}}).encode())
            env = {"OneDrive": od, "OneDriveConsumer": od, "APPDATA": os.path.join(tmp, "appdata")}
            found = P.detect(env=env, drives=[g])
            self.assertEqual([(f["client"], f["root"]) for f in found],
                             [("gdrive_desktop", os.path.join(g, "Mi unidad")), ("onedrive", od),
                              ("dropbox", db)])
            self.assertEqual(P.detect(env={}, drives=[]), [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.drive = os.path.join(self.tmp, "G", "Mi unidad")
        self.disk = os.path.join(self.tmp, "D")
        os.makedirs(self.drive)
        os.makedirs(self.disk)
        self.cfg = C.default_config()
        self.g = C.add_account(self.cfg, "synced", self.drive, "Drive del estudio", client="gdrive_desktop")
        self.d = C.add_account(self.cfg, "local", self.disk, "Disco D")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_no_rules_means_as_today(self):
        r = C.resolve(C.default_config(), "photos.raw")
        self.assertIsNone(r["account"])
        self.assertEqual(r["mode"], "hybrid")
        self.assertEqual(C.destination(C.default_config(), "deliveries", "a.jpg"), (None, None))

    def test_levels_override_field_by_field(self):
        """El ejemplo del encargo: Drive en general, PHOTOGRAPHY en una carpeta y SIGNAGE en otra."""
        C.add_rule(self.cfg, "global", category="*", account=self.g["id"], root="PhootFlow", mode="cloud_first",
                   versions=5)
        C.add_rule(self.cfg, "product", "PF-PHO", category="projects", root="Fotografía/Proyectos")
        C.add_rule(self.cfg, "workspace", "signage", category="*", account=self.d["id"], root="Rotulación")
        p = C.add_rule(self.cfg, "project", "boda-ana", category="deliveries", root="Clientes/Ana", keep_local="all")
        self.assertEqual(C.problems(self.cfg), [])

        r = C.resolve(self.cfg, "projects", products=["PF-PHO"])
        self.assertEqual((r["account"], r["root"], r["mode"], r["versions"]),
                         (self.g["id"], "Fotografía/Proyectos", "cloud_cache", 5))   # cloud_first = alias
        r = C.resolve(self.cfg, "projects", products=["PF-DES"])
        self.assertEqual(r["root"], "PhootFlow")
        r = C.resolve(self.cfg, "projects", products=["PF-PHO"], workspace="signage")
        self.assertEqual((r["account"], r["root"], r["mode"]), (self.d["id"], "Rotulación", "cloud_cache"))
        r = C.resolve(self.cfg, "deliveries", products=["PF-PHO"], project="boda-ana")
        self.assertEqual((r["account"], r["root"], r["keep_local"], r["mode"]),
                         (self.g["id"], "Clientes/Ana", "all", "cloud_cache"))
        self.assertEqual(r["why"]["root"], p["id"])

    def test_category_specificity_within_level(self):
        a = C.add_rule(self.cfg, "global", category="*", account=self.g["id"], root="Todo")
        b = C.add_rule(self.cfg, "global", category="photos.*", root="Fotos")
        c = C.add_rule(self.cfg, "global", category="photos.raw", root="RAW")
        self.assertEqual(C.resolve(self.cfg, "photos.raw")["root"], "RAW")
        self.assertEqual(C.resolve(self.cfg, "photos.edited")["why"]["root"], b["id"])
        self.assertEqual(C.resolve(self.cfg, "designs")["why"]["root"], a["id"])
        # el nivel manda sobre la categoría: un workspace con «*» gana a la global exacta
        C.add_rule(self.cfg, "workspace", "sports", category="*", root="Deporte")
        self.assertEqual(C.resolve(self.cfg, "photos.raw", workspace="sports")["root"], "Deporte")
        self.assertEqual(C.resolve(self.cfg, "photos.raw")["why"]["root"], c["id"])

    def test_account_change_does_not_inherit_other_root(self):
        C.add_rule(self.cfg, "global", account=self.g["id"], root="PhootFlow")
        C.add_rule(self.cfg, "workspace", "dtf", account=self.d["id"])
        r = C.resolve(self.cfg, "production", workspace="dtf")
        self.assertEqual((r["account"], r["root"]), (self.d["id"], ""))

    def test_destination_and_structure(self):
        C.add_rule(self.cfg, "global", category="deliveries", account=self.g["id"], root="Entregas",
                   structure="{year}/{client} - {project}")
        prov, path = C.destination(self.cfg, "deliveries", "Color/DSC1.jpg", project="boda-ana",
                                   values={"project": "Boda Ana: y Luis", "client": "Ana", "year": "2026"})
        self.assertIsInstance(prov, P.SyncedFolderProvider)
        self.assertEqual(path, "Entregas/2026/Ana - Boda Ana- y Luis/Color/DSC1.jpg")
        self.assertEqual(C.expand("{year}/{client} - {project}", {"year": "2026", "project": "X"}), "2026/X")
        self.assertEqual(C.expand("{client}/{project}", {}), "")

    def test_problems(self):
        C.add_rule(self.cfg, "project", category="photos.raw", account="no_existe", mode="rapido")
        C.add_rule(self.cfg, "global", category="inventada", versions=-1, structure="{nombre}", root="../x")
        C.add_account(self.cfg, "local", os.path.join(self.tmp, "no"), "Perdido")
        txt = "\n".join(C.problems(self.cfg))
        for frag in ("falta a qué project", "«no_existe» no existe", "modo desconocido", "categoría desconocida",
                     "0 o más", "{nombre}", "salir de la raíz", "no existe la carpeta"):
            self.assertIn(frag, txt)

    def test_accounts(self):
        dup = C.add_account(self.cfg, "local", self.disk, "Disco D")
        self.assertEqual(dup["id"], "disco_d_2")
        r = C.add_rule(self.cfg, account=dup["id"])
        self.assertEqual(C.remove_account(self.cfg, dup["id"]), [r["id"]])
        self.assertIsNotNone(C.account(self.cfg, dup["id"]))
        self.cfg["rules"].remove(r)
        self.assertEqual(C.remove_account(self.cfg, dup["id"]), [])
        self.assertIsNone(C.account(self.cfg, dup["id"]))
        with self.assertRaises(ValueError):
            C.add_account(self.cfg, "ftp")
        with self.assertRaises(P.NotFound):
            C.provider_for(self.cfg, "nada")

    def test_save_load_damaged_and_newer(self):
        cfgdir = os.path.join(self.tmp, "cfg")
        self.cfg["futuro"] = {"x": 1}
        C.add_rule(self.cfg, "global", account=self.g["id"])
        C.save(cfgdir, self.cfg)
        back = C.load(cfgdir)
        self.assertEqual(back["futuro"], {"x": 1})                 # claves desconocidas se conservan
        self.assertEqual(back["accounts"], self.cfg["accounts"])
        _write(C.path_for(cfgdir), b"{roto")
        self.assertEqual(C.load(cfgdir), C.default_config())
        self.assertTrue(any(n.startswith("almacenamiento.dañado-") for n in os.listdir(cfgdir)))
        newer = dict(self.cfg, schema=99)
        with self.assertRaises(ValueError):
            C.save(cfgdir, newer)


if __name__ == "__main__":
    unittest.main()


class EventsSyncedUploadTest(unittest.TestCase):
    """Events copia la entrega a la carpeta sincronizada con el proveedor común (`app.Worker.upload`, kind 2)."""

    def test_worker_upload_synced(self):
        import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)
        try:
            import app
            import engine as E
        except Exception as e:      # sin Qt o dependencias en este equipo
            self.skipTest(f"app no se importa: {e}")
        tmp = tempfile.mkdtemp()
        try:
            src = os.path.join(tmp, "Boda Ana")
            out = os.path.join(src, "Editadas")
            cloud = os.path.join(tmp, "OneDrive")
            os.makedirs(cloud)
            a = _write(os.path.join(out, E.DELIVERY_DIR, "Color", "DSC1.jpg"), b"jpg 1")
            _write(os.path.join(out, E.DELIVERY_DIR, "Color", "DSC2.jpg"), b"jpg 2")
            zp = _write(os.path.join(src, "Originales.zip"), b"zip")
            w = app.Worker("export", [], None, src, out, {"kind": 2, "folder": cloud, "originals": True})
            self.assertEqual(w.upload(zp), "")
            dst = os.path.join(cloud, "Boda Ana", "Editadas", *E.DELIVERY_DIR.replace("\\", "/").split("/"),
                               "Color", "DSC1.jpg")
            self.assertEqual(_read(dst), b"jpg 1")
            self.assertEqual(_read(os.path.join(cloud, "Boda Ana", "Originales", "Originales.zip")), b"zip")
            # segunda entrega: lo que cambió se sustituye, lo igual no se toca
            other = os.path.join(os.path.dirname(dst), "DSC2.jpg")
            os.utime(other, (1_000_000_000, 1_000_000_000))
            _write(a, b"jpg 1 retocada")
            w.upload(None)
            self.assertEqual(_read(dst), b"jpg 1 retocada")
            self.assertEqual(os.path.getmtime(other), 1_000_000_000)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
