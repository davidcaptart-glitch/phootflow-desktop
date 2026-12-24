"""Pruebas del File Reference Registry (storage/registry.py): sin red ni fotos reales."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import registry as R  # noqa: E402


def _read(path) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def _write(path, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.reg = R.Registry(os.path.join(self.tmp, "cfg", "almacenamiento", "registro.db"))

    def tearDown(self):
        self.reg.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def p(self, *parts):
        return os.path.join(self.tmp, *parts)

    def test_register_is_idempotent(self):
        a = _write(self.p("s", "a.jpg"), b"foto A" * 100)
        f1 = self.reg.register(a, kind="photo")
        f2 = self.reg.register(a)
        self.assertEqual(f1["id"], f2["id"])
        self.assertEqual(self.reg.count(), 1)
        self.assertEqual(f1["current_version"], R.content_hash(a))
        self.assertEqual(self.reg.versions(f1["id"])[0]["role"], "original")
        self.assertEqual(self.reg.status(f1["id"]), "ok")

    def test_legacy_id_matches_flow_assets(self):
        import hashlib
        a = _write(self.p("s", "a.jpg"), b"x")
        # misma fórmula que flow_assets.asset_id (sin importarlo: arrastra graphics_engine)
        want = "a" + hashlib.sha1(os.path.normcase(os.path.abspath(a)).encode("utf-8")).hexdigest()[:12]
        self.assertEqual(R.legacy_asset_id(a), want)
        f = self.reg.register(a)
        self.assertEqual(self.reg.resolve(want)["id"], f["id"])
        self.assertEqual(self.reg.resolve(f["id"])["id"], f["id"])
        self.assertIsNone(self.reg.resolve("a000000000000"))

    def test_flow_assets_formula_parity(self):
        try:
            import flow_assets
        except Exception as e:  # sin Qt/dependencias en este equipo
            self.skipTest(f"flow_assets no se importa: {e}")
        a = _write(self.p("s", "b.png"), b"y")
        self.assertEqual(R.legacy_asset_id(a), flow_assets.asset_id(a))

    def test_change_creates_new_version_and_keeps_old(self):
        a = _write(self.p("s", "a.jpg"), b"v1")
        f = self.reg.register(a)
        v1 = f["current_version"]
        _write(a, b"version dos, mas larga")
        self.assertEqual(self.reg.status(f["id"]), "modified")
        f2 = self.reg.register(a)
        self.assertEqual(f2["id"], f["id"])
        vs = self.reg.versions(f["id"])
        self.assertEqual([v["id"] for v in vs], [v1, R.content_hash(a)])
        self.assertEqual(vs[1]["role"], "working")
        self.assertEqual(vs[1]["parent"], v1)
        self.assertEqual(self.reg.status(f["id"]), "ok")

    def test_moved_file_keeps_identity(self):
        a = _write(self.p("s1", "a.arw"), b"RAW" * 1000)
        f = self.reg.register(a)
        old_legacy = R.legacy_asset_id(a)
        b = self.p("s2", "renombrada.arw")
        os.makedirs(os.path.dirname(b))
        shutil.move(a, b)
        self.assertEqual(self.reg.status(f["id"]), "missing")
        self.assertIsNone(self.reg.locate(f["id"]))
        f2 = self.reg.register(b)
        self.assertEqual(f2["id"], f["id"])
        self.assertEqual(self.reg.locate(f["id"]), R.norm_path(b))
        # los dos ids antiguos (ruta vieja y nueva) siguen resolviendo
        self.assertEqual(self.reg.resolve(old_legacy)["id"], f["id"])
        self.assertEqual(self.reg.resolve(R.legacy_asset_id(b))["id"], f["id"])
        self.assertEqual([loc["path"] for loc in self.reg.locations(f["id"])], [R.norm_path(b)])

    def test_copies_present_at_once_are_distinct_but_reported(self):
        a = _write(self.p("s", "a.jpg"), b"igual")
        b = _write(self.p("t", "a.jpg"), b"igual")
        fa, fb = self.reg.register(a), self.reg.register(b)
        self.assertNotEqual(fa["id"], fb["id"])
        self.assertEqual(self.reg.duplicates(), [sorted([fa["id"], fb["id"]])])

    def test_find_moved(self):
        a = _write(self.p("s", "a.jpg"), b"contenido unico" * 50)
        f = self.reg.register(a)
        _write(self.p("otra", "ruido.jpg"), b"x" * len(b"contenido unico" * 50))   # mismo tamaño, otro hash
        dest = self.p("otra", "sub", "a.jpg")
        os.makedirs(os.path.dirname(dest))
        shutil.move(a, dest)
        found = self.reg.find_moved(f["id"], [self.p("otra")])
        self.assertEqual(found, R.norm_path(dest))
        self.assertEqual(self.reg.locate(f["id"]), R.norm_path(dest))
        self.assertEqual(self.reg.count(), 1)

    def test_add_version_edited_elsewhere(self):
        raw = _write(self.p("s", "DSC1.arw"), b"raw")
        jpg = _write(self.p("s", "Editadas", "Entrega", "Color", "DSC1.jpg"), b"jpg editado")
        f = self.reg.register(raw, kind="photo", category="photos.raw")
        v = self.reg.add_version(f["id"], jpg, role="edited", label="Entrega")
        self.assertEqual(v["parent"], R.content_hash(raw))
        self.assertEqual(self.reg.get(f["id"])["current_version"], v["id"])
        self.assertEqual(self.reg.locate(f["id"]), R.norm_path(jpg))
        self.assertEqual(self.reg.locate(f["id"], R.content_hash(raw)), R.norm_path(raw))
        self.assertEqual(self.reg.by_path(jpg)["id"], f["id"])
        other = _write(self.p("s", "otra.jpg"), b"o")
        g = self.reg.register(other)
        with self.assertRaises(R.RegistryError):
            self.reg.add_version(f["id"], other)
        self.assertEqual(self.reg.count(), 2, g)

    def test_lock_protects_version(self):
        a = _write(self.p("s", "a.jpg"), b"a")
        f = self.reg.register(a)
        v = f["current_version"]
        self.reg.set_role(f["id"], v, "approved", "Aprobada por el cliente")
        self.reg.lock(f["id"], v)
        with self.assertRaises(R.RegistryError):
            self.reg.set_role(f["id"], v, "working")
        with self.assertRaises(R.RegistryError):
            self.reg.forget(f["id"])
        # cambiar el archivo no pisa la versión aprobada: crea otra
        _write(a, b"retocada despues")
        self.reg.register(a)
        vs = {x["id"]: x for x in self.reg.versions(f["id"])}
        self.assertEqual(vs[v]["role"], "approved")
        self.assertTrue(vs[v]["locked"])
        self.assertEqual(len(vs), 2)
        self.reg.lock(f["id"], v, False)
        self.reg.forget(f["id"])
        self.assertTrue(os.path.isfile(a))          # olvidar nunca borra
        self.assertIsNone(self.reg.resolve(R.legacy_asset_id(a)))

    def test_validation(self):
        with self.assertRaises(R.RegistryError):
            self.reg.register(self.p("no", "existe.jpg"))
        a = _write(self.p("s", "a.jpg"), b"a")
        with self.assertRaises(R.RegistryError):
            self.reg.register(a, role="inventado")
        f = self.reg.register(a)
        with self.assertRaises(R.RegistryError):
            self.reg.set_meta(f["id"], category="inventada")
        self.reg.set_meta(f["id"], category="photos.original", kind="photo")
        self.assertEqual(self.reg.get(f["id"])["category"], "photos.original")

    def test_persists_and_reopens(self):
        a = _write(self.p("s", "a.jpg"), b"a")
        fid = self.reg.register(a)["id"]
        path = self.reg.path
        self.reg.close()
        self.reg = R.Registry(path)
        self.assertEqual(self.reg.by_path(a)["id"], fid)

    def test_newer_schema_is_refused(self):
        path = self.reg.path
        self.reg._db.execute("update meta set v = '99' where k = 'schema'")
        self.reg.close()
        with self.assertRaises(R.RegistryError):
            R.Registry(path)
        self.reg = R.Registry(":memory:")

    def test_import_flow_library_read_only(self):
        a = _write(self.p("s", "a.jpg"), b"a")
        b = _write(self.p("s", "b.png"), b"b")
        lib = {"assets": {
            "aOLD1": {"id": "aOLD1", "path": a, "kind": "photo", "name": "a.jpg"},
            "aOLD2": {"id": "aOLD2", "path": b, "kind": "image", "name": "b.png"},
            "aOLD3": {"id": "aOLD3", "path": self.p("s", "falta.jpg"), "kind": "photo"}},
            "collections": []}
        lp = self.p("cfg", "flow", "biblioteca.json")
        os.makedirs(os.path.dirname(lp))
        with open(lp, "w", encoding="utf-8") as f:
            json.dump(lib, f)
        before = _read(lp)
        m = self.reg.import_flow_library(lp)
        self.assertEqual(m[""], "1")
        self.assertEqual(self.reg.resolve("aOLD1")["id"], m["aOLD1"])
        self.assertEqual(self.reg.get(m["aOLD2"])["kind"], "image")
        self.assertEqual(_read(lp), before)
        self.assertEqual(self.reg.import_flow_library(lp), m)       # idempotente
        self.assertEqual(self.reg.import_flow_library(self.p("no.json")), {})

    def test_threads(self):
        paths = [_write(self.p("s", f"{i}.jpg"), f"foto {i}".encode()) for i in range(40)]
        errs = []

        def work(chunk):
            try:
                for p in chunk:
                    self.reg.register(p)
            except Exception as e:      # pragma: no cover
                errs.append(e)
        ts = [threading.Thread(target=work, args=(paths[i::4],)) for i in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errs, [])
        self.assertEqual(self.reg.count(), 40)


class TrueCaseTest(unittest.TestCase):
    """Las mayúsculas del disco, sin cambiar el camino por el que se llega (nombre corto, unión)."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dir = os.path.join(os.path.realpath(self.tmp), "Carpeta Con Nombre Largo")
        os.makedirs(self.dir)
        self.f = os.path.join(self.dir, "Foto.JPG")
        open(self.f, "wb").close()

    def test_lowercase_gets_the_case_of_the_disk(self):
        self.assertEqual(R.true_case(self.f.lower()), self.f)

    @unittest.skipUnless(os.name == "nt", "nombres cortos y uniones de Windows")
    def test_short_name_and_junction_stay_as_given(self):
        short = R._short(self.f)
        if "~" in short:                                 # el disco puede no tener nombres cortos
            self.assertEqual(R.true_case(short.lower()), short)
            self.assertNotEqual(R.norm_path(R.true_case(short)), R.norm_path(self.f))
        import _winapi
        link = os.path.join(os.path.realpath(self.tmp), "union")
        _winapi.CreateJunction(self.dir, link)
        self.addCleanup(os.rmdir, link)
        via = os.path.join(link, "foto.jpg")
        self.assertEqual(R.true_case(via), os.path.join(link, "Foto.JPG"))


if __name__ == "__main__":
    unittest.main()
