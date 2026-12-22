"""HISTORIAL H4: proponer alternativas al cliente (collab.proposals + collab.transport.proposal_drive).

Drive simulado (el de las pruebas del portal): nada se envía ni sale a la red."""
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collab import inbox as IB  # noqa: E402
from collab import proposals as P  # noqa: E402
from collab.transport import drive_people as DP  # noqa: E402
from collab.transport import proposal_drive as PD  # noqa: E402
from history import store as HS  # noqa: E402
from library import catalog as C  # noqa: E402
from tests.test_entity_hub_collab import PermDrive  # noqa: E402


class CommentDrive(PermDrive):
    def __init__(self):
        super().__init__()
        self.notes: dict[str, list[dict]] = {}

    def comments(self, file_id):
        self._check(file_id)
        return self.notes.get(file_id, [])

    def say(self, file_id, text, cid=None, me=False):
        c = {"id": cid or f"c{len(self.notes.get(file_id, [])) + 1}", "content": text,
             "createdTime": "2026-12-22T10:00:00Z", "author": {"displayName": "Cliente", "me": me}, "replies": []}
        self.notes.setdefault(file_id, []).append(c)
        return c


def fake_render(frow, branch, state, out):
    import cv2
    img = np.full((60, 80, 3), (state.get("x", 0) * 37) % 255, np.uint8)
    cv2.imwrite(out, img)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = os.path.join(self.tmp, "cfg")
        self.hist = HS.HistoryStore(os.path.join(self.tmp, "hist"))
        self.addCleanup(self.hist.close)
        self.fid = self.hist.file_for(key="graphics:d1", module="graphics", name="Cartel Ana Pérez")
        self.hist.open(self.fid, {"x": 0})
        a1 = self.hist.record(self.fid, {"x": 1}, label="Mover")
        self.main = self.hist.active(self.fid)["id"]
        self.b1 = self.hist.new_branch(self.fid, a1, "Cálida (nota: el cliente es tacaño)")
        self.hist.record(self.fid, {"x": 2}, label="Color")
        self.b2 = self.hist.new_branch(self.fid, a1, "Fría")
        self.hist.record(self.fid, {"x": 3}, label="Color")
        self.b3 = self.hist.new_branch(self.fid, a1, "Para Luis García")
        self.hist.record(self.fid, {"x": 4}, label="Color")
        self.hist.checkout(self.fid, self.main)
        self.pr = P.Proposals(self.cfg, self.hist, render=fake_render)
        self.addCleanup(self.pr.close)
        self.people = [{"id": "ana", "name": "Ana", "email": "ana@ejemplo.test"},
                       {"id": "luis", "name": "Luis", "email": "Luis@Ejemplo.test"}]

    def make(self, **kw):
        args = dict(branch_ids=[self.b1, self.b2, self.b3], people=self.people, title="Cartel")
        args.update(kw)
        return self.pr.create(self.fid, **args)


