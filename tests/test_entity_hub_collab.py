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


class PermDrive:
    """Drive simulado con permisos por persona y heredados, como lo documenta Google: lo de una carpeta lo heredan
    sus archivos; mover un archivo vuelve a calcular lo heredado; la papelera **no** quita el acceso. Nada se envía."""

    def __init__(self):
        self.files, self.n, self.log = {"root": {"name": "Mi unidad", "parent": None, "folder": True}}, 0, []
        self.perms: dict[str, list[dict]] = {}
        self.fail_on: str | None = None          # nombre de método que falla una vez (corte de Internet)
        self.gone: set[str] = set()              # borrado a mano en Drive: 404
        self.broken: set[str] = set()            # falla siempre (otro error)

    def _check(self, file_id):
        import drive as DR
        if file_id in self.gone:
            raise DR.DriveError("Drive respondió 404: not found", 404)
        if file_id in self.broken:
            raise DR.DriveError("Drive respondió 500: error", 500)

    def _id(self):
        self.n += 1
        return f"id{self.n:04d}"

    def _maybe_fail(self, name):
        self.log.append(name)
        if self.fail_on == name:
            self.fail_on = None
            raise ConnectionError("Sin conexión")

    def ensure_folder(self, name, parent):
        for k, f in self.files.items():
            if f["name"] == name and f.get("parent") == parent and f.get("folder") and not f.get("trashed"):
                return k
        k = self._id()
        self.files[k] = {"name": name, "parent": parent, "folder": True}
        return k

    def upload_tagged(self, path, parent, props, name=None):
        self._maybe_fail("upload")
        k = self._id()
        with open(path, "rb") as f:
            self.files[k] = {"name": name or os.path.basename(path), "parent": parent, "data": f.read(),
                             "props": dict(props)}
        self._maybe_fail("after_upload")
        return k

    def find_tagged(self, parent, key, value):
        return [k for k, f in self.files.items() if f.get("parent") == parent and not f.get("trashed")
                and (f.get("props") or {}).get(key) == value]

    def update_content(self, file_id, path):
        self._check(file_id)
        with open(path, "rb") as f:
            self.files[file_id]["data"] = f.read()
        return file_id

    def share_with(self, file_id, email, role="reader", notify=True, message=""):
        self._maybe_fail("share")
        pid = self._id()
        self.perms.setdefault(file_id, []).append({"id": pid, "type": "user", "role": role, "email": email.lower()})
        self.log.append(("share", file_id, email))
        return pid

    def add_anyone(self, file_id, role="reader"):
        self.perms.setdefault(file_id, []).append({"id": self._id(), "type": "anyone", "role": role, "email": ""})

    def unshare_user(self, file_id, permission_id):
        self._maybe_fail("unshare")
        self._check(file_id)
        self.perms[file_id] = [p for p in self.perms.get(file_id, []) if p["id"] != permission_id]
        self.log.append(("unshare", file_id, permission_id))

    def permissions(self, file_id):
        self._check(file_id)
        out = [{"id": "own", "type": "user", "role": "owner", "email": "yo@ejemplo.test", "inherited": False}]
        k, first = file_id, True
        while k:
            out += [dict(p, inherited=not first) for p in self.perms.get(k, [])]
            k, first = self.files[k].get("parent"), False
        return out

    def move(self, file_id, new_parent=None, old_parent=None, new_name=None):
        self._maybe_fail("move")
        self._check(file_id)
        if new_parent and old_parent and new_parent != old_parent:
            self.files[file_id]["parent"] = new_parent
        return {}

    def trash(self, file_id):
        self._check(file_id)
        self.files[file_id]["trashed"] = True      # como Drive: quien tenía acceso lo sigue teniendo

    def can_view(self, file_id, email):
        return any(p["type"] == "anyone" or p.get("email") == email for p in self.permissions(file_id)
                   if p["role"] != "owner")

    def visible_to(self, email):
        return {k for k, f in self.files.items() if not f.get("folder") and self.can_view(k, email)}


