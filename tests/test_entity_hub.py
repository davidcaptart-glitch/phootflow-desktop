"""Pruebas de ENTITY HUB (entity_hub/hub.py) sobre LIBRARY. Sin red ni fotos reales."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from entity_hub import hub as H  # noqa: E402
from library import catalog as C  # noqa: E402
from library import schema as S  # noqa: E402


def _write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


class DataTest(unittest.TestCase):
    def test_templates_use_existing_types(self):
        s = S.Schema()
        for t in H.templates().values():
            for a in t["areas"]:
                for x in a.get("asset_types", []):
                    self.assertIn(x, s.assets, f"{t['id']}/{a['id']}")
                for x in a.get("entity_types", []):
                    self.assertIn(x, s.entities, f"{t['id']}/{a['id']}")
                for x in a.get("predicates", []):
                    self.assertIn(x, s.predicates)
                self.assertIn(a["kind"], H.AREA_KINDS)
        perms = set(H.permissions())
        for r in H.roles().values():
            self.assertTrue(set(r["permissions"]) <= perms, r["id"])
        for t in H.project_templates().values():
            for st in t["steps"]:
                for x in st.get("asset_types", []):
                    self.assertIn(x, s.assets)


class HubTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.cat = C.Catalog(C.default_path(self.cfg), S.Schema(self.cfg))
        self.hub = H.Hub(self.cat, self.cfg)
        c = self.cat
        self.club = c.create_entity("sports_club", "CD Sintético", data={"email": "club@example.test"})
        self.team = c.create_entity("team", "Alevín A", data={"category": "alevin"})
        self.team_b = c.create_entity("team", "Benjamín", data={"category": "benjamin"})
        self.kid = c.create_entity("athlete", "Jugador")
        self.adult = c.create_entity("athlete", "Jugadora", data={"consent_publish": "si"})
        self.sponsor = c.create_entity("company", "Patrocinador SL")
        for t in (self.team, self.team_b):
            c.relate(self.club["ref"], "has", t["ref"])
        c.relate(self.team["ref"], "has", self.kid["ref"])
        c.relate(self.team["ref"], "has", self.adult["ref"])
        c.relate(self.sponsor["ref"], "sponsors", self.club["ref"])
        self.crest = c.add_asset(self.f("id", "escudo.svg"), type="vector.crest")
        self.shirt = c.add_asset(self.f("kit", "camiseta.pffashion"), type="garment.jersey")
        self.poster = c.add_asset(self.f("g", "cartel.json"), type="design.poster")
        self.p_kid = c.add_asset(self.f("ph", "kid.jpg"))
        self.p_adult = c.add_asset(self.f("ph", "adult.jpg"))
        self.p_b = c.add_asset(self.f("ph", "benja.jpg"))
        for a in (self.crest, self.poster):
            c.relate(a["ref"], "belongs_to", self.club["ref"])
        c.relate(self.shirt["ref"], "belongs_to", self.team["ref"])
        c.relate(self.p_kid["ref"], "depicts", self.kid["ref"])
        c.relate(self.p_adult["ref"], "depicts", self.adult["ref"])
        c.relate(self.p_b["ref"], "belongs_to", self.team_b["ref"])

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def f(self, *parts):
        return _write(os.path.join(self.tmp, "files", *parts))

    def ids(self, rows):
        return {r["id"] for r in rows}

    def test_template_by_type_and_configurable(self):
        ref = self.club["ref"]
        self.assertEqual(self.hub.config(ref)["template"], "sports_club")
        ids = [a["id"] for a in self.hub.areas(ref)]
        self.assertIn("athletes", ids)
        comp = self.cat.create_entity("company", "Bar Sintético")
        self.assertEqual(self.hub.config(comp["ref"])["template"], "company")
        self.hub.set_template(comp["ref"], "restaurant")
        self.assertIn("food", [a["id"] for a in self.hub.areas(comp["ref"])])
        self.hub.customize_areas(ref, hidden=["merch", "overview"], extra=[{"id": "fans", "label": "Peñas",
                                                                             "kind": "assets",
                                                                             "asset_types": ["photo"]}])
        ids = [a["id"] for a in self.hub.areas(ref)]
        self.assertNotIn("merch", ids)
        self.assertIn("overview", ids)                      # el resumen no se oculta
        self.assertIn("fans", ids)

    def test_areas_are_queries_without_duplicates(self):
        ref = self.club["ref"]
        self.assertEqual(self.ids(self.hub.area_content(ref, "crests")["assets"]), {self.crest["id"]})
        self.assertEqual(self.ids(self.hub.area_content(ref, "kits")["assets"]), {self.shirt["id"]})
        self.assertEqual(self.ids(self.hub.area_content(ref, "posters")["assets"]), {self.poster["id"]})
        self.assertEqual(self.ids(self.hub.area_content(ref, "photography")["assets"]),
                         {self.p_kid["id"], self.p_adult["id"], self.p_b["id"]})
        self.assertEqual({e["ref"] for e in self.hub.area_content(ref, "sponsors")["entities"]},
                         {self.sponsor["ref"]})
        groups = self.hub.area_content(ref, "categories")["groups"]
        self.assertEqual(set(groups), {"alevin", "benjamin"})
        # el mismo archivo sale en varias áreas
        self.assertEqual(set(self.hub.areas_of_asset(ref, self.shirt["id"])), {"kits"})
        self.assertIn("merch", self.hub.areas_of_asset(ref, self.cat.set_type(self.shirt["id"],
                                                                              "garment.tshirt")["id"]))
        self.assertEqual(self.cat.count_assets(), 6)
        # archivar lo saca de su área y lo lleva al archivo
        self.cat.update_asset(self.poster["id"], status="archived")
        self.assertEqual(self.hub.area_content(ref, "posters")["assets"], [])
        self.assertEqual(self.ids(self.hub.area_content(ref, "archive")["assets"]), {self.poster["id"]})

    def test_overview_and_activity(self):
        ref = self.club["ref"]
        self.hub.add_member(ref, "Presidente", "direction")
        o = self.hub.overview(ref)
        self.assertEqual(o["asset_total"], 6)
        self.assertEqual(o["contact"]["email"], "club@example.test")
        self.assertEqual([m["name"] for m in o["responsible"]], ["Presidente"])
        self.assertEqual(o["areas"]["photography"], 3)
        kinds = {a["kind"] for a in self.hub.activity(ref)}
        self.assertTrue({"asset.new", "entity.create", "entity.relate", "hub.member.add"} <= kinds)
        rel = [(a["at"], a["detail"]) for a in self.hub.activity(ref) if a["kind"] == "entity.relate"]
        self.assertEqual(len(rel), len(set(rel)))                  # la relación club → equipo, una vez

    def test_projects_with_steps(self):
        ref = self.club["ref"]
        p = self.hub.new_project(ref, "Equipación 2027", template="kit_launch")
        self.assertEqual(p["type"], "campaign")
        self.hub.add_to_project(p["ref"], [self.shirt["id"], self.poster["id"]])
        st = self.hub.project_status(p["ref"])
        steps = {s["id"]: s for s in st["steps"]}
        self.assertEqual(steps["shirts"]["assets"], [self.shirt["id"]])
        self.assertEqual(steps["posters"]["assets"], [self.poster["id"]])
        self.hub.set_step(p["ref"], "approval", "done")
        self.assertGreater(self.hub.project_status(p["ref"])["progress"], 0)
        self.assertIn(p["ref"], {e["ref"] for e in self.hub.area_content(ref, "campaigns")["entities"]})
        sport = self.cat.create_entity("sport", "Fútbol")
        with self.assertRaises(H.HubError):
            self.hub.new_project(sport["ref"], "x")
        self.assertEqual(self.cat.entities(type="project"), [])        # no queda suelto

    def test_membership_grants_nothing_by_itself(self):
        ref = self.club["ref"]
        m = self.hub.add_member(ref, "Cliente", "client")
        self.assertEqual(m["areas"], [])
        self.assertEqual(self.hub.visible_assets(ref, m["id"]), set())
        self.assertFalse(self.hub.can(ref, m["id"], "view", self.crest["id"])[0])

    def test_roles_and_scopes(self):
        ref = self.club["ref"]
        coach = self.hub.add_member(ref, "Entrenador", "coach", entities=[self.team["ref"]])
        vis = self.hub.visible_assets(ref, coach["id"])
        # su equipo, sin la del menor sin permiso; nada del otro equipo
        self.assertEqual(vis, {self.shirt["id"], self.p_adult["id"]})
        kid = self.hub.add_member(ref, "Jugador", "athlete", entities=[self.kid["ref"]])
        self.assertEqual(self.hub.visible_assets(ref, kid["id"]), {self.p_kid["id"]})   # se ve a sí mismo
        sup = self.hub.add_member(ref, "Proveedor", "kit_supplier")
        self.assertEqual(self.hub.visible_assets(ref, sup["id"]), {self.shirt["id"]})
        self.assertTrue(self.hub.can(ref, sup["id"], "download.original", self.shirt["id"])[0])
        self.assertFalse(self.hub.can(ref, sup["id"], "approve", self.shirt["id"])[0])
        boss = self.hub.add_member(ref, "Dirección", "direction")
        self.assertEqual(len(self.hub.visible_assets(ref, boss["id"])), 6)          # gestiona: lo ve todo
        self.cat.update_asset(self.p_adult["id"], perms={"portal": False})
        self.assertNotIn(self.p_adult["id"], self.hub.visible_assets(ref, coach["id"]))
        self.hub.update_member(ref, coach["id"], denied=["view"])
        self.assertEqual(self.hub.visible_assets(ref, coach["id"]), set())
        self.assertIn("member.permissions", {x["action"] for x in self.hub.config(ref)["log"]})

    def test_review_comment_and_approve(self):
        ref = self.club["ref"]
        client = self.hub.add_member(ref, "Club", "client", areas=["kits", "posters"])
        viewer = self.hub.add_member(ref, "Socio", "viewer", areas=["kits"])
        self.hub.comment(ref, client["id"], self.shirt["id"], "Más rojo")
        with self.assertRaises(H.HubError):
            self.hub.comment(ref, viewer["id"], self.shirt["id"], "x")
        with self.assertRaises(H.HubError):
            self.hub.decide(ref, client["id"], self.crest["id"], "approved")         # fuera de su alcance
        self.hub.decide(ref, client["id"], self.shirt["id"], "approved")
        self.assertEqual(self.cat.asset(self.shirt["id"])["status"], "approved")
        self.assertEqual(self.hub.review_state(ref, self.shirt["id"]), "approved")
        # una versión nueva del archivo vuelve a «pendiente»
        time.sleep(0.02)
        with open(self.cat.asset(self.shirt["id"])["path"], "ab") as fh:
            fh.write(b"v2")
        os.utime(self.cat.asset(self.shirt["id"])["path"], (time.time() + 5, time.time() + 5))
        self.cat.add_asset(self.cat.asset(self.shirt["id"])["path"])
        self.assertEqual(self.hub.review_state(ref, self.shirt["id"]), "pending")

    def test_portal_plan(self):
        ref = self.club["ref"]
        coach = self.hub.add_member(ref, "Entrenador", "coach", entities=[self.team["ref"]])
        self.hub.add_member(ref, "Cliente", "client", areas=["crests"])
        self.hub.set_portal(ref, areas=["photography", "kits", "crests"], title="Universo CD", exclude=[self.p_b["id"]])
        plan = self.hub.portal_plan(ref)                           # un club: sin saber quién sale, fuera
        self.assertNotIn(self.p_adult["id"], {i["asset"] for i in plan["items"]})
        self.cat.update_asset(self.p_adult["id"], meta={"people": 1})        # Events ve a uno, el confirmado
        plan = self.hub.portal_plan(ref)
        self.assertEqual({i["asset"] for i in plan["items"]},
                         {self.p_adult["id"], self.shirt["id"], self.crest["id"]})   # sin menor, sin excluida
        self.assertTrue(any("privacidad" in n for n in plan["notes"]))
        g = {x["display"]: x for x in plan["grants"]}
        self.assertEqual(set(g["Entrenador"]["items"]), {self.p_adult["id"], self.shirt["id"]})
        self.assertEqual(set(g["Cliente"]["items"]), {self.crest["id"]})
        self.assertIn("approve", g["Cliente"]["permissions"])
        self.assertNotIn("approve", g["Entrenador"]["permissions"])
        self.assertEqual(plan["appearance"]["logo"], self.crest["id"])
        self.assertIsNone(plan["transport"])                       # publicar es de COLLABORATION
        self.assertEqual(len(self.hub.pending_reviews(ref)), 3)
        self.hub.set_portal(ref, expires=time.time() - 10)
        self.assertTrue(self.hub.overview(ref)["collaboration"]["expired"])
        self.assertEqual(coach["role"], "coach")

    def test_portal_uses_brand_studio_identity(self):
        from brand_core import store as BS
        b = BS.create(self.cfg, "Marca CD", colors=[{"hex": "#C8102E", "name": "Rojo"}])
        logo = self.f("marca", "logo.svg")
        b["logos"] = [{"id": "l1", "asset": {"id": "x", "path": logo}, "variant": "principal"}]
        BS.save(self.cfg, b)
        cat = C.Catalog.for_cfg(os.path.join(self.tmp, "cfg"))
        try:
            hub = H.Hub(cat, self.cfg)
            club = cat.create_entity("sports_club", "Otro CD")
            cat.relate(club["ref"], "has", f"brand:{b['id']}")
            ap = hub.appearance(club["ref"])
            self.assertEqual(ap["brand"], f"brand:{b['id']}")
            self.assertEqual(ap["logo"], C.asset_id(logo))
            self.assertIn("identity", [a["id"] for a in hub.areas(club["ref"])])
            self.assertIn(C.asset_id(logo), {a["id"] for a in hub.area_content(club["ref"], "crests")["assets"]})
        finally:
            cat.close()

    def test_damaged_config_is_set_aside(self):
        ref = self.club["ref"]
        self.hub.add_member(ref, "X", "viewer")
        p = self.hub._path(ref)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("{roto")
        ms = self.hub.config(ref)["members"]           # los miembros viven en COLLABORATION (D-14): siguen
        self.assertEqual([(m["name"], m["areas"], m["projects"]) for m in ms], [("X", [], [])])   # sin su alcance
        self.assertTrue(any(n.startswith(os.path.basename(p) + ".dañado") for n in os.listdir(os.path.dirname(p))))

    def test_user_templates_extend(self):
        d = os.path.join(self.cfg, "entity_hub", "plantillas")
        os.makedirs(d)
        with open(os.path.join(d, "peña.json"), "w", encoding="utf-8") as fh:
            json.dump({"id": "fan_club", "label": "Peña", "default_for": ["organization"],
                       "areas": [{"id": "overview", "kind": "overview"}, {"id": "fotos", "kind": "assets",
                                                                         "asset_types": ["photo"]}]}, fh)
        hub = H.Hub(self.cat, self.cfg)
        org = self.cat.create_entity("organization", "Peña")
        self.assertEqual(hub.config(org["ref"])["template"], "fan_club")


if __name__ == "__main__":
    unittest.main()