class CreateTest(Base):
    def test_fixed_images_public_names_and_shared(self):
        p = self.make()
        self.assertEqual([it["label"] for it in p["items"]], ["Propuesta 1", "Propuesta 2", "Propuesta 3"])
        for it in p["items"]:
            self.assertTrue(os.path.isfile(it["image"]))
            self.assertEqual(it["state_sha"], self.hist.action(self.hist.branch(it["branch"])["head"])["state_sha"])
        self.assertEqual([x["chooses"] for x in p["people"]], [True, False])      # una sola persona elige
        shared = {m["action"] for m in self.hist.marks(self.fid, "shared")}
        self.assertEqual(shared, {it["action"] for it in p["items"]})
        q = self.make(labels={self.b1: "Luz de tarde"}, branch_ids=[self.b1, self.b2])
        self.assertEqual([it["label"] for it in q["items"]], ["Luz de tarde", "Propuesta 2"])

    def test_refuses(self):
        with self.assertRaises(Exception):
            self.make(branch_ids=[self.b1])                                 # una sola alternativa
        with self.assertRaises(Exception):
            self.make(branch_ids=[self.b1, self.b2], people=[])
        self.hist.checkout(self.fid, self.b1)
        self.hist.undo(self.fid)
        self.hist.record(self.fid, {"x": 9}, label="Otro")                 # rama automática privada
        auto = next(b for b in self.hist.branches(self.fid) if b["auto"])
        with self.assertRaises(Exception) as e:
            self.make(branch_ids=[self.b2, auto["id"]])
        self.assertIn("ponle nombre", str(e.exception))
        with self.assertRaises(Exception):
            self.make(labels={self.b1: "Igual", self.b2: "Igual"}, branch_ids=[self.b1, self.b2])
        self.assertEqual(self.pr.all(), [])                                  # nada a medias

    def test_module_that_cannot_render(self):
        pr = P.Proposals(self.cfg, self.hist)
        self.addCleanup(pr.close)
        fid = self.hist.file_for(key="fashion:x", module="fashion")
        self.hist.open(fid, {"x": 0})
        a = self.hist.record(fid, {"x": 1})
        b1 = self.hist.new_branch(fid, a, "A")
        b2 = self.hist.new_branch(fid, a, "B")
        with self.assertRaises(P.CannotRender):
            pr.create(fid, [b1, b2], self.people)


class ChooseTest(Base):
    def test_one_chooser_others_opine(self):
        p = self.make()
        with self.assertRaises(Exception):
            self.pr.choose(p["id"], "luis", self.b1)
        self.assertIsNone(self.pr.chosen(p["id"])["branch"])
        self.pr.choose(p["id"], "ana", self.b1)
        self.pr.choose(p["id"], "ana", self.b3)                             # cambia de idea: cuenta la última
        ch = self.pr.chosen(p["id"])
        self.assertEqual((ch["branch"], ch["label"]), (self.b3, "Propuesta 3"))

    def test_two_choosers_must_agree(self):
        people = [dict(x, chooses=True) for x in self.people]
        p = self.make(people=people)
        self.pr.choose(p["id"], "ana", self.b1)
        ch = self.pr.chosen(p["id"])
        self.assertIsNone(ch["branch"])
        self.assertEqual(ch["waiting"], ["Luis"])
        self.pr.choose(p["id"], "luis", self.b3)
        ch = self.pr.chosen(p["id"])
        self.assertIsNone(ch["branch"])
        self.assertEqual(ch["disagree"], "Ana eligió la Propuesta 1 y Luis la Propuesta 3: decides tú.")
        self.pr.choose(p["id"], P.OWNER, self.b3)                           # decide el fotógrafo
        self.assertEqual(self.pr.chosen(p["id"])["branch"], self.b3)

    def test_apply_marks_history_only_if_unchanged(self):
        p = self.make()
        head2 = self.hist.branch(self.b2)["head"]
        self.hist.add_milestone(self.fid, "Versión para el cliente", head2)   # uno a mano en la misma acción
        self.pr.choose(p["id"], "ana", self.b2)
        out = self.pr.apply_choice(p["id"])
        self.assertTrue(out["ok"], out)
        ms = sorted((m["name"], m["origin"]) for m in self.hist.milestones(self.fid))
        self.assertEqual(ms, [(P.CHOSEN_NAME, P.CHOSEN_TAG), ("Versión para el cliente", "")])
        self.assertIn(head2, [m["action"] for m in self.hist.marks(self.fid, "approved")])
        self.assertEqual(self.hist.branch(self.b2)["state"], "approved")
        q = self.make(branch_ids=[self.b1, self.b3])
        self.pr.choose(q["id"], "ana", self.b1)
        self.hist.checkout(self.fid, self.b1)
        self.hist.record(self.fid, {"x": 11}, label="Retoque")              # la rama cambió tras proponerla
        before = len(self.hist.marks(self.fid, "approved"))
        out = self.pr.apply_choice(q["id"])
        self.assertFalse(out["ok"])
        self.assertIn("ha cambiado", out["why"])
        self.assertEqual(len(self.hist.marks(self.fid, "approved")), before)

    def test_withdraw_unshares_in_history(self):
        p = self.make()
        self.pr.withdraw(p["id"])
        self.assertEqual(self.hist.marks(self.fid, "shared"), [])
        self.assertEqual(self.pr.get(p["id"])["status"], "withdrawn")


