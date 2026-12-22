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


if __name__ == "__main__":
    unittest.main()
