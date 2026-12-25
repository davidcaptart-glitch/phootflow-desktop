"""Copias de seguridad de verdad (D-428/D-429), trozo b: `storage.hooks.after_save` = la copia de proyectos y
documentos al guardar, sobre la cola de siempre. Sin red: el Drive falso de S3."""
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import storage.hooks as SH  # noqa: E402
from storage import config as SC  # noqa: E402
from storage import status as ST  # noqa: E402
from tests.test_storage_status import Base, read, write  # noqa: E402


def join_saves():
    """Espera a los hilos de `after_save` que lanzó un guardado de un módulo (no devuelve el hilo)."""
    for t in threading.enumerate():
        if t.name.startswith("phootflow-after-save"):
            t.join(10)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class SaveTest(Base):
    rules = ({"category": "*", "account": "drive", "backup": True},)

    def setUp(self):
        super().setUp()
        self.cfg["rules"] = []
        for r in self.rules:
            SC.add_rule(self.cfg, "global", **dict(r))
        SC.save(self.cfg_dir, self.cfg)
        self.st._config = None
        self.key = os.path.normcase(os.path.abspath(self.cfg_dir))
        ST.Storage._shared[self.key] = self.st
        self.clock = Clock()
        self.q.start = lambda: None                    # la cola se pasa a mano (run_all): sin carreras con su hilo
        SH._last.clear()
        SH._later.clear()
        self.docs = os.path.join(self.tmp, "PhootFlow", "diseños")

    def tearDown(self):
        self.q.stop()
        ST.Storage._shared.pop(self.key, None)
        SH._last.clear()
        SH._later.clear()
        super().tearDown()

    def save(self, paths, module="graphics", final=False, base=""):
        t = SH.after_save(paths, module, cfg_dir=self.cfg_dir, final=final, clock=self.clock, base=base)
        if t is not None:
            t.join(10)
        self.q.stop()
        self.q.run_all()
        return t

    def cloud(self, *parts):
        try:
            return self.drive_file("/".join(("PhootFlow",) + parts))[1]
        except StopIteration:
            return None

    def files(self):
        return [f["name"] for f in self.fake.files.values() if f["id"] != "root" and not f.get("trashed")
                and f.get("mimeType") != "application/vnd.google-apps.folder"]

    def design(self, name="cartel.json", data=b'{"pages": []}'):
        return write(os.path.join(self.docs, name), data)


class BackupOnTest(SaveTest):
    def test_project_goes_to_the_cloud_under_its_module(self):
        p = self.design()
        v = write(os.path.join(self.tmp, "PhootFlow", "vectores", "logo.pfvector"), b"<vector/>")
        self.save([p])
        self.save([v], module="vector")
        self.assertEqual(self.cloud("graphics", "cartel.json"), read(p))
        self.assertEqual(self.cloud("vector", "logo.pfvector"), b"<vector/>")
        self.assertEqual(self.st.status(path=p).state, "both")

    def test_changed_project_keeps_the_previous_copy(self):
        p = self.design()
        self.save([p])
        write(p, b'{"pages": [1]}')
        self.clock.t += SH.SAVE_GAP
        self.save([p])
        self.assertEqual(self.cloud("graphics", "cartel.json"), b'{"pages": [1]}')
        names = [f["name"] for f in self.fake.files.values() if not f.get("trashed")]
        self.assertIn("Versiones anteriores", names)
        self.assertEqual(len(self.files()), 2, self.files())

    def test_gap_holds_back_and_close_sends_the_last(self):
        p = self.design()
        self.save([p])
        write(p, b'{"pages": [2]}')
        self.assertIsNone(self.save([p]))                           # dentro de los 10 min: se queda para luego
        self.assertNotEqual(self.cloud("graphics", "cartel.json"), b'{"pages": [2]}')
        self.save([p], final=True)                                  # al cerrar, sin freno
        self.assertEqual(self.cloud("graphics", "cartel.json"), b'{"pages": [2]}')

    def test_flush_sends_what_was_held(self):
        p = self.design()
        self.save([p])
        write(p, b'{"pages": [3]}')
        self.save([p])
        for t in SH.flush(clock=self.clock):
            t.join(10)
        self.q.stop()
        self.q.run_all()
        self.assertEqual(self.cloud("graphics", "cartel.json"), b'{"pages": [3]}')
        self.assertEqual(SH.flush(clock=self.clock), [])

    def test_never_originals_zips_or_hidden_folders(self):
        raw = write(os.path.join(self.tmp, "Boda", "DSC0001.ARW"), b"raw")
        jpg = write(os.path.join(self.tmp, "Boda", "DSC0002.jpg"), b"jpg")
        zp = write(os.path.join(self.tmp, "Boda", "Originales.zip"), b"zip")
        hid = write(os.path.join(self.tmp, "Boda", ".phootflow", "caras.json"), b"{}")
        self.save([raw, jpg, zp, hid], module="events", final=True)
        self.assertEqual(self.files(), [])
        self.assertTrue(os.path.exists(raw))                        # nada se toca aquí
        self.assertIsNotNone(SH.project_reason(zp, "documents"))

    def test_missing_file_and_bad_input_never_fail(self):
        self.assertIsNone(SH.after_save([], "graphics", cfg_dir=self.cfg_dir))
        self.save([os.path.join(self.docs, "no-existe.json"), None], final=True)