class PrivacyTest(Base):
    def test_confirmed_no_blocks_unknown_warns(self):
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        self.addCleanup(cat.close)
        pr = P.Proposals(self.cfg, self.hist, catalog=cat, render=fake_render)
        self.addCleanup(pr.close)
        photo = os.path.join(self.tmp, "foto.jpg")
        fake_render({}, {}, {"x": 1}, photo)
        a = cat.add_asset(photo)
        no = cat.create_entity("person", "Marta", data={"consent_publish": "no"})
        cat.relate(a["ref"], "depicts", no["ref"])
        with self.assertRaises(DP.Blocked):
            pr.create(self.fid, [self.b1, self.b2], self.people, sources=[photo])
        other = os.path.join(self.tmp, "otra.jpg")
        fake_render({}, {}, {"x": 2}, other)
        cat.add_asset(other)
        p = pr.create(self.fid, [self.b1, self.b2], self.people, sources=[other])
        self.assertTrue(any("sin confirmar" in w for w in p["warnings"]), p["warnings"])


class DetailsTest(Base):
    """Las dos correcciones del coordinador (D-232): fotos que no se saben y lo sin confirmar no cuenta."""

    def test_unknown_photos_are_checked_with_all_and_warned(self):
        cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        self.addCleanup(cat.close)
        pr = P.Proposals(self.cfg, self.hist, catalog=cat, render=fake_render)
        self.addCleanup(pr.close)
        bad = os.path.join(self.tmp, "marta.jpg")
        fake_render({}, {}, {"x": 5}, bad)
        a = cat.add_asset(bad)
        no = cat.create_entity("person", "Marta", data={"consent_publish": "no"})
        cat.relate(a["ref"], "depicts", no["ref"])
        p = pr.create(self.fid, [self.b1, self.b2], self.people, sources={self.b1: [], self.b2: []})
        self.assertEqual(p["warnings"], [])                                 # se sabe: no llevan fotos
        with self.assertRaises(P.PrivacyBlocked) as e:                      # b2 None: con todas, y bloquea
            pr.create(self.fid, [self.b1, self.b2], self.people, sources={self.b1: [bad], self.b2: None})
        self.assertEqual(set(e.exception.branches), {self.b1, self.b2})
        q = pr.create(self.fid, [self.b1, self.b2], self.people, sources={self.b1: [], self.b2: None})
        self.assertEqual(q["warnings"], ["De la Propuesta 2 no se ha podido saber qué fotos lleva: no se ha "
                                         "podido comprobar quién sale. Revísalo antes de enviar."])
        r = pr.create(self.fid, [self.b1, self.b2], self.people)            # nada dicho: ninguna se sabe
        self.assertIn("la Propuesta 1 y la Propuesta 2", r["warnings"][0])
        self.assertTrue(pr.recheck(r["id"])["warnings"])                    # y se vuelve a avisar al enviar

    def test_unconfirmed_choice_does_not_count(self):
        people = [dict(x, chooses=True) for x in self.people]
        p = self.make(people=people)
        self.pr.choose(p["id"], "ana", self.b1, transport="drive", verified=False)
        self.pr.choose(p["id"], "luis", self.b3)
        ch = self.pr.chosen(p["id"])
        self.assertEqual((ch["branch"], ch["disagree"]), (None, ""))       # sin «decides tú» todavía
        self.assertEqual((ch["waiting"], ch["unconfirmed"]), (["Ana"], ["Ana"]))
        self.pr.choose(p["id"], "ana", self.b3, transport="drive", verified=False)
        self.assertIsNone(self.pr.chosen(p["id"])["branch"])               # coinciden, pero sin confirmar
        self.pr.choose(p["id"], "ana", self.b1)                              # confirmada
        self.assertEqual(self.pr.chosen(p["id"])["disagree"],
                         "Ana eligió la Propuesta 1 y Luis la Propuesta 3: decides tú.")


