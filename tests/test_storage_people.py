"""D-448: las personas del equipo y la guarda de la nube. El fallo que se cierra: salir de la cuenta no desconectaba la
nube, y lo de una segunda persona habría subido al Drive de la primera. Sin red (Drive falso, sesión simulada)."""
import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cuenta_phootflow as CP  # noqa: E402
from storage import config as SC  # noqa: E402
from storage import home as H  # noqa: E402
from storage import mirror as MR  # noqa: E402
from storage import people as PE  # noqa: E402
from storage.providers.base import Account  # noqa: E402
from storage.providers.gdrive import GoogleDriveProvider  # noqa: E402
from tests.test_storage_mirror import BigDrive, write  # noqa: E402


class Fake:
    """La cuenta PhootFlow configurada, con quien haya entrado (`who`)."""

    def __init__(self):
        self.who = None

    def enabled(self):
        return True


class People(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        env = {"APPDATA": os.path.join(self.tmp, "Roaming"), "USERPROFILE": os.path.join(self.tmp, "Usuario")}
        self.old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        H._left.clear()
        PE._cache.clear()
        self.acc = Fake()
        self.patches = [mock.patch.object(CP, "current", lambda cfg: self.acc),
                        mock.patch.object(CP, "active_person",
                                          lambda a: SimpleNamespace(account_id=a.who, display=a.who) if a.who
                                          else None)]
        for p in self.patches:
            p.start()
        self.drive = BigDrive()
        self.cfg = H.data()
        cfg = SC.default_config()
        cfg["accounts"].append({"id": "drive", "provider": "gdrive", "label": "Drive de Ana", "root": ""})
        SC.save(self.cfg, cfg)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        H._left.clear()
        PE._cache.clear()
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def enter(self, who):
        self.acc.who = who
        PE._cache.clear()

    def sync(self):
        m = MR.Mirror(self.cfg, GoogleDriveProvider(Account("drive", "gdrive", root="root"), drive=self.drive),
                      machine="PC", account="drive")
        try:
            return m.sync()
        finally:
            m.close()

    def cloud(self):
        return {f["name"] for f in self.drive.files.values() if f["id"] in self.drive.data}

    # ---------------------------------------------------------------- el fallo
    def test_signing_out_disconnects_the_cloud(self):
        self.assertTrue(PE.unowned(self.cfg))                     # lo que hay, sin dueño: se pregunta una vez
        self.enter("ana")
        PE.adopt(self.cfg, "ana", "Ana", mine=True)
        self.assertFalse(PE.unowned(self.cfg))
        write(os.path.join(self.cfg, "diseños", "de_ana.json"), "de Ana")
        self.assertIsNone(PE.may_upload(self.cfg))
        self.assertTrue(self.sync().ok)
        self.assertIn("de_ana.json", self.cloud())
        # Ana sale de su cuenta: la nube para en el acto
        with mock.patch.object(H, "stop_running") as stopped:
            self.enter(None)
            PE.signed_out(self.cfg)
            stopped.assert_called_once()
        self.assertEqual(PE.may_upload(self.cfg), PE.SIGNED_OUT)
        write(os.path.join(self.cfg, "diseños", "otro.json"), "x")
        r = self.sync()
        self.assertEqual(r.stopped, "user")
        self.assertNotIn("otro.json", self.cloud())
        import drive as D
        with self.assertRaises(D.DriveError):
            D.Drive(self.cfg)._access()                           # ni la nube se abre
        from storage import sync as SY
        q = SY.SyncQueue(self.cfg)
        try:
            self.assertFalse(q.run_once())
        finally:
            q.close()
        # Luis entra en este mismo PhootFlow sin cambiar de persona: lo suyo no va al Drive de Ana
        self.enter("luis")
        self.assertEqual(PE.may_upload(self.cfg), PE.OTHER)
        write(os.path.join(self.cfg, "diseños", "de_luis.json"), "de Luis")
        self.assertEqual(self.sync().stopped, "user")
        self.assertNotIn("de_luis.json", self.cloud())
        # Ana vuelve: sigue donde estaba
        self.enter("ana")
        self.assertIsNone(PE.may_upload(self.cfg))
        self.assertTrue(self.sync().ok)
        self.assertIn("otro.json", self.cloud())

    def test_without_the_account_server_everything_as_today(self):
        self.acc.enabled = lambda: False
        self.assertFalse(PE.available(self.cfg))
        self.assertIsNone(PE.may_upload(self.cfg))
        self.assertTrue(self.sync().ok)

    def test_nobody_ever_signed_in(self):
        self.assertIsNone(PE.may_upload(self.cfg))                # sin dueño: con la licencia, como hoy

    # ---------------------------------------------------------------- lo que usa la ventana
    def test_contract_for_the_window(self):
        self.assertTrue(PE.available(self.cfg))
        self.enter("luis")
        root = PE.adopt(self.cfg, "luis", "Luis", mine=False)     # «No es mío»
        self.assertNotEqual(os.path.normcase(root), os.path.normcase(self.cfg))
        self.assertFalse(PE.unowned(self.cfg))                    # no se vuelve a preguntar
        self.assertEqual(SC.load(self.cfg)["accounts"][0]["label"], "Drive de Ana")   # lo de antes, intacto
        self.assertEqual(PE.current(), "luis")
        new = PE.switch(self.cfg, "ana", "Ana")
        self.assertEqual(PE.current(), "ana")
        self.assertEqual(H.data(), new)
        self.assertEqual({p["id"] for p in PE.people()}, {"luis", "ana"})
        self.assertEqual(PE.people()[0]["id"], "ana")             # la última, primero
        self.assertTrue(H.left(root))                             # lo de Luis ya no corre

    def test_new_pc_has_no_unowned_work(self):
        """Un equipo recién estrenado: los archivos que PhootFlow crea solo (la sesión de la cuenta, modelos, errores)
        no son trabajo de nadie, así que no se pregunta «¿es tuyo?»; un diseño sí."""
        b = H.base()
        os.remove(os.path.join(b, "almacenamiento.json"))                 # el de setUp: una nube conectada
        for rel in ("cuenta_sesion.bin", "errores/x.log", "modelos/m.onnx", "historial/historial.db"):
            write(os.path.join(b, *rel.split("/")), "x")
        self.assertFalse(PE.has_work(b))
        self.assertTrue(PE.unowned(self.cfg) is False)
        self.enter("ana")
        root = PE.switch(self.cfg, "ana", "Ana")                         # la primera, sin nada de antes
        self.assertEqual(os.path.normcase(root), os.path.normcase(b))    # se queda la carpeta de siempre
        write(os.path.join(b, "diseños", "cartel.json"), "{}")
        self.assertTrue(PE.has_work(b))

    def test_pending(self):
        from storage import cloud_mode as CM
        CM.enable(self.cfg, "drive")
        self.assertEqual(PE.pending(self.cfg)["files"], 0)
        write(os.path.join(self.cfg, "diseños", "nuevo.json"), "12345")
        p = PE.pending(self.cfg)
        self.assertEqual((p["files"], p["bytes"]), (1, 5))
        self.assertIn("Falta por subir", p["text"])
        self.sync()
        self.assertEqual(PE.pending(self.cfg)["files"], 0)


if __name__ == "__main__":
    unittest.main()