class PortalBase(unittest.TestCase):
    """C5: el portal en Drive. Grupos por alcance exacto, acceso por correo, fotos sin confirmar quién sale fuera en
    entidades con menores, permisos reales comprobados y retirar antes de subir."""

    def setUp(self):
        from PIL import Image
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
        self.club = self.cat.create_entity("sports_club", "CD Portal")
        self.teams = {}
        for t in ("Alevín A", "Infantil B"):
            e = self.cat.create_entity("team", t)
            self.cat.relate(self.club["ref"], "has", e["ref"])
            self.teams[t] = e["ref"]
        self.kid = self.cat.create_entity("person", "Niño", data={"minor": True, "consent_publish": "si"})
        self.ids = {}
        for n, c, team in (("a.jpg", (200, 40, 40), "Alevín A"), ("b.jpg", (40, 40, 200), "Infantil B"),
                           ("c.pdf", None, "Alevín A")):
            p = os.path.join(self.tmp, n)
            if c:
                Image.new("RGB", (900, 600), c).save(p, "JPEG")
            else:
                with open(p, "wb") as f:
                    f.write(b"%PDF-1.4")
            a = self.cat.add_asset(p)
            self.cat.relate(a["ref"], "belongs_to", self.teams[team])
            if c:                                   # una persona detectada y confirmada: se sabe quién sale
                self.cat.update_asset(a["id"], meta={"people": 1})
                self.cat.relate(a["ref"], "depicts", self.kid["ref"])
            self.ids[n] = a["id"]
        self.hub = H.Hub(self.cat, self.cfg)
        self.drive = PermDrive()
        self.ref = self.club["ref"]
        self.hub.set_portal(self.ref, include=list(self.ids.values()), title="Universo CD")

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def coach(self, name, team, email):
        return self.hub.add_member(self.ref, name, "coach", entities=[self.teams[team]], email=email)

    def publish(self, **kw):
        from collab.transport import portal as PT
        return PT.publish(self.drive, self.hub, self.ref, notify=False, **kw)

    def files_of(self, email):
        return {self.drive.files[k]["props"]["pf_asset"] for k in self.drive.visible_to(email)
                if not self.drive.files[k].get("trashed") or True}



