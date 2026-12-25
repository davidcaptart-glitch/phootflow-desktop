"""STORAGE S4: `storage.status` (el contrato con LIBRARY) y la cola híbrida `storage.sync`. Sin red: el Drive falso de
las pruebas de S3; la Papelera es una carpeta de la prueba."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import config as SC  # noqa: E402
from storage import registry as RG  # noqa: E402
from storage import status as ST  # noqa: E402
from storage import sync as SY  # noqa: E402
from storage.providers.base import Account  # noqa: E402
from storage.providers.gdrive import GoogleDriveProvider  # noqa: E402
from tests.test_storage_gdrive import FakeDrive  # noqa: E402


def read(path) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def write(path, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


class Base(unittest.TestCase):
    mode = "hybrid"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg_dir = os.path.join(self.tmp, "cfg")
        self.sess = os.path.join(self.tmp, "Boda")
        self.bin = os.path.join(self.tmp, "Papelera")
        os.makedirs(self.bin)
        self.fake = FakeDrive()
        self.cfg = SC.default_config()
        self.cfg["accounts"].append({"id": "drive", "provider": "gdrive", "label": "Mi Drive", "root": ""})
        SC.add_rule(self.cfg, "global", category="*", account="drive", mode=self.mode)
        self.sleeps = []
        self.open_storage()

    def open_storage(self):
        self.reg = RG.Registry(os.path.join(self.cfg_dir, "almacenamiento", "registro.db"))
        self.q = SY.SyncQueue(self.cfg_dir, self.reg, providers=self.prov, trash=self.trash,
                              machine="PC-PRUEBA", sleep=self.sleeps.append)
        self.st = ST.Storage(self.cfg_dir, queue=self.q, config=self.cfg)

    def close_storage(self):
        self.q.close()
        self.reg.close()

    def tearDown(self):
        self.close_storage()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def prov(self, aid):
        return GoogleDriveProvider(Account(aid, "gdrive", root="root"), drive=self.fake)

    def trash(self, paths):
        for p in paths:
            shutil.move(p, os.path.join(self.bin, os.path.basename(p)))

    def drive_file(self, remote):
        """(id, datos) del archivo de la ruta `remote` en el Drive falso."""
        parent = "root"
        parts = remote.split("/")
        for name in parts[:-1]:
            parent = next(f["id"] for f in self.fake.files.values() if f["name"] == name and parent in f["parents"]
                          and not f.get("trashed"))
        fid = next(f["id"] for f in self.fake.files.values() if f["name"] == parts[-1] and parent in f["parents"]
                   and not f.get("trashed"))
        return fid, self.fake.data.get(fid)

    def delivery(self, name="a.jpg", data=b"entrega-1"):
        return write(os.path.join(self.sess, "Entrega", "Color", name), data)

    def upload(self, *paths):
        jid = self.st.request("upload", list(paths), base=self.sess)
        self.q.run_all()
        return jid


class StatusTest(Base):
    def test_unregistered_and_no_account(self):
        p = self.delivery()
        fs = self.st.status(path=p)
        self.assertEqual((fs.state, fs.file_ref, fs.category), ("local", None, "deliveries"))
        self.assertTrue(fs.can("upload"))
        self.cfg["rules"].clear()
        fs = self.st.status(path=p)
        self.assertIn("Ajustes › Almacenamiento", fs.actions["upload"])
        self.assertEqual(self.st.status(path=os.path.join(self.sess, "no.jpg")).state, "missing")

    def test_upload_then_both(self):
        p = self.delivery()
        jid = self.st.request("upload", [p], base=self.sess)
        self.assertEqual(self.st.status(path=p).state, "upload")
        self.assertEqual(self.q.run_all(), 1)
        fs = self.st.status(path=p)
        self.assertEqual(fs.state, "both")
        self.assertEqual(fs.cloud[0].remote_path, "PhootFlow/Boda/Entrega/Color/a.jpg")
        self.assertEqual(fs.cloud[0].label, "Mi Drive")
        self.assertEqual(self.drive_file("PhootFlow/Boda/Entrega/Color/a.jpg")[1], b"entrega-1")
        self.assertEqual(self.st.job(jid)["state"], "done")
        self.assertEqual(self.reg.get(fs.file_ref)["category"], "deliveries")
        # otra vez: la nube ya la tiene; no se encola nada
        self.assertIsNone(self.st.request("upload", [p], base=self.sess))
        self.assertIn("ya tiene", self.st.estimate("upload", [p]).blocked[p])
        # por id también
        self.assertEqual(self.st.status(file_ref=fs.file_ref).state, "both")
        self.assertEqual(self.st.ref_for_path(p), fs.file_ref)
        self.assertEqual(os.path.normcase(self.st.path_for_ref(fs.file_ref)), os.path.normcase(p))

    def test_new_local_version_keeps_the_old_cloud_copy(self):
        p = self.delivery()
        self.upload(p)
        time.sleep(0.02)
        write(p, b"entrega-2, retocada")
        self.assertEqual(self.st.status(path=p).state, "local")
        self.upload(p)
        fs = self.st.status(path=p)
        self.assertEqual(fs.state, "both")
        self.assertEqual(self.drive_file("PhootFlow/Boda/Entrega/Color/a.jpg")[1], b"entrega-2, retocada")
        old = [f for f in self.fake.files.values() if f["name"].startswith("a ") and not f.get("trashed")]
        self.assertEqual(len(old), 1)
        self.assertEqual(self.fake.data[old[0]["id"]], b"entrega-1")
        self.assertIn(SY.VERSIONS_DIR, [f["name"] for f in self.fake.files.values()])
        self.assertEqual(len(self.reg.versions(fs.file_ref)), 2)

    def test_changed_in_the_cloud_is_a_conflict_and_nothing_is_overwritten(self):
        p = self.delivery()
        self.upload(p)
        fid, _ = self.drive_file("PhootFlow/Boda/Entrega/Color/a.jpg")
        self.fake._set(fid, b"lo cambio el cliente")
        time.sleep(0.02)
        write(p, b"entrega-2")
        jid = self.upload(p)
        self.assertEqual(self.st.status(path=p).state, "conflict")
        self.assertEqual(self.fake.data[fid], b"lo cambio el cliente")
        side = [f for f in self.fake.files.values() if "conflicto, PC-PRUEBA" in f["name"]]
        self.assertEqual(len(side), 1)
        self.assertEqual(self.fake.data[side[0]["id"]], b"entrega-2")
        self.assertEqual(self.st.job(jid)["state"], "done_with_problems")
        self.assertIn("No se ha pisado nada", self.st.job(jid)["errors"][0]["error"])
        self.assertIn("conflicto", self.st.status(path=p).actions["free_local"])

    def test_discards_are_never_uploaded(self):
        p = write(os.path.join(self.sess, "Descartadas", "x.ARW"), b"raw")
        self.assertIn("Descartadas", self.st.status(path=p).actions["upload"])
        self.assertIsNone(self.st.request("upload", [p], base=self.sess))
        self.assertEqual(self.fake.data, {})

    def test_priorities_deliveries_first(self):
        raw = write(os.path.join(self.sess, "DSC1.ARW"), b"raw")
        jpg = self.delivery()
        self.st.request("upload", [raw, jpg], base=self.sess)
        self.q.run_once()
        self.assertEqual(self.st.status(path=jpg).state, "both")
        self.assertEqual(self.st.status(path=raw).state, "upload")
        self.q.run_once()
        self.assertEqual(self.st.status(path=raw).state, "both")

    def test_screen_goes_first(self):
        a, b = self.delivery("a.jpg"), self.delivery("b.jpg")
        self.st.request("upload", [a], base=self.sess)
        self.st.request("upload", [b], base=self.sess, screen=True)
        self.q.run_once()
        self.assertEqual(self.st.status(path=b).state, "both")

    def test_changes_since(self):
        seq, _ = self.st.changes_since(0)
        p = self.delivery()
        self.upload(p)
        seq2, refs = self.st.changes_since(seq)
        self.assertGreater(seq2, seq)
        self.assertEqual(refs, [self.st.ref_for_path(p)])
        self.assertEqual(self.st.changes_since(seq2), (seq2, []))


class FreeTest(Base):
    def test_free_and_bring_back(self):
        p = self.delivery(data=b"x" * 5000)
        self.upload(p)
        est = self.st.estimate("free_local", [p])
        self.assertEqual((est.n, est.bytes, est.blocked), (1, 5000, {}))
        ref = self.st.ref_for_path(p)
        jid = self.st.request("free_local", [p])
        self.q.run_all()
        self.assertFalse(os.path.exists(p))
        self.assertTrue(os.path.exists(os.path.join(self.bin, "a.jpg")))          # a la Papelera
        fs = self.st.status(file_ref=ref)
        self.assertEqual(fs.state, "cloud")
        self.assertEqual(self.st.job(jid)["state"], "done")
        self.assertIn("No ocupa", fs.actions["free_local"])
        self.assertTrue(fs.can("bring_local"))
        self.assertEqual(self.st.estimate("bring_local", [ref]).bytes, 5000)
        self.st.request("bring_local", [ref])
        self.q.run_all()
        self.assertTrue(os.path.isfile(p))
        fs = self.st.status(path=p)
        self.assertEqual((fs.state, fs.file_ref), ("both", ref))          # el mismo archivo, no otro
        self.assertEqual(self.reg.count(), 1)

    def test_bring_back_keeps_the_real_name(self):
        p = write(os.path.join(self.sess, "Entrega", "Color", "DSC_0001.JPG"), b"jpg")
        self.upload(p)
        ref = self.st.ref_for_path(p)
        self.st.request("free_local", [p])
        self.q.run_all()
        shutil.rmtree(os.path.join(self.sess, "Entrega"))
        self.st.request("bring_local", [ref])
        self.q.run_all()
        self.assertIn("Entrega", os.listdir(self.sess))
        self.assertIn("DSC_0001.JPG", os.listdir(os.path.join(self.sess, "Entrega", "Color")))
        self.assertEqual(self.st.status(file_ref=ref).state, "both")

    def test_originals_are_never_freed(self):
        raw = write(os.path.join(self.sess, "DSC1.ARW"), b"raw")
        self.upload(raw)
        fs = self.st.status(path=raw)
        self.assertEqual(fs.state, "both")
        self.assertIn("original", fs.actions["free_local"])
        self.assertIsNone(self.st.request("free_local", [raw]))
        self.assertTrue(os.path.isfile(raw))

    def test_cloud_changed_before_freeing_blocks_it(self):
        p = self.delivery()
        self.upload(p)
        jid = self.st.request("free_local", [p])
        fid, _ = self.drive_file("PhootFlow/Boda/Entrega/Color/a.jpg")
        self.fake._set(fid, b"otra cosa")
        self.q.run_all()
        self.assertTrue(os.path.isfile(p))
        self.assertEqual(os.listdir(self.bin), [])
        self.assertIn("no es igual", self.st.job(jid)["errors"][0]["error"])

    def test_local_changed_before_freeing_blocks_it(self):
        p = self.delivery()
        self.upload(p)
        jid = self.st.request("free_local", [p])
        time.sleep(0.02)
        write(p, b"retocada sin subir")
        self.q.run_all()
        self.assertEqual(read(p), b"retocada sin subir")
        self.assertIn("cambiado", self.st.job(jid)["errors"][0]["error"])

    def test_bring_local_never_overwrites(self):
        p = self.delivery()
        self.upload(p)
        ref = self.st.ref_for_path(p)
        self.st.request("free_local", [p])
        self.q.run_all()
        write(p, b"otra foto con el mismo nombre")
        self.st.request("bring_local", [ref])
        self.q.run_all()
        self.assertEqual(read(p), b"otra foto con el mismo nombre")
        side = os.path.join(os.path.dirname(p), "a (de la nube).jpg")
        self.assertEqual(read(side), b"entrega-1")


class ShareModeTest(Base):
    mode = "share"

    def test_share_mode_does_not_free(self):
        p = self.delivery()
        self.upload(p)
        self.assertIn("no se libera", self.st.status(path=p).actions["free_local"])

    def test_share_mode_folder_is_not_synced(self):
        self.delivery()
        self.assertIsNone(self.st.sync_folder(self.sess))


class SyncFolderTest(Base):
    def test_hybrid_folder(self):
        jpg = self.delivery()
        raw = write(os.path.join(self.sess, "DSC1.ARW"), b"raw")
        write(os.path.join(self.sess, "Descartadas", "DSC2.ARW"), b"descartada")
        write(os.path.join(self.sess, ".phootflow", "analisis.json"), b"{}")
        self.st.sync_folder(self.sess)                           # originales a la nube: apagados de fábrica (D-429)
        self.assertEqual(self.st.status(path=raw).state, "local")
        from storage import originals as ORIG
        ORIG.set_cloud(self.cfg, True, "drive")                  # la persona los enciende
        jid = self.st.sync_folder(self.sess)
        self.assertEqual(self.reg.count(), 0)                    # pedir no lee los archivos
        self.assertEqual(self.st.status(path=jpg).state, "upload")
        self.assertEqual(self.q.job(jid)["files"], 1)
        self.q.run_all()
        self.assertEqual({self.st.status(path=x).state for x in (jpg, raw)}, {"both"})
        self.assertEqual(self.reg.get(self.st.ref_for_path(raw))["category"], "photos.raw")
        self.assertEqual(self.reg.versions(self.st.ref_for_path(raw))[0]["role"], "original")
        names = {f["name"] for f in self.fake.files.values()}
        self.assertNotIn("DSC2.ARW", names)
        self.assertNotIn("analisis.json", names)
        self.assertIsNone(self.st.sync_folder(self.sess))        # ya está todo

    def test_background_thread(self):
        p = self.delivery()
        self.q.start()
        try:
            self.st.request("upload", [p], base=self.sess)
            t0 = time.time()
            while self.st.status(path=p).state != "both" and time.time() - t0 < 10:
                time.sleep(0.05)
        finally:
            self.q.stop()
        self.assertEqual(self.st.status(path=p).state, "both")

    def test_ten_thousand_files(self):
        """Pedir la subida de una sesión de 10.000 archivos es inmediato (solo stat) y consultar su estado
        también; el alta en el registro va después, en la cola."""
        folder = os.path.join(self.sess, "Entrega", "Color")
        os.makedirs(folder)
        for i in range(10000):
            with open(os.path.join(folder, f"f{i:05d}.jpg"), "wb") as f:
                f.write(b"%d" % i)
        t0 = time.perf_counter()
        jid = self.st.sync_folder(self.sess)
        t_req = time.perf_counter() - t0
        self.assertEqual(self.q.job(jid)["files"], 10000)
        paths = [os.path.join(folder, f"f{i:05d}.jpg") for i in range(10000)]
        t0 = time.perf_counter()
        res = self.st.status_many(paths=paths)
        t_st = time.perf_counter() - t0
        self.assertEqual({r.state for r in res.values()}, {"upload"})
        self.assertLess(t_req, 10, f"pedir: {t_req:.1f} s")
        self.assertLess(t_st, 6, f"estado: {t_st:.1f} s")
        print(f"\n10.000 archivos: pedir {t_req:.2f} s, estado {t_st:.2f} s", file=sys.stderr)


class QueueTest(Base):
    def test_cancel_and_resume(self):
        a, b = self.delivery("a.jpg"), self.delivery("b.jpg")
        jid = self.st.request("upload", [a, b], base=self.sess)
        self.q._x("update task set state = 'running' where file_id = ?", (self.st.ref_for_path(a),))
        self.close_storage()
        self.open_storage()                                       # al volver a abrir, lo que corría vuelve a la cola
        self.assertEqual(self.q.job(jid)["counts"]["queued"], 2)
        self.assertEqual(self.st.cancel(jid), 2)
        self.assertEqual(self.q.run_all(), 0)
        self.assertEqual(self.st.status(path=a).state, "local")
        self.assertEqual(self.q.job(jid)["state"], "cancelled")

    def test_retries_then_fails(self):
        p = self.delivery()
        boom = {"n": 0}
        orig = self.fake.upload

        def bad(*a, **k):
            boom["n"] += 1
            raise OSError("sin red")
        self.fake.upload = bad
        jid = self.st.request("upload", [p], base=self.sess)
        self.q.run_all()
        self.assertEqual(boom["n"], SY.MAX_ATTEMPTS)
        self.assertEqual(self.q.job(jid)["counts"]["failed"], 1)
        self.assertIn("sin red", self.q.job(jid)["errors"][0]["error"])
        self.fake.upload = orig

    def test_yields_to_events(self):
        p = self.delivery()
        self.st.request("upload", [p], base=self.sess)
        with SY.busy("events.export"):
            self.assertTrue(SY.held())
            self.assertFalse(self.q.run_once())
        self.assertFalse(SY.held())
        self.assertTrue(self.q.run_once())

    def test_connecting_does_not_turn_on_hybrid(self):
        cfg = SC.default_config()
        cfg["accounts"].append({"id": "drive", "provider": "gdrive", "label": "Mi Drive", "root": ""})
        SC.add_rule(cfg, "global", category="*", account="drive")          # solo la cuenta, sin modo
        self.st._config = cfg
        self.delivery()
        self.assertIsNone(self.st.sync_folder(self.sess))
        self.assertEqual(SC.resolve(cfg, "*")["mode"], "share")

    def test_throttle(self):
        sleeps = []
        clock = [0.0]
        def nap(s):
            sleeps.append(s)
            clock[0] += s
        t = SY.Throttle(1000, sleep=nap, clock=lambda: clock[0])
        t.start()
        t.add(500)
        t.add(500)
        self.assertAlmostEqual(sum(sleeps), 1.0)
        self.assertEqual(SY.Throttle(None).add(10 ** 9), None)

    def test_upload_respects_limit(self):
        self.q.limit_bps = 1000
        p = self.delivery(data=b"x" * 3000)
        self.upload(p)
        self.assertAlmostEqual(sum(self.sleeps), 3.0, delta=0.2)

    def test_config_aliases(self):
        cfg = SC.default_config()
        SC.add_rule(cfg, "global", mode="cloud_first")
        self.assertEqual(SC.resolve(cfg, "*")["mode"], "cloud_cache")
        self.assertEqual(SC.problems(cfg), [])
        self.assertEqual(set(SC.MODES), {"local", "share", "hybrid", "cloud_cache"})

    def test_status_many_is_fast(self):
        paths = [write(os.path.join(self.sess, "Entrega", "Color", f"f{i}.jpg"), b"%d" % i) for i in range(1000)]
        for p in paths:
            self.reg.register(p, category="deliveries", role="final")
        t0 = time.thread_time()                       # lo que gasta esto, no el reloj: con el PC cargado no vale
        res = self.st.status_many(paths=paths)
        dt = time.thread_time() - t0
        self.assertEqual({r.state for r in res.values()}, {"local"})
        self.assertLess(dt, 1.5, f"{dt:.2f} s por 1000")
        self.assertEqual(len(self.st.in_state(["local"], under=self.sess)), 1000)
        self.assertEqual(self.st.in_state(["both"], under=self.sess), [])


if __name__ == "__main__":
    unittest.main()


class HooksTest(Base):
    """`storage.hooks`: lo que llaman Events (al acabar de exportar) y `export_visible.note_exports` (el resto)."""

    def setUp(self):
        super().setUp()
        import storage.hooks as SH
        self.SH = SH
        SC.save(self.cfg_dir, self.cfg)
        self.st._config = None                                   # que lea almacenamiento.json, como de verdad
        self.key = os.path.normcase(os.path.abspath(self.cfg_dir))
        ST.Storage._shared[self.key] = self.st

    def tearDown(self):
        self.q.stop()
        ST.Storage._shared.pop(self.key, None)
        super().tearDown()

    def wait_both(self, p):
        t0 = time.time()
        while self.st.status(path=p).state != "both" and time.time() - t0 < 10:
            time.sleep(0.05)
        return self.st.status(path=p).state

    def test_after_files_only_those_files(self):
        p = self.delivery()
        other = self.delivery("otra.jpg")
        self.SH.after_files([p], cfg_dir=self.cfg_dir).join(10)
        self.assertEqual(self.wait_both(p), "both")
        self.assertEqual(self.st.status(path=other).state, "local")

    def test_after_stage(self):
        p = self.delivery()
        self.SH.after_stage(self.sess, cfg_dir=self.cfg_dir).join(10)
        self.assertEqual(self.wait_both(p), "both")

    def test_nothing_without_a_chosen_mode(self):
        cfg = SC.default_config()
        cfg["accounts"] = self.cfg["accounts"]
        SC.add_rule(cfg, "global", category="*", account="drive")
        SC.save(self.cfg_dir, cfg)
        p = self.delivery()
        self.assertIsNone(self.SH.after_files([p], cfg_dir=self.cfg_dir))
        self.assertIsNone(self.SH.after_stage(self.sess, cfg_dir=self.cfg_dir))
        self.assertFalse(self.SH.start(self.cfg_dir))


class StartupTest(HooksTest):
    def test_resumes_what_was_left(self):
        p = self.delivery()
        self.st.request("upload", [p], base=self.sess)            # quedó en la cola la vez anterior
        t0 = time.perf_counter()
        th = self.SH.start_in_background(self.cfg_dir)
        self.assertLess(time.perf_counter() - t0, 3)              # el arranque no espera a la cola
        th.join(10)
        self.assertEqual(self.wait_both(p), "both")
        self.SH.stop()
        self.assertIsNone(self.q._thread)

    def test_nothing_without_hybrid(self):
        cfg = SC.default_config()
        cfg["accounts"] = self.cfg["accounts"]
        SC.save(self.cfg_dir, cfg)
        self.assertIsNone(self.SH.start_in_background(self.cfg_dir))
        self.assertIsNone(self.SH.start_in_background(os.path.join(self.tmp, "no-existe")))

    def test_shell_calls_it(self):
        import inspect
        import shell_wiring
        self.assertIn("_start_storage(shell)", inspect.getsource(shell_wiring.install))
        src = inspect.getsource(shell_wiring._start_storage)
        self.assertIn("start_in_background", src)
        self.assertIn("aboutToQuit.connect(stop)", src)
        self.assertIn("threading.Thread", src)