class BranchPrivacyTest(Base):
    """Privacidad por rama (coordinador, 22/12): bloquea solo su rama y no se quita sola; lo que no tiene rama vale
    para todas; se comprueba otra vez al enviar; quedan al menos 2 ramas."""

    def setUp(self):
        super().setUp()
        self.cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        self.addCleanup(self.cat.close)
        self.pr = P.Proposals(self.cfg, self.hist, catalog=self.cat, render=fake_render)
        self.addCleanup(self.pr.close)
        self.ok = self.photo("bien.jpg", 1)
        self.bad = self.photo("marta.jpg", 2)
        self.marta = self.cat.create_entity("person", "Marta", data={"consent_publish": "no"})
        self.cat.relate(self.cat.by_path(self.bad)["ref"], "depicts", self.marta["ref"])
        self.drive = CommentDrive()

    def photo(self, name, x):
        path = os.path.join(self.tmp, name)
        fake_render({}, {}, {"x": x}, path)
        a = self.cat.add_asset(path)
        self.cat.update_asset(a["id"], meta={"people": 0})
        return path

    def test_blocks_only_that_branch_and_never_removes_it(self):
        src = {self.b1: [self.ok], self.b2: [self.ok], self.b3: [self.bad]}
        with self.assertRaises(P.PrivacyBlocked) as e:
            self.make(sources=src)
        self.assertEqual(list(e.exception.branches), [self.b3])
        self.assertIn("Para Luis García", str(e.exception))
        self.assertIn("marta.jpg", str(e.exception))
        self.assertEqual(self.pr.all(), [])                                  # no se quita sola: no se crea
        p = self.make(branch_ids=[self.b1, self.b2], sources=src)           # sin esa rama, sí
        self.assertEqual(len(p["items"]), 2)

    def test_unknown_branch_or_list_counts_for_all(self):
        with self.assertRaises(P.PrivacyBlocked) as e:                      # b2 sin fotos conocidas: todas
            self.make(branch_ids=[self.b1, self.b2], sources={self.b1: [self.bad]})
        self.assertEqual(set(e.exception.branches), {self.b1, self.b2})
        with self.assertRaises(P.PrivacyBlocked) as e:                      # lo común, en todas
            self.make(branch_ids=[self.b1, self.b2], sources={P.ALL: [self.bad], self.b2: [self.ok]})
        self.assertEqual(set(e.exception.branches), {self.b1, self.b2})
        with self.assertRaises(P.PrivacyBlocked):                           # una lista sin ramas
            self.make(branch_ids=[self.b1, self.b2], sources=[self.bad])

    def test_checked_again_when_sending(self):
        src = {self.b1: [self.ok], self.b2: [self.ok], self.b3: [self.photo("luego.jpg", 3)]}
        p = self.make(sources=src)
        later = self.cat.by_path(src[self.b3][0])
        self.cat.relate(later["ref"], "depicts", self.marta["ref"])        # el «no» llega antes de enviar
        with self.assertRaises(P.PrivacyBlocked) as e:
            PD.publish(self.drive, self.pr, p["id"], notify=False)
        self.assertFalse(e.exception.sent)
        self.assertEqual([f for f in self.drive.files.values() if not f.get("folder")], [])   # nada subido
        self.pr.remove_branch(p["id"], self.b3)
        PD.publish(self.drive, self.pr, p["id"], notify=False)
        self.assertEqual(len(self.drive.visible_to("ana@ejemplo.test")), 2)
        q = self.make(branch_ids=[self.b1, self.b2, self.b3],
                      sources={self.b1: [self.ok], self.b2: [self.ok], self.b3: [self.photo("despues.jpg", 4)]})
        drive2 = CommentDrive()
        PD.publish(drive2, self.pr, q["id"], notify=False)
        self.cat.relate(self.cat.by_path(os.path.join(self.tmp, "despues.jpg"))["ref"], "depicts",
                        self.marta["ref"])                                   # y si llega ya enviada
        with self.assertRaises(P.PrivacyBlocked) as e:
            PD.publish(drive2, self.pr, q["id"], notify=False)
        self.assertTrue(e.exception.sent)
        self.assertIn("quita el acceso", str(e.exception))
        self.assertEqual(len(drive2.visible_to("ana@ejemplo.test")), 3)    # avisa: no lo quita solo
        self.pr.remove_branch(q["id"], self.b3)
        st = PD.publish(drive2, self.pr, q["id"], notify=False)
        self.assertEqual(st["removed"], 2)                                  # la de Ana y la de Luis
        self.assertEqual(len(drive2.visible_to("ana@ejemplo.test")), 2)

    def test_at_least_two_branches(self):
        p = self.make(branch_ids=[self.b1, self.b2])
        with self.assertRaises(Exception) as e:
            self.pr.remove_branch(p["id"], self.b2)
        self.assertIn("al menos 2", str(e.exception))
        self.assertEqual(len(self.pr.get(p["id"])["items"]), 2)