class SpacesTest(SaveTest):
    def test_each_space_project_keeps_its_folder(self):
        from workspaces.project_store import ProjectStore
        store = ProjectStore("dtf", ".pfdtf", lambda d: d, lambda: "x")
        a = store.save(self.cfg_dir, {"id": "j1", "name": "A"}, version=False)   # el cfg del almacén = el de PhootFlow
        b = store.save(self.cfg_dir, {"id": "j2", "name": "B"}, version=False)
        join_saves()
        self.q.stop()
        self.q.run_all()
        self.assertEqual(self.cloud("dtf", "j1", "proyecto.pfdtf"), read(a))
        self.assertEqual(self.cloud("dtf", "j2", "proyecto.pfdtf"), read(b))

    def test_personal_spaces_go_to_the_private_folder_without_faces(self):
        """D-436: CELEBRATION, SPORTS y PORTRAIT suben con su `privado/` a «PhootFlow/Privado»; caras, nunca."""
        for mod in SH.PERSONAL:
            p = write(os.path.join(self.tmp, mod, "proyectos", "p1", "proyecto.pf" + mod), b"{}")
            write(os.path.join(self.tmp, mod, "proyectos", "p1", "privado", "firma.pdf"), b"%PDF")
            write(os.path.join(self.tmp, mod, "proyectos", "p1", "privado", "caras", "v.bin"), b"vec")
            write(os.path.join(self.tmp, mod, "proyectos", "p1", "privado", "personas.json"), b"{}")
            self.save([p], module=mod, final=True, base=os.path.dirname(os.path.dirname(p)))
            self.assertEqual(self.cloud("Privado", mod, "p1", "proyecto.pf" + mod), b"{}")
            self.assertEqual(self.cloud("Privado", mod, "p1", "privado", "firma.pdf"), b"%PDF")
        self.assertFalse([f for f in self.files() if f in ("v.bin", "personas.json")], self.files())

    def test_switch_keeps_personal_spaces_here(self):
        from storage import setup as SU
        SU.set_personal_cloud(self.cfg, False)
        SC.save(self.cfg_dir, self.cfg)
        self.st._config = None
        p = write(os.path.join(self.tmp, "sports", "proyectos", "p1", "proyecto.pfsports"), b"{}")
        self.save([p], module="sports", final=True, base=os.path.dirname(os.path.dirname(p)))
        self.assertEqual(self.files(), [])

    def test_fashion_project(self):
        import fashion_doc as FD
        p = FD.save(self.cfg_dir, FD.new_project("Camisetas"), version=False)
        join_saves()
        self.q.stop()
        self.q.run_all()
        self.assertEqual(self.cloud("fashion", os.path.basename(p)), read(p))


