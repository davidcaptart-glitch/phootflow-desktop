"""Resolver un conflicto (storage/conflicts.py, lámina LibraryNube · 3) con el Drive simulado: quedarse con las dos,
vale la de este equipo o la de la nube; la otra siempre recuperable en «Versiones anteriores»; nada se pisa."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import storage.conflicts as CF  # noqa: E402
from tests.test_storage_status import Base, read, write  # noqa: E402

RP = "PhootFlow/Boda/Entrega/Color/a.jpg"


class UploadConflict(Base):
    """La nube cambió mientras aquí también: lo nuestro está al lado en la nube."""

    def setUp(self):
        super().setUp()
        self.p = self.delivery()
        self.upload(self.p)
        self.fid, _ = self.drive_file(RP)
        self.fake._set(self.fid, b"del otro equipo")
        time.sleep(0.02)
        write(self.p, b"de este equipo")
        self.upload(self.p)
        self.ref = self.st.ref_for_path(self.p)
        self.assertEqual(self.st.status(path=self.p).state, "conflict")

    def names(self):
        return {f["name"]: self.fake.data.get(f["id"]) for f in self.fake.files.values() if not f.get("trashed")}

    def test_info(self):
        c = CF.info(self.q, self.ref)
        self.assertEqual(c.kind, "upload")
        self.assertEqual(c.local.size, len(b"de este equipo"))
        self.assertEqual(c.cloud.size, len(b"del otro equipo"))
        self.assertIn("conflicto, PC-PRUEBA", c.side_name)
        self.assertIn(c.side_name, CF.describe(c)["local"])
        self.assertTrue(CF.when_text(time.time()).startswith("hoy, "))

    def test_keep_both(self):
        out = CF.resolve(self.q, self.ref, CF.BOTH)
        n = self.names()
        self.assertEqual(n["a.jpg"], b"de este equipo")
        self.assertEqual(n["a (de la nube).jpg"], b"del otro equipo")
        self.assertEqual(read(self.p), b"de este equipo")
        self.assertEqual(read(out["both"][1]), b"del otro equipo")
        self.assertEqual(self.st.status(path=self.p).state, "both")
        self.assertEqual(self.st.status(path=out["both"][1]).state, "both")
        self.assertFalse(any("conflicto" in k for k in n))

    def test_local_wins(self):
        out = CF.resolve(self.q, self.ref, CF.LOCAL)
        n = self.names()
        self.assertEqual(n["a.jpg"], b"de este equipo")
        prev = [k for k in n if k.startswith("a 20")]          # «Versiones anteriores/a <fecha>.jpg»
        self.assertEqual([n[k] for k in prev], [b"del otro equipo"])
        self.assertIn("Versiones anteriores", out["previous"][0])
        self.assertEqual(self.st.status(path=self.p).state, "both")

    def test_cloud_wins(self):
        out = CF.resolve(self.q, self.ref, CF.CLOUD)
        self.assertEqual(read(self.p), b"del otro equipo")
        local_prev = out["previous"][0]
        self.assertIn("Versiones anteriores", local_prev)
        self.assertEqual(read(local_prev), b"de este equipo")      # recuperable
        self.assertEqual(self.names()["a.jpg"], b"del otro equipo")
        self.assertEqual(self.st.status(path=self.p).state, "both")
        self.assertTrue(self.st.status(path=self.p).can("free_local"))

    def test_changed_again_touches_nothing(self):
        self.fake._set(self.fid, b"y otra vez")
        with self.assertRaises(CF.ConflictChanged):
            CF.resolve(self.q, self.ref, CF.CLOUD)
        self.assertEqual(read(self.p), b"de este equipo")
        self.assertEqual(self.st.status(path=self.p).state, "conflict")

    def test_cloud_copy_to_look(self):
        v = CF.cloud_copy(self.q, self.ref)
        self.assertEqual(read(v), b"del otro equipo")
        self.assertTrue(v.startswith(self.cfg_dir))

    def test_unknown_choice(self):
        with self.assertRaises(ValueError):
            CF.resolve(self.q, self.ref, "newest")


class DownloadConflict(Base):
    """Al traer, aquí había otro con el mismo nombre: lo de la nube se bajó al lado."""

    def setUp(self):
        super().setUp()
        self.p = self.delivery()
        self.upload(self.p)
        self.ref = self.st.ref_for_path(self.p)
        self.st.request("free_local", [self.p])
        self.q.run_all()
        write(self.p, b"otra con el mismo nombre")
        self.st.request("bring_local", [self.ref])
        self.q.run_all()
        self.side = os.path.join(os.path.dirname(self.p), "a (de la nube).jpg")
        self.assertEqual(read(self.side), b"entrega-1")

    def test_cloud_wins(self):
        out = CF.resolve(self.q, self.ref, CF.CLOUD)
        self.assertEqual(read(self.p), b"entrega-1")
        self.assertFalse(os.path.exists(self.side))
        self.assertEqual(read(out["previous"][0]), b"otra con el mismo nombre")

    def test_keep_both(self):
        out = CF.resolve(self.q, self.ref, CF.BOTH)
        self.assertEqual(read(self.p), b"otra con el mismo nombre")
        self.assertEqual(read(out["both"][1]), b"entrega-1")
        names = {f["name"]: self.fake.data.get(f["id"]) for f in self.fake.files.values() if not f.get("trashed")}
        self.assertEqual(names["a.jpg"], b"otra con el mismo nombre")
        self.assertEqual(names["a (de la nube).jpg"], b"entrega-1")

    def test_local_wins(self):
        out = CF.resolve(self.q, self.ref, CF.LOCAL)
        self.assertEqual(read(self.p), b"otra con el mismo nombre")
        self.assertEqual(len(out["previous"]), 2)                # en la nube y lo bajado aquí, apartados
        self.assertTrue(all("Versiones anteriores" in x for x in out["previous"]))


if __name__ == "__main__":
    unittest.main()
