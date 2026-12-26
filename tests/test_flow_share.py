"""GALLERY y REVIEW de Flow: compartir por Drive (Drive simulado en memoria, sin red)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)

import drive as D            # noqa: E402
import flow_assets as FA     # noqa: E402
import flow_model as FM      # noqa: E402
import flow_share as SH      # noqa: E402


class FakeDrive:
    """Lo mismo que drive.Drive para Flow, en memoria."""

    def __init__(self):
        self.files, self.perms, self.trashed, self.notes, self.n = {}, {}, set(), {}, 0

    def _id(self):
        self.n += 1
        return f"id{self.n:04d}"

    def ensure_folder(self, name, parent):
        for k, f in self.files.items():
            if f["name"] == name and f.get("parent") == parent and f.get("folder"):
                return k
        k = self._id()
        self.files[k] = {"name": name, "parent": parent, "folder": True}
        return k

    def upload(self, path, parent, progress=None):
        k = self._id()
        with open(path, "rb") as f:
            self.files[k] = {"name": os.path.basename(path), "parent": parent, "data": f.read()}
        self.notes[k] = []
        return k

    def update_content(self, file_id, path):
        with open(path, "rb") as f:
            self.files[file_id]["data"] = f.read()
        return file_id

    def trash(self, file_id):
        self.trashed.add(file_id)

    offline = False

    def move(self, file_id, new_parent=None, old_parent=None, new_name=None):
        if self.offline:
            raise OSError("Sin conexión")
        self.files[file_id]["parent"] = new_parent
        return {}

    def permissions(self, file_id):
        out, k = [], file_id
        while k:                                     # el enlace de la carpeta lo heredan los de dentro
            out += [{"id": "anyone", "type": "anyone", "role": r} for r in self.perms.get(k, [])]
            k = self.files.get(k, {}).get("parent")
        return out

    def visible(self, folder):
        """Lo que ve quien tiene el enlace de `folder`."""
        return sorted(f["name"] for k, f in self.files.items()
                      if not f.get("folder") and f.get("parent") == folder and k not in self.trashed)

    def share_link(self, file_id, role="reader"):
        self.perms.setdefault(file_id, []).append(role)
        return f"https://drive.google.com/drive/folders/{file_id}"

    def unshare(self, file_id):
        n = len(self.perms.pop(file_id, []))
        return n

    def comments(self, file_id):
        return self.notes.get(file_id, [])

    def reply(self, file_id, comment_id, text, resolve=False):
        for c in self.notes[file_id]:
            if c["id"] == comment_id:
                c.setdefault("replies", []).append({"id": "r1", "content": text, "author": {"me": True},
                                                    "action": "resolve" if resolve else ""})
                if resolve:
                    c["resolved"] = True
        return {"id": "r1"}

    def can_comment(self, file_id):
        """Como Drive: alguien de fuera comenta solo si el archivo o una carpeta de encima se compartió para
        comentar (o editar); con «reader» (solo ver), no."""
        k = file_id
        while k in self.files:
            if any(r in ("commenter", "writer") for r in self.perms.get(k, [])):
                return True
            k = self.files[k].get("parent")
        return False

    def client_comment(self, file_id, text, t):
        if not self.can_comment(file_id):
            raise PermissionError("Con el enlace de solo ver no se puede comentar")
        self.notes[file_id].append({"id": f"c{len(self.notes[file_id])}{file_id}", "content": text,
                                    "createdTime": t, "author": {"displayName": "Ana"}})


class VerdictTest(unittest.TestCase):
    def test_classify(self):
        for t in ("¡Perfecta!", "Sí", "me encanta ❤", "Aprobada", "sin cambios, gracias", "👍", "Me la quedo",
                  "me gusta más esta", "Esta la elijo", "También la elijo", "La escojo", "Elegida",
                  "Esta la quiero"):
            self.assertEqual(SH.verdict(t), SH.APPROVE, t)
        for t in ("Cambia el texto de arriba", "no me gusta", "No la elijo", "no la quiero", "quita esta foto", "más luz por favor",
                  "Mejor sin el logo", "👎"):
            self.assertEqual(SH.verdict(t), SH.CHANGE, t)
        for t in ("¿Qué papel es?", ""):
            self.assertEqual(SH.verdict(t), SH.NOTE, t)


class ShareTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.drive = FakeDrive()
        self.doc = FM.new_document("Álbum Ana", "multipage", "Álbum 30×30 cm", pages=3)
        self.content = {}

    def render(self, item):
        p = os.path.join(self.tmp, item["name"])
        with open(p, "wb") as f:
            f.write(self.content.get(item["key"], b"v1-" + item["key"].encode()))
        return p

    def test_review_publish_incremental_and_comments(self):
        s = SH.new_share(self.doc, "review", "Álbum Ana · revisión 1")
        items = SH.review_items(self.doc)
        self.assertEqual(len(items), len(self.doc["pages"]))
        st = SH.publish(self.drive, s, items, self.render)
        self.assertEqual(st["uploaded"], len(items))
        self.assertTrue(s["shared"] and s["link"].startswith("https://"))
        self.assertEqual(self.drive.perms[s["folder_id"]], ["commenter"])
        fid0 = s["items"][0]["file_id"]

        # el cliente comenta: la primera aprobada, la segunda con cambios
        self.drive.client_comment(fid0, "Perfecta", "2026-12-01T10:00:00Z")
        fid1 = s["items"][1]["file_id"]
        self.drive.client_comment(fid1, "Cambia la foto de la derecha", "2026-12-01T10:01:00Z")
        r = SH.sync(self.drive, s)
        self.assertEqual(r, {"new": 2, "total": 2})
        self.assertEqual(SH.item_status(s, s["items"][0]), "approved")
        self.assertEqual(SH.item_status(s, s["items"][1]), "changes")
        self.assertEqual(SH.item_status(s, s["items"][2]), "pending")

        # se cambia la página 2 y se vuelve a publicar: mismo archivo de Drive, el resto sin tocar
        self.content[s["items"][1]["key"]] = b"v2"
        st = SH.publish(self.drive, s, SH.review_items(self.doc), self.render)
        self.assertEqual((st["uploaded"], st["updated"], st["unchanged"]), (0, 1, len(items) - 1))
        self.assertEqual(s["items"][1]["file_id"], fid1)
        self.assertEqual(self.drive.files[fid1]["data"], b"v2")

        # responder y resolver: el cambio deja de contar
        cid = s["comments"][fid1][0]["id"]
        SH.reply(self.drive, s, fid1, cid, "Cambiada", resolve=True)
        SH.sync(self.drive, s)
        self.assertEqual(SH.item_status(s, s["items"][1]), "noted")
        self.assertIn("Cambia la foto", SH.report_text(s))

        # quitar una página: su archivo va a la papelera de Drive, no se borra
        FM.delete_page(self.doc, 2)
        st = SH.publish(self.drive, s, SH.review_items(self.doc), self.render)
        self.assertEqual(st["removed"], 1)
        self.assertEqual(len(self.drive.trashed), 1)

        # corrección manual que sobrevive a otra publicación
        SH.set_status(s, s["items"][0]["key"], "changes")
        SH.publish(self.drive, s, SH.review_items(self.doc), self.render)
        self.assertEqual(SH.item_status(s, s["items"][0]), "changes")
        SH.set_status(s, s["items"][0]["key"], None)
        self.assertEqual(SH.item_status(s, s["items"][0]), "approved")

        # dejar de compartir quita el enlace y no borra nada
        self.assertEqual(SH.stop(self.drive, s), 1)
        self.assertFalse(s["shared"])
        self.assertNotIn(s["folder_id"], self.drive.perms)
        self.assertIn(fid0, self.drive.files)

    def test_gallery_favorites_to_library(self):
        lib = FA.Library(self.tmp)
        paths = []
        for n in ("a.jpg", "b.jpg", "c.jpg"):
            p = os.path.join(self.tmp, n)
            with open(p, "wb") as f:
                f.write(n.encode())
            paths.append(p)
        recs = lib.add_many([FA.asset_record(p, "events") for p in paths])
        s = SH.new_share(self.doc, "gallery", "Galería Ana")
        items = SH.gallery_items(lib.query())
        self.assertEqual(len(items), 3)
        SH.publish(self.drive, s, items, self.render)
        by_name = {it["name"]: it for it in s["items"]}
        self.drive.client_comment(by_name["a.jpg"]["file_id"], "❤", "2026-12-01T10:00:00Z")
        self.drive.client_comment(by_name["b.jpg"]["file_id"], "esta no", "2026-12-01T10:00:00Z")
        SH.sync(self.drive, s)
        self.assertEqual(SH.status_label(s, SH.item_status(s, by_name["a.jpg"])), "Favorita")
        self.assertEqual(SH.apply_favorites(lib, s), 1)
        fav = [r for r in lib.query(favorite=True)]
        self.assertEqual([r["name"] for r in fav], ["a.jpg"])
        self.assertIn("cliente: Galería Ana", fav[0]["tags"])
        self.assertTrue(recs)

    def test_persist_in_document(self):
        import flow_store as FS
        s = SH.new_share(self.doc, "review", "R")
        SH.publish(self.drive, s, SH.review_items(self.doc), self.render)
        path = FS.save(self.tmp, self.doc)
        doc2 = FM.normalize(FS.read(path))
        self.assertEqual(SH.share(doc2, s["id"])["items"][0]["file_id"], s["items"][0]["file_id"])


class DriveCallsTest(unittest.TestCase):
    """Las peticiones nuevas de drive.py, con `_call` interceptado."""

    def setUp(self):
        self.d = D.Drive(tempfile.mkdtemp())
        self.calls = []

        def fake(method, url, body=None, headers=None, raw=False):
            self.calls.append((method, url, body))
            if "permissions?fields" in url:
                return {"permissions": [{"id": "anyoneWithLink", "type": "anyone"},
                                        {"id": "123", "type": "user"}]}, {}
            if "/comments?" in url:
                if "pageToken" not in url:
                    return {"comments": [{"id": "c1", "content": "ok"}, {"id": "c2", "deleted": True}],
                            "nextPageToken": "T"}, {}
                return {"comments": [{"id": "c3", "content": "no"}]}, {}
            if url.endswith("fields=webViewLink&supportsAllDrives=true"):
                return {"webViewLink": "https://x"}, {}
            return {"id": "f1"}, {}
        self.d._call = fake

    def anyone_requests(self):
        return [c for c in self.calls if c[0] == "POST" and "/permissions" in c[1]]

    def test_requests(self):
        self.assertEqual(self.d.share_link("F", "commenter"), "https://x")
        # antes del permiso se mira que no es la carpeta privada (D-436, storage.private.guard)
        self.assertEqual([c[2] for c in self.anyone_requests()], [{"role": "commenter", "type": "anyone"}])
        self.calls.clear()
        self.assertEqual(self.d.unshare("F"), 1)
        self.assertEqual([c[0] for c in self.calls], ["GET", "DELETE"])
        self.assertIn("/permissions/anyoneWithLink", self.calls[1][1])
        self.calls.clear()
        self.assertEqual([c["id"] for c in self.d.comments("F")], ["c1", "c3"])
        self.calls.clear()
        self.d.reply("F", "c1", "Hecho", resolve=True)
        self.assertEqual(self.calls[0][2], {"content": "Hecho", "action": "resolve"})
        self.calls.clear()
        self.d.trash("F")
        self.assertEqual(self.calls[0][:1] + (self.calls[0][2],), ("PATCH", {"trashed": True}))
        p = os.path.join(tempfile.mkdtemp(), "x.jpg")
        with open(p, "wb") as f:
            f.write(b"abc")
        self.calls.clear()
        self.d.update_content("F", p)
        self.assertEqual(self.calls[0][0], "PATCH")
        self.assertIn("uploadType=media", self.calls[0][1])
        self.assertEqual(self.calls[0][2], b"abc")


class ViewShareTest(unittest.TestCase):
    """La pestaña Compartir con un Drive en memoria: prepara JPG reales, guarda los ids y deshacer no los pierde."""

    def test_view(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        import flow
        import flow_store as FS
        from PIL import Image
        cfg = tempfile.mkdtemp()
        v = flow.FlowView(cfg, lambda: "")
        fake = FakeDrive()
        fake.connected = lambda: True
        v._gdrive = fake
        doc = FM.new_document("Álbum", "multipage", "Álbum 30×30 cm", pages=2)
        v.load_doc(doc, FS.doc_path(cfg, doc["id"]))
        v.add_text("title")
        s = SH.new_share(v.doc, "review", "Revisión")
        items = SH.review_items(v.doc)
        paths = v._render_share(s, items)
        self.assertEqual(len(paths), len(v.doc["pages"]))
        with Image.open(next(iter(paths.values()))) as im:
            self.assertEqual(im.format, "JPEG")
            self.assertGreaterEqual(max(im.size), 2000)
        SH.publish(fake, s, items, lambda it: paths[it["key"]])
        v._share_changed(s)
        self.assertEqual(v.sh_tree.topLevelItemCount(), len(items))
        self.assertTrue(v.sh_open.isEnabled())
        self.assertFalse(v.hist.dirty())          # se guarda al momento
        self.assertTrue(FS.read(v.path)["shares"][0]["items"][0]["file_id"])
        v.undo()                                  # deshace el texto… y las comparticiones siguen
        v.undo()
        self.assertEqual(SH.shares(v.doc)[0]["items"][0]["file_id"], s["items"][0]["file_id"])
        fid = s["items"][0]["file_id"]
        fake.client_comment(fid, "Cambia el título", "2026-12-01T10:00:00Z")
        SH.sync(fake, SH.shares(v.doc)[0])
        v.refresh_shares()
        v.sh_tree.setCurrentItem(v.sh_tree.topLevelItem(0))
        self.assertEqual(v.sh_tree.topLevelItem(0).text(1), "Pide cambios")
        self.assertEqual(v.sh_comments.count(), 1)


class PrivateNeverShared(unittest.TestCase):
    """D-436: una carpeta de «PhootFlow/Privado» (o lo que la contiene) nunca llega a pedir el permiso «anyone»."""

    def test_private_folder_never_asks_for_anyone(self):
        import drive as D
        from storage import private as PV
        d = D.Drive.__new__(D.Drive)
        calls = []
        tree = {"P1": {"name": "boda", "parents": ["PV"]}, "PV": {"name": "Privado", "parents": ["PF"]},
                "PF": {"name": "PhootFlow", "parents": ["root"]}, "root": {"name": "Mi unidad"}}
        d.metadata = lambda fid: dict(tree[fid], id=fid, mimeType="application/vnd.google-apps.folder")
        d._call = lambda method, url, body=None, headers=None, raw=False: calls.append((method, url, body)) or ({}, {})
        d.children = lambda parent, name=None: [{"id": "PV", "name": "Privado"}] if parent == "PF" else []
        for fid in ("P1", "PV", "PF", "root"):
            with self.assertRaises(PV.PrivateFolder):
                d.share_link(fid, "reader")
        self.assertFalse([c for c in calls if c[0] == "POST" and "/permissions" in c[1]])


if __name__ == "__main__":
    unittest.main()