class PortalDriveTest(PortalBase):
    def test_exact_scope_not_union_and_by_email(self):
        from collab.transport import portal as PT
        self.coach("Luis", "Alevín A", "luis@ejemplo.test")
        self.coach("Marta", "Infantil B", "marta@ejemplo.test")
        self.coach("Pepe", "Alevín A", "pepe@ejemplo.test")              # mismo alcance que Luis: comparten
        self.hub.add_member(self.ref, "Familia", "athlete", entities=[self.teams["Alevín A"]],
                            email="familia@ejemplo.test")
        self.hub.add_member(self.ref, "Abuela", "athlete", entities=[self.teams["Alevín A"]],
                            email="abuela@ejemplo.test")              # mismo alcance, pero cada una en su carpeta
        self.hub.add_member(self.ref, "Sin correo", "athlete", entities=[self.teams["Alevín A"]])
        pv = PT.preview(self.hub, self.ref)
        self.assertEqual(sorted(g["name"] for g in pv["groups"]),
                         ["Abuela (Deportista)", "Entrenador/a · Alevín A", "Entrenador/a · Infantil B",
                          "Familia (Deportista)"])
        self.assertEqual([x["name"] for x in pv["left_out"]], ["Sin correo"])
        st = self.publish()
        a, b = self.ids["a.jpg"], self.ids["b.jpg"]
        self.assertEqual(self.files_of("luis@ejemplo.test"), {a})
        self.assertEqual(self.files_of("pepe@ejemplo.test"), {a})
        self.assertEqual(self.files_of("marta@ejemplo.test"), {b})          # no ve lo del Alevín A
        self.assertEqual(self.files_of("familia@ejemplo.test"), {a})
        self.assertFalse(any(p["type"] == "anyone" for ps in self.drive.perms.values() for p in ps))
        shared = [x for x in self.drive.log if isinstance(x, tuple) and x[0] == "share"]
        folders = {f: {e for (_, f2, e) in shared if f2 == f} for (_, f, _) in shared}
        self.assertIn({"luis@ejemplo.test", "pepe@ejemplo.test"}, folders.values())
        self.assertIn({"familia@ejemplo.test"}, folders.values())
        self.assertEqual((st["skipped"], st["shared"]), (3, 5))               # el PDF no (en 3 carpetas); sin correo no entra
        self.assertTrue(any("Sin correo" in n for n in st["notes"]))

    def test_unconfirmed_people_are_out_with_minors_and_tied_to_version(self):
        a = self.ids["a.jpg"]
        self.cat.update_asset(a, meta={"people": 3})                       # 3 se ven, 1 confirmado
        plan = self.hub.portal_plan(self.ref)
        self.assertEqual(plan["minors"], "yes")
        self.assertNotIn(a, {i["asset"] for i in plan["items"]})
        self.assertEqual([x["asset"] for x in plan["unconfirmed_out"]], [a])
        self.cat.update_asset(self.ids["b.jpg"], meta={"people": None})    # no se sabe cuántos: también fuera
        self.assertNotIn(self.ids["b.jpg"], {i["asset"] for i in self.hub.portal_plan(self.ref)["items"]})
        self.hub.allow_unconfirmed(self.ref, a)                            # a mano, una a una
        self.assertIn(a, {i["asset"] for i in self.hub.portal_plan(self.ref)["items"]})
        from PIL import Image
        Image.new("RGB", (900, 600), (10, 200, 10)).save(self.cat.asset(a)["path"], "JPEG")   # la foto cambia
        self.assertNotIn(a, {i["asset"] for i in self.hub.portal_plan(self.ref)["items"]})  # se vuelve a preguntar

    def test_unknown_age_counts_as_minors_and_known_adults_publish_counted(self):
        co = self.cat.create_entity("company", "Estudio")
        ana = self.cat.create_entity("person", "Ana", data={"consent_publish": "si"})       # sin edad
        self.cat.relate(co["ref"], "has", ana["ref"])
        p = os.path.join(self.tmp, "d.jpg")
        from PIL import Image
        Image.new("RGB", (600, 400), (90, 90, 90)).save(p, "JPEG")
        d = self.cat.add_asset(p)
        self.cat.relate(d["ref"], "belongs_to", co["ref"])
        self.cat.update_asset(d["id"], meta={"people": 2})
        self.hub.set_portal(co["ref"], include=[d["id"]])
        self.assertEqual(self.hub.minors_state(co["ref"])[0], "unknown")
        self.assertEqual(self.hub.portal_plan(co["ref"])["items"], [])
        self.cat.update_entity(ana["ref"], data={"consent_publish": "si", "minor": False})  # edad clara…
        self.assertEqual(self.hub.minors_state(co["ref"])[0], "unknown")    # …pero falta que lo confirme él
        self.hub.declare_no_minors(co["ref"])
        plan = self.hub.portal_plan(co["ref"])
        self.assertEqual((plan["minors"], [i["asset"] for i in plan["items"]]), ("no", [d["id"]]))
        self.assertTrue(any("sin confirmar quién sale" in n for n in plan["notes"]))

    def test_inherited_or_foreign_permissions_block_before_uploading(self):
        from collab.transport import portal as PT
        self.coach("Luis", "Alevín A", "luis@ejemplo.test")
        self.drive.add_anyone("root")                                      # «Mi unidad» compartida con cualquiera
        with self.assertRaises(PT.PortalBlocked) as e:
            self.publish()
        self.assertIn("anyone", str(e.exception))
        self.assertFalse([k for k, f in self.drive.files.items() if not f.get("folder")])   # nada subido
        self.drive.perms["root"] = []
        st = self.publish()
        folder = next(g["folder"] for g in self.hub.config(self.ref)["portal"]["drive"]["groups"].values())
        self.drive.share_with(folder, "intruso@ejemplo.test")              # alguien de fuera en la carpeta
        self.hub.add_member(self.ref, "Marta", "coach", entities=[self.teams["Infantil B"]],
                            email="marta@ejemplo.test")
        with self.assertRaises(PT.PortalBlocked) as e:
            self.publish()
        self.assertIn("intruso@ejemplo.test", str(e.exception))
        self.assertEqual(st["shared"], 1)

    def test_removed_file_loses_access_before_trash(self):
        from collab.transport import portal as PT
        self.coach("Luis", "Alevín A", "luis@ejemplo.test")
        self.publish()
        a = self.ids["a.jpg"]
        fid = self.hub.config(self.ref)["portal"]["drive"]["groups"]
        fid = next(g["files"][a]["file_id"] for g in fid.values())
        self.hub.set_portal(self.ref, exclude=[a])
        st = self.publish()
        self.assertEqual(st["removed"], 1)
        self.assertTrue(self.drive.files[fid].get("trashed"))
        self.assertFalse(self.drive.can_view(fid, "luis@ejemplo.test"))   # en la papelera y sin acceso
        self.assertLess(self.drive.log.index("move"), len(self.drive.log))
        # un archivo con un permiso directo (no heredado) no se manda a la papelera: se dice
        self.hub.set_portal(self.ref, exclude=[])
        self.publish()
        fid2 = next(g["files"][a]["file_id"] for g in self.hub.config(self.ref)["portal"]["drive"]["groups"].values())
        self.drive.share_with(fid2, "otro@ejemplo.test")
        self.hub.set_portal(self.ref, exclude=[a])
        with self.assertRaises(PT.PortalBlocked):
            self.publish()
        self.assertFalse(self.drive.files[fid2].get("trashed"))

    def test_scope_change_moves_folder_and_removes_old_first(self):
        m = self.coach("Luis", "Alevín A", "luis@ejemplo.test")
        self.publish()
        self.hub.update_member(self.ref, m["id"], entities=[self.teams["Infantil B"]])
        self.drive.log.clear()
        self.publish()
        ev = [x[0] for x in self.drive.log if isinstance(x, tuple)]
        self.assertEqual(ev, ["unshare", "share"])                         # la de antes, antes
        self.assertEqual(self.files_of("luis@ejemplo.test"), {self.ids["b.jpg"]})

    def test_cuts_midway_leave_nothing_visible_and_no_duplicates(self):
        self.coach("Luis", "Alevín A", "luis@ejemplo.test")
        self.drive.fail_on = "after_upload"                                # subido pero no apuntado
        with self.assertRaises(ConnectionError):
            self.publish()
        self.assertEqual(self.files_of("luis@ejemplo.test"), set())       # aún no compartido
        self.publish()
        uploaded = [k for k, f in self.drive.files.items() if not f.get("folder")]
        self.assertEqual(len(uploaded), 1)                                # sin duplicados
        a = self.ids["a.jpg"]
        self.hub.set_portal(self.ref, exclude=[a])
        self.drive.fail_on = "move"                                       # corte al retirar
        from collab.transport import portal as PT
        with self.assertRaises(PT.PortalBlocked):
            self.publish()
        self.publish()
        self.assertEqual(self.files_of("luis@ejemplo.test"), set())
        groups = self.hub.config(self.ref)["portal"]["drive"]["groups"]
        self.assertEqual([g["files"] for g in groups.values()], [{}])

    def test_unpublish_removes_every_person(self):
        from collab.transport import drive as LD
        from collab.transport import portal as PT
        self.coach("Luis", "Alevín A", "luis@ejemplo.test")
        self.coach("Marta", "Infantil B", "marta@ejemplo.test")
        self.publish()
        ln = LD.Links.for_cfg(self.cfg)
        try:
            recs = [r for r in ln.all() if r["origin"] == "entity_hub"]
            self.assertEqual((len(recs), {r["expires"] for r in recs}), (2, {None}))   # PORTAL_DAYS sin decidir
        finally:
            ln.close()
        self.assertEqual(PT.unpublish(self.drive, self.hub, self.ref), 2)
        self.assertEqual((self.files_of("luis@ejemplo.test"), self.files_of("marta@ejemplo.test")), (set(), set()))


