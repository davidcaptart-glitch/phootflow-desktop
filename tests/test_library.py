"""Pruebas de PHOOTFLOW LIBRARY (library/): tipos, entidades, relaciones, búsqueda y adaptadores. Sin red ni fotos."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from library import adapters as A  # noqa: E402
from library import catalog as C  # noqa: E402
from library import schema as S  # noqa: E402


def _write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_builtin_is_coherent(self):
        self.assertEqual(S.Schema().problems(), [])

    def test_types_and_subtypes(self):
        s = S.Schema()
        self.assertEqual(s.type_for_ext(".ARW"), "photo.raw")
        self.assertEqual(s.type_for_ext(".jpg"), "photo.jpeg")
        self.assertEqual(s.type_for_ext(".pfdtf"), "production.dtf")
        self.assertEqual(s.type_for_ext(".xyz"), "file")
        self.assertTrue(s.is_a("photo.raw", "photo"))
        self.assertFalse(s.is_a("photo", "photo.raw"))
        keys = [f["key"] for f in s.meta_schema("photo.raw")]
        self.assertIn("camera", keys)
        self.assertIn("variant", [f["key"] for f in s.meta_schema("vector.crest")])   # meta_from
        self.assertTrue(s.allowed("has", "team", "athlete"))
        self.assertFalse(s.allowed("has", "athlete", "sports_club"))
        self.assertTrue(s.allowed("depicts", "asset", "athlete"))

    def test_user_types_extend_without_code(self):
        s = S.Schema(self.tmp)
        s.save_user("asset", {"id": "tattoo_stencil", "label": "Stencil", "parent": "production", "ext": [".pfstencil"],
                              "meta": [{"key": "skin_mm", "label": "Tamaño", "type": "number"}], "extra": 1})
        s.save_user("entity", {"id": "restaurant", "label": "Restaurante", "sections": []})
        s2 = S.Schema(self.tmp)
        self.assertEqual(s2.type_for_ext(".pfstencil"), "tattoo_stencil")
        self.assertTrue(s2.is_a("tattoo_stencil", "production"))
        self.assertEqual(s2.assets["tattoo_stencil"]["extra"], 1)         # claves desconocidas se conservan
        self.assertIn("restaurant", s2.entities)
        self.assertEqual(s2.origin[("entity", "restaurant")], "user")
        self.assertEqual(s2.problems(), [])

    def test_clean_meta_keeps_unknown(self):
        s = S.Schema()
        m = S.clean_meta(s, "photo", {"width": "4000", "orientation": "rara", "mine": 3})
        self.assertEqual(m, {"width": 4000, "mine": 3})


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cat = C.Catalog(os.path.join(self.tmp, "cfg", "biblioteca", "catalogo.db"))

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def f(self, *parts, data=b"x"):
        return _write(os.path.join(self.tmp, *parts), data)

    def test_asset_ids_match_flow_and_storage(self):
        from storage import registry as R
        p = self.f("s", "a.jpg")
        a = self.cat.add_asset(p)
        self.assertEqual(a["id"], R.legacy_asset_id(p))
        self.assertEqual(a["type"], "photo.jpeg")
        self.assertEqual(a["perms"]["visibility"], "private")

    def test_memo_se_borra_al_escribir(self):
        a = self.cat.add_asset(self.f("s", "a.jpg"))
        b = self.cat.add_asset(self.f("s", "b.jpg"))
        e = self.cat.create_entity("client", "Ana")["ref"]
        self.cat.relate(a["ref"], "belongs_to", e)
        with self.cat.memo():
            self.assertEqual(self.cat.assets_of(e), {a["id"]})
            self.cat.relate(b["ref"], "belongs_to", e)                 # una escritura en medio
            self.assertEqual(self.cat.assets_of(e), {a["id"], b["id"]})
            self.cat.assets_of(e).clear()                              # lo devuelto es una copia
            self.assertEqual(len(self.cat.assets_of(e)), 2)
        self.assertIsNone(self.cat._memo)

    def test_reindex_keeps_user_changes(self):
        p = self.f("logos", "club.svg")
        a = self.cat.add_asset(p)
        self.cat.set_type(a["id"], "vector.crest", by="David")
        self.cat.update_asset(a["id"], add_tag="oficial", meta={"variant": "principal"}, status="approved")
        a2 = self.cat.add_asset(p)
        self.assertEqual(a2["type"], "vector.crest")
        self.assertEqual(a2["tags"], ["oficial"])
        self.assertEqual(a2["status"], "approved")
        self.assertEqual(a2["meta"]["variant"], "principal")
        self.assertEqual(self.cat.count_assets(), 1)
        trail = self.cat.trail(a["id"])
        self.assertEqual([t["new"] for t in trail if t["field"] == "type"], ["vector", "vector.crest"])
        self.assertEqual(trail[1]["by"], "David")

    def test_ai_type_does_not_override_manual(self):
        a = self.cat.add_asset(self.f("x", "a.png"))
        self.cat.set_type(a["id"], "image.cutout")
        self.cat.set_type(a["id"], "image", source="ai", score=0.9)
        self.assertEqual(self.cat.asset(a["id"])["type"], "image.cutout")

    def test_index_folder_skips_hidden_and_twins(self):
        self.f("ses", "a.ARW")
        self.f("ses", "a.xmp")
        self.f("ses", ".phootflow", "analisis.json")
        self.f("ses", "Entrega", "a.jpg")
        self.assertEqual(self.cat.index_folder(os.path.join(self.tmp, "ses")), 2)

    def test_sync_flow_library(self):
        p = self.f("d", "logo.png")
        lib = os.path.join(self.tmp, "biblioteca.json")
        with open(lib, "w", encoding="utf-8") as fh:
            json.dump({"assets": {"x": {"path": p, "kind": "image", "module": "graphics", "tags": ["club"]}}}, fh)
        self.assertEqual(self.cat.sync_flow_library(lib), 1)
        a = self.cat.by_path(p)
        self.assertEqual((a["module"], a["tags"]), ("graphics", ["club"]))

    def test_entities_relations_and_deep_search(self):
        cat = self.cat
        client = cat.create_entity("client", "Ayuntamiento de Ronda")
        comp = cat.create_entity("company", "Ronda Sport SL")
        brand = cat.create_entity("project", "Feria 2026")
        cat.relate(client["ref"], "owns", comp["ref"])
        cat.relate(comp["ref"], "owns", brand["ref"])
        p1 = cat.add_asset(self.f("a", "cartel.pdf"))
        p2 = cat.add_asset(self.f("a", "foto.jpg"))
        cat.relate(p1["ref"], "belongs_to", brand["ref"])
        cat.relate(p2["ref"], "belongs_to", client["ref"])
        cat.relate(p2["ref"], "used_in", brand["ref"])            # varias entidades, un solo archivo
        self.assertEqual({a["id"] for a in cat.find(related=[client["ref"]])}, {p1["id"], p2["id"]})
        self.assertEqual({a["id"] for a in cat.find(related=[client["ref"]], deep=False)}, {p2["id"]})
        self.assertEqual([a["id"] for a in cat.find(related=[client["ref"]], types=["photo"])], [p2["id"]])
        self.assertEqual([a["id"] for a in cat.find(related=[client["ref"], brand["ref"]], types=["photo"])],
                         [p2["id"]])
        self.assertEqual(cat.count_assets(), 2)
        with self.assertRaises(C.CatalogError):
            cat.relate(brand["ref"], "owns", client["ref"])     # no admitida (proyecto no posee)
        with self.assertRaises(C.CatalogError):
            cat.relate(comp["ref"], "owns", client["ref"])      # predicado no admitido para cliente como objeto
        self.assertEqual([e["ref"] for e in cat.find_entities(types=["company"], related_to=client["ref"])],
                         [comp["ref"]])

    def test_cycle_refused(self):
        a = self.cat.create_entity("organization", "Federación")
        b = self.cat.create_entity("company", "Liga")
        self.cat.relate(a["ref"], "has", b["ref"])
        with self.assertRaises(C.CatalogError):
            self.cat.relate(b["ref"], "has", a["ref"])

    def test_suggestions_never_confirm_and_rejections_stick(self):
        cat = self.cat
        club = cat.create_entity("client", "Atlético Serrano")
        a = cat.add_asset(self.f("Atlético Serrano", "img_01.jpg"))
        sug = cat.suggest_from_names(a["id"])
        self.assertEqual(len(sug), 1)
        self.assertEqual(sug[0]["state"], "suggested")
        self.assertLessEqual(sug[0]["score"], 0.6)
        self.assertEqual(cat.find(related=[club["ref"]]), [])            # sugerida no cuenta
        self.assertEqual(len(cat.find(related=[club["ref"]], include_suggested=True)), 1)
        cat.reject(sug[0]["id"], by="David")
        self.assertEqual(cat.suggest_from_names(a["id"]), [])            # no vuelve
        self.assertEqual(cat.relation(sug[0]["id"])["state"], "rejected")
        cat.relate(a["ref"], "belongs_to", club["ref"])                  # a mano manda
        self.assertEqual(len(cat.find(related=[club["ref"]])), 1)
        self.assertEqual([t["new"] for t in cat.trail(sug[0]["id"])], ["suggested", "rejected", "confirmed"])

    def test_sensitive_people_not_suggested_by_name(self):
        cat = self.cat
        cat.create_entity("person", "Lucía Martín")
        a = cat.add_asset(self.f("Lucía Martín", "x.jpg"))
        self.assertEqual(cat.suggest_from_names(a["id"]), [])

    def test_privacy_from_confirmed_depicts(self):
        cat = self.cat
        kid = cat.create_entity("person", "Niño")
        a = cat.add_asset(self.f("p", "x.jpg"))
        self.assertFalse(cat.privacy(a["id"])["blocked"])
        cat.relate(a["ref"], "depicts", kid["ref"])
        self.assertTrue(cat.privacy(a["id"])["blocked"])
        self.assertEqual(cat.find(publishable=True), [])
        cat.update_entity(kid["ref"], data={"consent_publish": "si"})
        self.assertFalse(cat.privacy(a["id"])["blocked"])

    def test_folder_entities_contain_assets(self):
        cat = self.cat
        ses = os.path.join(self.tmp, "Boda")
        self.f("Boda", "a.jpg")
        self.f("Boda", "sub", "b.jpg")
        self.f("Otra", "c.jpg")
        cat.index_folder(self.tmp)
        proj = cat.create_entity("project", "Boda", data={"folder": ses})
        self.assertEqual(len(cat.assets_of(proj["ref"])), 2)

    def test_entity_view_sections_depend_on_type(self):
        cat = self.cat
        club = cat.create_entity("sports_club", "CD Sintético")
        team = cat.create_entity("team", "Alevín A")
        kid = cat.create_entity("athlete", "Jugador")
        cat.relate(club["ref"], "has", team["ref"])
        cat.relate(team["ref"], "has", kid["ref"])
        shirt = cat.add_asset(self.f("k", "camiseta.pffashion"))
        photo = cat.add_asset(self.f("k", "p.jpg"))
        cat.relate(shirt["ref"], "belongs_to", team["ref"])
        cat.relate(photo["ref"], "depicts", kid["ref"])
        v = cat.entity_view(club["ref"])
        secs = {s["id"]: s for s in v["sections"]}
        self.assertEqual([e["ref"] for e in secs["teams"]["entities"]], [team["ref"]])
        self.assertEqual([e["ref"] for e in secs["athletes"]["entities"]], [kid["ref"]])
        self.assertEqual([a["id"] for a in secs["kits"]["assets"]], [shirt["id"]])
        self.assertEqual([a["id"] for a in secs["photos"]["assets"]], [photo["id"]])
        self.assertNotIn("kits", {s["id"] for s in cat.entity_view(kid["ref"])["sections"]})
        card = cat.asset_card(photo["id"])
        self.assertIn("athlete", card["facets"])
        self.assertIn("team", card["facets"])                  # por contenerlo
        self.assertIn("sports_club", card["facets"])

    def test_remove_never_touches_files(self):
        p = self.f("r", "a.jpg")
        a = self.cat.add_asset(p)
        self.cat.remove_asset(a["id"])
        self.assertTrue(os.path.exists(p))
        self.assertIsNone(self.cat.asset(a["id"]))

    def test_duplicates_only_reported(self):
        self.cat.add_asset(self.f("d1", "a.jpg", data=b"same" * 50))
        self.cat.add_asset(self.f("d2", "b.jpg", data=b"same" * 50))
        self.cat.add_asset(self.f("d3", "c.jpg", data=b"diff" * 50))
        self.assertEqual(len(self.cat.duplicates()), 1)


class AdapterTest(unittest.TestCase):
    """Los adaptadores leen los workspaces sin copiar: sus entidades no se editan en LIBRARY."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sports_brand_product(self):
        from sports import model as SM, store as SS, assign as SA
        from workspaces import photo_sessions as PS
        from brand_core import store as BS

        club = SM.new_club("CD Prueba", sports=["futbol"])
        season = club["current"]
        team = SM.add(club, "teams", name="Infantil", season=season, sport="futbol", coach="Ana Ruiz")
        kid = SM.add(club, "athletes", name="Pablo", teams=[team["id"]], minor=True)
        ok = SM.add(club, "athletes", name="Marta", teams=[team["id"]],
                     consent={"image": "si", "publish": "si", "faces": "no", "ai": "no", "by": "ella"})
        folder = os.path.join(self.tmp, "Partido")
        _write(os.path.join(folder, "001.jpg"))
        _write(os.path.join(folder, "002.jpg"))
        ev = SM.add(club, "events", name="Jornada 1", season=season, teams=[team["id"]], competition="Liga Local",
                    sessions=[PS.clean({"folder": folder})])
        SS.STORE.save(self.cfg, club)
        ses = ev["sessions"][0]
        d = SA.load(PS.out_dir(ses), club=club["id"], event=ev["id"])
        a1 = SA.set_manual(d, "001.jpg", "athlete", kid["id"])
        SA.suggest(d, "002.jpg", "athlete", ok["id"], "kit", 0.7)          # sugerida: no entra
        SA.save(PS.out_dir(ses), d)
        self.assertEqual(a1["state"], "confirmed")

        brand = BS.create(self.cfg, "Marca Prueba")
        logo = _write(os.path.join(self.tmp, "logos", "escudo.svg"), b"<svg/>")
        brand["logos"] = [{"id": "l1", "asset": {"id": "x", "path": logo}, "variant": "principal"}]
        BS.save(self.cfg, brand)

        cat = C.Catalog.for_cfg(self.cfg)
        try:
            self.assertEqual(cat.refresh(), [])
            cat.index_folder(folder, module="events", workspace="sports")     # la sesión, por referencia
            cref = f"sports:{club['id']}"
            tref = f"{cref}/team:{team['id']}"
            kref = f"{cref}/athlete:{kid['id']}"
            self.assertEqual(cat.entity(cref)["type"], "sports_club")
            athletes = {e["name"] for e in cat.find_entities(types=["athlete"], related_to=tref)}
            self.assertEqual(athletes, {"Pablo", "Marta"})
            photos = cat.find(related=[kref])
            self.assertEqual([os.path.basename(a["path"]) for a in photos], ["001.jpg"])
            # todas las fotos del evento por la carpeta de la sesión; las del club por contenerlo todo
            self.assertEqual(len(cat.find(related=[f"{cref}/event:{ev['id']}"])), 2)
            self.assertEqual(len(cat.find(related=[cref], types=["photo"])), 2)
            comp = [e for e in cat.entities(type="competition")]
            self.assertEqual(len(comp), 1)
            self.assertEqual(len(cat.find(related=[comp[0]["ref"]])), 2)
            self.assertTrue(cat.privacy(photos[0]["id"])["blocked"])          # menor sin firma
            with self.assertRaises(C.CatalogError):
                cat.update_entity(kref, name="Otro")                           # se edita en Sports
            # LIBRARY puede añadir relaciones propias a entidades de un workspace, sin copiarlas
            poster = cat.add_asset(_write(os.path.join(self.tmp, "cartel.pdf")))
            cat.relate(poster["ref"], "belongs_to", tref)
            self.assertIn(poster["id"], {a["id"] for a in cat.find(related=[cref])})
            # «esta foto no es suya» anula la implícita
            row = cat.relate(photos[0]["ref"], "depicts", kref)
            cat.reject(row["id"])
            self.assertEqual(cat.find(related=[kref]), [])
            bref = f"brand:{brand['id']}"
            logos = cat.find(related=[bref])
            self.assertEqual([a["type"] for a in logos], ["vector.logo"])
            self.assertEqual(cat.count_assets(), 4)
        finally:
            cat.close()

    def test_broken_workspace_does_not_break_library(self):
        class Bad(A.Adapter):
            name = "bad"

            def collect(self):
                raise RuntimeError("roto")
        cat = C.Catalog(os.path.join(self.tmp, "c.db"), adapters=[Bad(self.cfg)])
        try:
            self.assertEqual(cat.refresh(), ["bad: roto"])
            self.assertEqual(cat.entities(), [])
        finally:
            cat.close()


if __name__ == "__main__":
    unittest.main()
