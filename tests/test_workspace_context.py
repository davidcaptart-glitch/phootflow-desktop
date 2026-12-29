"""WORKSPACE CONTEXT ENGINE, fase 1: destinos, señales y lo que abre cada licencia (sin Qt, sin red)."""
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import session_setup as SS  # noqa: E402
from workspace_context import model as M  # noqa: E402
from workspace_context import targets as T  # noqa: E402
from workspaces import registry as R  # noqa: E402


def ent_of(*products) -> EN.Entitlements:
    cat = D.catalog_v1()
    grants = {}
    for p in products:
        for g in D.current_composition(cat, p)["derechos"]:
            grants[g] = None
    return EN.Entitlements(grants)


class ModelTest(unittest.TestCase):
    def test_linking_words_say_nothing(self):
        """«Torneo de primavera» no es una celebración porque lleve «de»."""
        from workspace_context import model as MD, targets as TG
        for t in TG.all_targets():
            self.assertFalse(set(t.signals.keywords) & MD.EMPTY, t.id)

    def test_normalize(self):
        self.assertEqual(M.normalize("Cumpleaños_Lucía-2026"), "cumpleanos lucia 2026")
        self.assertEqual(M.words("Boda  boda BODA Ana"), ("boda", "ana"))
        self.assertEqual(M.normalize(None), "")

    def test_signals_build_and_merge(self):
        a = M.Signals.build("Fútbol liga", scenes=("Deporte",), exts=(".PFX", ""), objects=("pelota",))
        self.assertEqual(a.keywords, ("futbol", "liga"))
        self.assertEqual(a.exts, (".pfx",))
        b = a.merged(M.Signals.build(["liga", "Partido"], weight=2))
        self.assertEqual(b.keywords, ("futbol", "liga", "partido"))
        self.assertEqual(b.weight, 2.0)
        self.assertEqual(b.to_dict()["scenes"], ["Deporte"])


class TargetsTest(unittest.TestCase):
    def test_all_families_come_from_what_exists(self):
        ids = {t.id for t in T.all_targets()}
        for env in D.ENVIRONMENTS:
            self.assertIn(T.env_id(env), ids)
        for st in SS.TYPES:
            self.assertEqual(T.session_id(st.key) in ids, st.key != SS.AUTO)
        for w in R.catalog():
            self.assertIn(T.ws_id(w.id), ids)
        self.assertEqual(len(ids), len(T.all_targets()), "ids repetidos")

    def test_env_exts_match_their_modules(self):
        import fashion_doc
        import flow_model
        import session_file
        import vector_model
        from forms import kinds as forms_kinds
        from forms import importer
        from render3d import scene_doc
        self.assertEqual(T.ENV_EXTS, {"events": (session_file.EXT,), "vector": (vector_model.EXT,),
                                      "flow": (flow_model.EXT,), "fashion": (fashion_doc.EXT,),
                                      "render": (scene_doc.EXT, ".glb", ".obj"), "forms": (*forms_kinds.ALL, *importer.extensions()), "sculpt": (".pfsculpt",)})

    def test_open_is_what_the_shell_understands(self):
        for t in T.all_targets():
            if t.kind == M.WORKSPACE:
                self.assertEqual(t.open, R.get(t.workspace).env)
            else:
                self.assertIn(t.open, D.APP_ENVIRONMENTS)

    def test_session_types_have_signals(self):
        for t in T.session_targets():
            self.assertTrue(t.signals.keywords, t.id)
            self.assertEqual(t.signals.scenes, (SS.BY_KEY[t.session_type].style,))
        self.assertIn("pelota", T.get("events:deporte").signals.objects)

    def test_workspace_signals_from_registry(self):
        t = T.get("ws:tattoo")
        self.assertIn("tatuaje", t.signals.keywords)
        self.assertIn(".pftattoo", t.signals.exts)
        # el perfil por defecto que apunta a un tipo de sesión añade su escena
        self.assertIn("Discoteca / noche", T.get("ws:nightlife").signals.scenes)