class PortalReviewFixesTest(PortalBase):
    """Lo que encontró el coordinador en 5caa6f4."""

    def test_delivered_copy_inherits_privacy_and_people(self):
        from PIL import Image
        no = self.cat.create_entity("person", "Sin permiso", data={"minor": False})   # sin consentimiento
        orig = self.cat.asset(self.ids["a.jpg"])
        self.cat.relate(orig["ref"], "depicts", no["ref"])
        p = os.path.join(self.tmp, "Entrega", "a.jpg")
        os.makedirs(os.path.dirname(p))
        Image.new("RGB", (900, 600), (200, 40, 40)).save(p, "JPEG")
        ent = self.cat.add_asset(p)
        self.cat.relate(ent["ref"], "derived_from", orig["ref"])
        self.cat.relate(ent["ref"], "belongs_to", self.teams["Alevín A"])
        self.assertTrue(self.cat.privacy(orig["id"])["blocked"])
        self.assertTrue(self.cat.privacy(ent["id"])["blocked"])            # la Entrega hereda el «no»
        comp = self.cat.add_asset(self.f("cartel.jpg"))                     # una composición con la foto
        self.cat.relate(orig["ref"], "used_in", comp["ref"])
        self.assertTrue(self.cat.privacy(comp["id"])["blocked"])
        self.cat.update_asset(orig["id"], meta={"people": 3})
        self.assertTrue(self.hub.unconfirmed_people(self.cat.asset(ent["id"])))   # el recuento, del original

    def f(self, name, color=(90, 90, 90)):
        from PIL import Image
        p = os.path.join(self.tmp, name)
        Image.new("RGB", (600, 400), color).save(p, "JPEG")
        return p

    def test_no_people_is_unknown_until_declared(self):
        cli = self.cat.create_entity("company", "Familia Prueba")
        d = self.cat.add_asset(self.f("fam.jpg"))
        self.cat.relate(d["ref"], "belongs_to", cli["ref"])
        self.hub.set_portal(cli["ref"], include=[d["id"]])
        self.assertEqual(self.hub.minors_state(cli["ref"])[0], "unknown")
        self.assertEqual(self.hub.portal_plan(cli["ref"])["items"], [])
        self.hub.declare_no_minors(cli["ref"])
        self.assertEqual([i["asset"] for i in self.hub.portal_plan(cli["ref"])["items"]], [d["id"]])
        self.assertIn("portal.no_minors", [x["action"] for x in self.hub.config(cli["ref"])["log"]])
        kid = self.cat.create_entity("person", "Peque", data={"minor": True})
        self.cat.relate(cli["ref"], "has", kid["ref"])
        self.assertEqual(self.hub.minors_state(cli["ref"])[0], "yes")      # un menor gana a lo declarado

    def test_poster_jpg_counts_as_image(self):
        d = self.cat.add_asset(self.f("cartel_equipo.jpg"))
        self.cat.update_asset(d["id"], meta={})
        a = self.cat.asset(d["id"])
        a = dict(a, type="design.poster")
        self.assertTrue(self.hub.unconfirmed_people(a))

    def test_crests_and_logos_only_when_trusted(self):
        """Un escudo o logo no espera a confirmar quién sale solo si su subtipo lo puso una persona o viene de la marca
        o del club, y no sale de una foto."""
        png = self.f("escudo.png")
        guessed = self.cat.add_asset(png)                                   # tipo por la extensión: imagen
        self.cat.set_type(guessed["id"], "vector.crest", source="rule")     # deducido, no fijado
        self.assertTrue(self.hub.unconfirmed_people(self.cat.asset(guessed["id"])))
        self.cat.set_type(guessed["id"], "vector.crest")                    # a mano: fijado
        self.assertFalse(self.hub.unconfirmed_people(self.cat.asset(guessed["id"])))
        brand = self.cat.add_asset(self.f("logo.png"), type="vector.logo", module="brand", workspace="brand")
        self.assertFalse(self.hub.unconfirmed_people(self.cat.asset(brand["id"])))
        given = self.cat.add_asset(self.f("otro_logo.png"), type="vector.logo")   # dado, pero no por marca ni club
        self.assertTrue(self.hub.unconfirmed_people(self.cat.asset(given["id"])))
        sil = self.cat.add_asset(self.f("silueta.png"))                     # vectorizada de la foto de un niño
        self.cat.set_type(sil["id"], "vector.logo")
        self.cat.relate(sil["ref"], "derived_from", self.cat.asset(self.ids["a.jpg"])["ref"])
        self.cat.update_asset(self.ids["a.jpg"], meta={"people": 3})       # en la foto salen 3, uno confirmado
        self.assertFalse(self.hub.is_trusted_logo(self.cat.asset(sil["id"])))
        self.assertTrue(self.hub.unconfirmed_people(self.cat.asset(sil["id"])))
        ill = self.cat.add_asset(self.f("ilustra.png"))                     # otro vector.* (no logo ni escudo)
        self.cat.set_type(ill["id"], "vector.illustration")
        self.assertTrue(self.hub.unconfirmed_people(self.cat.asset(ill["id"])))

    def test_one_failure_does_not_stop_other_removals(self):
        from collab.transport import portal as PT
        self.coach("Luis", "Alevín A", "luis@ejemplo.test")
        self.coach("Marta", "Infantil B", "marta@ejemplo.test")
        self.publish()
        gs = self.hub.config(self.ref)["portal"]["drive"]["groups"]
        fa = next(g["files"][self.ids["a.jpg"]]["file_id"] for g in gs.values() if self.ids["a.jpg"] in g["files"])
        fb = next(g["files"][self.ids["b.jpg"]]["file_id"] for g in gs.values() if self.ids["b.jpg"] in g["files"])
        self.drive.gone.add(fa)                                            # borrado a mano: 404 = ya quitado
        self.drive.broken.add(fb)                                          # otro fallo
        self.hub.set_portal(self.ref, exclude=[self.ids["a.jpg"], self.ids["b.jpg"]])
        self.drive.share_with(next(iter(gs.values()))["folder"], "x@ejemplo.test")   # no se llega a mirar
        n_files = len(self.drive.files)
        with self.assertRaises(PT.PortalBlocked) as e:
            self.publish()
        self.assertIn("b.jpg", str(e.exception))
        self.assertNotIn("a.jpg", str(e.exception))
        self.assertEqual(len(self.drive.files), n_files)                   # no se ha subido nada
        gs = self.hub.config(self.ref)["portal"]["drive"]["groups"]
        self.assertFalse(any(self.ids["a.jpg"] in g["files"] for g in gs.values()))   # la de 404, dada por quitada

    def test_allowed_by_permission_id_and_odd_case(self):
        self.coach("Luis", "Alevín A", "luis@ejemplo.test")
        self.publish()
        for ps in self.drive.perms.values():
            for p in ps:
                if p.get("email") == "luis@ejemplo.test":
                    p["email"] = "Luis@Ejemplo.TEST "                       # Google lo devuelve de otra forma
        self.publish()                                                      # no se bloquea solo

    def test_retired_folder_must_not_be_shared(self):
        from collab.transport import portal as PT
        self.coach("Luis", "Alevín A", "luis@ejemplo.test")
        self.publish()
        self.drive.add_anyone(self.hub.config(self.ref)["portal"]["drive"]["retired"])
        self.hub.set_portal(self.ref, exclude=[self.ids["a.jpg"]])
        with self.assertRaises(PT.PortalBlocked) as e:
            self.publish()
        self.assertIn("retirado", str(e.exception))
        self.assertTrue(self.drive.can_view(next(iter(self.drive.visible_to("luis@ejemplo.test"))),
                                            "luis@ejemplo.test"))      # no se movió nada


class PeopleCountTest(unittest.TestCase):
    def test_people_from_events_analysis(self):
        from library.modules import _people_count as pc
        self.assertEqual(pc({"faces": 2, "objects": [["persona", 0.9, 0, 0, 1, 1]] * 3}), 3)   # caras o cuerpos
        self.assertEqual(pc({"faces": 2, "objects": []}), 2)
        self.assertIsNone(pc({"faces": 0, "objects": []}))       # «nadie» no se distingue de «sin detector»
        self.assertIsNone(pc({}))


if __name__ == "__main__":
    unittest.main()
