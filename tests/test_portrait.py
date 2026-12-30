"""PORTRAIT STUDIO, fase 1: sesión de retrato, planificación, referencias, fotos enlazadas, perfiles, privacidad,
registro, catálogo comercial y vista (sin fotos reales)."""
import json
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import portrait.model as RM  # noqa: E402
import portrait.profiles as RP  # noqa: E402
import portrait.store as RS  # noqa: E402
from workspaces import registry as R  # noqa: E402

TEN = {"studio", "fashion", "corporate", "outdoor", "fine_art", "boudoir", "family", "actor_model", "maternity",
       "beauty"}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        self.src = os.path.join(self.dir, "tarjeta")
        os.makedirs(self.src)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def photo(self, name: str, folder: str | None = None) -> str:
        p = os.path.join(folder or self.src, name)
        Image.new("RGB", (64, 48), (180, 120, 100)).save(p)
        return p


class TestModel(Tmp):
    def test_new_from_profile(self):
        prof = RP.builtin()["corporate"]
        d = RM.new_project("Equipo Acme", date="2026-12-20", profile=prof)
        self.assertEqual((d["type"], d["date"], d["status"]), ("corporate", "2026-12-20", "planned"))
        self.assertEqual([s["title"] for s in d["shots"]], [s["title"] for s in prof["shots"]])
        self.assertEqual(d["lighting"]["scheme"], "loop")
        self.assertFalse(d["privacy"]["sensitive"])
        self.assertTrue(RM.new_project("B", profile=RP.builtin()["boudoir"])["privacy"]["sensitive"])

    def test_normalize_is_defensive_and_keeps_unknown(self):
        d = RM.normalize({"name": "x", "date": "2026-02-30", "start": "25:00", "shots": [{"title": ""}, "nada",
                          {"title": "Perfil", "ratio": "abc", "status": "rara"}], "futuro": {"a": 1},
                          "lighting": {"scheme": "inventado", "lights": [{"modifier": "softbox", "angle": 270}]}})
        self.assertEqual((d["date"], d["start"]), ("", ""))
        self.assertEqual(len(d["shots"]), 1)
        self.assertEqual((d["shots"][0]["ratio"], d["shots"][0]["status"]), ("", "todo"))
        self.assertEqual(d["lighting"]["scheme"], "")
        self.assertEqual(d["lighting"]["lights"][0]["angle"], -90.0)
        self.assertEqual(d["futuro"], {"a": 1})
        with self.assertRaises(ValueError):
            RM.normalize({"format": "otra-cosa"})
        with self.assertRaises(ValueError):
            RM.normalize({"version": RM.VERSION + 1})

    def test_lists(self):
        d = RM.new_project("x")
        a = RM.add(d, "shots", title="Uno", ratio="4:5")
        b = RM.add(d, "shots", title="Dos")
        RM.add(d, "wardrobe", name="Traje azul")
        with self.assertRaises(ValueError):
            RM.add(d, "backgrounds", name="  ")
        self.assertTrue(RM.move(d, "shots", b["id"], -1))
        self.assertEqual([s["title"] for s in d["shots"]], ["Dos", "Uno"])
        RM.update(d, "shots", a["id"], status="done")
        self.assertEqual(RM.find(d, "shots", a["id"])["status"], "done")
        self.assertTrue(RM.remove(d, "shots", b["id"]))
        self.assertEqual(RM.summary(d)["shots_done"], 1)

    def test_lighting_recipe(self):
        d = RM.new_project("x")
        lights = RM.apply_lighting_preset(d, "rembrandt")
        self.assertEqual([l["role"] for l in lights], ["key", "fill"])
        self.assertEqual(lights[0]["angle"], 45.0)
        RM.apply_lighting_preset(d, "split")           # con luces ya puestas no las cambia
        self.assertEqual((d["lighting"]["scheme"], len(d["lighting"]["lights"])), ("split", 2))
        with self.assertRaises(ValueError):
            RM.apply_lighting_preset(d, "nada")
        for scheme in RM.LIGHT_RECIPES:
            self.assertIn(scheme, RM.LIGHTING)

    def test_references_by_reference(self):
        d = RM.new_project("x")
        p = self.photo("ref.jpg")
        r = RM.add_reference(d, p, "la luz")
        self.assertIs(RM.add_reference(d, p), r)          # no se repite
        self.assertEqual(RM.reference_links(d)[r["id"]], "ok")
        with open(p, "ab") as f:
            f.write(b"x")
        self.assertEqual(RM.reference_links(d)[r["id"]], "modified")
        os.remove(p)
        self.assertEqual(RM.reference_links(d)[r["id"]], "missing")
        self.assertTrue(RM.remove_reference(d, r["id"]))
        self.assertEqual(d["assets"], {})
        with self.assertRaises(ValueError):
            RM.add_reference(d, os.path.join(self.dir, "no.jpg"))

    def test_sessions_link_never_copy(self):
        d = RM.new_project("Ana", date="2026-12-15")
        self.photo("a.jpg")
        s = RM.link_session(d, self.src)
        self.assertIs(RM.link_session(d, self.src + os.sep), s)
        self.assertEqual(os.listdir(self.src), ["a.jpg"])
        self.assertEqual(RM.normalize(d)["sessions"][0]["folder"], s["folder"])
        name = RM.import_folder_name(dict(d, name='Ana: "book"'))
        self.assertTrue(name.startswith("2026-12-15 Ana") and name.endswith("book"))
        self.assertFalse(set(name) & set(':"<>|?*'))
        self.assertTrue(RM.unlink_session(d, s["id"]))

    def test_privacy_consent_and_ai(self):
        d = RM.new_project("x", profile=RP.builtin()["boudoir"])
        self.assertFalse(RM.ai_allowed(d))
        RM.set_consent(d, {"ai": True}, date="2026-12-15", by="Cliente")
        self.assertTrue(RM.ai_allowed(d))
        self.assertTrue(d["privacy"]["log"])
        self.assertTrue(RM.ai_allowed(RM.new_project("y")))   # no sensible: IA local permitida

    def test_pipeline(self):
        d = RM.new_project("x")
        st = {s["key"]: s["state"] for s in RM.pipeline(d)}
        self.assertEqual(st["plan"], "next")
        self.assertEqual(st["selection"], "todo")
        self.assertEqual(st["retouch"], "todo")
        self.assertEqual(st["light"], "todo")
        self.assertEqual(st["delivery"], "todo")
        RM.add(d, "shots", title="Uno")
        st = {s["key"]: s["state"] for s in RM.pipeline(d, [{"exists": True, "photos": 3, "analyzed": 0, "kept": 0,
                                                              "reviewed": 0, "exported": 0}])}
        self.assertEqual((st["plan"], st["photos"]), ("done", "done"))