class DriveTest(Base):
    def setUp(self):
        super().setUp()
        self.drive = CommentDrive()

    def names(self):
        return [f["name"] for f in self.drive.files.values()]

    def test_one_folder_per_person_and_public_names(self):
        p = self.make()
        st = PD.publish(self.drive, self.pr, p["id"], notify=False)
        self.assertEqual((st["uploaded"], st["shared"]), (6, 2))
        ana = self.drive.visible_to("ana@ejemplo.test")
        luis = self.drive.visible_to("luis@ejemplo.test")
        self.assertEqual(len(ana), 3)
        self.assertEqual(len(luis), 3)
        self.assertFalse(ana & luis)                                        # nadie ve lo de los demás
        joined = " ".join(self.names())
        for secret in ("tacaño", "Luis García", "Fría", "Cálida", "Cartel Ana Pérez"):
            self.assertNotIn(secret, joined)
        self.assertIn("Propuesta 1.jpg", self.names())
        self.assertEqual(self.drive.perms[self.drive.files[next(iter(ana))]["parent"]][0]["role"], "commenter")

    def test_resend_does_not_duplicate_and_cut_repeats(self):
        p = self.make()
        self.drive.fail_on = "after_upload"                                 # subido y sin apuntar
        with self.assertRaises(ConnectionError):
            PD.publish(self.drive, self.pr, p["id"], notify=False)
        PD.publish(self.drive, self.pr, p["id"], notify=False)
        PD.publish(self.drive, self.pr, p["id"], notify=False)
        files = [k for k, f in self.drive.files.items() if not f.get("folder") and not f.get("trashed")]
        self.assertEqual(len(files), 6)
        self.assertEqual(sum(len(v) for v in self.drive.perms.values()), 2)
        self.assertEqual(len([f for f in self.drive.files.values() if f.get("folder")]), 5)   # raíz, mía, retirado, 2

    def test_person_removed_loses_access(self):
        p = self.make()
        PD.publish(self.drive, self.pr, p["id"], notify=False)
        q = self.pr.get(p["id"])
        q["people"] = [x for x in q["people"] if x["id"] != "luis"]
        self.pr.save(q)
        st = PD.publish(self.drive, self.pr, p["id"], notify=False)
        self.assertEqual((st["unshared"], st["removed"]), (1, 3))
        self.assertEqual(self.drive.visible_to("luis@ejemplo.test"), set())
        self.assertEqual(len(self.drive.visible_to("ana@ejemplo.test")), 3)
        self.assertEqual(PD.unpublish(self.drive, self.pr, p["id"]), 1)
        self.assertEqual(self.drive.visible_to("ana@ejemplo.test"), set())

    def test_foreign_access_blocks(self):
        p = self.make()
        PD.publish(self.drive, self.pr, p["id"], notify=False)
        root = self.pr.get(p["id"])["drive"]["root"]
        self.drive.add_anyone(root)
        with self.assertRaises(DP.Blocked):
            PD.publish(self.drive, self.pr, p["id"], notify=False)

    def test_comments_are_proposals_until_confirmed(self):
        p = self.make()
        PD.publish(self.drive, self.pr, p["id"], notify=False)
        q = self.pr.get(p["id"])
        fa = q["drive"]["people"]["ana"]["files"][self.b2]["file_id"]
        fl = q["drive"]["people"]["luis"]["files"][self.b1]["file_id"]
        self.drive.say(fa, "Me quedo con esta, perfecta")
        self.drive.say(fl, "Me encanta esta")
        self.drive.say(fl, "nota mía", me=True)
        self.assertEqual(PD.collect(self.drive, self.pr, p["id"]), 2)
        self.assertEqual(PD.collect(self.drive, self.pr, p["id"]), 0)      # no se repite
        self.assertIsNone(self.pr.chosen(p["id"])["branch"])                # nada decide solo (D-20)
        box = self.pr.box
        items = {i["author"]: i for i in box.items(link_id=p["id"])}
        self.assertEqual(items["Ana"]["suggestion"], IB.SELECT)
        self.pr.confirm(p["id"], items["Luis"]["id"])                        # Luis opina: queda como nota
        self.assertIsNone(self.pr.chosen(p["id"])["branch"])
        self.pr.confirm(p["id"], items["Ana"]["id"])
        self.assertEqual(self.pr.chosen(p["id"])["branch"], self.b2)
        box.undo(items["Ana"]["id"])                                         # deshacer quita su elección
        self.assertIsNone(self.pr.chosen(p["id"])["branch"])


