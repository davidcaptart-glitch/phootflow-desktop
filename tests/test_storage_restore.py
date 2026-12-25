"""Copias de seguridad (D-428/D-429), pieza 4: el estado para la ventana y recuperar desde la copia en una carpeta
limpia, comprobando que lo recuperado se abre igual. Sin red: el Drive falso de S3 y carpetas como discos."""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import storage.hooks as SH  # noqa: E402
from storage import backup_state as BS  # noqa: E402
from storage import status as ST  # noqa: E402
from storage import sync as SY  # noqa: E402
from tests.test_storage_backup import SaveTest  # noqa: E402
from tests.test_storage_external import DiskTest  # noqa: E402
from tests.test_storage_status import read, write  # noqa: E402


class CloudRestoreTest(SaveTest):
    def test_designs_come_back_and_open_the_same(self):
        import graphics_engine as G
        import vector_model as VM
        d = G.new_design(1080, 1350, name="Cartel")
        os.makedirs(self.docs, exist_ok=True)
        gpath = G.save(d, self.docs)
        vdoc = VM.new_document(800, 600, name="Logo")
        vpath = os.path.join(self.tmp, "PhootFlow", "vectores", "logo.pfvector")
        os.makedirs(os.path.dirname(vpath))
        VM.save(vdoc, vpath)
        self.save([gpath], final=True)
        self.save([vpath], module="vector", final=True)
        prov = self.q.provider("drive")
        out = os.path.join(self.tmp, "Recuperado")
        r1 = BS.restore(prov, "PhootFlow/graphics", os.path.join(out, "graphics"))
        r2 = BS.restore(prov, "PhootFlow/vector", os.path.join(out, "vector"))
        self.assertTrue(r1.ok and r2.ok, (r1.failed, r2.failed))
        g2 = os.path.join(out, "graphics", os.path.basename(gpath))
        v2 = os.path.join(out, "vector", "logo.pfvector")
        self.assertEqual(G.load(g2), G.load(gpath))                     # se abre igual
        self.assertEqual(VM.load(v2), VM.load(vpath))
        self.assertIn("todos iguales", BS.restore_report(r1))

    def test_only_into_a_clean_folder(self):
        p = self.design()
        self.save([p], final=True)
        dest = write(os.path.join(self.tmp, "Ocupada", "algo.txt"), b"mio")
        with self.assertRaises(BS.NotClean):
            BS.restore(self.q.provider("drive"), "PhootFlow/graphics", os.path.dirname(dest))
        self.assertEqual(read(dest), b"mio")

    def test_state_counts_what_is_missing_and_survives_closing(self):
        p = self.design()
        self.q.start = lambda: None                                      # la cola no llega a subirlo
        t = SH.after_save([p], "graphics", cfg_dir=self.cfg_dir, final=True, clock=self.clock)
        t.join(10)
        self.q.stop()                                                    # se cierra sin haberlo subido
        st = BS.state(self.cfg_dir)
        drive = next(a for a in st["accounts"] if a["id"] == "drive")
        self.assertEqual((st["pending"], drive["pending"], drive["done"]), (1, 1, 0))
        self.assertTrue(st["projects"])
        self.assertFalse(st["originals"]["cloud"])
        self.close_storage()                                             # PhootFlow se cierra…
        ST.Storage._shared.pop(self.key, None)
        self.open_storage()                                              # …y se vuelve a abrir
        ST.Storage._shared[self.key] = self.st
        self.assertTrue(self.q.pending())                                # sigue en la cola
        self.q.run_all()
        st = BS.state(self.cfg_dir)
        drive = next(a for a in st["accounts"] if a["id"] == "drive")
        self.assertEqual((st["pending"], drive["done"]), (0, 1))
        self.assertIsNotNone(drive["last"])
        self.assertEqual(self.drive_file("PhootFlow/graphics/cartel.json")[1], read(p))

    def test_failed_copies_are_listed(self):
        p = self.design()
        self.fake.upload = lambda *a, **k: (_ for _ in ()).throw(OSError("sin red"))
        self.save([p], final=True)
        st = BS.state(self.cfg_dir)
        self.assertEqual([f["file"] for f in st["failed"]], [SY.RG.norm_path(p)])
        self.assertIn("sin red", st["failed"][0]["error"])


class DiskRestoreTest(DiskTest):
    def test_session_comes_back_from_the_disk_without_old_versions(self):
        self.copy()
        write(self.jpg, b"jpg-2")
        os.utime(self.jpg, (1e9, 1e9))
        self.copy()
        prov = self.prov(self.acc["id"])
        self.assertEqual(BS.versions_size(prov, "Boda"), {"files": 1, "bytes": 5})
        out = os.path.join(self.tmp, "Recuperado")
        r = BS.restore(prov, "Boda", out)
        self.assertTrue(r.ok, r.failed)
        self.assertEqual(r.skipped_versions, 1)
        self.assertEqual(read(os.path.join(out, "DSC0001.ARW")), b"raw-1")
        self.assertEqual(read(os.path.join(out, "Editadas", "Entrega", "Color", "DSC0001.jpg")), b"jpg-2")
        self.assertEqual(read(self.raw), b"raw-1")                        # el original y la copia, intactos

    def test_state_says_where_and_if_the_disk_is_plugged(self):
        self.copy()
        st = BS.state(self.cfg_dir, roots=self.roots)
        disk = next(a for a in st["accounts"] if a["id"] == self.acc["id"])
        self.assertEqual((disk["kind"], disk["present"], disk["done"]), ("disk", True, 2))
        self.assertEqual(disk["folders"], [self.photos])
        self.assertFalse(BS.state(self.cfg_dir, roots=[])["accounts"][0]["present"])

    def test_a_broken_copy_is_not_kept(self):
        self.copy()
        prov = self.prov(self.acc["id"])
        real = prov.md5
        prov.md5 = lambda p: "x" if p.endswith(".ARW") else real(p)
        out = os.path.join(self.tmp, "Recuperado")
        r = BS.restore(prov, "Boda", out)
        self.assertFalse(r.ok)
        self.assertFalse(os.path.exists(os.path.join(out, "DSC0001.ARW")))
        self.assertTrue(os.path.exists(os.path.join(out, "Editadas", "Entrega", "Color", "DSC0001.jpg")))
        shutil.rmtree(out)


if __name__ == "__main__":
    unittest.main()
