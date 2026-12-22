"""COLLABORATION C5 (D-14): los miembros y revisiones de ENTITY HUB viven en `collab`; lo de antes se migra una vez."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from entity_hub import hub as H  # noqa: E402
from library import catalog as C  # noqa: E402


class MigrateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        self.club = self.cat.create_entity("sports_club", "CD Prueba")
        self.files = []
        for n in ("a.png", "b.png"):
            p = os.path.join(self.tmp, n)
            with open(p, "wb") as f:
                f.write(n.encode())
            a = self.cat.add_asset(p)
            self.cat.relate(a["ref"], "belongs_to", self.club["ref"])
            self.files.append(self.cat.asset(a["id"]))
        self.hub = H.Hub(self.cat, self.cfg)

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_old_members_and_reviews_move_to_collab_once(self):
        ref = self.club["ref"]
        a, b = self.files
        old = {"ref": ref, "members": [{"id": "m1", "name": "Ana", "email": "ana@ejemplo.test", "role": "client",
                                        "areas": ["*"], "projects": [], "entities": [], "extra": [], "denied": []}],
               "reviews": [{"id": "v1", "kind": "decision", "decision": "approved", "asset": a["id"],
                            "mtime": a["mtime"], "member": "m1", "by": "Ana", "text": "", "at": 1.0},
                           {"id": "v2", "kind": "decision", "decision": "approved", "asset": b["id"],
                            "mtime": b["mtime"] - 50, "member": "m1", "by": "Ana", "text": "", "at": 2.0},
                           {"id": "v3", "kind": "comment", "asset": a["id"], "member": "m1", "by": "Ana",
                            "text": "Más rojo", "region": {"x": 0.1, "y": 0.2}, "at": 3.0}]}
        with open(self.hub._path(ref), "w", encoding="utf-8") as f:
            json.dump(old, f)
        cfg = self.hub.config(ref)
        (m,) = cfg["members"]
        self.assertEqual((m["name"], m["role"], m["areas"], m["email"]), ("Ana", "client", ["*"], "ana@ejemplo.test"))
        self.assertTrue(m["id"].startswith("pr"))                              # participante de COLLABORATION
        kinds = [(r["kind"], r["asset"], r["by"]) for r in cfg["reviews"]]
        self.assertEqual(kinds, [("decision", a["id"], "Ana"), ("decision", b["id"], "Ana"),
                                 ("comment", a["id"], "Ana")])
        self.assertEqual(cfg["reviews"][2]["region"], {"x": 0.1, "y": 0.2})
        self.assertEqual(self.hub.review_state(ref, a["id"]), "approved")      # mismo archivo: la vale
        self.assertEqual(self.hub.review_state(ref, b["id"]), "pending")       # cambió: versión desconocida
        self.assertTrue(cfg["reviews"][1]["version"].startswith("desconocida"))
        with open(self.hub._path(ref), encoding="utf-8") as f:
            saved = json.load(f)
        self.assertNotIn("members", saved)                                      # ya no viven en el JSON
        self.assertNotIn("reviews", saved)
        again = self.hub.config(ref)                                            # una sola vez
        self.assertEqual((len(again["members"]), len(again["reviews"])), (1, 3))

    def test_member_crud_goes_to_collab(self):
        ref = self.club["ref"]
        m = self.hub.add_member(ref, "Luis", "coach", areas=["photography"], email="luis@ejemplo.test")
        with self.assertRaises(H.HubError):                                     # ya está (por su correo)
            self.hub.add_member(ref, "Luis 2", "viewer", email="luis@ejemplo.test")
        self.hub.update_member(ref, m["id"], name="Luis G.", role="viewer", areas=["kits"], denied=["view"])
        got = self.hub.member(ref, m["id"])
        self.assertEqual((got["name"], got["role"], got["areas"], got["denied"]),
                         ("Luis G.", "viewer", ["kits"], ["view"]))
        from collab import spaces as SPC
        from collab.store import Store
        st = Store.for_cfg(self.cfg)
        try:
            sp = SPC.Spaces(st, self.cfg)
            sid = self.hub._space(sp, ref, create=False)
            self.assertEqual([p["principal"]["display"] for p in sp.participants(sid)], ["Luis G."])
        finally:
            st.close()
        self.hub.remove_member(ref, m["id"])
        self.assertEqual(self.hub.config(ref)["members"], [])

    def test_decision_follows_file_version(self):
        ref = self.club["ref"]
        a = self.files[0]
        self.hub.decide(ref, H.OWNER, a["id"], "approved")
        self.assertEqual(self.hub.review_state(ref, a["id"]), "approved")
        with open(a["path"], "ab") as f:
            f.write(b"v2")
        self.assertEqual(self.hub.review_state(ref, a["id"]), "pending")       # por la huella, no por la fecha
        self.assertEqual(len(self.hub.reviews(ref, a["id"])), 1)               # la de antes se conserva


if __name__ == "__main__":
    unittest.main()
