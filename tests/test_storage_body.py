"""El cuerpo de una persona no sale del equipo por ninguna vía (D-305, D-533), y su proyecto sí, y se abre en otro equipo. Todo inventado."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import drive as D  # noqa: E402
from storage import backup_state as BS  # noqa: E402
from storage import external as EX  # noqa: E402
from storage import hooks as SH  # noqa: E402
from storage import mirror as MR  # noqa: E402
from storage import private as PV  # noqa: E402
from storage import status as ST  # noqa: E402
from storage import sync as SY  # noqa: E402
from storage.providers.base import Account  # noqa: E402
from storage.providers.local import LocalProvider  # noqa: E402
from storage.providers.synced import SyncedFolderProvider  # noqa: E402
from tattoo import model as TM  # noqa: E402
from tattoo import placement as PL  # noqa: E402
from tattoo import stage as TSG  # noqa: E402
from tattoo import store as TS  # noqa: E402
from tests.test_storage_mirror import Base, read, write  # noqa: E402

HEX = "0" * 32
BODY = ("tattoo/proyectos/t1/privado/e1.sellado", "tattoo/proyectos/t1/privado/clave.bin", "tattoo/papelera/t1-3/privado/e1.sellado",
        "tattoo/papelera/t1-3/privado/otro.glb", f"escaneos/privado/{HEX}/fotos/0001.jpg", f"escaneos/privado/{HEX}/clave.bin",
        f".piel/{HEX}/ficha", f".piel/{HEX}/clave.bin", "cuerpos/c0123456789ab.json", "cuerpos/quitados/c0123456789ab.json")
FINE = ("tattoo/proyectos/t1/proyecto.pftattoo", "tattoo/proyectos/t1/dibujos/a.png", "tattoo/versiones/t1/1.pftattoo", f"escaneos/{HEX}/modelo.glb",
        "Fotos/Tattoo/privado/IMG_1.jpg", "Fotos/cuerpos/lista.json", "sports/proyectos/p1/privado/permiso.pdf")


class Regla(unittest.TestCase):
    def test_what_is_a_body(self):
        for p in BODY:
            for x in (p, "C:/Users/x/AppData/Roaming/PhootFlow/" + p, ("D:/" + p).replace("/", "\\")):
                self.assertTrue(PV.is_body_data(x), x)
                self.assertTrue(SY.blocked_reason(x), x)
        self.assertTrue(PV.is_body_data("PhootFlow/tattoo/t1/privado/e1.sellado"))            # la ruta de la nube no lleva «proyectos»
        for p in FINE:
            self.assertFalse(PV.is_body_data("C:/x/" + p), p)
        self.assertIsNone(SY.blocked_reason("C:/x/Fotos/Tattoo/privado/IMG_1.jpg"))           # las fotos de una carpeta suya, como siempre


class Vias(Base):
    """Cada camino por el que PhootFlow saca archivos."""

    def fill(self, k="A"):
        for p in BODY + FINE[:4]:
            write(self.p(k, p), "cuerpo" if p in BODY else "{}")

    def paths(self):
        return [p for p in self._walk("")]

    def _walk(self, top):
        pr = self.prov()
        for e in pr.list(top):
            if e.is_dir:
                yield from self._walk(e.path)
            else:
                yield e.path

    def test_copy_of_all_the_work(self):
        self.fill()
        r = self.sync("A")
        self.assertTrue(r.ok, (r.stopped, r.message))
        up = self.paths()
        self.assertEqual([p for p in up if PV.is_body_data(p)], [])
        self.assertNotIn(b"cuerpo", self.drive.data.values())
        self.assertIn("PhootFlow/tattoo/t1/proyecto.pftattoo", up)
        for p in BODY:
            self.assertEqual(read(self.p("A", p)), b"cuerpo")

    def test_what_an_old_version_uploaded(self):
        self.fill()
        with mock.patch.object(PV, "is_body_data", return_value=False):                      # como antes del arreglo
            self.sync("A")
        old = [p for p in self.paths() if PV.is_body_data(p)]
        self.assertGreaterEqual(len(old), 3)
        self.assertFalse(self.sync("A").aside)                                               # ni baja, ni sube, ni aparta nada
        self.sync("B")
        self.assertFalse(os.path.exists(self.p("B", "tattoo/proyectos/t1/privado")))         # y otro equipo no los recibe
        found = BS.scans_sent(self.pc["A"], self.prov())
        self.assertEqual(found, {"drive": sorted(p for p in old)})
        gone, there = self.p("A", BODY[0]), next(p for p in old if p.endswith("t1/privado/e1.sellado") and "papelera" not in p)
        m = MR.Mirror(self.pc["A"], self.prov())                                             # «Liberar espacio» había dejado la única copia en la nube
        m.db.execute("insert into freed values ('drive', ?, ?, 0)", (there, gone))
        m.db.commit()
        m.close()
        os.remove(gone)
        self.assertEqual(BS.scans_remove(self.pc["A"], found, self.prov()), len(old))
        self.assertEqual(BS.scans_sent(self.pc["A"], self.prov()), {})
        self.assertTrue(self.sync("A").ok)
        for p in BODY:
            self.assertEqual(read(self.p("A", p)), b"cuerpo", p)                              # lo de aquí, intacto

    def test_looking_never_says_none_without_looking(self):
        class Off:
            def stat(self, p):
                raise OSError("sin red")
        with self.assertRaises(OSError):
            BS.scans_sent(self.pc["A"], Off())

    def test_hybrid_queue(self):
        self.fill()
        for p in BODY:
            self.assertTrue(SH.project_reason(self.p("A", p), "project"), p)
        q = ST.Storage.for_cfg(self.pc["A"]).queue
        q._providers = getattr(q, "_providers", {})
        with mock.patch.object(q, "provider", return_value=self.prov()):
            for p in BODY:                                                                   # aunque alguien lo pusiera en la cola a mano
                q.enqueue("upload", [{"file_id": None, "version_id": None, "local_path": self.p("A", p), "size": 6, "remote_path": "x/" + p, "priority": 1}], "drive")
            for _ in BODY * 2:
                q.run_once()
        self.assertEqual({r["state"] for r in BS._queue_rows(self.pc["A"])}, {"blocked"})
        self.assertEqual(self.drive.data, {})
        q.close() if hasattr(q, "close") else None

    def test_documents_on_save(self):
        self.fill()
        with mock.patch.object(ST.Storage, "for_cfg") as f:
            SH._save_now(self.pc["A"], [(self.p("A", p), "tattoo", "", "") for p in BODY])
            f.return_value._enqueue.assert_not_called()

    def test_disk_synced_folder_and_drive(self):
        self.fill()
        self.assertEqual([p for p in EX.walk(self.pc["A"]) if PV.is_body_data(p)], [])
        out = os.path.join(self.tmp, "salida")
        os.makedirs(out)
        d = D.Drive.__new__(D.Drive)
        d._call = lambda *a, **k: self.fail("ha llegado a llamar a Drive")
        for p in BODY:
            lp = self.p("A", p)
            for prov in (LocalProvider(Account("l", "local", root=out)), SyncedFolderProvider(Account("s", "synced", root=out)), self.prov()):
                with self.assertRaises(PV.PrivateFolder):
                    prov.write_from(lp, "a.bin")
            for go in (lambda: d.upload(lp, "x"), lambda: d.upload_tagged(lp, "x", {}), lambda: d.update_content("i", lp)):
                with self.assertRaises(PV.PrivateFolder):
                    go()
        self.assertEqual(os.listdir(out), [])

    def test_share_and_ai(self):
        import ai_attachments as AT
        from collab.transport import module_share as MS
        self.fill()
        items = [MS.Item(self.p("A", p), os.path.basename(p)) for p in BODY]
        r = MS.plan(self.pc["A"], items)
        self.assertEqual((r["ok"], len(r["hard"])), ([], len(BODY)))
        for p in BODY:
            self.assertTrue(MS.leave_block(self.pc["A"], self.p("A", p)), p)
            self.assertFalse(AT.read(self.p("A", p), self.pc["A"]).can_send, p)

    def test_copies_of_a_project_go_without_it(self):
        """Duplicar, y el ZIP o la carpeta que alguien haga con `extra_files`."""
        doc = self.project("A")
        two = TS.duplicate(self.pc["A"], doc)
        self.assertFalse(os.path.exists(TS.private_dir(self.pc["A"], two["id"])))
        self.assertEqual(PV.extra_files(TS.path_of(self.pc["A"], doc["id"])), [])

    # ---------------------------------------------------------------- el proyecto, en el otro equipo
    def project(self, k):
        from PIL import Image
        doc = TM.new_project("Brazo")
        art = os.path.join(TS.designs_dir(self.pc[k], doc["id"]), "ola.png")
        os.makedirs(os.path.dirname(art))
        Image.new("RGBA", (40, 40), (0, 0, 0, 255)).save(art)
        TM.add_design(doc, art)
        s = write(os.path.join(TS.private_dir(self.pc[k], doc["id"]), "e1" + TS.SEALED), b"cuerpo")
        PL.add_map(doc, s, "scan", True, "Escaneo")
        TS.save(self.pc[k], doc)
        return doc

    def test_opens_on_the_other_computer(self):
        doc = self.project("A")
        self.assertTrue(self.sync("A").ok)
        self.assertTrue(self.sync("B").ok)
        self.assertNotIn(b"cuerpo", self.drive.data.values())
        got = TS.load(self.pc["B"], doc["id"])
        self.assertEqual((len(got["designs"]), len(got["bodymaps"])), (1, 1))
        got["bodymaps"][0]["path"] = os.path.join(TS.private_dir(self.pc["B"], doc["id"]), "e1" + TS.SEALED)
        with self.assertRaises(PL.SurfaceError) as e:
            TSG.open_stage(got["bodymaps"][0])
        self.assertEqual(str(e.exception), TS.ELSEWHERE)
        with self.assertRaises(PL.SurfaceError), TS.readable(got["bodymaps"][0]["path"]):
            pass
        got["name"] = "Cambiado en B"
        TS.save(self.pc["B"], got)
        self.sync("B")
        self.sync("A")
        back = TS.load(self.pc["A"], doc["id"])
        self.assertEqual((back["name"], len(back["bodymaps"])), ("Cambiado en B", 1))         # y al volver, el escaneo sigue en su sitio
        self.assertTrue(os.path.isfile(os.path.join(TS.private_dir(self.pc["A"], doc["id"]), "e1" + TS.SEALED)))
        self.assertEqual(BS.scans_here(self.pc["A"]), {"scans": 1, "projects": 1})
        self.assertEqual(BS.scans_here(self.pc["B"]), {"scans": 0, "projects": 0})


class Ventana(unittest.TestCase):
    def test_words(self):
        import tests._qt_env  # noqa: F401
        import storage_settings_ui as U
        self.assertEqual(U.scans_text({"scans": 0, "projects": 0}), U.SCANS_DESC)
        self.assertIn("Tienes 1 en 1 proyecto de TATTOO: en tu nube o en otro equipo ese proyecto se abre sin él.", U.scans_text({"scans": 1, "projects": 1}))
        self.assertIn("Tienes 3 en 2 proyectos de TATTOO: en tu nube o en otro equipo esos proyectos se abren sin ellos.", U.scans_text({"scans": 3, "projects": 2}))

    def test_the_button_asks_before_removing(self):
        import tests._qt_env  # noqa: F401
        import storage_settings_ui as U
        cls = next(c for c in vars(U).values() if isinstance(c, type) and "check_scans" in vars(c))
        s = mock.Mock()
        cls._scans_answer(s, {})
        self.assertIn("no hay ningún escaneo", s.s._info.call_args[0][1])
        cls._scans_answer(s, OSError("sin red"))
        self.assertIn("No sabemos", s.s._info.call_args[0][1])
        s.s._ask.return_value = False
        cls._scans_answer(s, {"drive": ["a", "b"]})
        s.run.assert_not_called()
        s.s._ask.return_value = True
        cls._scans_answer(s, {"drive": ["a", "b"]})
        self.assertEqual(s.run.call_args[0][0], "scans_gone")


if __name__ == "__main__":
    unittest.main()