class DiscoverTest(unittest.TestCase):
    def test_no_license_opens_nothing(self):
        d = T.discover(EN.Entitlements({}))
        self.assertEqual([t.id for t in d.available], ["env:render", "env:forms", "env:sculpt"])      # los 3D son de todos (D-193)
        self.assertTrue(all(not a.ok and a.message for a in d.locked + d.planned))

    def test_full_license(self):
        d = T.discover(EN.Entitlements(None))
        ids = set(d.ids())
        self.assertTrue({T.env_id(e) for e in D.ENVIRONMENTS} <= ids)
        self.assertIn("events:disco", ids)
        for w in R.catalog():
            self.assertEqual(T.ws_id(w.id) in ids, w.functional, w.id)
        self.assertEqual(d.locked, [])

    def test_planned_are_never_available(self):
        for ent in (EN.Entitlements(None), ent_of("PF-ALL"), EN.Entitlements({})):
            d = T.discover(ent)
            for a in d.planned:
                self.assertNotIn(a.target.id, d.ids())
                self.assertFalse(R.get(a.target.workspace).functional)

    def test_photography_license(self):
        d = T.discover(ent_of("PF-PHO"))
        ids = set(d.ids())
        self.assertTrue({"env:events", "env:studio", "env:edits", "events:boda"} <= ids)
        self.assertNotIn("env:graphics", ids)
        locked = {a.target.id: a for a in d.locked}
        self.assertIn("env:graphics", locked)
        self.assertIn("GRAPHICS", locked["env:graphics"].message)
        self.assertEqual(locked["env:graphics"].missing, [D.GRAPHICS])
        self.assertIn("ws:tattoo", locked)   # existe pero la licencia no lo incluye
        self.assertIn("TATTOO STUDIO", locked["ws:tattoo"].message)

    def test_design_license_has_no_session_types(self):
        d = T.discover(ent_of("PF-DES"))
        self.assertFalse(any(i.startswith("events:") for i in d.ids()))
        self.assertIn("env:vector", d.ids())

    def test_stand_in_is_the_events_session_type(self):
        """Decisión del 15/12/2026: mientras NIGHTLIFE, SPORTS… no se puedan abrir, su tipo de Events."""
        d = T.discover(ent_of("PF-PHO"))
        for w in R.catalog():
            st = R.profile(w).get("tipo_sesion")
            if w.functional or not st or st == "auto":
                continue
            sub = d.stand_in(T.ws_id(w.id))
            self.assertIsNotNone(sub, w.id)
            self.assertEqual(sub.id, T.session_id(st))
        # sin Events no hay sustituto
        self.assertIsNone(T.discover(ent_of("PF-DES")).stand_in("ws:nightlife"))
        # un workspace sin tipo de sesión no tiene sustituto
        self.assertIsNone(d.stand_in("ws:signage"))

    def test_expired_grant(self):
        ent = EN.Entitlements({D.EVENTS: 1000.0})
        self.assertIn("env:events", T.discover(ent, ahora=999.0).ids())
        self.assertNotIn("env:events", T.discover(ent, ahora=1001.0).ids())

    def test_json(self):
        import json
        json.dumps(T.discover(ent_of("PF-ALL")).to_dict())


class NewWorkspaceTest(unittest.TestCase):
    """Un workspace nuevo entra en los destinos solo con registrarse: el motor no cambia."""

    def setUp(self):
        R.load_builtin()
        self.ws = R.register(R.Workspace(
            id="pruebacontexto", name="PRUEBA STUDIO", icon="star", tip="Solo para las pruebas.",
            grant="workspace.pruebacontexto.access", product="WS-PRUEBACONTEXTO", requires=("events",),
            keywords="Cetrería halcón", status=R.PLANNED,
            config_schema={"tipo_sesion": {"type": "choice", "label": "Tipo", "default": "exterior",
                                           "choices": ["auto", "exterior"]}},
            extra={"context": {"scenes": ["Exterior / paisaje"], "objects": ["ave"], "weight": 1.5}}))

    def tearDown(self):
        R._REGISTRY.pop("pruebacontexto", None)

    def test_registered_workspace_is_a_target(self):
        t = T.get("ws:pruebacontexto")
        self.assertIsNotNone(t)
        self.assertEqual(t.signals.keywords[:2], ("cetreria", "halcon"))
        self.assertIn("ave", t.signals.objects)
        self.assertEqual(t.signals.weight, 1.5)
        d = T.discover(EN.Entitlements(None))
        self.assertNotIn("ws:pruebacontexto", d.ids())
        self.assertEqual(d.stand_in("ws:pruebacontexto").id, "events:exterior")


