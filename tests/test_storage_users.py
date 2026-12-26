"""D-447: dos personas en el mismo equipo. Cada una tiene sus datos (catálogo de LIBRARY, nubes y cola, colaboración,
historial, diseños…); B no ve ni sube nada de A, y al volver A lo tiene todo. Con una sola persona, la carpeta de
siempre, sin mover nada. Sin red (Drive falso)."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import config as SC  # noqa: E402
from storage import home as H  # noqa: E402
from storage import mirror as MR  # noqa: E402
from storage.providers.base import Account  # noqa: E402
from storage.providers.gdrive import GoogleDriveProvider  # noqa: E402
from tests.test_storage_mirror import BigDrive, write  # noqa: E402


class TwoPeople(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        env = {"APPDATA": os.path.join(self.tmp, "Roaming"), "USERPROFILE": os.path.join(self.tmp, "Usuario")}
        self.old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.drive = BigDrive()
        H._left.clear()

    def tearDown(self):
        H._left.clear()
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def prov(self):
        return GoogleDriveProvider(Account("drive", "gdrive", root="root"), drive=self.drive)

    def cloud_names(self):
        return {f["name"] for f in self.drive.files.values() if f["id"] in self.drive.data}

    def test_one_person_keeps_the_usual_folder(self):
        before = H.data()
        H.user_for("u1", "Ana")
        self.assertEqual(H.data(), before)                       # sin mover nada
        self.assertEqual(H.default_root(), os.path.join(os.environ["USERPROFILE"], "PhootFlow"))

    def test_b_sees_and_uploads_nothing_of_a_and_a_gets_it_all_back(self):
        H.user_for("u1", "Ana")
        a = H.data()
        cfg = SC.default_config()
        cfg["accounts"].append({"id": "drive", "provider": "gdrive", "label": "Drive de Ana", "root": ""})
        SC.save(a, cfg)
        write(os.path.join(a, "diseños", "cartel.json"), "de Ana")
        write(os.path.join(a, "biblioteca", "catalogo.db"), b"catalogo de Ana")
        from collab import review as RV
        rv = RV.Reviews.for_cfg(a)
        rv.create("Boda de Ana", [])
        rv.close()
        from storage import sync as SY
        q = SY.SyncQueue(a)
        q.enqueue("upload", [{"file_id": None, "version_id": None, "local_path": os.path.join(a, "diseños", "cartel.json"),
                              "size": 6, "remote_path": "PhootFlow/graphics/cartel.json", "priority": 5}], "drive")

        closed = []
        H.user_for("u2", "Luis")
        b = H.switch_user("u2", close=lambda: closed.append(True))
        self.assertEqual(closed, [True])                         # primero se cierra lo abierto
        self.assertNotEqual(os.path.normcase(b), os.path.normcase(a))
        self.assertEqual(H.data(), b)
        # B no ve nada de A
        self.assertEqual(SC.load(b)["accounts"], [])
        self.assertFalse(os.path.exists(os.path.join(b, "biblioteca", "catalogo.db")))
        self.assertFalse(os.path.exists(os.path.join(b, "colaboracion", "colab.db")))
        self.assertFalse(any(os.path.normcase(x.local).startswith(os.path.normcase(a) + os.sep)
                             for x in MR.areas(b) if not os.path.normcase(x.local).startswith(os.path.normcase(b))))
        self.assertEqual(H.data("modelos"), os.path.join(H.base(), "modelos"))      # lo del equipo, de las dos
        self.assertTrue(H.default_root().endswith("PhootFlow - Luis"))
        write(os.path.join(b, "diseños", "de_luis.json"), "de Luis")
        # y nada de A sube con B activa
        self.assertTrue(H.left(a))
        self.assertFalse(q.run_once())
        self.assertEqual(q._q("select state from task")[0]["state"], "queued")
        m = MR.Mirror(a, self.prov(), machine="PC", account="drive")
        try:
            r = m.sync()
        finally:
            m.close()
        self.assertEqual(r.stopped, "user")
        self.assertEqual(self.cloud_names(), set())
        q.close()
        # A vuelve y lo tiene todo
        self.assertEqual(os.path.normcase(H.switch_user("u1")), os.path.normcase(a))
        self.assertFalse(H.left(a))
        self.assertTrue(H.left(b))
        with open(os.path.join(a, "diseños", "cartel.json"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "de Ana")
        self.assertEqual(SC.load(a)["accounts"][0]["label"], "Drive de Ana")
        rv = RV.Reviews.for_cfg(a)
        self.assertEqual([x["title"] for x in rv.all()], ["Boda de Ana"])
        rv.close()
        m = MR.Mirror(a, self.prov(), machine="PC", account="drive")
        try:
            self.assertTrue(m.sync().ok)                         # lo de A sube con A
        finally:
            m.close()
        self.assertIn("cartel.json", self.cloud_names())
        self.assertNotIn("de_luis.json", self.cloud_names())    # y nunca lo de Luis, aunque viva dentro

    def test_unknown_person_cannot_be_switched_to(self):
        H.user_for("u1", "Ana")
        with self.assertRaises(ValueError):
            H.switch_user("nadie")
        with open(os.path.join(H.base(), H.USERS), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["active"], "u1")


if __name__ == "__main__":
    unittest.main()