class PhotoEditsTest(SaveTest):
    """Los ajustes por foto de Studio y Edits: lo único de `.phootflow` que puede salir, con lista explícita."""

    def setUp(self):
        super().setUp()
        import edits_engine as EE
        import studio_engine as SE
        self.SE, self.EE = SE, EE
        self._cfgs = (SE.BACKUP_CFG, EE.BACKUP_CFG)
        SE.BACKUP_CFG = EE.BACKUP_CFG = self.cfg_dir
        self.photo = write(os.path.join(self.sess, "DSC0001.jpg"), b"foto")

    def tearDown(self):
        self.SE.BACKUP_CFG, self.EE.BACKUP_CFG = self._cfgs
        super().tearDown()

    def run_saves(self):
        join_saves()
        self.q.stop()
        self.q.run_all()

    def test_only_the_listed_sidecars(self):
        from storage import sync as SY
        hid = os.path.join(self.sess, ".phootflow")
        yes = [os.path.join(hid, "studio", "a.jpg.json"), os.path.join(hid, "studio", "copias", "a.jpg.1.json"),
               os.path.join(hid, "studio", "instantaneas", "a.json"), os.path.join(hid, "edits", "a.jpg.json"),
               os.path.join(hid, "edits", "capas", "logo.png")]
        no = [os.path.join(hid, "analisis.json"), os.path.join(hid, "personas.json"), os.path.join(hid, "caras",
              "x.json"), os.path.join(hid, "revision.json"), os.path.join(hid, "studio", "a.jpg.json.tmp"),
              os.path.join(hid, "studio", "caras", "x.json"), os.path.join(hid, "edits", "capas", "x.npz"),
              os.path.join(self.tmp, ".oculta", ".phootflow", "studio", "a.json")]
        for p in yes:
            self.assertIsNone(SY.blocked_reason(p), p)
        for p in no:
            self.assertIsNotNone(SY.blocked_reason(p), p)

    def test_studio_settings_go_next_to_their_session(self):
        self.SE.save(self.sess, self.photo, {"exposure": 0.5})
        self.run_saves()
        p = self.SE.settings_file(self.sess, self.photo)
        self.assertEqual(self.cloud("Boda", ".phootflow", "studio", "DSC0001.jpg.json"), read(p))
        self.assertIsNone(self.cloud("Boda", "DSC0001.jpg"))                 # la foto, no

    def test_edits_document_and_its_layer_images(self):
        layer = write(os.path.join(self.EE.edits_dir(self.sess), "capas", "logo.png"), b"png")
        self.EE.save(self.sess, self.photo, {"layers": [{"kind": "image", "path": layer}], "base": None})
        self.run_saves()
        self.assertIsNotNone(self.cloud("Boda", ".phootflow", "edits", "DSC0001.jpg.json"))
        self.assertEqual(self.cloud("Boda", ".phootflow", "edits", "capas", "logo.png"), b"png")

    def test_without_the_window_folder_nothing_is_copied(self):
        self.SE.BACKUP_CFG = None
        self.SE.save(self.sess, self.photo, {"exposure": 0.5})
        self.run_saves()
        self.assertEqual(self.files(), [])


class HybridTest(SaveTest):
    rules = ({"category": "*", "account": "drive", "mode": "hybrid"},)

    def test_hybrid_also_backs_up_projects(self):
        p = self.design()
        self.save([p])
        self.assertEqual(self.cloud("graphics", "cartel.json"), read(p))


class AccountOnlyTest(SaveTest):
    rules = ({"category": "*", "account": "drive"},)                 # «Proyectos y documentos» de hoy: sin modo

    def test_account_alone_uploads_nothing(self):
        p = self.design()
        self.assertIsNone(SH.after_save([p], "graphics", cfg_dir=self.cfg_dir, final=True))
        self.assertFalse(SH.backs_up(SC.resolve(self.cfg, "designs")))


class OnlyProjectsTest(SaveTest):
    rules = ({"category": "*", "account": "drive"}, {"category": "projects", "backup": True})

    def test_backup_by_category(self):
        flow = write(os.path.join(self.tmp, "PhootFlow", "flow", "album.pfflow"), b"{}")
        p = self.design()
        self.save([flow], module="flow", final=True)
        self.save([p], final=True)
        self.assertEqual(self.cloud("flow", "album.pfflow"), b"{}")
        self.assertIsNone(self.cloud("graphics", "cartel.json"))


if __name__ == "__main__":
    unittest.main()