class ExpiryTest(Base):
    """30 días como las revisiones (D-124), en «Enlaces compartidos» como «Propuesta». Caducar o quitarlo a mano
    quita el permiso de cada persona (nunca el `unshare` del enlace); sin red, queda pendiente y se reintenta."""

    DAY = 86400.0

    def setUp(self):
        super().setUp()
        from collab.transport import drive as LD
        self.LD = LD
        self.drive = CommentDrive()                  # sin `unshare`: si se llamara al del enlace, fallaría
        self.p = self.make()
        st = PD.publish(self.drive, self.pr, self.p["id"], notify=False)
        self.lid = st["link"]
        fa = self.pr.get(self.p["id"])["drive"]["people"]["ana"]["files"][self.b1]["file_id"]
        self.drive.say(fa, "Me quedo con esta")
        PD.collect(self.drive, self.pr, self.p["id"])

    def link(self):
        ln = self.LD.Links.for_cfg(self.cfg)
        try:
            return ln.get(self.lid)
        finally:
            ln.close()

    def test_listed_as_proposal_for_30_days(self):
        import share_core as SC
        rec = self.link()
        self.assertEqual((rec["origin"], rec["kind"], rec["role"]), ("history", "proposal", "commenter"))
        self.assertAlmostEqual(rec["expires"] - rec["created"], 30 * self.DAY, delta=5)
        self.assertEqual(self.LD.status(rec, rec["created"] + 24 * self.DAY)["state"], "expiring")
        rows = SC.rows(self.cfg)
        self.assertEqual([(r["kind_name"], r["origin_name"]) for r in rows], [("Propuesta", "Propuestas")])

    def test_expiry_removes_each_person_and_keeps_the_proposal(self):
        rec = self.link()
        n = self.LD.enforce_expiry(self.cfg, self.drive, now=rec["created"] + 31 * self.DAY)
        self.assertEqual(n, 1)
        self.assertEqual(self.drive.visible_to("ana@ejemplo.test"), set())
        self.assertEqual(self.drive.visible_to("luis@ejemplo.test"), set())
        rec = self.link()
        self.assertEqual((self.LD.status(rec)["state"], rec["revoked_why"]), ("revoked", "caducado"))
        p = self.pr.get(self.p["id"])
        self.assertEqual(p["status"], "sent")                               # no se retira
        self.assertEqual(len(self.pr.box.items(states=(), link_id=self.p["id"])), 1)   # lo comentado sigue
        PD.publish(self.drive, self.pr, self.p["id"], notify=False)        # volver a enviarla: otra caducidad
        rec2 = self.link()
        self.assertIsNone(rec2["revoked_at"])
        self.assertGreater(rec2["expires"], rec["expires"])
        self.assertEqual(len(self.drive.visible_to("ana@ejemplo.test")), 3)

    def test_network_failure_stays_pending_and_retries(self):
        rec = self.link()
        self.drive.fail_on = "unshare"                                      # sin red a mitad
        self.assertEqual(self.LD.enforce_expiry(self.cfg, self.drive, now=rec["created"] + 31 * self.DAY), 0)
        rec = self.link()
        self.assertEqual(self.LD.status(rec)["state"], "pending")            # no se da por cerrada
        self.assertTrue(self.drive.visible_to("ana@ejemplo.test") or self.drive.visible_to("luis@ejemplo.test"))
        self.assertEqual(self.LD.enforce_expiry(self.cfg, self.drive, now=rec["created"] + 32 * self.DAY), 1)
        self.assertEqual(self.LD.status(self.link())["state"], "revoked")
        self.assertEqual(self.drive.visible_to("ana@ejemplo.test") | self.drive.visible_to("luis@ejemplo.test"),
                         set())

    def test_manual_revoke_and_its_failure(self):
        ln = self.LD.Links.for_cfg(self.cfg)
        self.addCleanup(ln.close)
        self.drive.fail_on = "unshare"
        with self.assertRaises(Exception):
            ln.revoke(self.lid, self.drive)
        self.assertEqual(self.LD.status(ln.get(self.lid))["state"], "pending")
        self.assertEqual(self.LD.enforce_expiry(self.cfg, self.drive, links=ln), 1)     # se reintenta solo
        self.assertEqual(self.LD.status(ln.get(self.lid))["state"], "revoked")
        self.assertEqual(ln.get(self.lid)["revoked_why"], "manual")
        PD.publish(self.drive, self.pr, self.p["id"], notify=False)
        self.assertEqual(ln.revoke(self.lid, self.drive), 2)
        self.assertEqual(self.drive.visible_to("ana@ejemplo.test"), set())