class TestProfiles(Tmp):
    def test_ten_builtin(self):
        ps = RP.builtin()
        self.assertEqual(set(ps), TEN)
        import studio_engine as SE
        for p in ps.values():
            self.assertTrue(p["shots"] and p["lighting"] and p["exports"], p["id"])
            self.assertTrue(not p["studio_preset"] or p["studio_preset"] in SE.LIGHTCRAFT_PRESETS, p["id"])
            self.assertIn(p["retouch"], RP.RETOUCH)
        self.assertTrue(ps["boudoir"]["sensitive"])
        self.assertEqual(sum(p["sensitive"] for p in ps.values()), 1)

    def test_user_override_keeps_unknown_and_restores(self):
        RP.save_user(self.cfg, dict(RP.builtin()["corporate"], name="Mío", lighting=["loop", "inventado"],
                                    extra={"x": 1}))
        p = RP.all_profiles(self.cfg)["corporate"]
        self.assertEqual((p["name"], p["origin"], p["lighting"], p["extra"]), ("Mío", "user", ["loop"], {"x": 1}))
        with open(os.path.join(RP.user_dir(self.cfg), "roto.json"), "w", encoding="utf-8") as f:
            f.write("{")
        self.assertEqual(len(RP.all_profiles(self.cfg)), 10)
        self.assertTrue(RP.delete_user(self.cfg, "corporate"))
        self.assertEqual(RP.get(self.cfg, "corporate")["origin"], "builtin")
        self.assertEqual(RP.get(self.cfg, "no-existe")["id"], RP.DEFAULT)


class TestStore(Tmp):
    def test_save_load_duplicate_trash(self):
        d = RM.new_project("Ana", profile=RP.builtin()["actor_model"])
        d["client"]["name"] = "Ana"
        RM.set_consent(d, {"portfolio": True})
        RM.link_session(d, self.src)
        RS.STORE.save(self.cfg, d)
        self.assertEqual(RS.STORE.load(self.cfg, d["id"])["client"]["name"], "Ana")
        c = RS.duplicate(self.cfg, d)
        self.assertNotEqual(c["id"], d["id"])
        self.assertEqual((c["sessions"], c["client"]["name"], c["privacy"]["log"]), ([], "", []))
        self.assertFalse(c["privacy"]["consent"]["uses"]["portfolio"])
        self.assertEqual(len(c["shots"]), len(d["shots"]))
        RS.STORE.delete(self.cfg, d["id"])
        self.assertEqual([p["id"] for p in RS.STORE.list_projects(self.cfg)], [c["id"]])
        self.assertTrue(RS.STORE.deleted_projects(self.cfg))
        self.assertTrue(os.path.isdir(self.src))            # las fotos no se tocan

    def test_import_file(self):
        d = RM.new_project("Fuera")
        p = os.path.join(self.dir, "fuera" + RM.EXT)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        self.assertEqual(RS.STORE.import_file(self.cfg, p)["name"], "Fuera")


class SelTmp(Tmp):
    """Sesión sintética: 4 JPG con un análisis de Events hecho a mano (dos son una ráfaga)."""

    def make_session(self):
        import portrait.selection as SEL
        self.folder = os.path.join(self.dir, "sesion")
        os.makedirs(self.folder)
        for n in ("a.jpg", "b.jpg", "c.jpg", "d.jpg"):
            self.photo(n, self.folder)
        doc = RM.new_project("Sel")
        s = RM.link_session(doc, self.folder)
        work = SEL.work_dir(s)
        os.makedirs(work)
        data = {"a.jpg": dict(sharp=90, face_sharp=80, faces=1, eyes_open=0.95, dhash=0b1111),
                "b.jpg": dict(sharp=40, face_sharp=30, faces=1, eyes_open=0.9, dhash=0b1110),   # ráfaga con a
                "c.jpg": dict(sharp=70, face_sharp=60, faces=1, eyes_open=0.1, dhash=(1 << 40) - 1),
                "d.jpg": dict(sharp=10, face_sharp=5, faces=1, eyes_open=0.9, dhash=1 << 63)}
        with open(os.path.join(work, "analisis.json"), "w", encoding="utf-8") as f:
            json.dump({k: {"sig": "x", "data": v} for k, v in data.items()}, f)
        self.review = {"d.jpg": {"keep": False, "reason": "movida", "reviewed": False}}
        with open(os.path.join(work, "revision.json"), "w", encoding="utf-8") as f:
            json.dump(self.review, f)
        self.work = work
        return doc, s


class TestRatings(Tmp):
    def test_write_restore_keeps_studio_settings(self):
        import ratings as RT
        import studio_engine as SE
        p = self.photo("f.jpg")
        self.assertEqual(RT.read(p), RT.DEFAULT)
        before = RT.write(p, rating=4, label="green", bogus=1)
        self.assertTrue(before["_created"])
        self.assertEqual(SE.load(self.src, p)["rating"], 4)          # Studio lo lee tal cual
        RT.restore(p, before)
        self.assertFalse(RT.has_marks(p))                          # lo creó la valoración: se quita
        SE.save(self.src, p, SE.new_settings(exposure=0.5))
        b2 = RT.write(p, flag=-1, rating=9)
        s = SE.load(self.src, p)
        self.assertEqual((s["exposure"], s["flag"], s["rating"]), (0.5, -1, 5))
        self.assertEqual(RT.xmp_rating(p), -1)
        RT.restore(p, b2)
        self.assertEqual((SE.load(self.src, p)["exposure"], RT.read(p)["flag"]), (0.5, 0))

    def test_studio_keeps_marks_out_of_presets(self):
        import studio_engine as SE
        import ratings as RT
        self.assertTrue(set(RT.MARK_KEYS) <= SE.PRESET_KEYS_EXCLUDED)

    def test_xmp_uses_studio_rating(self):
        import engine as E
        import ratings as RT
        raw = os.path.join(self.src, "r.arw")
        with open(raw, "wb") as f:
            f.write(b"\0" * 16)
        ph = E.Photo(path=raw, keep=True)
        RT.write(raw, rating=3, label="red")
        xmp = E.xmp_sidecar(ph, E.Settings())
        with open(xmp, encoding="utf-8") as f:
            body = f.read()
        self.assertIn('xmp:Rating="3"', body)
        self.assertIn('xmp:Label="Red"', body)
        os.remove(xmp)
        RT.write(raw, rating=0, label="")
        with open(E.xmp_sidecar(ph, E.Settings()), encoding="utf-8") as f:
            self.assertIn('xmp:Rating="1"', f.read())               # sin valoración: la de Events

    def test_flow_library_uses_studio_rating(self):
        import flow_assets as FA
        import ratings as RT
        lib = FA.Library(self.cfg)
        rec = lib.add(FA.asset_record(self.photo("g.jpg"), "events", "photo"))
        lib.set_meta([rec["id"]], rating=4)
        self.assertEqual(RT.read(rec["path"])["rating"], 4)
        RT.write(rec["path"], rating=2)                             # valorada en Studio
        self.assertEqual(lib.rating_of(lib.assets[rec["id"]]), 2)
        self.assertEqual(lib.query(min_rating=3), [])


