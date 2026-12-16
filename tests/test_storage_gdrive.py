"""STORAGE S3: Google Drive como proveedor común y su permiso cifrado. Sin red: un Drive falso en memoria y, para las
llamadas nuevas de drive.py (listar por páginas, descargar, mover, cuota), un servidor local."""
import hashlib
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import drive  # noqa: E402
from storage import secrets as S  # noqa: E402
from storage import providers as SP  # noqa: E402
from storage.providers.gdrive import FOLDER, GoogleDriveProvider  # noqa: E402


class FakeDrive:
    """Lo mínimo de `drive.Drive` que usa el proveedor, en memoria."""

    def __init__(self):
        self.files = {"root": {"id": "root", "name": "", "mimeType": FOLDER, "parents": []}}
        self.data, self.n, self.calls = {}, 0, []

    def _new(self, name, parent, mime, data=None):
        self.n += 1
        fid = f"F{self.n}"
        self.files[fid] = {"id": fid, "name": name, "mimeType": mime, "parents": [parent],
                           "modifiedTime": "2026-12-16T10:00:00Z"}
        if data is not None:
            self._set(fid, data)
        return fid

    def _set(self, fid, data):
        self.data[fid] = data
        self.files[fid].update(size=str(len(data)), md5Checksum=hashlib.md5(data).hexdigest())

    def children(self, parent, name=None):
        self.calls.append(("children", parent, name))
        return [dict(f) for f in self.files.values() if parent in f["parents"] and not f.get("trashed")
                and (name is None or f["name"] == name)]

    def ensure_folder(self, name, parent):
        self.calls.append(("ensure_folder", name, parent))
        for f in self.children(parent, name):
            if f["mimeType"] == FOLDER:
                return f["id"]
        return self._new(name, parent, FOLDER)

    def upload(self, path, parent, progress=None):
        self.calls.append(("upload", os.path.basename(path), parent))
        with open(path, "rb") as f:
            return self._new(os.path.basename(path), parent, "image/jpeg", f.read())

    def update_content(self, fid, path):
        self.calls.append(("update_content", fid))
        with open(path, "rb") as f:
            self._set(fid, f.read())
        return fid

    def metadata(self, fid):
        return dict(self.files[fid])

    def download(self, fid, path, progress=None):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(self.data[fid])
        return path

    def move(self, fid, new_parent=None, old_parent=None, new_name=None):
        f = self.files[fid]
        if new_parent and old_parent and new_parent != old_parent:
            f["parents"] = [new_parent]
        if new_name:
            f["name"] = new_name
        return dict(f)

    def trash(self, fid):
        self.calls.append(("trash", fid))
        self.files[fid]["trashed"] = True

    def quota(self):
        return {"limit": "1000", "usage": "250"}

    def share_link(self, fid, role="reader"):
        return f"https://drive.google.com/file/d/{fid}/view?{role}"


class ProviderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.fd = FakeDrive()
        self.p = SP.make({"id": "g1", "provider": "gdrive", "root": "root"}, drive=self.fd)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _file(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def test_made_by_registry(self):
        self.assertIsInstance(self.p, GoogleDriveProvider)
        self.assertEqual(SP.LABELS["gdrive"], "Google Drive")
        self.assertIn("share", self.p.caps)

    def test_write_creates_folders_and_lists(self):
        e = self.p.write_from(self._file("a.jpg", b"uno"), "Bodas/2026/a.jpg")
        self.assertEqual((e.name, e.size, e.is_dir), ("a.jpg", 3, False))
        self.assertTrue(e.remote_id)
        self.assertEqual([x.name for x in self.p.list("")], ["Bodas"])
        self.assertEqual([(x.name, x.is_dir) for x in self.p.list("Bodas")], [("2026", True)])
        self.assertEqual(self.p.stat("Bodas/2026/a.jpg").size, 3)
        self.assertIsNone(self.p.stat("Bodas/2026/no.jpg"))
        with self.assertRaises(SP.NotFound):
            self.p.list("No/Existe")
        # la segunda vez no se vuelven a buscar las carpetas
        n = len(self.fd.calls)
        self.p.write_from(self._file("b.jpg", b"dos"), "Bodas/2026/b.jpg")
        self.assertFalse([c for c in self.fd.calls[n:] if c[0] == "ensure_folder"])

    def test_never_overwrites_silently(self):
        self.p.write_from(self._file("a.jpg", b"uno"), "x/a.jpg")
        fid = self.p.stat("x/a.jpg").remote_id
        n = len(self.fd.calls)
        self.p.write_from(self._file("a.jpg", b"uno"), "x/a.jpg")        # mismo contenido: nada
        self.assertFalse([c for c in self.fd.calls[n:] if c[0] in ("upload", "update_content")])
        with self.assertRaises(SP.Conflict):
            self.p.write_from(self._file("a.jpg", b"otro"), "x/a.jpg")
        self.assertEqual(self.fd.data[fid], b"uno")
        e = self.p.write_from(self._file("a.jpg", b"otro"), "x/a.jpg", overwrite=True)
        self.assertEqual(e.remote_id, fid)                                # mismo archivo: enlace y comentarios
        self.assertEqual(self.fd.data[fid], b"otro")
        self.assertEqual(len([f for f in self.fd.files.values() if f["name"] == "a.jpg"]), 1)

    def test_folder_and_file_name_clash(self):
        self.p.write_from(self._file("a", b"1"), "x/a")
        with self.assertRaises(SP.Conflict):
            self.p.write_from(self._file("b", b"2"), "x/a/b")
        self.p.mkdir("y/z")
        with self.assertRaises(SP.Conflict):
            self.p.write_from(self._file("c", b"3"), "y/z", overwrite=True)

    def test_read_move_trash_quota_share(self):
        self.p.write_from(self._file("a.jpg", b"hola"), "x/a.jpg")
        out = os.path.join(self.tmp, "bajada", "a.jpg")
        self.p.read_to("x/a.jpg", out)
        with open(out, "rb") as f:
            self.assertEqual(f.read(), b"hola")
        e = self.p.move("x/a.jpg", "y/b.jpg")
        self.assertEqual(e.name, "b.jpg")
        self.assertIsNone(self.p.stat("x/a.jpg"))
        self.assertEqual(self.p.stat("y/b.jpg").size, 4)
        self.p.write_from(self._file("c.jpg", b"c"), "y/c.jpg")
        with self.assertRaises(SP.Conflict):
            self.p.move("y/c.jpg", "y/b.jpg")
        self.p.trash("y/b.jpg")
        self.assertIsNone(self.p.stat("y/b.jpg"))
        self.assertTrue(self.fd.files[e.remote_id]["trashed"])           # papelera de Drive, no borrado
        with self.assertRaises(SP.NotFound):
            self.p.trash("")
        q = self.p.quota()
        self.assertEqual((q.total, q.used, q.free), (1000, 250, 750))
        self.assertIn("commenter", self.p.share_link("y/c.jpg", "commenter"))

    def test_duplicates_in_drive(self):
        self.p.write_from(self._file("a.jpg", b"1"), "x/a.jpg")
        parent = self.p._folder_id("x")
        self.fd._new("a.jpg", parent, "image/jpeg", b"2")                 # otro programa sube el mismo nombre
        self.assertEqual(self.p.duplicates_in("x"), ["a.jpg"])

    def test_paths_cannot_escape(self):
        with self.assertRaises(SP.PathError):
            self.p.write_from(self._file("a", b"1"), "../a")


class SecretTest(unittest.TestCase):
    def test_round_trip_and_not_in_clear(self):
        d = tempfile.mkdtemp()
        try:
            s = S.SecretFile(os.path.join(d, "sub", "t.bin"))
            self.assertIsNone(s.read())
            s.write({"refresh_token": "SECRETO-123", "ñ": 1})
            self.assertEqual(s.read(), {"refresh_token": "SECRETO-123", "ñ": 1})
            with open(s.path, "rb") as f:
                raw = f.read()
            if S.PROTECTED:
                self.assertNotIn(b"SECRETO", raw)
                with self.assertRaises(S.SecretError):                    # otra clave = otro programa
                    S.SecretFile(s.path, b"otra").read()
            s.delete()
            self.assertFalse(s.exists())
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_damaged(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "t.bin")
            with open(p, "wb") as f:
                f.write(b"basura")
            with self.assertRaises(S.SecretError):
                S.SecretFile(p).read()
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Google(http.server.BaseHTTPRequestHandler):
    """Drive v3 de mentira para las llamadas nuevas de drive.py."""
    calls = []

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        Google.calls.append(("GET", self.path))
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path == "/drive/files" and "pageToken" not in q:
            return self._json({"files": [{"id": "1", "name": "a"}], "nextPageToken": "P2"})
        if u.path == "/drive/files":
            return self._json({"files": [{"id": "2", "name": "b"}]})
        if u.path == "/drive/files/BIN" and q.get("alt") == ["media"]:
            b = b"x" * 2500
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        if u.path == "/drive/files/GONE":
            return self._json({"error": "no"}, 404)
        if u.path == "/drive/about":
            return self._json({"storageQuota": {"limit": "10", "usage": "4"}})
        self._json({"id": u.path.rsplit("/", 1)[-1], "name": "n"})

    def do_PATCH(self):
        n = int(self.headers.get("Content-Length") or 0)
        Google.calls.append(("PATCH", self.path, self.rfile.read(n)))
        self._json({"id": "M", "name": "nuevo"})

    def log_message(self, *a):
        pass


class DriveClientTest(unittest.TestCase):
    def setUp(self):
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Google)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{self.srv.server_port}"
        self.old = drive.API, drive.CHUNK
        drive.API, drive.CHUNK = base + "/drive", 1000
        self.cfg = tempfile.mkdtemp()
        self.d = drive.Drive(self.cfg)
        self.d._tok = {"access_token": "t", "refresh_token": "r", "expires_at": time.time() + 999}
        Google.calls = []

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        drive.API, drive.CHUNK = self.old
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_children_pages_and_name_quoting(self):
        self.assertEqual([f["id"] for f in self.d.children("P", "l'a")], ["1", "2"])
        q = urllib.parse.parse_qs(urllib.parse.urlparse(Google.calls[0][1]).query)["q"][0]
        self.assertIn("name = 'l\\'a'", q)
        self.assertIn("trashed = false", q)

    def test_download_move_quota(self):
        out = os.path.join(self.cfg, "x", "f.bin")
        seen = []
        self.d.download("BIN", out, lambda a, b: seen.append((a, b)))
        self.assertEqual(os.path.getsize(out), 2500)
        self.assertEqual(seen[-1], (2500, 2500))
        self.assertFalse(os.path.exists(out + ".part"))
        with self.assertRaises(drive.DriveError):
            self.d.download("GONE", os.path.join(self.cfg, "g.bin"))
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "g.bin.part")))
        self.d.move("M", "NEW", "OLD", "nuevo")
        path, body = Google.calls[-1][1], Google.calls[-1][2]
        self.assertIn("addParents=NEW", path)
        self.assertIn("removeParents=OLD", path)
        self.assertEqual(json.loads(body), {"name": "nuevo"})
        self.assertEqual(self.d.quota(), {"limit": "10", "usage": "4"})

    def test_plain_token_is_migrated(self):
        d = drive.Drive(self.cfg)
        with open(d.token_path, "w") as f:
            json.dump({"access_token": "t", "refresh_token": "r", "expires_at": time.time() + 999}, f)
        with open(d.client_path, "w") as f:
            json.dump({"installed": {"client_id": "c"}}, f)
        self.assertTrue(d.connected())
        self.assertEqual(d._access(), "t")
        self.assertFalse(os.path.exists(d.token_path))
        self.assertTrue(d.secret.exists())
        d2 = drive.Drive(self.cfg)                      # otra instancia lo lee del cifrado
        self.assertEqual(d2._access(), "t")
        d2.disconnect()
        self.assertFalse(d2.secret.exists())


if __name__ == "__main__":
    unittest.main()
