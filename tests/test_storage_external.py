"""Copias de seguridad (D-428/D-429), pieza 2: el disco externo (`storage.external`). Las «unidades» son carpetas
temporales; nada sale del equipo ni toca un disco de verdad."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import config as SC  # noqa: E402
from storage import external as EX  # noqa: E402
from storage import registry as RG  # noqa: E402
from storage import sync as SY  # noqa: E402
from storage.providers.base import Account  # noqa: E402
from tests.test_storage_status import read, write  # noqa: E402


class DiskTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg_dir = os.path.join(self.tmp, "cfg")
        self.drives = os.path.join(self.tmp, "unidades")
        self.e = os.path.join(self.drives, "E")
        os.makedirs(self.e)
        self.roots = [self.e]
        self.photos = os.path.join(self.tmp, "Fotos", "Boda")
        self.raw = write(os.path.join(self.photos, "DSC0001.ARW"), b"raw-1")
        self.jpg = write(os.path.join(self.photos, "Editadas", "Entrega", "Color", "DSC0001.jpg"), b"jpg-1")
        self.cfg = SC.default_config()
        self.acc = EX.prepare(self.e, "Disco azul")
        self.cfg["accounts"].append(self.acc)
        EX.set_folders(self.cfg, self.acc["id"], [self.photos])
        SC.save(self.cfg_dir, self.cfg)
        self.reg = RG.Registry(os.path.join(self.cfg_dir, "almacenamiento", "registro.db"))
        self.q = SY.SyncQueue(self.cfg_dir, self.reg, providers=self.prov, machine="PC-PRUEBA", sleep=lambda s: None)

    def prov(self, aid):
        a = SC.account(SC.load(self.cfg_dir), aid)
        return EX.ExternalProvider(Account(a["id"], a["provider"], a.get("label", ""), a.get("root", ""),
                                           dict(a.get("extra") or {})), roots=lambda: self.roots)

    def tearDown(self):
        self.q.stop()
        self.q.close()
        self.reg.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def copy(self):
        j = EX.copy_new(self.cfg_dir, self.acc["id"], queue=self.q)
        self.q.run_all()
        return j

    def on_disk(self, *parts, drive=None):
        p = os.path.join(drive or self.e, "PhootFlow", "Boda", *parts)
        return read(p) if os.path.isfile(p) else None

    def disk_files(self, drive=None):
        out = []
        for d, _, fs in os.walk(os.path.join(drive or self.e, "PhootFlow")):
            out += [os.path.relpath(os.path.join(d, f), drive or self.e).replace("\\", "/") for f in fs]
        return sorted(out)


class MarkerTest(DiskTest):
    def test_same_disk_same_account_and_found_by_its_mark(self):
        self.assertEqual(EX.prepare(self.e)["id"], self.acc["id"])
        self.assertEqual(EX.find(self.acc["extra"]["disk"], self.roots), self.e)
        self.assertEqual(EX.present(self.cfg, self.roots), {self.acc["id"]: self.e})
        self.assertEqual(EX.present(self.cfg, []), {})


class CopyTest(DiskTest):
    def test_copies_the_folders_and_checks_each_file(self):
        self.assertIsNotNone(self.copy())
        self.assertEqual(self.on_disk("DSC0001.ARW"), b"raw-1")
        self.assertEqual(self.on_disk("Editadas", "Entrega", "Color", "DSC0001.jpg"), b"jpg-1")
        self.assertIsNone(self.copy())                                  # lo que ya está igual no se vuelve a copiar
        self.assertEqual(read(self.raw), b"raw-1")                      # el original, intacto

    def test_never_discards_hidden_or_half_files(self):
        write(os.path.join(self.photos, "Descartadas", "DSC0009.ARW"), b"x")
        write(os.path.join(self.photos, "Editadas", ".phootflow", "analisis.json"), b"{}")
        write(os.path.join(self.photos, "Editadas", ".phootflow", "personas.json"), b"{}")
        write(os.path.join(self.photos, "DSC0003.ARW.part"), b"x")
        side = write(os.path.join(self.photos, ".phootflow", "studio", "DSC0001.ARW.json"), b"{}")
        self.copy()
        files = self.disk_files()
        self.assertFalse([f for f in files if "Descartadas" in f or "analisis" in f or "personas" in f
                          or f.endswith(".part")], files)
        self.assertEqual(self.on_disk(".phootflow", "studio", "DSC0001.ARW.json"), read(side))

    def test_a_changed_file_keeps_the_old_copy(self):
        self.copy()
        write(self.jpg, b"jpg-2")
        os.utime(self.jpg, (1e9, 1e9))
        self.copy()
        self.assertEqual(self.on_disk("Editadas", "Entrega", "Color", "DSC0001.jpg"), b"jpg-2")
        old = [f for f in self.disk_files() if SY.VERSIONS_DIR in f]
        self.assertEqual(len(old), 1, self.disk_files())

    def test_never_overwrites_what_someone_else_changed_on_the_disk(self):
        self.copy()
        write(os.path.join(self.e, "PhootFlow", "Boda", "DSC0001.ARW"), b"lo cambio otro")
        write(self.raw, b"raw-2")
        os.utime(self.raw, (1e9, 1e9))
        self.copy()
        self.assertEqual(self.on_disk("DSC0001.ARW"), b"lo cambio otro")
        side = [f for f in self.disk_files() if "conflicto" in f]
        self.assertEqual(len(side), 1, self.disk_files())

    def test_a_bad_copy_never_gets_the_good_name(self):
        real = EX.content_hash
        calls = {"n": 0}

        def flaky(p):
            calls["n"] += 1
            return "otra" if p.endswith(".part") else real(p)
        EX.content_hash = flaky
        try:
            self.copy()
        finally:
            EX.content_hash = real
        self.assertEqual([f for f in self.disk_files() if not f.endswith(EX.MARKER)], [])
        self.assertTrue(calls["n"])
        self.copy()                                                      # al reintentar, bien
        self.assertEqual(self.on_disk("DSC0001.ARW"), b"raw-1")

    def test_new_drive_letter_same_disk(self):
        self.copy()
        f = os.path.join(self.drives, "F")
        os.rename(self.e, f)                                             # mañana es la F:
        self.roots = [f]
        write(os.path.join(self.photos, "DSC0002.ARW"), b"raw-nueva")
        self.q._prov_cache.clear()
        self.assertIsNotNone(EX.copy_new(self.cfg_dir, self.acc["id"], queue=self.q))
        self.q.run_all()
        self.assertEqual(self.on_disk("DSC0002.ARW", drive=f), b"raw-nueva")

    def test_unplugged_disk_queues_nothing(self):
        self.roots = []
        self.assertIsNone(EX.copy_new(self.cfg_dir, self.acc["id"], queue=self.q))


class SpacesTest(DiskTest):
    """CELEBRATION, SPORTS y PORTRAIT no salen a la nube, pero sí al disco de copias, sin datos de caras."""

    def test_personal_spaces_go_to_the_disk_without_faces(self):
        club = write(os.path.join(self.cfg_dir, "sports", "proyectos", "sc1", "proyecto.pfsports"), b"{club}")
        write(os.path.join(self.cfg_dir, "sports", "caras", "sc1.bin"), b"caras")
        write(os.path.join(self.cfg_dir, "sports", "proyectos", "sc1", "caras", "ref.bin"), b"caras")
        boda = write(os.path.join(self.cfg_dir, "celebration", "proyectos", "c1", "proyecto.pfcelebration"), b"{b}")
        self.copy()
        files = self.disk_files()
        self.assertEqual(read(os.path.join(self.e, "PhootFlow", "Espacios", "sports", "sc1", "proyecto.pfsports")),
                         read(club))
        self.assertIn("PhootFlow/Espacios/celebration/c1/proyecto.pfcelebration", files)
        self.assertFalse([f for f in files if "caras" in f], files)
        self.assertEqual(read(boda), b"{b}")

    def test_state_says_only_on_this_computer(self):
        from storage import backup_state as BS
        write(os.path.join(self.cfg_dir, "portrait", "proyectos", "r1", "proyecto.pfportrait"), b"{}")
        st = BS.state(self.cfg_dir, roots=self.roots)
        self.assertEqual([(x["what"], x["where"], x["disk"]) for x in st["local_only"]],
                         [("PORTRAIT", "Solo en este equipo", True)])
        self.assertIn("otras personas", st["local_only"][0]["why"])


class WatchTest(DiskTest):
    def test_copies_when_plugged_in_once(self):
        self.roots = []
        w = EX.Watch(self.cfg_dir, roots=lambda: self.roots, queue=self.q)
        self.q.start = lambda: None                                      # la cola se pasa a mano
        self.assertEqual(w.check(), [])
        self.roots = [self.e]                                            # se enchufa
        self.assertEqual(len(w.check()), 1)
        self.q.run_all()
        self.assertEqual(self.on_disk("DSC0001.ARW"), b"raw-1")
        write(os.path.join(self.photos, "DSC0002.ARW"), b"x")
        self.assertEqual(w.check(), [])                                  # sigue enchufado: no repite
        self.roots = []
        w.check()
        self.roots = [self.e]                                            # se vuelve a enchufar: lo nuevo
        self.assertEqual(len(w.check()), 1)


if __name__ == "__main__":
    unittest.main()