class RenderTest(unittest.TestCase):
    """Las imágenes de verdad de cada módulo (sin ventana)."""

    def test_graphics_vector_and_studio_key(self):
        import tests._qt_env  # noqa: F401,E402
        from PySide6.QtWidgets import QApplication
        import graphics_engine as G
        import vector_model as VM
        from collab import proposal_render as PR
        QApplication.instance() or QApplication([])
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t, True)
        g = PR.render({"module": "graphics"}, {}, G.new_design(300, 200), os.path.join(t, "g.jpg"))
        v = PR.render({"module": "vector"}, {}, VM.new_document(400, 400), os.path.join(t, "v.jpg"))
        import cv2
        self.assertEqual(cv2.imread(g).shape[:2], (1365, 2048))
        self.assertEqual(cv2.imread(v).shape[:2], (2048, 2048))
        self.assertEqual(PR.photo_of("studio:c:\\fotos\\a#b.arw#2"), "c:\\fotos\\a#b.arw")
        self.assertTrue(PR.supported("studio") and not PR.supported("fashion"))
        with self.assertRaises(P.CannotRender):
            PR.render({"module": "studio", "key": "studio:" + os.path.join(t, "no.arw") + "#0"}, {}, {}, "x.jpg")
        src = os.path.join(t, "foto.jpg")
        cv2.imwrite(src, cv2.GaussianBlur(np.random.default_rng(1).integers(0, 255, (300, 450, 3), np.uint8),
                                          (0, 0), 5))
        dark = PR.render({"module": "studio", "key": "studio:" + os.path.normcase(src) + "#0"}, {},
                         {"exposure": -1.0}, os.path.join(t, "s1.jpg"))
        light = PR.render({"module": "studio", "key": "studio:" + os.path.normcase(src) + "#0"}, {},
                          {"exposure": 1.0}, os.path.join(t, "s2.jpg"))
        self.assertLess(cv2.imread(dark).mean() + 20, cv2.imread(light).mean())      # cada rama, sus ajustes


if __name__ == "__main__":
    unittest.main()