class TestExpression(unittest.TestCase):
    def test_expression_from_blendshapes(self):
        import eyes
        e = eyes.expression({"eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.9})
        self.assertIn("eyes", e["issues"])
        e = eyes.expression({"jawOpen": 0.3})
        self.assertEqual(e["issues"], ["half_mouth"])
        e = eyes.expression({"jawOpen": 0.3, "mouthSmileLeft": 0.8, "mouthSmileRight": 0.7})
        self.assertEqual(e["issues"], [])
        e = eyes.expression({"eyeLookUpLeft": 0.8, "eyeLookUpRight": 0.7, "browDownLeft": 0.7,
                             "browDownRight": 0.7})
        self.assertEqual(e["issues"], ["gaze", "frown"])


class TestSelection(SelTmp):
    def test_rows_and_recommendations_change_nothing(self):
        import portrait.selection as SEL
        _, s = self.make_session()
        rows = SEL.photo_rows(s)
        self.assertEqual([r["name"] for r in rows], ["a.jpg", "b.jpg", "c.jpg", "d.jpg"])
        self.assertEqual(SEL.bursts(rows), [[0, 1]])
        recs = SEL.recommend(rows)
        self.assertEqual(recs["a.jpg"]["tier"], "pick")
        self.assertIn("La mejor de 2 parecidas", recs["a.jpg"]["why"])
        self.assertTrue(any("parecida mejor" in i for i in recs["b.jpg"]["issues"]))
        self.assertEqual(recs["c.jpg"]["tier"], "weak")              # ojos cerrados
        self.assertEqual(recs["d.jpg"]["tier"], "weak")              # Events la descartaría
        with open(os.path.join(self.work, "revision.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), self.review)             # recomendar no toca nada
        self.assertFalse(os.path.isdir(os.path.join(self.folder, ".phootflow", "studio")))
        self.assertEqual(SEL.counts(rows, recs)["pick"], 1)

    def test_accept_and_undo(self):
        import portrait.selection as SEL
        import ratings as RT
        _, s = self.make_session()
        rows = SEL.photo_rows(s)
        SEL.set_marks([rows[2]], rating=2)
        recs = SEL.recommend(rows)
        undo = SEL.accept_suggestions(rows, recs)
        self.assertEqual([p for p, _ in undo], [rows[0]["path"]])
        self.assertEqual(RT.read(rows[0]["path"])["flag"], 1)
        self.assertEqual(SEL.picked_count(self.folder), 1)
        self.assertTrue(SEL.matches(rows[0], recs["a.jpg"], "picked"))
        SEL.undo(undo, rows)
        self.assertEqual(rows[0]["marks"]["flag"], 0)
        self.assertFalse(RT.has_marks(rows[0]["path"]))
        self.assertEqual(RT.read(rows[2]["path"])["rating"], 2)      # lo demás sigue

    def test_expressions_cached_and_used(self):
        import portrait.selection as SEL
        _, s = self.make_session()
        rows = SEL.photo_rows(s)
        seen = []

        def fake(rgb):
            seen.append(rgb.shape)
            return [{"eyes": 1.0, "smile": 0.1, "mouth": 0.3, "gaze": 0.0, "frown": 0.0,
                     "issues": ["half_mouth"]}]

        rep = SEL.analyze_expressions(self.folder, rows, scorer=fake)
        self.assertEqual((rep["done"], len(seen)), (4, 4))
        rep = SEL.analyze_expressions(self.folder, SEL.photo_rows(s), scorer=fake)
        self.assertEqual((rep["done"], rep["cached"]), (0, 4))
        recs = SEL.recommend(SEL.photo_rows(s))
        self.assertIn("Boca a medias", recs["a.jpg"]["issues"])
        self.assertNotEqual(recs["a.jpg"]["tier"], "pick")


class TestRegistryAndCatalog(unittest.TestCase):
    def test_registered_and_gated(self):
        self.assertEqual(R.load_errors(), {})
        w = R.get("portrait")
        self.assertEqual((w.code, w.grant, w.status), ("WS-PORTRAIT", D.WS_PORTRAIT_ACCESS, R.DEVELOPMENT))
        self.assertEqual((w.requires, w.optional_envs), (("studio", "edits"), ("events", "flow")))
        self.assertTrue(w.functional)
        self.assertIn(w, R.all_workspaces())
        self.assertEqual(w.file_ext, RM.EXT)
        self.assertFalse(R.access(w, EN.Entitlements({})).ok)
        self.assertTrue(R.access(w, EN.Entitlements(None)).ok)
        only_ws = R.access(w, EN.Entitlements({D.WS_PORTRAIT_ACCESS: None}))
        self.assertFalse(only_ws.ok)
        self.assertIn("STUDIO", only_ws.message)
        self.assertEqual(set(R.profile(w)), {"tipo_retrato", "retoque", "tipo_sesion"})

    def test_catalog_rule_included_in_photography(self):
        # decisión de David (15/12/2026): incluido en PF-PHO y PF-ALL, no es un añadido; aún no se vende
        cat = D.catalog_v1()
        self.assertEqual(D.workspace_offer(cat, "WS-PORTRAIT"), {"PF-PHO": "incluido", "PF-ALL": "incluido"})
        self.assertFalse(cat["productos"]["WS-PORTRAIT"]["vendible"])
        pho = EN.Entitlements({g: None for g in D.current_composition(cat, "PF-PHO")["derechos"]})
        self.assertTrue(R.access(R.get("portrait"), pho).ok)
        des = EN.Entitlements({g: None for g in D.current_composition(cat, "PF-DES")["derechos"]})
        self.assertFalse(R.access(R.get("portrait"), des).ok)


class TestView(Tmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        import portrait.view as PV
        self.calls = []

        class Host:
            def open_from_flow(host, env, path):
                self.calls.append((env, path))

            def open_session_file(host, path):
                self.calls.append(("events", path))

        self.v = PV.PortraitView(self.cfg, Host(), QSettings(os.path.join(self.dir, "p.ini"), QSettings.IniFormat))
        self.v.ask = False

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_empty_state(self):
        from PySide6.QtCore import Qt
        self.assertIsNone(self.v.doc)
        self.assertEqual(self.v.pf_list.count(), 10)
        self.assertFalse(self.v.nav.item(1).flags() & Qt.ItemIsEnabled)     # sin sesión: no hay planificación
        self.assertFalse(self.v.nav.item(3).flags() & Qt.ItemIsEnabled)     # selección: sin sesión
        self.assertFalse(self.v.nav.item(4).flags() & Qt.ItemIsEnabled)     # retoque: sin sesión
        self.assertFalse(self.v.nav.item(5).flags() & Qt.ItemIsEnabled)     # luz, color y fondo: sin sesión
        self.assertFalse(self.v.frame.is_locked("delivery"))

    def test_built_with_kit(self):
        from PySide6.QtCore import Qt
        import workspaces.view_kit as VK
        from workspaces import registry as R
        f = self.v.frame
        self.assertIsInstance(f, VK.WorkspaceFrame)
        self.assertEqual(f.keys()[:10], ["panel", "plan", "photos", "selection", "retouch", "light", "assistant",
                                        "delivery", "privacy", "profiles"])
        planned = [w for w, _, st in R.get("portrait").workflows if st == "planned"]
        self.assertEqual(planned, [])                       # el catálogo manda en lo bloqueado
        self.assertTrue(all(f.is_locked(k) for k in planned))
        self.assertEqual(f.current(), "panel")
        self.v.show_section("plan")                     # sin sesión: no se entra
        self.assertEqual(f.current(), "panel")
        self.v.show_section("delivery")                 # tampoco
        self.assertEqual(f.current(), "panel")
        self.v.show_section("profiles")
        self.assertEqual(f.current(), "profiles")
        self.v.create_project("Kit", "studio", "", "")
        self.assertTrue(f.nav.item(1).flags() & Qt.ItemIsEnabled)
        steps = [self.v.steps_row.itemAt(i).widget() for i in range(self.v.steps_row.count())]
        names = {w.objectName() for w in steps if w is not None}
        self.assertTrue(names <= {"step", "stepNext", "stepDone", "stepLine"}, names)
        self.assertIn("stepNext", names)

    def test_no_own_styles(self):
        """Como test_view_kit.TestNoOwnStyles: ni QSS ni colores ni nombres propios (docs/estilo_comun.md §1)."""
        import re
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "portrait", "view.py")
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("setStyleSheet", src)
        code = "\n".join(line.split("#", 1)[0] if not line.lstrip().startswith(("\"", "'")) else line
                         for line in src.splitlines())
        self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}", code))
        self.assertNotRegex(src, r"\bprt[A-Z]\w*")

    def test_full_flow(self):
        doc = self.v.create_project("Book de Ana", "actor_model", "2026-12-20", "Ana")
        self.assertEqual(self.v.name.text(), "Book de Ana")
        self.assertEqual(self.v.tables["shots"].rowCount(), 4)
        self.v.add_item("wardrobe", name="Camisa blanca")
        self.v.l_scheme.setCurrentIndex(self.v.l_scheme.findData("clamshell"))
        self.v._apply_recipe()
        self.assertEqual(self.v.l_table.rowCount(), 2)
        self.assertEqual(self.v.add_references([self.photo("ref.jpg")]), 1)
        self.photo("a.jpg")
        self.v.link_folder(self.src)
        self.assertEqual(self.v.t_sess.rowCount(), 1)
        self.v.t_sess.selectRow(0)
        self.v.open_photo("studio")
        self.assertEqual(self.calls[-1], ("studio", os.path.join(self.src, "a.jpg")))
        self.v.open_in_events()
        self.assertEqual(self.calls[-1][0], "events")
        saved = RS.STORE.load(self.cfg, doc["id"])                          # abrir guarda antes
        self.assertEqual((len(saved["wardrobe"]), saved["lighting"]["scheme"]), (1, "clamshell"))
        self.v.undo()
        self.assertEqual(self.v.doc["sessions"], [])
        self.v._set_type("boudoir")
        self.assertTrue(self.v.doc["privacy"]["sensitive"])
        self.assertIn("sensible", self.v.sens_lbl.text())
        self.v._set_consent("ai", True)
        self.assertTrue(RM.ai_allowed(self.v.doc))
        self.assertGreaterEqual(self.v.pv_log.count(), 2)
        self.v._set_field("date", "2026-13-01")                              # no válida: no cambia
        self.assertEqual(self.v.doc["date"], "2026-12-20")
        self.v.save_now()
        self.assertEqual(RS.STORE.load(self.cfg, doc["id"])["type"], "boudoir")


class TestFraming(unittest.TestCase):
    """El dibujo de cada toma: el plano sale del título y nunca queda un marco vacío."""

    def test_plan_y_dibujo(self):
        import portrait.framing as FR
        import portrait.profiles as RP
        for title, want in (("Headshot comercial (sonrisa)", "head"), ("Plano medio", "half"), ("Cuerpo entero", "full"), ("Perfil", "profile"),
                            ("Plano americano", "knee"), ("Todos juntos", "group"), ("Con la pareja", "pair"), ("Detalle de ojos y labios", "eyes"),
                            ("Primerísimo primer plano", "head"), ("Lo que salga", "half")):
            self.assertEqual(FR.plan_of(title), want, title)
        for key in ("4:5|Plano medio", "16:9|Entorno amplio", "|Sin formato", "0:0|Raro"):
            img = FR.pixmap(key).toImage()
            colors = {img.pixelColor(x, y).name() for x in range(100, 220, 4) for y in range(20, 160, 4) if img.pixelColor(x, y).alpha() > 200}
            self.assertGreater(len(colors), 1, key)


class TestSelectionView(SelTmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        import portrait.view as PV
        self.v = PV.PortraitView(self.cfg, None, QSettings(os.path.join(self.dir, "p.ini"), QSettings.IniFormat))
        self.v.ask = False

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_selection_flow(self):
        import portrait.view as PV
        import ratings as RT
        self.v.create_project("Sel", "studio")
        _, s = self.make_session()
        self.v.link_folder(self.folder)
        self.v.show_section("selection")
        self.assertEqual(self.v.frame.current(), "selection")
        self.assertEqual(self.v.s_grid.count(), 4)
        self.v.s_filter.setCurrentIndex(self.v.s_filter.findData("pick"))
        self.v._sel_fill()
        self.assertEqual(self.v.s_grid.count(), 1)
        self.assertEqual(self.v.accept_suggestions(), 1)
        a = os.path.join(self.folder, "a.jpg")
        self.assertEqual(RT.read(a)["flag"], 1)
        self.assertEqual(self.v._picked, 1)
        self.v.undo()                                                # en la selección deshace la valoración
        self.assertEqual(RT.read(a)["flag"], 0)
        self.v.s_filter.setCurrentIndex(0)
        self.v._sel_fill()
        self.v.s_grid.setCurrentRow(3)
        self.v.apply_marks(None, rating=5, label="blue", client=True)
        d = os.path.join(self.folder, "d.jpg")
        self.assertEqual(RT.read(d), {"rating": 5, "flag": 0, "label": "blue", "client": True})
        self.assertIn("★★★★★", self.v.s_grid.item(3).text())
        self.assertEqual(self.v.doc["sessions"][0]["folder"], self.v._sel_session()["folder"])


class TestRetouch(Tmp):
    def test_levels_preserve_identity_and_texture(self):
        import numpy as np
        import edits_engine as EE
        import portrait.retouch as RTC
        rng = np.random.default_rng(1)
        img = np.clip(0.6 + rng.normal(0, 0.04, (192, 192, 3)), 0, 1).astype(np.float32)
        for level, lv in RTC.LEVELS.items():
            doc = RTC.apply_to_doc(EE.new_doc(), level, [])
            kinds = [l["kind"] for l in doc["layers"]]
            self.assertNotIn("liquify", kinds)
            port = next(l for l in doc["layers"] if l["kind"] == "portrait")
            self.assertEqual((port["iris_color"], port["lip_color"], port["blush"]), ("", "", 0))
            skin = next(l for l in doc["layers"] if l["kind"] == "skin")
            self.assertGreaterEqual(skin["texture"], RTC.TEXTURE_MIN)
            lay = EE.new_layer("skin", amount=skin["amount"], texture=skin["texture"], auto=False,
                               strokes=[[0.5, 0.5, 0.7, 1]])
            kept = RTC.texture_kept(img, EE.apply_skin(img, lay, "t"))
            self.assertGreaterEqual(kept, RTC.TEXTURE_KEEP, level)
        self.assertFalse(RTC.LEVELS["natural"]["blemishes"])

    def test_replace_and_remove_keep_user_layers(self):
        import edits_engine as EE
        import portrait.retouch as RTC
        doc = EE.new_doc()
        mine = EE.add_layer(doc, "text")
        RTC.apply_to_doc(doc, "beauty", [{"tool": "heal", "r": 0.01, "pts": [[0.5, 0.5]], "src": None,
                                          "hard": 0.35, "auto": True}])
        self.assertEqual(RTC.level_of(doc), "beauty")
        self.assertEqual(len(doc["layers"]), 5)
        RTC.apply_to_doc(doc, "natural")
        self.assertEqual((RTC.level_of(doc), len(doc["layers"])), ("natural", 3))
        self.assertEqual(RTC.remove_from_doc(doc), 2)
        self.assertEqual(doc["layers"], [mine])
        with self.assertRaises(ValueError):
            RTC.apply_to_doc(doc, "plastico")

    def test_photo_apply_undo_and_batch(self):
        import edits_engine as EE
        import portrait.retouch as RTC
        a, b = self.photo("a.jpg"), self.photo("b.jpg")
        mine = EE.new_doc()
        EE.add_layer(mine, "text")
        EE.save(self.src, b, mine)
        entries, errors = RTC.apply_many([a, b, os.path.join(self.src, "no.jpg")], "editorial", blemishes=True)
        self.assertEqual((len(entries), len(errors)), (2, 1))
        da = EE.load(self.src, a)
        self.assertTrue(da["_events_override"])
        self.assertEqual(RTC.photo_level(a), "editorial")
        self.assertEqual(len(EE.load(self.src, b)["layers"]), 1 + 3)      # el texto se queda
        before, after = RTC.preview(a, "beauty", 200, blemishes=False)
        self.assertEqual(before.shape, after.shape)
        RTC.undo(entries)
        self.assertIsNone(EE.load(self.src, a))                           # no tenía documento: se quita
        self.assertEqual(EE.load(self.src, b)["layers"], mine["layers"])
        RTC.apply_photo(a, "natural", deliver=False)
        self.assertFalse(EE.load(self.src, a)["_events_override"])
        e = RTC.remove_photo(a)
        self.assertEqual(RTC.photo_level(a), "")
        self.assertIsNone(RTC.remove_photo(a))
        RTC.undo([e])
        self.assertEqual(RTC.photo_level(a), "natural")


class TestRetouchView(SelTmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        import portrait.view as PV
        self.v = PV.PortraitView(self.cfg, None, QSettings(os.path.join(self.dir, "p.ini"), QSettings.IniFormat))
        self.v.ask = False

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_retouch_flow(self):
        import portrait.retouch as RTC
        import portrait.view as PV
        import ratings as RT
        self.v.create_project("Ret", "beauty")
        self.make_session()
        self.v.link_folder(self.folder)
        a = os.path.join(self.folder, "a.jpg")
        RT.write(a, flag=1)
        self.v.show_section("retouch")
        self.assertEqual(self.v.frame.current(), "retouch")
        self.assertEqual(self.v._level(), "beauty")                       # el del tipo de retrato
        self.assertEqual(self.v.r_list.count(), 1)
        self.v._set_level("natural")
        self.assertEqual(self.v.apply_retouch(wait=True), 1)
        self.assertEqual(RTC.photo_level(a), "natural")
        self.assertIn("Natural", self.v.r_list.item(0).text())
        self.assertTrue(any(e["action"] == "retouch" for e in self.v.doc["privacy"]["log"]))
        self.v.undo()
        self.assertEqual(RTC.photo_level(a), "")
        self.v.apply_retouch(wait=True)
        self.assertEqual(self.v.remove_retouch(), 1)
        self.assertEqual(RTC.photo_level(a), "")
        self.v.doc["privacy"]["sensitive"] = True                         # sensible sin consentimiento
        self.assertEqual(self.v.apply_retouch(wait=True), 0)



def synth_face(lit="right", ratio=4.0, triangle=False, catch=(10,), W=600, H=700, fw=260):
    """Cara sintética: malla con los puntos que usa `portrait.lighting` (óvalo, ojos, boca, nariz, iris) y una
    luz plana de un lado con la relación `ratio`; `triangle` = mancha de Rembrandt; `catch` = horas de los
    reflejos en los iris."""
    import math
    import cv2
    import numpy as np
    import portrait.lighting as LT
    cx, cy = W / 2, H / 2 - 20
    pts = np.zeros((478, 2), np.float32)
    ex, d = fw * 0.22, 130.0
    E = np.array([cx, cy - 40.0])
    pts[33], pts[263] = E + [-ex, 0], E + [ex, 0]
    M = E + [0, d]
    pts[61], pts[291] = M + [-50, 0], M + [50, 0]
    pts[234], pts[454], pts[1] = [cx - fw / 2, cy], [cx + fw / 2, cy], E + [0, d * 0.6]
    for k, i in enumerate(LT.FACE_OVAL):
        a = 2 * math.pi * k / len(LT.FACE_OVAL) - math.pi / 2
        pts[i] = [cx + fw / 2 * math.cos(a), cy + fw * 0.68 * math.sin(a)]
    r = 11
    for c_idx, ring in LT.IRIS:
        c = pts[33] if c_idx == 468 else pts[263]
        pts[c_idx] = c
        for j, i in enumerate(ring):
            pts[i] = c + [r * math.cos(j * math.pi / 2), r * math.sin(j * math.pi / 2)]
    img = np.full((H, W, 3), 0.35, np.float32)
    xx = np.mgrid[0:H, 0:W][1].astype(np.float32)
    s = (xx - E[0]) / fw
    hiv, lov = 0.75, 0.75 * (1 / ratio) ** (1 / 2.2)
    val = np.where(s > 0, hiv, lov) if lit == "right" else np.where(s < 0, hiv, lov)
    val = cv2.GaussianBlur(val.astype(np.float32), (0, 0), 6)
    oval = np.zeros((H, W), np.uint8)
    cv2.fillPoly(oval, [np.round(pts[LT.FACE_OVAL]).astype(np.int32)], 1)
    for ch, f in enumerate((1.0, 0.8, 0.7)):
        img[..., ch] = np.where(oval > 0, val * f, img[..., ch])
    if triangle:
        sg = -1 if lit == "right" else 1
        c = E + [sg * 0.2 * fw, 0.45 * d]
        cv2.circle(img, (int(c[0]), int(c[1])), int(0.05 * fw), (hiv, hiv * .8, hiv * .7), -1)
    for c_idx, _ in LT.IRIS:
        c = pts[c_idx]
        cv2.circle(img, (int(c[0]), int(c[1])), r, (0.15, 0.1, 0.08), -1)
        for hh in catch:
            a = math.radians(hh * 30)
            q = c + [0.55 * r * math.sin(a), -0.55 * r * math.cos(a)]
            cv2.circle(img, (int(round(q[0])), int(round(q[1]))), 2, (1, 1, 1), -1)
    return img, pts


class TestLighting(Tmp):
    def test_patterns_from_synthetic_faces(self):
        import portrait.lighting as LT
        cases = (({}, "loop", "right"), ({"triangle": True}, "rembrandt", "right"),
                 ({"ratio": 8}, "split", "right"), ({"lit": "left", "ratio": 2.0}, "loop", "left"),
                 ({"ratio": 1.1, "catch": (11, 6)}, "clamshell", "center"))
        for kw, pattern, side in cases:
            img, pts = synth_face(**kw)
            r = LT.analyze_face(img, pts)
            self.assertEqual((r["pattern"], r["side"]), (pattern, side), kw)
            self.assertTrue(r["explain"])
        img, pts = synth_face(ratio=4.0)
        r = LT.analyze_face(img, pts)
        self.assertAlmostEqual(r["stops"], 2.0, delta=0.3)              # 1:4 = 2 pasos
        cl = r["catchlights"]
        self.assertEqual((cl["count"], cl["main"]["clock"]), (1, 10))
        self.assertIn("Encaja", LT.compare(r, "loop"))
        self.assertIn("Planificado", LT.compare(r, "butterfly"))

    def test_tiny_face_is_honest(self):
        import portrait.lighting as LT
        img, pts = synth_face(W=120, H=140, fw=30)
        r = LT.analyze_face(img, pts)
        self.assertEqual(r["pattern"], "")
        self.assertIn("pequeña", r["explain"][0])

    def test_layers_are_marked_and_separate_from_retouch(self):
        import edits_engine as EE
        import portrait.lighting as LT
        import portrait.retouch as RTC
        img, pts = synth_face()
        res = LT.analyze_face(img, pts)
        doc = RTC.apply_to_doc(EE.new_doc(), "natural", [])
        n_ret = len(doc["layers"])
        LT.apply_to_doc(doc, "fill", res, 50)
        LT.apply_to_doc(doc, "rim", res, 50)
        LT.apply_to_doc(doc, "backdrop", backdrop={"kind": "paper", "shadow": 30})
        LT.apply_to_doc(doc, "fill", res, 75)                            # cambiar = sustituir, no sumar
        self.assertEqual(LT.marks_of(doc), {"fill", "rim", "backdrop"})
        self.assertEqual(len(doc["layers"]), n_ret + 3)
        fill = next(l for l in doc["layers"] if l.get(LT.MARK) == "fill")
        self.assertEqual(fill["p"]["ambient"], 0.0)                     # solo suma luz
        self.assertLess(fill["p"]["x"], 0.5)                             # desde el lado de la sombra (izquierda)
        self.assertIn("Ajuste fotográfico", fill["name"])
        self.assertIn("Simulación", next(l for l in doc["layers"] if l.get(LT.MARK) == "rim")["name"])
        RTC.apply_to_doc(doc, "beauty", [])                              # el retoque no quita la luz
        self.assertEqual(LT.marks_of(doc), {"fill", "rim", "backdrop"})
        LT.remove_from_doc(doc)
        self.assertEqual(LT.marks_of(doc), set())
        self.assertEqual(RTC.level_of(doc), "beauty")
        with self.assertRaises(ValueError):
            LT.apply_to_doc(doc, "fill", {"pattern": ""})               # sin cara no se coloca la luz

    def test_scheme_points(self):
        import portrait.lighting as LT
        pts = LT.scheme_points([{"role": "key", "angle": 45, "power": 1}, {"role": "fill", "angle": -45}])
        self.assertLess(pts[0]["x"], 0)                                  # a la izquierda del sujeto
        self.assertGreater(pts[1]["x"], 0)
        self.assertGreater(pts[0]["y"], 0)                               # del lado de la cámara


class TestBackdrops(Tmp):
    def test_kinds_and_compose(self):
        import numpy as np
        import backdrops as BD
        for k in BD.KINDS:
            a = BD.render(k, 80, 60, {}, seed=2)
            self.assertEqual((a.shape, str(a.dtype)), ((80, 60, 3), "float32"))
            self.assertTrue(0 <= a.min() and a.max() <= 1)
            self.assertTrue(np.array_equal(a, BD.render(k, 80, 60, {}, seed=2)))   # repetible
        for name, kind, p in BD.PRESETS.values():
            BD.params(kind, p)
        with self.assertRaises(ValueError):
            BD.render("nube", 10, 10)
        img = np.full((100, 80, 3), 0.5, np.float32)
        alpha = np.zeros((100, 80), np.float32)
        alpha[30:90, 25:55] = 1
        sh = BD.contact_shadow(alpha, 60, 40)
        self.assertEqual(float(sh[alpha > 0].max()), 0.0)                # nunca sobre el sujeto
        self.assertGreater(float(sh[92:96, 30:50].mean()), float(sh[5:10, 30:50].mean()))   # más abajo
        bg = BD.render("solid", 100, 80, {"color": "#ffffff"})
        out = BD.compose(img, alpha, bg, shadow=60)
        self.assertTrue(np.allclose(out[alpha > 0], 0.5))               # el sujeto no cambia
        self.assertLess(float(out[95, 40, 0]), 1.0)                      # la sombra oscurece el fondo

    def test_edits_background_replace(self):
        import numpy as np
        import edits_engine as EE
        img = np.zeros((90, 90, 3), np.float32)
        img[..., 1] = 1.0                                                # fondo verde (croma)
        img[20:70, 30:60] = (0.8, 0.5, 0.4)
        lay = EE.new_layer("background", mode="replace", detect="color", key_color="#00ff00", tol=20, soft=2,
                           backdrop={"kind": "solid", "color": "#202020"}, shadow=0)
        out, alpha = EE.apply_background(img, lay)
        self.assertIsNone(alpha)
        self.assertTrue(np.allclose(out[5, 5], 0x20 / 255, atol=0.02))  # el fondo nuevo
        self.assertTrue(np.allclose(out[45, 45], (0.8, 0.5, 0.4), atol=0.05))


class TestSkinColor(Tmp):
    def test_solve_and_states(self):
        import numpy as np
        import portrait.skin_color as SC
        raw, tgt = np.array([0.30, 0.18, 0.12]), np.array([0.25, 0.2, 0.15])
        T, G = SC.solve_wb(raw, tgt)
        got = raw * SC._wb(T, G)
        self.assertTrue(np.allclose(got / got[1], tgt / tgt[1], atol=1e-4))
        zero = {"temp": 0, "tint": 0, "exposure": 0}
        self.assertEqual(SC.describe(raw, zero)["state"], "ok")
        self.assertIsNone(SC.correction(SC.describe(raw, zero)))        # dentro de la franja no se toca
        pink = SC.describe(np.array([0.30, 0.15, 0.20]), zero)
        self.assertEqual(pink["state"], "magenta")                       # 353°: el círculo da la vuelta
        green = SC.describe(np.array([0.2, 0.25, 0.08]), zero)
        self.assertEqual(green["state"], "green")
        mild = SC.describe(np.array([0.30, 0.17, 0.16]), zero)
        fix = SC.correction(mild)
        after = SC.describe(np.array(mild["raw"]), fix)
        self.assertEqual(after["state"], "ok")
        self.assertAlmostEqual(after["lab"][0], mild["lab"][0], delta=1.5)   # misma luz
        ref = SC.describe(raw, {"temp": 10, "tint": -5, "exposure": 0.3})
        other = SC.describe(np.array([0.2, 0.15, 0.13]), zero)
        m = SC.match(ref, other, light=True)
        out = SC.describe(np.array(other["raw"]), m)
        self.assertAlmostEqual(out["hue"], ref["hue"], delta=1.0)
        self.assertAlmostEqual(out["lab"][0], ref["lab"][0], delta=1.5)

    def test_apply_undo_keeps_other_studio_settings(self):
        import json
        import ratings as RT
        import portrait.skin_color as SC
        p = self.photo("s.jpg")
        e = SC.apply(p, {"temp": 12, "tint": -3, "exposure": 0.4, "contrast": 99})
        with open(RT.settings_path(p), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"temp": 12, "tint": -3, "exposure": 0.4})   # solo sus claves
        SC.undo([e])
        self.assertFalse(os.path.exists(RT.settings_path(p)))            # no existía: se quita
        RT.write(p, rating=4)
        e = SC.apply(p, {"temp": 5})
        SC.undo([e])
        self.assertEqual(RT.read(p)["rating"], 4)


class TestLightView(SelTmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        import portrait.view as PV
        self.v = PV.PortraitView(self.cfg, None, QSettings(os.path.join(self.dir, "p.ini"), QSettings.IniFormat))
        self.v.ask = False

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_light_flow(self):
        import portrait.lighting as LT
        import ratings as RT
        self.v.create_project("Luz", "studio")
        self.make_session()
        self.v.link_folder(self.folder)
        a = os.path.join(self.folder, "a.jpg")
        RT.write(a, flag=1)
        self.v.show_section("light")
        self.assertEqual(self.v.frame.current(), "light")
        self.assertEqual(self.v.l_list.count(), 1)
        self.assertEqual(self.v.apply_light("backdrop", wait=True), 1)
        self.assertEqual(LT.photo_marks(a), {"backdrop"})
        self.assertTrue(any(e["action"] == "light" for e in self.v.doc["privacy"]["log"]))
        steps = {s["key"]: s["state"] for s in RM.pipeline(self.v.doc, self.v._stats, 0, 0, self.v._lit)}
        self.assertEqual(steps["light"], "done")
        self.v.undo()
        self.assertEqual(LT.photo_marks(a), set())
        self.v.apply_light("backdrop", wait=True)
        self.assertEqual(self.v.remove_light(), 1)
        self.assertEqual(LT.photo_marks(a), set())
        n = len(self.v._light_undo)
        self.assertEqual(self.v.correct_skin(wait=True), 1)              # sin cara: se mira, no cambia nada
        self.assertEqual(len(self.v._light_undo), n)
        if os.path.exists(RT.settings_path(a)):
            with open(RT.settings_path(a), encoding="utf-8") as fh:
                self.assertNotIn("temp", fh.read())
        self.v.doc["privacy"]["sensitive"] = True                         # sensible sin consentimiento
        self.assertEqual(self.v.apply_light("backdrop", wait=True), 0)



class TestAssistant(SelTmp):
    def row(self, name="a.jpg", **kw):
        p = self.photo(name)
        r = {"name": name, "path": p, "faces": 1, "eyes_open": 0.9,
             "marks": {"rating": 0, "flag": 0, "label": "", "client": False}}
        r.update(kw)
        return r

    def test_advise_only_proposes(self):
        import portrait.assistant as AS
        import portrait.skin_color as SC
        import numpy as np
        r = self.row()
        skin = SC.describe(np.array([0.30, 0.15, 0.20]), {"temp": 0, "tint": 0, "exposure": 0})
        m = {"light": {"pattern": "loop", "stops": 3.1, "faces": 1},
             "hints": {"faces": 1, "texts": ["ojeras marcadas"]}, "skin": skin}
        kinds = [g["kind"] for g in AS.advise(r, {"tier": "pick", "why": ["nítida"]}, m, "butterfly", "editorial")]
        self.assertEqual(kinds, ["pick", "retouch", "fill", "skin"])
        self.assertEqual([g["kind"] for g in AS.advise(r, {"tier": "pick"}, m, "split")], ["pick", "retouch", "skin"])
        self.assertEqual([g["kind"] for g in AS.advise(r, {}, m, "", retouched="natural", lit={"fill"})], ["skin"])
        weak = AS.advise(self.row("b.jpg", eyes_open=0.1), {"tier": "maybe"}, None)
        self.assertEqual([g["kind"] for g in weak], ["reject"])
        self.assertIn("no se mueve ni se borra", weak[0]["why"])
        rated = self.row("c.jpg", marks={"rating": 3, "flag": 0, "label": "", "client": False})
        self.assertEqual(AS.advise(rated, {"tier": "pick"}, None), [])   # lo valorado por ti manda
        rejected = self.row("d.jpg", marks={"rating": 0, "flag": -1, "label": "", "client": False})
        self.assertEqual(AS.advise(rejected, {}, m), [])

    def test_accept_and_undo_everything(self):
        import portrait.assistant as AS
        import portrait.lighting as LT
        import portrait.retouch as RTC
        import portrait.skin_color as SC
        import ratings as RT
        r = self.row()
        p = r["path"]
        img, pts = synth_face()
        res = LT.analyze_face(img, pts)
        sugs = [AS._sug(r, "pick", ""), AS._sug(r, "retouch", "", level="natural"),
                AS._sug(r, "skin", "", temp=7, tint=-2, exposure=0.1)]
        done, errors = AS.apply_many(sugs[:1] + sugs[2:])
        self.assertEqual(errors, [])
        self.assertEqual((RT.read(p)["flag"], SC.studio_settings(p)["temp"]), (1, 7))
        import unittest.mock as mock
        with mock.patch.object(LT, "analyze_photo", return_value=res):
            e = AS.apply(AS._sug(r, "fill", "", amount=50))
        done.append(e)
        self.assertEqual(LT.photo_marks(p), {"fill"})
        with mock.patch.object(RTC, "base_image", return_value=img):
            done.append(AS.apply(sugs[1]))
        self.assertEqual(RTC.photo_level(p), "natural")
        AS.undo(done)
        self.assertEqual((RT.read(p)["flag"], RTC.photo_level(p), LT.photo_marks(p)), (0, "", set()))
        self.assertFalse(os.path.exists(RT.settings_path(p)))
        with self.assertRaises(ValueError):
            AS.apply(dict(sugs[0], kind="borrar"))

    def test_cache_and_dismiss(self):
        import portrait.assistant as AS
        doc, s = self.make_session()
        import portrait.selection as SEL
        rows = SEL.photo_rows(s)
        calls = []
        orig = AS.measure
        AS.measure = lambda path, max_px=1600: calls.append(path) or {"light": {"faces": 0, "pattern": ""}}
        try:
            data = AS.measure_many(self.folder, rows)
            self.assertEqual(len(calls), 4)
            AS.measure_many(self.folder, rows)
            self.assertEqual(len(calls), 4)                              # en caché por firma
        finally:
            AS.measure = orig
        sugs = AS.suggestions(rows, SEL.recommend(rows), data)
        self.assertTrue(sugs)
        ids = [sugs[0]["id"]]
        self.assertEqual(AS.dismiss(self.folder, ids), ids)
        self.assertNotIn(ids[0], [g["id"] for g in AS.suggestions(rows, SEL.recommend(rows), AS.load(self.folder))])
        AS.undismiss(self.folder, ids)
        self.assertIn(ids[0], [g["id"] for g in AS.suggestions(rows, SEL.recommend(rows), AS.load(self.folder))])


class TestAssistantView(SelTmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        import portrait.view as PV
        self.v = PV.PortraitView(self.cfg, None, QSettings(os.path.join(self.dir, "p.ini"), QSettings.IniFormat))
        self.v.ask = False

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_assistant_flow(self):
        from PySide6.QtCore import Qt
        import portrait.assistant as AS
        import ratings as RT
        self.v.create_project("Asis", "studio")
        self.make_session()
        self.v.link_folder(self.folder)
        orig = AS.measure
        AS.measure = lambda path, max_px=1600: {"light": {"faces": 0, "pattern": ""}}
        try:
            self.v.show_section("assistant")
            self.assertEqual(self.v.frame.current(), "assistant")
            self.assertTrue(self.v.review_assistant(wait=True))
        finally:
            AS.measure = orig
        kinds = {g["photo"]: g["kind"] for g in self.v._a_sugs}
        self.assertEqual(kinds.get("a.jpg"), "pick")
        a = os.path.join(self.folder, "a.jpg")
        self.v.a_list.clearSelection()
        for i in range(self.v.a_list.count()):
            it = self.v.a_list.item(i)
            it.setCheckState(Qt.Checked if it.data(Qt.UserRole) == "a.jpg:pick" else Qt.Unchecked)
        self.assertEqual(self.v.accept_assistant(wait=True), 1)
        self.assertEqual(RT.read(a)["flag"], 1)
        self.assertTrue(any(e["action"] == "assistant" for e in self.v.doc["privacy"]["log"]))
        self.assertNotIn("a.jpg:pick", [g["id"] for g in self.v._a_sugs])   # ya elegida: no se repite
        self.v.undo()
        self.assertEqual(RT.read(a)["flag"], 0)
        self.v.doc["privacy"]["sensitive"] = True                         # sensible sin consentimiento
        self.assertFalse(self.v.review_assistant(wait=True))


if __name__ == "__main__":
    unittest.main()
