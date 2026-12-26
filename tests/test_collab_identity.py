"""D-447: en COLLABORATION firma la persona que ha entrado (account:<id>), no «Tú»; lo de antes se liga a su dueño
preguntando y sin reescribir la actividad; otra persona no aprueba en nombre de nadie; sin cuenta, como hoy."""
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collab import identity as ID  # noqa: E402
from collab import review as RV  # noqa: E402
from collab import seen as SEEN  # noqa: E402
from collab.model import CollabError  # noqa: E402


def _w(path, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def who(account_id):
    return (lambda: SimpleNamespace(account_id=account_id, display=account_id)) if account_id else (lambda: None)


class Identity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = os.path.join(self.tmp.name, "cfg")
        self.a = _w(os.path.join(self.tmp.name, "Entrega", "a.jpg"), b"a1")
        self.opened = []

    def tearDown(self):
        for r in self.opened:
            r.close()
        self.tmp.cleanup()

    def rv(self, account=None):
        r = RV.Reviews.for_cfg(self.cfg, person_fn=who(account))
        self.opened.append(r)
        return r

    def request(self, rv):
        r = rv.create("Boda · entrega", [{"path": self.a}], approvers=("Ana",), reviewers=("Luis",))
        rv.submit(r["id"])
        return r["id"], rv.items(r["id"])[0]["key"]

    def activity(self, rv):
        return [(a["action"], a["principal_id"]) for a in rv.st.activity()]

    # ---------------------------------------------------------------- sin cuenta, como hoy
    def test_without_account_it_is_you(self):
        rv = self.rv()
        rid, k = self.request(rv)
        rv.decide(rid, k, RV.OWNER, "approved")
        self.assertEqual(rv.state(rid), RV.APPROVED)
        self.assertIn(("review.decide", "Tú"), self.activity(rv))

    # ---------------------------------------------------------------- con cuenta, firma ella
    def test_signed_by_the_person(self):
        rv = self.rv("u1")                                         # nada de antes: queda ligada sola
        self.assertFalse(rv.who.needs_claim())
        rid, k = self.request(rv)
        c = rv.comment(rid, RV.OWNER, "Me gusta", key=k)
        self.assertEqual(c["author"], "account:u1")
        rv.decide(rid, k, RV.OWNER, "approved")                    # lo que la pantalla manda como «Tú»
        self.assertEqual(rv.state(rid), RV.APPROVED)
        acts = self.activity(rv)
        self.assertIn(("review.create", "account:u1"), acts)
        self.assertIn(("review.decide", "account:u1"), acts)
        self.assertNotIn("Tú", {p for _a, p in acts})
        self.assertEqual(rv.who.label("account:u1"), "Tú")

    def test_another_person_cannot_approve_for_the_owner(self):
        rv = self.rv("u1")
        rid, k = self.request(rv)
        rv.close()
        self.opened.remove(rv)
        other = self.rv("u2")                                      # otra persona en estos datos
        self.assertFalse(other.who.i_am_owner)
        with self.assertRaises(CollabError):
            other.decide(rid, k, RV.OWNER, "approved")             # «Tú» es ella, y no participa
        with self.assertRaises(CollabError):
            other.decide(rid, k, "account:u1", "approved")         # ni en nombre de la dueña
        self.assertNotEqual(other.state(rid), RV.APPROVED)

    # ---------------------------------------------------------------- lo de antes
    def test_earlier_work_is_claimed_by_asking(self):
        rv = self.rv()                                             # antes de tener cuenta
        rid, k = self.request(rv)
        rv.decide(rid, k, RV.OWNER, "changes")
        before = [dict(a) for a in rv.st.activity()]
        rv.close()
        self.opened.remove(rv)
        rv = self.rv("u1")
        self.assertTrue(rv.who.needs_claim())                      # se pregunta
        self.assertFalse(rv.who.is_owner("account:u1"))            # hasta contestar, no manda
        rv.who.claim()
        self.assertTrue(rv.who.is_owner("account:u1"))
        self.assertEqual([dict(a) for a in rv.st.activity()][:len(before)], before)   # la actividad, igual
        rv.decide(rid, k, RV.OWNER, "approved")                    # ahora firma ella y su decisión manda
        self.assertEqual(rv.state(rid), RV.APPROVED)
        self.assertEqual(rv.who.label("Tú"), "Tú")                 # lo de antes se le enseña como suyo

    def test_declined_claim_stays_and_is_not_asked_again(self):
        rv = self.rv()
        self.request(rv)
        rv.close()
        self.opened.remove(rv)
        rv = self.rv("u2")
        rv.who.decline()
        rv.close()
        self.opened.remove(rv)
        rv = self.rv("u2")
        self.assertFalse(rv.who.needs_claim())
        self.assertFalse(rv.who.i_am_owner)

    # ---------------------------------------------------------------- bandeja
    def test_inbox_is_theirs(self):
        rv = self.rv("u1")
        rid, k = self.request(rv)
        rv.comment(rid, RV.OWNER, "Lo mío", key=k)
        rv.comment(rid, "Luis", "Lo de Luis", key=k)
        s = SEEN.Seen(rv.st, person_fn=who("u1"))
        texts = [x["text"] for x in s.items() if x["kind"] == "comment"]
        self.assertIn("Lo de Luis", texts)
        self.assertNotIn("Lo mío", texts)                          # lo que escribo yo no me avisa

    def test_owner_ids(self):
        w = ID.Who(self.rv().st, who(None))
        self.assertEqual(w.me, ID.OWNER)
        self.assertEqual(w.by(""), ID.OWNER)


class HistorySigned(unittest.TestCase):
    def test_milestones_and_branches_are_signed(self):
        from history import store as HS
        with tempfile.TemporaryDirectory() as d:
            st = HS.HistoryStore(d)
            try:
                st.signer = lambda: "account:u1"
                fid = st.file_for(key="graphics:doc-1", module="graphics")
                st.record(fid, '{"x": 1}', "Mover")
                st.add_milestone(fid, "Para el cliente")
                ms = st._q("select by from milestone")
                self.assertEqual({m["by"] for m in ms}, {"account:u1"})
            finally:
                st.close()


if __name__ == "__main__":
    unittest.main()
