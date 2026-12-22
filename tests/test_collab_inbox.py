"""COLLABORATION C3: la bandeja. Lo que vuelve del cliente es siempre propuesta (D-20); confirmar aplica y se deshace."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ratings as RT                                  # noqa: E402
from collab import inbox as IB                        # noqa: E402
from collab.model import CollabError                  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.cfg = os.path.join(self.tmp.name, "cfg")
        self.box = IB.Inbox.for_cfg(self.cfg)
        self.photos = []
        for n in ("a.jpg", "b.jpg"):
            p = os.path.join(self.tmp.name, "Sesion", "Editadas", n)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(b"x")
            self.photos.append(p)

    def tearDown(self):
        self.box.close()
        self.tmp.cleanup()

    def comment(self, text, cid="c1", path=None, reply_id=""):
        return self.box.propose("events", "f1" if path is None else f"f-{os.path.basename(path)}", cid, text,
                                reply_id=reply_id, link_id="ln1", path=self.photos[0] if path is None else path,
                                author="Ana", at="2026-12-22T10:00:00Z")


class InboxTest(Base):
    def test_comment_is_only_a_proposal(self):
        it = self.comment("¡Me la quedo, preciosa!")
        self.assertEqual((it["suggestion"], it["state"]), (IB.SELECT, IB.NEW))
        self.assertFalse(RT.read(self.photos[0])["client"])          # nada aplicado sin confirmar
        self.assertEqual(self.box.client_selected(), [])
        self.assertEqual(self.box.counts()["pending"], 1)

    def test_same_comment_twice_is_one_item(self):
        self.assertIsNotNone(self.comment("Sí"))
        self.assertIsNone(self.comment("Sí"))
        self.assertIsNotNone(self.comment("Y esta también", reply_id="r1"))   # una respuesta es otra entrada
        self.assertEqual(len(self.box.items()), 2)

    def test_confirm_select_and_undo(self):
        it = self.comment("Me encanta")
        self.box.confirm(it["id"])
        self.assertTrue(RT.read(self.photos[0])["client"])           # Studio, XMP, Flow y LIBRARY lo leen de aquí
        self.assertEqual(self.box.client_selected(), [self.photos[0]])
        sel = self.box.selections()
        self.assertEqual((sel[0]["purpose"], sel[0]["count"]), ("favorites", 1))
        self.assertEqual(self.box.items(), [])                       # ya no espera decisión
        self.box.undo(it["id"])
        self.assertFalse(RT.read(self.photos[0])["client"])
        self.assertEqual(self.box.client_selected(), [])
        self.assertEqual(self.box.get(it["id"])["state"], IB.UNDONE)

    def test_undo_keeps_photo_selected_by_another_confirmed(self):
        a = self.comment("me encanta", "c1")
        b = self.comment("Para el álbum, me gusta", "c2")
        self.box.confirm(a["id"])
        self.box.confirm(b["id"], purpose="album")
        self.box.undo(a["id"])
        self.assertTrue(RT.read(self.photos[0])["client"])           # la otra la sigue eligiendo
        self.box.undo(b["id"])
        self.assertFalse(RT.read(self.photos[0])["client"])

    def test_undo_keeps_photographer_marks(self):
        RT.write(self.photos[0], rating=3)
        it = self.comment("Perfecta")
        self.box.confirm(it["id"])
        RT.write(self.photos[0], rating=5)                           # el fotógrafo la valora después
        self.box.undo(it["id"])
        self.assertEqual(RT.read(self.photos[0]), dict(RT.DEFAULT, rating=5))

    def test_owner_decides_another_action(self):
        it = self.comment("¿se puede quitar el cartel del fondo?")
        self.assertEqual(it["suggestion"], IB.RETOUCH)
        self.box.confirm(it["id"])
        tasks = self.box.tasks()
        self.assertEqual((tasks[0]["kind"], tasks[0]["path"]), ("retouch", self.photos[0]))
        self.assertIn("cartel", tasks[0]["text"])
        self.box.undo(it["id"])
        self.assertEqual(self.box.tasks(), [])
        other = self.comment("Bonita", "c9")
        self.box.confirm(other["id"], action=IB.RETOUCH)              # el dueño manda sobre lo deducido
        self.assertFalse(RT.read(self.photos[0])["client"])
        self.assertEqual(len(self.box.tasks()), 1)

    def test_dismiss_note_and_reopen(self):
        it = self.comment("Gracias por las fotos")
        self.assertEqual(it["suggestion"], IB.NOTE)
        self.box.mark_seen([it["id"]])
        self.assertEqual(self.box.get(it["id"])["state"], IB.SEEN)
        self.box.dismiss(it["id"])
        with self.assertRaises(CollabError):
            self.box.confirm(it["id"])                                # decidida: no se aplica otra vez
        self.box.undo(it["id"])                                       # vuelve a la bandeja
        self.assertEqual(self.box.get(it["id"])["state"], IB.SEEN)

    def test_unknown_photo_cannot_be_applied(self):
        it = self.box.propose("flow", "fx", "cx", "Me encanta", link_id="ln1", path="")
        with self.assertRaises(CollabError):
            self.box.confirm(it["id"])
        self.box.dismiss(it["id"])

    def test_everything_goes_to_activity(self):
        it = self.comment("Sí")
        self.box.confirm(it["id"])
        self.box.undo(it["id"])
        acts = [a["action"] for a in self.box.st.activity()]
        for a in ("inbox.propose", "inbox.confirm", "inbox.undo"):
            self.assertIn(a, acts)

    def test_failed_confirm_leaves_nothing_half_done(self):
        it = self.comment("Sí")
        orig = self.box._apply
        self.box._apply = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disco"))
        with self.assertRaises(RuntimeError):
            self.box.confirm(it["id"])
        self.box._apply = orig
        self.assertFalse(RT.read(self.photos[0])["client"])
        self.assertEqual(self.box.get(it["id"])["state"], IB.NEW)


class DetailsTest(Base):
    def test_mixed_text_suggests_nothing(self):
        for text in ("me encanta, pero más clara", "Perfecta pero quita el logo", "sí, pero más luz"):
            it = self.box.propose("events", "f1", f"c-{text}", text, path=self.photos[0])
            self.assertEqual((it["suggestion"], it["hint"]), (IB.NOTE, IB.MIXED), text)
        self.assertEqual(IB.read_text("no me gusta nada")[0], IB.RETOUCH)   # «no me gusta» no es «me gusta»
        self.assertEqual(IB.read_text("Me encanta")[0], IB.SELECT)
        it = self.box.items()[0]
        self.box.confirm(it["id"])                                     # confirmar sin elegir = solo leída
        self.assertFalse(RT.read(self.photos[0])["client"])
        self.assertEqual(self.box.tasks(), [])

    def test_retouch_remembers_the_version_it_was_about(self):
        it = self.comment("Más clara, por favor")
        self.assertEqual(it["version"], IB.file_version(self.photos[0]))
        self.assertFalse(self.box.changed_since(it))
        self.box.confirm(it["id"])
        with open(self.photos[0], "wb") as f:                          # reexportada
            f.write(b"otra")
        self.assertTrue(self.box.changed_since(self.box.get(it["id"])))
        self.assertTrue(self.box.changed_since(self.box.tasks()[0]))
        drive = self.box.propose("events", "f2", "c2", "quita el cartel", path=self.photos[1], version="md5drive")
        self.assertTrue(self.box.changed_since(drive))                  # Drive tiene otra que la de este equipo

    def test_undo_does_not_overwrite_a_later_change(self):
        it = self.comment("Me encanta")
        self.box.confirm(it["id"])
        RT.write(self.photos[0], client=False)                         # alguien la quitó después a mano
        out = self.box.undo(it["id"])
        self.assertIn("no se ha tocado", out["warning"])
        self.assertFalse(RT.read(self.photos[0])["client"])
        self.assertEqual(self.box.client_selected(), [])

    def test_old_inbox_gets_new_columns(self):
        import sqlite3
        db = os.path.join(self.tmp.name, "vieja.db")
        con = sqlite3.connect(db)
        con.executescript("create table inbox_item (id text primary key, source text not null default 'drive', "
                          "origin text not null, link_id text not null default '', file_id text not null default '',"
                          " comment_id text not null default '', reply_id text not null default '', path text not null"
                          " default '', title text not null default '', author text not null default '', text text "
                          "not null default '', at text not null default '', received real not null, suggestion text "
                          "not null, action text not null default '', state text not null default 'new', decided_at "
                          "real, effect text not null default '{}', unique (source, file_id, comment_id, reply_id));"
                          "create table task (id text primary key, kind text not null, path text not null default '',"
                          " title text not null default '', text text not null default '', origin text not null "
                          "default '', link_id text not null default '', inbox_id text not null default '', state "
                          "text not null default 'open', created real not null, done_at real);")
        con.close()
        from collab.store import Store
        box = IB.Inbox(Store(db))
        self.assertIsNotNone(box.propose("flow", "f", "c", "Sí", path=self.photos[0]))
        box.close()


class _Drive:
    """El Drive simulado de Flow con lo que usa la bandeja: carpetas, comentarios con autor y respuestas."""

    def __new__(cls):
        from tests.test_flow_share import FakeDrive

        class D(FakeDrive):
            fail = set()

            def children(self, parent, name=None):
                return [{"id": k, "name": f["name"], "folder": f.get("folder", False)}
                        for k, f in self.files.items() if f.get("parent") == parent and k not in self.trashed]

            def comments(self, file_id):
                if file_id in self.fail:
                    raise OSError("Drive no responde")
                return super().comments(file_id)

            def said(self, file_id, cid, text, who="Ana", replies=()):
                if who != "yo" and not self.can_comment(file_id):
                    raise PermissionError("Con el enlace de solo ver no se puede comentar")
                self.notes.setdefault(file_id, []).append(
                    {"id": cid, "content": text, "createdTime": "2026-12-22T10:00:00Z",
                     "author": {"displayName": who, "me": who == "yo"}, "replies": list(replies)})
        return D()


def _as_commenter(drive, cfg, url):
    """Como si la entrega se hubiera compartido para comentar: el permiso en Drive y en el registro de enlaces."""
    from collab.transport import drive as LD
    fid = url.rstrip("/").rsplit("/", 1)[-1]
    drive.share_link(fid, "commenter")
    ln = LD.Links.for_cfg(cfg)
    try:
        with ln.st.tx() as db:
            db.execute("update drive_link set role = 'commenter' where url = ?", (url,))
    finally:
        ln.close()


class CollectTest(Base):
    def deliver(self, name="Boda Ana", comment=True):
        """Una entrega de Events. Hoy se comparten «solo ver» (sin comentarios); `comment` = como si se hubiera
        compartido para comentar (el interruptor que se le ha propuesto a David)."""
        from collab.transport import events as EV
        self.drive = _Drive()
        self.drive.cfg = self.cfg
        out = os.path.dirname(self.photos[0])
        tree = [(r, f) for r, _, fs in os.walk(out) for f in fs if not f.endswith(".json")]
        link = EV.publish_session(self.drive, name, out, tree, folder_link="CarpetaRaiz01", cfg_dir=self.cfg)
        if comment:
            _as_commenter(self.drive, self.cfg, link)
        return {f["name"]: k for k, f in self.drive.files.items() if not f.get("folder")}

    def collect(self):
        from collab.transport import drive_inbox as DI
        self.box.close()
        r = DI.collect(self.drive, self.cfg)
        self.box = IB.Inbox.for_cfg(self.cfg)
        return r

    def test_comment_on_delivery_reaches_inbox_with_its_photo(self):
        ids = self.deliver()
        self.drive.said(ids["a.jpg"], "c1", "¡Me la quedo!", replies=[
            {"id": "r1", "content": "Perfecto, anotado", "author": {"displayName": "yo", "me": True}},
            {"id": "r2", "content": "Y en grande para el salón", "author": {"displayName": "Ana"}}])
        self.drive.said(ids["b.jpg"], "c2", "Un comentario mío", who="yo")          # los tuyos no
        r = self.collect()
        self.assertEqual((r["new"], r["links"], r["errors"]), (2, 1, []))
        its = self.box.items()
        self.assertEqual([(i["path"], i["suggestion"]) for i in its],
                         [(self.photos[0], IB.SELECT), (self.photos[0], IB.NOTE)])
        self.assertEqual(its[0]["version"], IB.file_version(self.photos[0]))      # lo que se subió
        self.assertFalse(RT.read(self.photos[0])["client"])                         # nada aplicado
        self.assertEqual(self.collect()["new"], 0)                                  # sin duplicados
        self.box.confirm(its[0]["id"])
        self.assertTrue(RT.read(self.photos[0])["client"])
        self.box.undo(its[0]["id"])
        self.assertFalse(RT.read(self.photos[0])["client"])

    def test_delivery_from_before_c3_is_matched_by_path(self):
        from collab.transport import drive_inbox as DI
        ids = self.deliver()
        DI._ready(self.box.st)
        with self.box.st.tx() as db:
            db.execute("delete from drive_file")                       # como una entrega anterior a C3
        self.drive.said(ids["b.jpg"], "c1", "quita la farola de detrás")
        self.collect()
        it = self.box.items()[0]
        self.assertEqual((it["path"], it["suggestion"]), (self.photos[1], IB.RETOUCH))

    def test_view_only_delivery_is_not_queried_and_says_why(self):
        from collab.transport import drive_inbox as DI
        ids = self.deliver(comment=False)
        with self.assertRaises(PermissionError):                         # Drive no deja comentar ahí
            self.drive.said(ids["a.jpg"], "c1", "Me la quedo")
        self.drive.fail.update(ids.values())                               # y no se pregunta
        r = self.collect()
        self.assertEqual((r["new"], r["links"], r["errors"]), (0, 0, []))
        self.assertEqual([v["note"] for v in r["view_only"]], [DI.VIEW_ONLY_NOTE])

    def test_collect_if_due(self):
        from collab.transport import drive_inbox as DI
        self.deliver()
        self.assertEqual(DI.collect_if_due(None, self.cfg)["skipped"], "no_drive")

        class Off:
            def connected(self):
                return False
        self.assertEqual(DI.collect_if_due(Off(), self.cfg)["note"], DI.NO_DRIVE_NOTE)
        self.box.close()
        try:
            self.assertIn("new", DI.collect_if_due(self.drive, self.cfg))
            self.assertEqual(DI.collect_if_due(self.drive, self.cfg)["skipped"], "recent")    # < 10 min
            self.assertIn("new", DI.collect_if_due(self.drive, self.cfg, force=True))         # «Comprobar ahora»
            self.assertIn("new", DI.collect_if_due(self.drive, self.cfg, now=DI.last_collect(self.cfg) + 601))
        finally:
            self.box = IB.Inbox.for_cfg(self.cfg)

    def test_a_failing_file_does_not_stop_the_rest(self):
        ids = self.deliver("Una")
        self.drive.said(ids["a.jpg"], "c1", "Sí")
        self.drive.fail.add(ids["a.jpg"])
        r = self.collect()
        self.assertEqual(len(r["errors"]), 1)
        self.drive.fail.clear()
        self.assertEqual(self.collect()["new"], 1)

    def test_flow_gallery_and_review(self):
        from collab.transport import drive_inbox as DI
        doc = {"shares": [
            {"id": "s1", "kind": "gallery", "items": [{"key": "k1", "name": "a.jpg", "src": self.photos[0],
                                                       "file_id": "g1"}],
             "comments": {"g1": [{"id": "c1", "author": "Luis", "text": "Me encanta", "time": "t", "replies": []}]}},
            {"id": "s2", "kind": "review", "items": [{"key": "p1", "name": "001 Portada.jpg", "page": 1,
                                                      "file_id": "v1"}],
             "comments": {"v1": [{"id": "c9", "author": "Luis", "text": "Cambia el título", "time": "t",
                                  "replies": [{"id": "r", "author": "yo", "me": True, "text": "Hecho"}]}]}}]}
        self.assertEqual(DI.from_flow(self.box, doc), 2)
        self.assertEqual(DI.from_flow(self.box, doc), 0)
        gal, rev = self.box.items(origin="flow", link_id="s1")[0], self.box.items(origin="flow", link_id="s2")[0]
        self.assertEqual((gal["path"], gal["suggestion"]), (self.photos[0], IB.SELECT))
        self.assertEqual((rev["path"], rev["title"]), ("", "001 Portada.jpg"))   # página: se lee, no se aplica
        with self.assertRaises(CollabError):
            self.box.confirm(rev["id"])


class EndToEndTest(Base):
    """El caso del roadmap: «elegida» en la entrega de Drive → bandeja → confirmar → la original marcada, visible en
    LIBRARY («Seleccionadas por el cliente»); deshacer lo quita."""

    def test_delivery_comment_marks_the_original_and_library_sees_it(self):
        import json
        from collab.transport import drive_inbox as DI
        from collab.transport import events as EV
        from library import catalog as C
        from library import modules as LM
        ses = os.path.join(self.tmp.name, "Boda Luis")
        orig = os.path.join(ses, "IMG_7.jpg")
        out = os.path.join(ses, "Editadas")
        deliv = os.path.join(out, "Entrega", "Color", "IMG_7.jpg")
        for p, data in ((orig, b"raw"), (deliv, b"jpg")):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(data)
        os.makedirs(os.path.join(out, ".phootflow"))
        with open(os.path.join(out, ".phootflow", "analisis.json"), "w", encoding="utf-8") as f:
            json.dump({"IMG_7.jpg": {"sig": 1, "data": {}}}, f)
        drive = _Drive()
        drive.cfg = self.cfg
        link = EV.publish_session(drive, "Boda Luis", out, [(os.path.dirname(deliv), "IMG_7.jpg")],
                                  folder_link="CarpetaRaiz01", cfg_dir=self.cfg)
        _as_commenter(drive, self.cfg, link)
        fid = next(k for k, f in drive.files.items() if f["name"] == "IMG_7.jpg")
        drive.said(fid, "c1", "Esta me encanta")
        self.box.close()
        DI.collect(drive, self.cfg)
        self.box = IB.Inbox.for_cfg(self.cfg)
        it = self.box.items()[0]
        self.assertEqual((os.path.normcase(it["path"]), os.path.normcase(it["shown"])),
                         (os.path.normcase(orig), os.path.normcase(deliv)))       # se marca la original
        self.assertFalse(self.box.changed_since(it))
        self.box.confirm(it["id"])
        self.assertTrue(RT.read(orig)["client"])
        self.assertFalse(RT.has_marks(deliv))                          # la de Entrega no se toca
        self.assertTrue(LM.add_session(self.cfg, ses))
        cat = C.Catalog.for_cfg(self.cfg)
        try:
            self.assertEqual(cat.refresh(), [])
            names = [a["name"] for a in cat.find(client_selected=True)]
            self.assertEqual(names, ["IMG_7.jpg"])
            self.box.undo(it["id"])
            cat.refresh()
            self.assertEqual(cat.find(client_selected=True), [])
        finally:
            cat.close()
        with open(deliv, "wb") as f:                                   # reexportada
            f.write(b"jpg nueva")
        self.assertTrue(self.box.changed_since(it))


class FlowNotifyTest(Base):
    """C3d: el aviso de comentarios de Flow (`flow_notify.check`) deja lo sincronizado en la bandeja."""

    def test_check_feeds_the_inbox(self):
        import flow_notify as NT
        import flow_share as FS

        class D:
            cfg = self.cfg
            data = {}

            def comments(self, fid):
                return self.data.get(fid, [])

        def c(cid, text):
            return {"id": cid, "author": {"displayName": "Ana"}, "content": text, "createdTime": "t", "replies": []}

        doc = {"shares": []}
        s = FS.new_share(doc, "gallery", "Galería")
        s["folder_id"] = "F"
        s["items"] = [{"key": "k1", "name": "a.jpg", "src": self.photos[0], "file_id": "g1"}]
        dr = D()
        dr.data["g1"] = [c("c1", "Bonita")]
        self.box.close()
        NT.check(dr, doc)                                              # la primera vez: lo de antes, ya leído
        self.box = IB.Inbox.for_cfg(self.cfg)
        self.assertEqual([r["state"] for r in self.box.items()], [IB.SEEN])
        dr.data["g1"].append(c("c2", "Me la quedo"))
        self.box.close()
        NT.check(dr, doc)
        self.box = IB.Inbox.for_cfg(self.cfg)
        new = self.box.items(states=(IB.NEW,))
        self.assertEqual([(r["suggestion"], r["path"]) for r in new], [(IB.SELECT, self.photos[0])])
        self.assertFalse(RT.read(self.photos[0])["client"])            # solo propuesta
        self.box.close()
        NT.mark_seen(s, "g1", self.cfg)                                # leído en Flow = leído en la bandeja
        self.box = IB.Inbox.for_cfg(self.cfg)
        self.assertEqual(self.box.items(states=(IB.NEW,)), [])


class XmpTest(unittest.TestCase):
    """Lo que eligió el cliente va al XMP nuevo como palabra clave, sin estrellas ni color; el que existe no cambia."""

    def test_client_keyword_only_in_new_xmp(self):
        import xml.dom.minidom

        import engine as E
        with tempfile.TemporaryDirectory() as d:
            raw = os.path.join(d, "r.arw")
            with open(raw, "wb") as f:
                f.write(b"\0" * 16)
            ph = E.Photo(path=raw, keep=True)
            RT.write(raw, client=True)
            with open(E.xmp_sidecar(ph, E.Settings()), encoding="utf-8") as f:
                body = f.read()
            xml.dom.minidom.parseString(body)                               # sigue siendo XML válido
            self.assertIn(f"<rdf:li>{E.CLIENT_KEYWORD}</rdf:li>", body)
            self.assertIn('xmp:Rating="1"', body)                           # las estrellas, las de siempre
            self.assertNotIn("xmp:Label", body)
            self.assertEqual(E.xmp_sidecar(ph, E.Settings()), "")           # ya existe: no se toca
            os.remove(os.path.join(d, "r.xmp"))
            RT.write(raw, client=False)
            with open(E.xmp_sidecar(ph, E.Settings()), encoding="utf-8") as f:
                body = f.read()
            xml.dom.minidom.parseString(body)
            self.assertNotIn("dc:subject", body)


class StudioBadgeTest(unittest.TestCase):
    """Studio dice que la eligió el cliente, aparte de las estrellas y la marca del fotógrafo."""

    def test_studio_shows_client_choice(self):
        import time

        import tests._qt_env  # noqa: F401
        from PIL import Image
        from PySide6.QtWidgets import QApplication

        import studio
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            photos = os.path.join(tmp, "fotos")
            os.makedirs(photos)
            a = os.path.join(photos, "a.jpg")
            Image.new("RGB", (120, 80), (90, 90, 90)).save(a)
            RT.write(a, rating=2, client=True)
            v = studio.StudioView(os.path.join(tmp, "cfg"))
            try:
                v.open_folder(photos)
                t0 = time.time()
                while v.cur is None and time.time() - t0 < 20:
                    app.processEvents()
                    time.sleep(0.01)
                self.assertIn("Elegida por el cliente", v.flag_lbl.text())
                self.assertEqual(v._rating(), 2)                           # sus estrellas, igual
                v.film.viewport().grab()                                    # la tira pinta el distintivo
                RT.write(a, client=False)
                v.cur.settings["client"] = False
                v._show_rating()
                self.assertNotIn("cliente", v.flag_lbl.text())
            finally:
                v.deleteLater()
                app.processEvents()


if __name__ == "__main__":
    unittest.main()
