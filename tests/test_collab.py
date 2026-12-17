"""Pruebas del núcleo de COLLABORATION (collab/, fase C1). Sin red, sin Qt, archivos sintéticos."""
import copy
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collab import model as M  # noqa: E402
from collab import policy as P  # noqa: E402
from collab import roles as R  # noqa: E402
from collab.core import Collab  # noqa: E402
from collab.model import CollabError  # noqa: E402
from collab.store import Store  # noqa: E402
from library import catalog as C  # noqa: E402
from library import schema as S  # noqa: E402
from storage import registry as RG  # noqa: E402

CASES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "collab_policy_cases.json")


def _write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def _merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


class RolesTest(unittest.TestCase):
    def test_expand_and_subtract(self):
        self.assertEqual(R.expand(["approve"]), {"approve", "review", "comment", "view"})
        self.assertEqual(R.expand(["nada"]), set())
        self.assertEqual(R.subtract(R.expand(["approve", "download.preview"]), ["comment"]),
                         {"view", "download.preview"})
        self.assertEqual(R.expand(["manage"]), set(R.PERMISSIONS))

    def test_roles_use_known_permissions_and_entity_hub_agrees(self):
        for r in R.roles().values():
            self.assertTrue(set(r["permissions"]) <= set(R.PERMISSIONS), r["id"])
        from entity_hub import hub as H
        self.assertTrue(set(H.permissions()) <= set(R.PERMISSIONS))
        ours = R.roles()
        new = {"favorite", "task", "invite"}         # permisos nuevos de COLLABORATION que ENTITY HUB no tenía
        for rid, r in H.roles().items():           # mismos roles (fuente única en C5): solo pueden sumar lo nuevo
            self.assertEqual(set(ours[rid]["permissions"]) - new, set(r["permissions"]), rid)

    def test_user_roles_override(self):
        tmp = tempfile.mkdtemp()
        try:
            R.save_role(tmp, {"id": "client", "label": "Cliente sin aprobar", "permissions": ["view", "comment", "x"]})
            self.assertEqual(R.roles(tmp)["client"]["permissions"], ["view", "comment"])
            _write(os.path.join(tmp, R.USER_SUB, "roto.json"), b"{no")
            self.assertIn("viewer", R.roles(tmp))
            with self.assertRaises(CollabError):
                R.save_role(tmp, {"id": "owner", "permissions": []})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class PolicyCasesTest(unittest.TestCase):
    def test_cases(self):
        with open(CASES, encoding="utf-8") as f:
            data = json.load(f)
        for case in data["cases"]:
            ctx = _merge(data["base"], case["patch"])
            json.dumps(ctx)                          # serializable: lo mismo podrá ejecutarlo la función de Cloud
            d = P.decide(ctx, case["action"])
            self.assertEqual(d.code, case["expect"], f"{case['name']}: {d.reason}")
            self.assertEqual(d.ok, case["expect"] in ("ok", "owner"), case["name"])
            if not d.ok:
                self.assertTrue(d.reason, case["name"])


class StoreTest(unittest.TestCase):
    def test_activity_is_append_only(self):
        st = Store(":memory:")
        with st.tx() as db:
            st.log(db, "space.create", "sp1", "owner")
        with self.assertRaises(sqlite3.DatabaseError):
            with st.tx() as db:
                db.execute("update activity set action = 'x'")
        with self.assertRaises(sqlite3.DatabaseError):
            with st.tx() as db:
                db.execute("delete from activity")
        self.assertEqual([a["action"] for a in st.activity()], ["space.create"])


class CollabTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.cat = C.Catalog(C.default_path(self.cfg), S.Schema(self.cfg))
        self.reg = RG.Registry(RG.default_path(self.cfg))
        self.col = Collab(Store.for_cfg(self.cfg), self.cat, self.reg, self.cfg)
        self.sess = os.path.join(self.tmp, "sesion")
        self.a = self.add("a.jpg", b"A1")
        self.b = self.add("b.jpg", b"B1")
        self.priv = self.add("privada/c.jpg", b"C1", perms={"share": False})
        self.kid = self.add("d.jpg", b"D1")
        _write(os.path.join(self.sess, ".phootflow", "analisis.json"), b"{}")        # nunca se comparte
        _write(os.path.join(self.sess, "suelta.jpg"), b"E1")                         # no está en LIBRARY
        menor = self.cat.create_entity("athlete", "Menor")
        self.cat.relate(self.kid["ref"], "depicts", menor["ref"])
        self.menor = menor
        self.space = self.col.spaces.create("session", "Boda sintética")

    def tearDown(self):
        self.col.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add(self, rel, data, perms=None):
        return self.cat.add_asset(_write(os.path.join(self.sess, rel), data), perms=perms)

    def guest(self, role="client", email="ana@example.test", **kw):
        sp = self.space["id"]
        part = self.col.spaces.add(sp, "Ana", role, email=email, **kw)
        _inv, token = self.col.spaces.invite(sp, part["principal_id"])
        self.col.spaces.accept(token)
        return part["principal_id"]

    def folder_share(self, **kw):
        sh = self.col.shares.create(self.space["id"], "selection", "folder", {"path": self.sess}, **kw)
        self.col.shares.publish(sh["id"])
        return sh["id"]

    def key(self, asset):
        sid = getattr(self, "_sid", None)
        rows = [it for it in self.col.shares.items(sid) if it["asset_id"] == asset["id"]] if sid else []
        return rows[0]["key"] if rows else M.ref_key({"asset_id": asset["id"]})

    # ---- espacios y personas
    def test_membership_grants_nothing(self):
        sid = self.folder_share()
        part = self.col.spaces.add(self.space["id"], "Ana", "client", email="ana@example.test")
        pid = part["principal_id"]
        k = self.col.shares.items(sid)[0]["key"]
        self.assertEqual(self.col.shares.can(pid, "view", sid, k).code, "not_accepted")
        _inv, token = self.col.spaces.invite(self.space["id"], pid)
        self.col.spaces.accept(token)
        self.assertEqual(self.col.shares.can(pid, "view", sid, k).code, "no_grant")
        self.assertTrue(self.col.spaces.principal(pid)["verified"])            # aceptó por correo

    def test_invitation_token_only_returned_once_and_expires(self):
        part = self.col.spaces.add(self.space["id"], "Luis", "viewer", email="luis@example.test")
        inv, token = self.col.spaces.invite(self.space["id"], part["principal_id"], expires=time.time() - 1)
        self.assertNotIn(token, json.dumps(inv))
        with self.assertRaises(CollabError):
            self.col.spaces.accept(token)
        with self.assertRaises(CollabError):
            self.col.spaces.accept("inventado")
        with self.assertRaises(CollabError):
            self.col.spaces.add(self.space["id"], "Sin rol", "owner")

    def test_code_invitation_does_not_verify(self):
        part = self.col.spaces.add(self.space["id"], "Por código", "client")
        _inv, token = self.col.spaces.invite(self.space["id"], part["principal_id"], channel="code")
        self.col.spaces.accept(token)
        self.assertFalse(self.col.spaces.principal(part["principal_id"])["verified"])

    # ---- resolver y fijar la lista
    def test_folder_share_is_an_explicit_list(self):
        sh = self.col.shares.create(self.space["id"], "selection", "folder", {"path": self.sess})
        plan = self.col.shares.plan(sh["id"])
        self.assertEqual({x["asset_id"] for x in plan["items"]}, {self.a["id"], self.b["id"]})
        reasons = {x["asset_id"]: x["reason"] for x in plan["excluded"]}
        self.assertIn("no compartible", reasons[self.priv["id"]])
        self.assertIn("Privacidad", reasons[self.kid["id"]])
        self.assertIn(C.asset_id(os.path.join(self.sess, "suelta.jpg")), reasons)
        self.assertFalse(any("analisis" in x["name"] for x in plan["excluded"] + plan["items"]))
        self.assertEqual(self.col.shares.items(sh["id"]), [])                    # plan no toca nada
        st = self.col.shares.publish(sh["id"])
        self.assertEqual(st["added"], 2)
        items = self.col.shares.items(sh["id"])
        self.assertTrue(all(it["version_id"] and it["ref"]["file_ref"] for it in items))
        self.assertNotIn(self.sess, json.dumps([it["ref"] for it in items]))     # sin rutas en lo compartido

    def test_grant_never_reaches_beyond_the_list(self):
        sid = self.folder_share()
        self._sid = sid
        pid = self.guest()
        self.col.shares.set_grant(sid, pid, ["view", "select", "comment"])
        self.assertTrue(self.col.shares.can(pid, "view", sid, self.key(self.a)))
        for x in (self.priv, self.kid):
            self.assertEqual(self.col.shares.can(pid, "view", sid, M.ref_key({"asset_id": x["id"]})).code,
                             "not_in_share")
        # lo que entra en la carpeta después no se ve si el Share no «sigue»
        late = self.add("nueva.jpg", b"N1")
        self.col.shares.publish(sid)
        self.assertNotIn(late["id"], {it["asset_id"] for it in self.col.shares.items(sid)})
        self.assertEqual(len(self.col.shares.visible(pid, sid)), 2)

    def test_follow_adds_and_removes(self):
        sid = self.folder_share(follow=True)
        late = self.add("nueva.jpg", b"N1")
        os.remove(self.b["path"])
        st = self.col.shares.publish(sid)
        ids = {it["asset_id"] for it in self.col.shares.items(sid)}
        self.assertIn(late["id"], ids)
        self.assertEqual(st["added"], 1)

    def test_version_is_pinned(self):
        sid = self.folder_share()
        self._sid = sid
        pid = self.guest()
        self.col.shares.set_grant(sid, pid, ["view", "approve"])
        k = self.key(self.a)
        v1 = self.col.shares.items(sid)[0]["version_id"]
        time.sleep(0.02)
        _write(self.a["path"], b"A2 retocada")
        self.assertTrue(self.col.refs.changed(self.col.shares.items(sid)[0]["ref"]))
        st = self.col.shares.publish(sid)
        self.assertEqual(st["updated"], 1)
        v2 = [it for it in self.col.shares.items(sid) if it["key"] == k][0]["version_id"]
        self.assertNotEqual(v1, v2)
        self.assertEqual(self.col.shares.can(pid, "approve", sid, k, version_id=v1).code, "other_version")
        self.assertTrue(self.col.shares.can(pid, "approve", sid, k, version_id=v2))
        self.assertEqual(len(self.reg.versions(k)), 2)                           # las dos versiones siguen

    def test_moving_the_file_keeps_the_reference(self):
        sid = self.folder_share()
        it = [x for x in self.col.shares.items(sid) if x["asset_id"] == self.a["id"]][0]
        new = os.path.join(self.tmp, "movida", "a.jpg")
        os.makedirs(os.path.dirname(new))
        shutil.move(self.a["path"], new)
        self.assertIsNone(self.col.refs.path(it["ref"]))
        self.assertEqual(self.reg.register(new)["id"], it["ref"]["file_ref"])    # reconocida como movida
        self.assertEqual(os.path.normcase(self.col.refs.path(it["ref"])), os.path.normcase(new))

    def test_privacy_and_explicit_assets(self):
        sh = self.col.shares.create(self.space["id"], "review", "asset",
                                    {"assets": [self.a["id"], self.priv["id"], self.kid["id"]]})
        self.col.shares.publish(sh["id"])
        ids = {it["asset_id"] for it in self.col.shares.items(sh["id"])}
        self.assertEqual(ids, {self.a["id"], self.priv["id"]})                   # elegida a mano: entra
        self.assertEqual(self.col.shares.add_items(sh["id"], [self.kid["id"]]), 0)

    def test_entity_share(self):
        club = self.cat.create_entity("sports_club", "Club")
        self.cat.relate(self.a["ref"], "belongs_to", club["ref"])
        self.cat.relate(self.kid["ref"], "belongs_to", club["ref"])
        sh = self.col.shares.create(self.space["id"], "portal", "entity", {"entity": club["ref"]})
        self.col.shares.publish(sh["id"])
        self.assertEqual({it["asset_id"] for it in self.col.shares.items(sh["id"])}, {self.a["id"]})
        with self.assertRaises(CollabError):
            self.col.shares.create(self.space["id"], "portal", "workspace", {})

    def test_person_sees_themself_despite_privacy(self):
        sh = self.col.shares.create(self.space["id"], "view", "asset", {"assets": [self.a["id"]]})
        self.col.shares.publish(sh["id"])
        # el menor sale en una foto que el dueño añade luego; la privacidad la bloquea… salvo para él
        self.cat.relate(self.b["ref"], "depicts", self.menor["ref"])
        pid = self.guest(represents=[self.menor["ref"]])
        other = self.guest(email="otro@example.test")
        self.col.shares.set_grant(sh["id"], "*", ["view"])
        with self.col.store.tx() as db:            # simula que entró antes de bloquearse
            ref = self.col.refs.for_asset(self.b["id"])
            self.col.store.insert(db, "share_item", {"share_id": sh["id"], "key": M.ref_key(ref), "ref": ref,
                                                     "asset_id": self.b["id"], "version_id": ref["version_id"],
                                                     "added_at": time.time()})
        k = M.ref_key(ref)
        self.assertTrue(self.col.shares.can(pid, "view", sh["id"], k))
        self.assertEqual(self.col.shares.can(other, "view", sh["id"], k).code, "privacy")

    def test_link_grant_is_limited(self):
        sid = self.folder_share()
        with self.assertRaises(CollabError):
            self.col.shares.set_grant(sid, "*", ["view", "approve"])
        with self.assertRaises(CollabError):
            self.col.shares.set_grant(sid, "*", ["download.final"])
        self.col.shares.set_grant(sid, "*", ["view", "comment"])

    def test_revoking(self):
        sid = self.folder_share()
        self._sid = sid
        pid = self.guest()
        self.col.shares.set_grant(sid, pid, ["view"])
        k = self.key(self.a)
        self.assertTrue(self.col.shares.can(pid, "view", sid, k))
        self.col.spaces.revoke(self.space["id"], pid)
        self.assertEqual(self.col.shares.can(pid, "view", sid, k).code, "not_participant")
        pid2 = self.guest(email="b@example.test")
        self.col.shares.set_grant(sid, pid2, ["view"])
        self.col.shares.revoke(sid)
        self.assertEqual(self.col.shares.can(pid2, "view", sid, k).code, "share_revoked")
        self.assertEqual(self.col.shares.status_many([self.a["id"]]), {})

    def test_status_for_library_and_activity(self):
        sid = self.folder_share()
        st = self.col.shares.status_many([self.a["id"], self.priv["id"]])
        self.assertEqual(list(st), [self.a["id"]])
        self.assertEqual(st[self.a["id"]][0]["share_id"], sid)
        acts = [a["action"] for a in self.col.activity(self.space["id"])]
        self.assertEqual(acts[:3], ["space.create", "share.create", "share.publish"])

    def test_downloads_follow_the_purpose(self):
        sh = self.col.shares.create(self.space["id"], "selection", "asset", {"assets": [self.a["id"]]})
        self.assertFalse(any(sh["download"].values()))
        d = self.col.shares.create(self.space["id"], "delivery", "asset", {"assets": [self.a["id"]]})
        self.assertTrue(d["download"]["final"])
        self.assertFalse(d["download"]["original"])
        u = self.col.shares.update(d["id"], download={"original": True})
        self.assertTrue(u["download"]["original"] and u["download"]["final"])


if __name__ == "__main__":
    unittest.main()