class NoQtTest(unittest.TestCase):
    def test_imports_without_qt(self):
        code = ("import sys, entitlements as EN, workspace_context.targets as T; "
                "T.discover(EN.Entitlements(None)); "
                "assert not any(m.startswith('PySide6') for m in sys.modules), 'carga Qt'")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        r = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()


# ====================================================================== fase 2: señales y recomendación
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402

from workspace_context import recommend as RC  # noqa: E402
from workspace_context import signals as S  # noqa: E402

PHO_ONLY = {D.EVENTS: None, D.STUDIO: None, D.EDITS: None}


def _disc(grants=None):
    return T.discover(EN.Entitlements(grants))


class _Folder(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def folder(self, name, n=40, ext=".jpg", docs=(), parent=""):
        d = os.path.join(self.root, parent, name) if parent else os.path.join(self.root, name)
        os.makedirs(d)
        for i in range(n):
            open(os.path.join(d, f"IMG_{i:04d}{ext}"), "wb").close()
        for x in docs:
            open(os.path.join(d, x), "wb").close()
        return d

    def analysis(self, folder, rows):
        wd = os.path.join(folder, "Editadas", ".phootflow")
        os.makedirs(wd, exist_ok=True)
        with open(os.path.join(wd, S.ANALYSIS), "w", encoding="utf-8") as f:
            json.dump({f"IMG_{i:04d}.jpg": {"sig": "x", "data": r} for i, r in enumerate(rows)}, f)

    def rec(self, folder, grants=None, **kw):
        return RC.recommend(S.collect(folder, deep=kw.pop("deep", False)), _disc(grants), **kw)


class SignalsTest(_Folder):
    def test_names_files_and_twins(self):
        d = self.folder("Boda Ana_y-Luis", n=0, parent="2026 Clientes")
        for i in range(5):
            for ext in (".ARW", ".JPG"):
                open(os.path.join(d, f"DSC{i}{ext}"), "wb").close()
        open(os.path.join(d, "logo.pfvector"), "wb").close()
        sig = S.collect(d, deep=False)
        self.assertEqual(sig.name_words, ("boda", "ana", "y", "luis"))
        self.assertIn("clientes", sig.parent_words)
        self.assertEqual(sig.n_photos, 5)       # un RAW con su JPG gemelo es una foto
        self.assertEqual(sig.n_raw, 5)
        self.assertEqual(sig.docs, {".pfvector": 1})

    def test_description_and_tags_count_as_name(self):
        sig = S.collect(self.folder("Sesion 12"), deep=False, description="Partido de liga", tags=("Fútbol",))
        self.assertIn("futbol", sig.name_words)

    def test_analysis_distribution(self):
        d = self.folder("x", n=4)
        self.analysis(d, [
            {"scene_ai": {"Deporte": 0.8, "Boda": 0.2}, "objects": [["pelota", 0.6, 0, 0, 1, 1]], "face_boxes": []},
            {"scene_ai": {"Deporte": 0.7, "Boda": 0.3}, "objects": [["pelota", 0.1, 0, 0, 1, 1]],
             "face_boxes": [[0, 0, 1, 1]]},
            {"scene_ai": {"Deporte": 0.4, "Boda": 0.6}, "objects": []},
            {"scene_ai": {}},
            "dañado",
        ])
        sig = S.collect(d, deep=False)
        self.assertEqual(sig.analyzed, 4)
        self.assertAlmostEqual(sig.scenes["Deporte"], 2 / 3, places=2)
        self.assertEqual(sig.objects, {"pelota": 0.25})   # la de 0,1 no llega a OBJ_MIN
        self.assertEqual(sig.faces, 0.25)

    def test_broken_analysis_is_ignored(self):
        d = self.folder("x", n=2)
        wd = os.path.join(d, "Editadas", ".phootflow")
        os.makedirs(wd)
        with open(os.path.join(wd, S.ANALYSIS), "w", encoding="utf-8") as f:
            f.write("{roto")
        self.assertEqual(S.collect(d, deep=False).analyzed, 0)

    def test_exif_sample(self):
        from PIL import Image
        d = self.folder("x", n=0)
        for i, (w, h) in enumerate([(60, 40), (40, 60), (40, 60)]):
            ex = Image.Exif()
            ex[0x010F], ex[0x0110] = "SONY", "ILCE-6700"
            ex[0x8769] = {0x8827: 6400, 0x920A: (300, 1), 0x9003: f"2026:06:0{i + 1} 22:00:00"}
            Image.new("RGB", (w, h)).save(os.path.join(d, f"p{i}.jpg"), exif=ex)
        sig = S.collect(d, deep=True)
        self.assertEqual(sig.sampled, 3)
        self.assertEqual(sig.cameras, ["SONY ILCE-6700"])
        self.assertEqual(sig.days, 3)
        self.assertEqual(sig.iso, 6400)
        self.assertEqual(sig.focal, 300)
        self.assertAlmostEqual(sig.portrait_share, 2 / 3, places=2)

    def test_nothing_is_written(self):
        d = self.folder("Boda", n=3)
        before = sorted(os.listdir(d))
        S.collect(d)
        self.assertEqual(sorted(os.listdir(d)), before)

    def test_missing_folder(self):
        sig = S.collect(os.path.join(self.root, "no-existe"))
        self.assertEqual((sig.n_photos, sig.analyzed), (0, 0))

    def test_fast_with_2000_files(self):
        d = self.folder("Sesion grande", n=2000, ext=".arw")
        t0 = time.thread_time()                       # lo que gasta esto, no el reloj: con el PC cargado no vale
        sig = S.collect(d, deep=False)
        RC.recommend(sig, _disc())
        self.assertLess(time.thread_time() - t0, 0.3 + 0.7 * bool(os.environ.get("CI")))
        self.assertEqual(sig.n_photos, 2000)

    def test_with_ai(self):
        sig = S.with_ai(S.FolderSignals("x"), [{"Deporte": 0.9, "Boda": 0.1}] * 3 + [{"Boda": 0.7}])
        self.assertEqual((sig.ai_n, sig.ai["Deporte"]), (4, 0.75))


class RecommendTest(_Folder):
    def test_name_picks_the_session_type_with_photography_license(self):
        r = self.rec(self.folder("Liga futbol jornada 3"), PHO_ONLY)
        self.assertEqual(r.target.id, "events:deporte")
        self.assertEqual(r.source, "nombre")
        self.assertGreaterEqual(r.confidence, RC.SUGGEST_MIN)
        self.assertTrue(any("futbol" in x for x in r.reasons))
        self.assertFalse(r.auto)                   # nunca solo por el nombre

    def test_stand_in_for_a_workspace_that_cannot_open(self):
        """SPORTS sigue sin vista: lo suyo pasa a Events · Deporte."""
        if R.get("sports").functional:
            self.skipTest("SPORTS ya tiene vista")
        r = self.rec(self.folder("Campeonato dorsales"), PHO_ONLY)  # «dorsal» solo lo declara SPORTS
        self.assertEqual(r.target.id, "events:deporte")
        self.assertEqual(r.stands_in_for, "ws:sports")
        self.assertTrue(any("SPORTS" in x for x in r.reasons))

    def test_available_workspace_wins_over_its_session_type(self):
        avail = [w for w in R.catalog() if w.functional and R.profile(w).get("tipo_sesion") not in (None, "auto")]
        if not avail:
            self.skipTest("ningún workspace funcional con tipo de sesión")
        ws = avail[0]
        st = SS.BY_KEY[R.profile(ws).get("tipo_sesion")]
        word = next(w for w in M.words(st.keywords) if w in T.get(T.ws_id(ws.id)).signals.keywords)
        r = self.rec(self.folder(f"{word} 2026"))
        self.assertEqual(r.target.id, T.ws_id(ws.id))
        self.assertIn(T.session_id(st.key), [s.target.id for s in r.alternatives])
        # el workspace y su tipo de sesión no compiten: la confianza no baja por tenerlos a los dos
        self.assertGreaterEqual(r.confidence, RC.SUGGEST_MIN)

    def test_no_license_no_recommendation(self):
        r = self.rec(self.folder("Boda"), {})
        self.assertIsNone(r.target)
        self.assertEqual(r.alternatives, [])

    def test_photos_alone_recommend_nothing(self):
        r = self.rec(self.folder("DSC varios"))
        self.assertIsNone(r.target)

    def test_unavailable_without_stand_in_is_reported_not_opened(self):
        ws = next((w for w in R.catalog() if not w.functional and not T._ws_session_type(w)
                   and w.keywords), None)
        if ws is None:
            self.skipTest("todos los workspaces tienen vista o sustituto")
        word = T.get(T.ws_id(ws.id)).signals.keywords[0]
        r = self.rec(self.folder(word, n=0))
        self.assertNotEqual(getattr(r.target, "id", ""), T.ws_id(ws.id))
        self.assertIn(T.ws_id(ws.id), [m["target"] for m in r.missed])
        self.assertTrue(all(m["message"] for m in r.missed))

    def test_locked_workspace_is_reported(self):
        r = self.rec(self.folder("Tatuaje brazo", n=0), PHO_ONLY)
        self.assertIsNone(r.target)
        miss = {m["target"]: m for m in r.missed}
        self.assertIn("ws:tattoo", miss)
        self.assertIn("TATTOO STUDIO", miss["ws:tattoo"]["message"])

    def test_documents_point_to_their_environment(self):
        r = self.rec(self.folder("Encargo", n=0, docs=("a.pfvector", "b.pfvector")))
        self.assertEqual(r.target.id, "env:vector")
        self.assertEqual(r.source, "archivos")

    def test_analysis_beats_nothing(self):
        d = self.folder("Sesion 0042")
        self.analysis(d, [{"scene_ai": {"Discoteca / noche": 0.9, "Boda": 0.1}}] * 30
                      + [{"scene_ai": {"Boda": 0.9}}] * 3)
        r = self.rec(d, PHO_ONLY)
        self.assertEqual(r.target.id, "events:disco")
        self.assertEqual(r.source, "análisis")

    def test_ai_level_is_optional_and_never_auto(self):
        d = self.folder("Sesion 0043")
        sig = S.with_ai(S.collect(d, deep=False), [{"Deporte": 0.9}] * 14 + [{"Boda": 0.9}] * 2)
        r = RC.recommend(sig, _disc(PHO_ONLY))
        self.assertEqual(r.target.id, "events:deporte")
        self.assertEqual(r.source, "ia")
        self.assertFalse(r.auto)

    def test_tele_and_high_iso_help_but_alone_do_not_decide(self):
        sig = S.collect(self.folder("Carpeta 0044"), deep=False)
        sig.focal = 400
        self.assertIsNone(RC.recommend(sig, _disc(PHO_ONLY)).target)

    def test_rule_evidence_and_auto(self):
        from workspace_context.model import Evidence
        d = self.folder("Sesion 0045")
        r = self.rec(d, PHO_ONLY, extra=[Evidence("events:retrato", "regla", 1.0, "Regla «Retratos»")])
        self.assertEqual(r.target.id, "events:retrato")
        self.assertEqual(r.source, "regla")
        self.assertTrue(r.auto)
        self.assertEqual(r.reasons[0], "Regla «Retratos»")

    def test_saved_project_context_wins(self):
        d = self.folder("Liga futbol")
        r = self.rec(d, PHO_ONLY, saved="env:studio")
        self.assertEqual((r.target.id, r.source, r.auto, r.confidence), ("env:studio", "proyecto", True, 1.0))

    def test_saved_target_not_allowed_anymore(self):
        d = self.folder("Liga futbol")
        r = self.rec(d, PHO_ONLY, saved="env:vector")   # ya no está en la licencia: se recomienda como siempre
        self.assertEqual(r.target.id, "events:deporte")
        r = self.rec(d, PHO_ONLY, saved="ws:no-existe")
        self.assertEqual(r.target.id, "events:deporte")

    def test_saved_planned_workspace_uses_its_stand_in(self):
        if R.get("sports").functional:
            self.skipTest("SPORTS ya tiene vista")
        r = self.rec(self.folder("x"), PHO_ONLY, saved="ws:sports")
        self.assertEqual((r.target.id, r.stands_in_for, r.auto), ("events:deporte", "ws:sports", True))

    def test_json(self):
        r = self.rec(self.folder("Boda Ana"))
        json.dumps(r.to_dict())
        json.dumps(r.signals)

    def test_recommend_folder_shortcut(self):
        r = RC.recommend_folder(self.folder("Concierto"), EN.Entitlements(PHO_ONLY), deep=False)
        self.assertEqual(r.target.id, "events:disco")   # con licencia de fotografía, NIGHTLIFE no entra

    def test_match(self):
        self.assertTrue(RC._match("bodas", "boda"))
        self.assertTrue(RC._match("futbolistas", "futbol"))
        self.assertFalse(RC._match("dj", "djembe"))
        self.assertFalse(RC._match("bo", "boda"))
