"""D-05 / D-334: Google Drive con `drive.file`. Sin red: Drive simulado. Comprueba la carpeta de entrega opcional de
Events, el aviso de la carpeta pegada que PhootFlow ya no ve, el aviso de volver a conectar y que quitar un enlace
que no se ve queda pendiente (nunca se da por quitado)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import drive as gdrive  # noqa: E402
from collab.transport import drive as LD  # noqa: E402
from collab.transport import events as EV  # noqa: E402
from tests.test_storage_gdrive import FakeDrive  # noqa: E402


class Blind(FakeDrive):
    """Un Drive con `drive.file`: lo que no creó la app da 404."""

    def __init__(self, hidden=("CarpetaDeDavid01",)):
        super().__init__()
        self.hidden = set(hidden)
        self.n = 10 ** 9                       # ids largos, como los de Drive (F1000000001)

    def check_folder(self, fid):
        if fid in self.hidden:
            raise gdrive.DriveError("Drive respondió 404: File not found", 404)
        return self.files[fid]["name"]

    def ensure_folder(self, name, parent):
        if parent in self.hidden:
            raise gdrive.DriveError("Drive respondió 404: File not found", 404)
        return super().ensure_folder(name, parent)

    def unshare(self, fid):
        if fid in self.hidden:
            raise gdrive.DriveError("Drive respondió 404: File not found", 404)
        return 1


class ScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_scope_is_drive_file(self):
        self.assertEqual(gdrive.SCOPE, "https://www.googleapis.com/auth/drive.file")

    def test_wide_permission(self):
        d = gdrive.Drive(self.tmp)
        self.assertFalse(d.wide_permission())                 # sin conectar
        for scope, wide in ((gdrive.FULL_SCOPE, True), (None, True), (gdrive.SCOPE, False),
                            (gdrive.SCOPE + " openid", False)):
            tok = {"access_token": "a", "refresh_token": "r", "expires_at": 9e12}
            if scope:
                tok["scope"] = scope
            d = gdrive.Drive(self.tmp)
            d.secret.write(tok)
            self.assertEqual(d.wide_permission(), wide, scope)

    def test_not_visible(self):
        self.assertTrue(gdrive.not_visible(gdrive.DriveError("x", 404)))
        self.assertFalse(gdrive.not_visible(gdrive.DriveError("x", 500)))
        self.assertFalse(gdrive.not_visible(ValueError()))


class EventsFolderTest(unittest.TestCase):
    def test_empty_folder_creates_phootflow_entregas(self):
        dv = Blind()
        pid = EV.delivery_parent(dv, "")
        names = [dv.files[pid]["name"], dv.files[dv.files[pid]["parents"][0]]["name"]]
        self.assertEqual(names, ["Entregas", "PhootFlow"])
        self.assertEqual(EV.delivery_parent(dv, "  "), pid)          # no la repite
        EV.check_destination(dv, "")                                 # vacío vale sin preguntar

    def test_pasted_folder_not_visible(self):
        dv = Blind()
        with self.assertRaises(gdrive.DriveError) as e:
            EV.check_destination(dv, "https://drive.google.com/drive/folders/CarpetaDeDavid01")
        self.assertIn("PhootFlow › Entregas", str(e.exception))
        self.assertIn("sigue igual", str(e.exception))
        with self.assertRaises(gdrive.DriveError) as e:
            EV._session_folder(dv, "Boda", "CarpetaDeDavid01")
        self.assertEqual(str(e.exception), EV.PASTED_NOT_VISIBLE)

    def test_pasted_folder_created_by_the_app_still_works(self):
        dv = Blind()
        mine = dv.ensure_folder("Entregas 2026", "root")
        EV.check_destination(dv, mine)
        self.assertTrue(EV._session_folder(dv, "Boda", mine))


class OldLinksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.links = LD.Links.for_cfg(self.tmp)

    def tearDown(self):
        self.links.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_revoke_not_visible_stays_pending(self):
        rec = self.links.record("events", "x", "delivery", "Boda", "CarpetaDeDavid01", "https://drive/x")
        with self.assertRaises(gdrive.DriveError):
            self.links.revoke(rec["id"], Blind())
        r = self.links.get(rec["id"])
        self.assertIsNone(r["revoked_at"])                          # sigue abierto: no se da por quitado
        self.assertIn("ya no ve esta carpeta", r["revoked_why"])
        self.assertIn(rec["id"], [x["id"] for x in self.links.pending()])

    def test_revoke_visible(self):
        rec = self.links.record("events", "y", "delivery", "Boda", "F_app", "https://drive/y")
        self.links.revoke(rec["id"], Blind())
        self.assertIsNotNone(self.links.get(rec["id"])["revoked_at"])


class NoticeTest(unittest.TestCase):
    def test_reconnect_notice_once_and_only_with_old_permission(self):
        import settings_link as SL
        tmp = tempfile.mkdtemp()
        try:
            with open(os.path.join(tmp, "client_secret.json"), "w", encoding="utf-8") as f:
                f.write('{"installed": {"client_id": "c", "token_uri": "t"}}')
            d = gdrive.Drive(tmp)
            if not d.has_client():
                self.skipTest("cliente de Drive en otra ruta")
            ids = lambda: [n.id for n in SL.notices(tmp)]
            self.assertNotIn("drive.scope", ids())                    # sin conectar
            d.secret.write({"access_token": "a", "refresh_token": "r", "scope": gdrive.FULL_SCOPE})
            self.assertIn("drive.scope", ids())
            d.secret.write({"access_token": "a", "refresh_token": "r", "scope": gdrive.SCOPE})
            self.assertNotIn("drive.scope", ids())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
