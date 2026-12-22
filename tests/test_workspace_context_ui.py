"""WORKSPACE CONTEXT ENGINE, fase 3: selector contextual en «Abrir carpeta» (Qt offscreen, sin fotos reales)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication  # noqa: E402

qapp = QApplication.instance() or QApplication([])

import app as A  # noqa: E402
import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import session_presets as SP  # noqa: E402
import session_setup as SS  # noqa: E402
import workspace_context_ui as WCU  # noqa: E402
from workspace_context import signals as S  # noqa: E402
from workspace_context import targets as T  # noqa: E402

PHO = EN.Entitlements({D.EVENTS: None, D.STUDIO: None, D.EDITS: None})
DES = EN.Entitlements({D.GRAPHICS: None, D.VECTOR: None})
ALL = EN.Entitlements(None)


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        # La memoria de elecciones aprende también de las dos carpetas de arriba: que no sean las temporales
        self.root = os.path.join(self.tmp, "00", "00")
        os.makedirs(self.root)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def folder(self, name, n=40):
        d = os.path.join(self.root, name)
        os.makedirs(d)
        for i in range(n):
            open(os.path.join(d, f"IMG_{i:04d}.jpg"), "wb").close()
        return d


class PickerTest(_Base):
    def test_recommended_is_preselected(self):
        p = WCU.ContextPicker(self.folder("Liga futbol"), PHO, deep=False)
        self.assertEqual(p.rec.target.id, "events:deporte")
        self.assertEqual(p.selected().id, "events:deporte")
        self.assertIsNotNone(p.card)

    def test_only_what_the_license_opens(self):
        p = WCU.ContextPicker(self.folder("Boda"), PHO, deep=False)
        allowed = set(T.discover(PHO).ids())
        self.assertEqual(set(p.buttons), allowed)
        self.assertNotIn("env:graphics", p.buttons)
        self.assertFalse(any(i.startswith("ws:") for i in p.buttons))

    def test_no_clues_keeps_events_as_before(self):
        p = WCU.ContextPicker(self.folder("DSC varios"), PHO, deep=False)
        self.assertIsNone(p.rec.target)
        self.assertIsNone(p.card)
        self.assertEqual(p.selected().id, "env:events")

    def test_without_events_nothing_is_forced(self):
        p = WCU.ContextPicker(self.folder("DSC varios"), DES, deep=False)
        self.assertIsNone(p.selected())

    def test_select_and_signal(self):
        p = WCU.ContextPicker(self.folder("Boda"), PHO, deep=False)
        got = []
        p.chosen.connect(got.append)
        self.assertTrue(p.select("env:studio"))
        self.assertEqual(p.selected().id, "env:studio")
        self.assertEqual(got[-1].id, "env:studio")
        self.assertFalse(p.select("env:vector"))       # no está en la licencia

    def test_missed_is_said(self):
        p = WCU.ContextPicker(self.folder("Tatuaje brazo", n=0), PHO, deep=False)
        self.assertIn("ws:tattoo", [m["target"] for m in p.rec.missed])
        texts = [w.text() for w in p.findChildren(A.QLabel)]
        self.assertTrue(any("TATTOO STUDIO encajaría" in t for t in texts))

    def test_deep_result_updates_until_the_user_picks(self):
        d = self.folder("Carpeta 7")
        p = WCU.ContextPicker(d, PHO, deep=False)
        self.assertIsNone(p.rec.target)
        sig = S.with_ai(S.collect(d, deep=False), [{"Deporte": 0.9}] * 10)   # como si llegara del hilo
        p._deep_done(sig)
        self.assertEqual(p.selected().id, "events:deporte")
        # si el usuario ya eligió, lo que llega después no lo cambia
        p2 = WCU.ContextPicker(d, PHO, deep=False)
        p2.select("env:studio")
        p2._deep_done(sig)
        self.assertEqual(p2.selected().id, "env:studio")

    def test_deep_thread_runs(self):
        p = WCU.ContextPicker(self.folder("Boda"), PHO, deep=True)
        self.assertTrue(hasattr(p, "_bridge"))

    def test_confidence_text(self):
        p = WCU.ContextPicker(self.folder("Liga futbol"), PHO, deep=False)
        self.assertIn("por el nombre de la carpeta", WCU.confidence_text(p.rec))


class ModeDialogTest(_Base):
    def test_open_session_type(self):
        dlg = A.ModeDialog(None, self.folder("Concierto"), PHO)
        self.assertTrue(dlg.b_open.text().startswith("Abrir en Events"))
        dlg._open()
        self.assertEqual((dlg.choice, dlg.session_type()), ("events", "disco"))

    def test_open_other_target(self):
        dlg = A.ModeDialog(None, self.folder("Concierto"), PHO)
        dlg.picker.select("env:edits")
        self.assertEqual(dlg.b_open.text(), "Abrir en Edits")
        dlg._open()
        self.assertEqual((dlg.choice, dlg.session_type()), ("edits", ""))

    def test_available_workspace(self):
        if not any(t.id == "ws:nightlife" for t in T.discover(ALL).available):
            self.skipTest("NIGHTLIFE sin vista")
        dlg = A.ModeDialog(None, self.folder("Concierto"), ALL)
        dlg._open()
        self.assertEqual(dlg.choice, "ws:nightlife")

    def test_double_click_opens(self):
        dlg = A.ModeDialog(None, self.folder("Liga futbol"), PHO)
        dlg.picker.activated.emit(dlg.picker.rec.target)
        self.assertEqual(dlg.result(), A.QDialog.Accepted)
        self.assertEqual(dlg.choice, "events")

    def test_nothing_selected_cannot_open(self):
        dlg = A.ModeDialog(None, self.folder("DSC"), DES)
        self.assertFalse(dlg.b_open.isEnabled())
        dlg._open()
        self.assertEqual(dlg.choice, "")


class _Events:
    def __init__(self, out):
        self._out, self.applied, self.setup, self.opened = out, [], 0, None
        self.src = A.QLineEdit()

    def open_session(self, d, preset=None):
        self.opened = (d, preset)

    def out_dir(self):
        return self._out

    def snapshot(self):
        return {"style": "Cumpleaños / fiesta", "quality": 90, "cloud": "drive"}

    def apply_snapshot(self, v):
        self.applied.append(dict(v))

    def open_setup(self, start=False):
        self.setup += 1

    def apply_preset(self, name):
        self.applied.append({"preset": name})

    def save(self):
        pass


class _Host:
    def __init__(self, out):
        self.events, self.switched, self.folder = _Events(out), [], ""
        self.studio = self.edits = type("V", (), {"open_folder": lambda self, d: None})()

    def _can_enter(self, choice):
        return True

    def switch(self, env, quiet=False):
        self.switched.append(env)
        return True

    def _note_use(self, folder, choice, session_type="", profile=""):
        A.Shell._note_use(self, folder, choice, session_type, profile)


class OpenFolderInTest(_Base):
    def _run(self, choice, preset, st):
        h = _Host(os.path.join(self.root, "salida"))
        A.Shell.open_folder_in(h, self.folder("x"), choice, preset, st)
        qapp.processEvents()
        return h

    def test_new_session_gets_the_type_and_what_it_proposes(self):
        h = self._run("events", SP.KEEP, "disco")
        v = h.events.applied[-1]
        self.assertEqual(v["style"], SS.BY_KEY["disco"].style)
        self.assertEqual(v["look"], "Vivo")             # lo que propone «Discoteca / noche»
        self.assertEqual(v["cloud"], "drive")           # y no toca lo demás
        self.assertEqual(h.events.setup, 1)
        self.assertEqual(h.switched, ["events"])

    def test_with_a_preset_only_the_type(self):
        h = self._run("events", "Boda", "deporte")
        self.assertEqual(h.events.applied[-1], {"style": SS.BY_KEY["deporte"].style})

    def test_saved_session_is_not_touched(self):
        h = _Host(os.path.join(self.root, "salida"))
        wd = os.path.join(h.events.out_dir(), ".phootflow")
        os.makedirs(wd)
        open(os.path.join(wd, "analisis.json"), "w").close()
        A.Shell.open_folder_in(h, self.folder("x"), "events", SP.KEEP, "disco")
        qapp.processEvents()
        self.assertEqual(h.events.applied, [])
        self.assertEqual(h.events.setup, 0)

    def test_workspace_goes_through_switch(self):
        h = self._run("ws:nightlife", SP.KEEP, "")
        self.assertEqual(h.switched, ["ws:nightlife"])
        self.assertEqual(h.events.src.text(), os.path.join(self.root, "x"))


class ProjectContextTest(_Base):
    """Fase 4: la carpeta recuerda dónde se trabajó (contexto.json) sin copiar nada."""

    def test_note_and_current(self):
        from workspace_context import project as PC
        d = self.folder("Boda")
        before = sorted(os.listdir(d))
        self.assertEqual(PC.current(d), "")
        self.assertTrue(PC.note_use(d, "events:boda", now="2026-12-15T10:00:00"))
        self.assertTrue(PC.note_use(d, "env:graphics", now="2026-12-15T11:00:00"))
        self.assertEqual(PC.current(d), "env:graphics")
        PC.note_use(d, "events:boda", now="2026-12-16T09:00:00")
        PC.note_use(d, "env:events", now="2026-12-16T10:00:00")      # volver a Events no pierde el tipo
        self.assertEqual(PC.current(d), "events:boda")
        u = PC.used(d)
        self.assertEqual([x["target"] for x in u], ["events:boda", "env:graphics"])
        self.assertEqual(u[0]["n"], 2)
        # solo se añade .phootflow/contexto.json: las fotos siguen igual
        self.assertEqual(sorted(os.listdir(d)), sorted(before + [".phootflow"]))
        self.assertEqual(os.listdir(os.path.join(d, ".phootflow")), ["contexto.json"])

    def test_damaged_is_set_aside(self):
        from workspace_context import project as PC
        d = self.folder("x", n=0)
        os.makedirs(os.path.join(d, ".phootflow"))
        with open(PC.path(d), "w", encoding="utf-8") as f:
            f.write("{roto")
        self.assertEqual(PC.current(d), "")
        self.assertTrue(os.path.isfile(os.path.join(d, ".phootflow", "contexto.dañado.json")))
        self.assertTrue(PC.note_use(d, "env:studio"))
        self.assertEqual(PC.current(d), "env:studio")

    def test_unknown_keys_survive_and_missing_folder(self):
        from workspace_context import project as PC
        d = self.folder("y", n=0)
        PC.note_use(d, "env:edits")
        data = PC.load(d)
        data["futuro"] = 1
        PC.save(d, data)
        PC.note_use(d, "env:studio")
        self.assertEqual(PC.load(d)["futuro"], 1)
        self.assertFalse(PC.note_use(os.path.join(self.root, "no-existe"), "env:events"))
        self.assertTrue(PC.forget(d))
        self.assertEqual(PC.current(d), "")

    def test_saved_target_is_preselected_in_the_picker(self):
        from workspace_context import project as PC
        d = self.folder("Concierto")
        PC.note_use(d, "env:studio")
        dlg = A.ModeDialog(None, d, PHO, PC.current(d))
        self.assertEqual(dlg.picker.selected().id, "env:studio")
        self.assertEqual(dlg.picker.rec.source, "proyecto")

    def test_open_folder_goes_where_it_was_left(self):
        from workspace_context import project as PC
        d = self.folder("Liga futbol")
        PC.note_use(d, "events:deporte")
        h = _Host(os.path.join(self.root, "salida"))
        h._entitlements = lambda: PHO
        h.open_folder_in = lambda *a: h.opened.append(a)
        h._opened_where_left = lambda name: None
        h.opened = []
        A.Shell.open_folder(h, d)
        self.assertEqual(h.opened, [(d, "events", SP.KEEP, "deporte")])

    def test_saved_without_license_falls_back_to_the_dialog(self):
        from unittest import mock
        from workspace_context import project as PC
        d = self.folder("Diseño")
        PC.note_use(d, "env:graphics")
        h = _Host(os.path.join(self.root, "salida"))
        h._entitlements = lambda: PHO                 # sin Graphics
        h.opened = []
        h.open_folder_in = lambda *a: h.opened.append(a)
        asked = []

        class Dlg:
            def __init__(self, parent, folder, ent, saved):
                asked.append(saved)

            def exec(self):
                return A.QDialog.Rejected

        with mock.patch.object(A, "ModeDialog", Dlg):
            A.Shell.open_folder(h, d)
        self.assertEqual((h.opened, asked), ([], ["env:graphics"]))   # no se abre a ciegas: pregunta

    def test_open_folder_in_notes_the_use(self):
        from workspace_context import project as PC
        h = _Host(os.path.join(self.root, "salida"))
        A.Shell.open_folder_in(h, self.folder("x"), "events", SP.KEEP, "disco")
        self.assertEqual(PC.current(os.path.join(self.root, "x")), "events:disco")


class ProfilesTest(_Base):
    """Fase 5: perfiles de trabajo (destino + ajustes guardados de Events), sin conceder nada."""

    def store(self):
        from workspace_context import profiles as PR
        return PR.Store(os.path.join(self.root, "cfg"))

    def test_builtin_are_valid(self):
        from workspace_context import profiles as PR
        st = self.store()
        ids = [p["id"] for p in st.all()]
        self.assertIn("boda-completa", ids)
        for p in st.all():
            self.assertEqual(p["origin"], "incluido")
            self.assertEqual(PR.validate(p, st.cfg_dir), [], p["id"])
            self.assertFalse(set(p["events"]["values"]) & set(PR.DANGEROUS))

    def test_override_restore_duplicate(self):
        st = self.store()
        p = st.get("boda-completa")
        p["name"] = "Mi boda"
        p["futuro"] = {"x": 1}                       # clave desconocida: se conserva
        st.save(p)
        self.assertEqual(st.get("boda-completa")["name"], "Mi boda")
        self.assertEqual(st.get("boda-completa")["futuro"], {"x": 1})
        self.assertTrue(st.overrides_builtin("boda-completa"))
        d = st.duplicate("boda-completa")
        self.assertNotEqual(d["id"], "boda-completa")
        self.assertEqual(d["origin"], "propio")
        st.delete("boda-completa")                   # vuelve el incluido
        self.assertEqual(st.get("boda-completa")["name"], "Boda completa")

    def test_from_session_type_and_create(self):
        st = self.store()
        p = st.from_session_type("disco", {"style": "Boda", "cloud": "drive", "quality": 90})
        self.assertEqual(p["target"], "events:disco")
        self.assertEqual(p["events"]["values"]["style"], SS.BY_KEY["disco"].style)
        self.assertNotIn("cloud", p["events"]["values"])
        q = st.create("Mi perfil", "env:studio", values={"bw": True, "no_existe": 1})
        self.assertEqual(q["events"]["values"], {"bw": True})

    def test_export_import_never_overwrites_and_strips_danger(self):
        import json
        st = self.store()
        path = st.export("boda-completa", os.path.join(self.root, "b"))
        self.assertTrue(path.endswith(".pfperfil"))
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["events"]["values"].update({"del_disc": True, "trash_orig": True, "bw": True})
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        p, notes = st.import_file(path)
        self.assertNotEqual(p["id"], "boda-completa")
        self.assertEqual(p["origin"], "importado")
        self.assertEqual(p["events"]["values"], {"bw": True})
        self.assertEqual(len(notes), 2)
        self.assertEqual(st.get("boda-completa")["name"], "Boda completa")

    def test_damaged_user_file_set_aside(self):
        st = self.store()
        os.makedirs(st.dir)
        with open(os.path.join(st.dir, "roto.json"), "w", encoding="utf-8") as f:
            f.write("{")
        st.all()
        self.assertTrue(os.path.isfile(os.path.join(st.dir, "roto.json.dañado")))

    def test_a_profile_grants_nothing(self):
        from workspace_context import profiles as PR
        st = self.store()
        p = st.get("boda-completa")
        ok, why = PR.access(p, T.discover(DES))
        self.assertFalse(ok)
        self.assertTrue(why)
        pick = WCU.ContextPicker(self.folder("Boda"), DES, deep=False, store=st)
        self.assertNotIn("perfil:boda-completa", pick.buttons)

    def test_picker_profile_selection(self):
        st = self.store()
        dlg = A.ModeDialog(None, self.folder("Boda Ana"), PHO)
        dlg.picker.store = st
        b = dlg.picker.buttons["perfil:boda-completa"]
        b.click()
        self.assertEqual(dlg.picker.selected().id, "events:boda")
        self.assertEqual(dlg.picker.selected_profile()["id"], "boda-completa")
        self.assertEqual(dlg.preset_choice(), "Boda")       # trae sus ajustes guardados
        dlg._open()
        self.assertEqual((dlg.choice, dlg.session_type(), dlg.profile["id"]), ("events", "boda", "boda-completa"))

    def test_open_folder_in_applies_values_and_notes_profile(self):
        from workspace_context import project as PC
        st = self.store()
        h = _Host(os.path.join(self.root, "salida"))
        d = self.folder("x")
        A.Shell.open_folder_in(h, d, "events", SP.KEEP, "disco", st.get("concierto-noche"))
        qapp.processEvents()
        self.assertEqual(h.events.applied[-1], {"bw": True})
        self.assertEqual(PC.load(d)["current"]["profile"], "concierto-noche")

    def test_manager(self):
        from unittest import mock
        st = self.store()
        m = WCU.ProfileManager(st, T.discover(PHO), None, current=T.get("env:studio"))
        self.assertEqual(m.list.count(), len(st.all()))
        m.list.setCurrentRow(0)
        pid = m._pid()
        m.duplicate()
        self.assertEqual(m.list.count(), len(st.all()))
        self.assertNotEqual(m._pid(), pid)
        with mock.patch.object(WCU, "ask", lambda *a: True):
            m.delete()
        self.assertEqual(m.list.count(), len(st.builtin()))


class RulesTest(_Base):
    """Fase 6: reglas del usuario; mandan sobre lo adivinado, no sobre el contexto guardado, y no conceden nada."""

    def cfg(self, *rules, enabled=True):
        from workspace_context import rules as RU
        cfg = os.path.join(self.root, "cfg")
        RU.save(cfg, {"enabled": enabled, "rules": list(rules)})
        return cfg

    def rule(self, name, target, profile="", direct=False, **when):
        return {"name": name, "when": when, "then": {"target": target, "profile": profile}, "direct": direct}

    def test_match_conditions(self):
        from workspace_context import rules as RU
        r = RU.clean_rule(self.rule("C", "env:studio", name_contains="Concierto, sala", exts=["NEF"]))
        self.assertEqual(r["when"]["exts"], [".nef"])
        self.assertTrue(RU.matches(r, r"C:\x\Sala Apolo", {".nef": 3}))
        self.assertEqual(RU.matches(r, r"C:\x\Sala Apolo", {".jpg": 3}), "")     # todas las condiciones
        self.assertEqual(RU.matches(RU.clean_rule(self.rule("Vacía", "env:studio")), "C:/x/y", {}), "")
        r2 = RU.clean_rule(self.rule("P", "env:edits", path_contains=["Clientes/Bodas"]))
        self.assertTrue(RU.matches(r2, r"D:\Clientes\Bodás\Ana", {}))           # sin tildes ni separadores

    def test_rule_beats_the_guess_and_priority(self):
        cfg = self.cfg(self.rule("Studio", "env:studio", name_contains=["boda"]),
                       self.rule("Edits", "env:edits", name_contains=["boda"]))
        p = WCU.ContextPicker(self.folder("Boda Ana"), PHO, deep=False, rules_dir=cfg)
        self.assertEqual((p.rec.target.id, p.rec.source, p.rec.confidence), ("env:studio", "regla", 1.0))
        self.assertIn("Tu regla «Studio»", p.rec.reasons[0])
        self.assertIn("events:boda", [a.target.id for a in p.rec.alternatives])   # lo adivinado sigue a mano
        self.assertFalse(p.rec.auto)

    def test_disabled_rules(self):
        r = self.rule("Studio", "env:studio", name_contains=["boda"])
        p = WCU.ContextPicker(self.folder("Boda"), PHO, deep=False, rules_dir=self.cfg(r, enabled=False))
        self.assertEqual(p.rec.target.id, "events:boda")
        r["enabled"] = False
        p = WCU.ContextPicker(self.folder("Boda 2"), PHO, deep=False, rules_dir=self.cfg(r))
        self.assertEqual(p.rec.target.id, "events:boda")

    def test_rule_to_locked_target_is_ignored_and_said(self):
        cfg = self.cfg(self.rule("Diseño", "env:graphics", name_contains=["boda"]),
                       self.rule("Studio", "env:studio", name_contains=["boda"]))
        p = WCU.ContextPicker(self.folder("Boda"), PHO, deep=False, rules_dir=cfg)
        self.assertEqual(p.rec.target.id, "env:studio")
        self.assertTrue(any("Diseño" in n for n in p.rec.notes))
        self.assertNotIn("env:graphics", p.buttons)

    def test_saved_context_beats_rules(self):
        cfg = self.cfg(self.rule("Studio", "env:studio", name_contains=["boda"]))
        p = WCU.ContextPicker(self.folder("Boda"), PHO, deep=False, rules_dir=cfg, saved="env:edits")
        self.assertEqual((p.rec.target.id, p.rec.source), ("env:edits", "proyecto"))

    def test_rule_with_profile_preselects_it(self):
        from workspace_context import profiles as PR
        cfg = self.cfg(self.rule("Conciertos", "events:disco", "concierto-noche", name_contains=["concierto"]))
        p = WCU.ContextPicker(self.folder("Concierto"), PHO, deep=False, rules_dir=cfg, store=PR.Store(cfg))
        self.assertEqual(p.selected_profile()["id"], "concierto-noche")

    def test_direct_rule_opens_without_asking(self):
        from unittest import mock
        cfg = self.cfg(self.rule("Conciertos", "events:disco", "boda-completa", direct=True,
                                 name_contains=["concierto"]))
        d = self.folder("Concierto")
        h = _Host(os.path.join(self.root, "salida"))
        h._entitlements = lambda: PHO
        h.opened = []
        h.open_folder_in = lambda *a: h.opened.append(a)
        h._opened_where_left = lambda *a: None
        with mock.patch.object(A, "CFG_DIR", cfg), \
                mock.patch.object(A, "ModeDialog", side_effect=AssertionError("no debía preguntar")):
            A.Shell.open_folder(h, d)
        self.assertEqual(h.opened[0][:4], (d, "events", "Boda", "disco"))
        self.assertEqual(h.opened[0][4]["id"], "boda-completa")

    def test_suggest_and_manager(self):
        from unittest import mock
        from workspace_context import rules as RU
        r = RU.suggest_from_folder(r"C:\x\Concierto Sala 2026", "events:disco")
        self.assertEqual(r["when"]["name_contains"], ["concierto"])
        cfg = self.cfg(self.rule("A", "env:studio", name_contains=["a"]), self.rule("B", "env:edits",
                                                                                    name_contains=["b"]))
        m = WCU.RulesManager(cfg, T.discover(PHO), None, folder="")
        m.list.setCurrentRow(1)
        m.move(-1)
        self.assertEqual([x["name"] for x in RU.load(cfg)["rules"]], ["B", "A"])
        with mock.patch.object(WCU, "ask", lambda *a: True):
            m.delete()
        self.assertEqual([x["name"] for x in RU.load(cfg)["rules"]], ["A"])
        m.on.setChecked(False)
        self.assertFalse(RU.load(cfg)["enabled"])

    def test_damaged_and_unknown_keys(self):
        from workspace_context import rules as RU
        cfg = os.path.join(self.root, "cfg2")
        os.makedirs(os.path.join(cfg, "workspaces"))
        with open(RU.path(cfg), "w", encoding="utf-8") as f:
            f.write("[roto")
        self.assertEqual(RU.load(cfg)["rules"], [])
        self.assertTrue(os.path.isfile(RU.path(cfg) + ".dañado"))
        RU.save(cfg, {"rules": [{**self.rule("X", "env:studio", name_contains=["x"]), "futuro": 1}]})
        self.assertEqual(RU.load(cfg)["rules"][0]["futuro"], 1)


if __name__ == "__main__":
    unittest.main()


class MemoryTest(_Base):
    """Fase 7: PhootFlow aprende lo que sueles elegir por las palabras del nombre de la carpeta."""

    def cfg(self):
        d = os.path.join(self.root, "cfg")
        os.makedirs(d, exist_ok=True)
        return d

    def test_keywords_skip_noise(self):
        from workspace_context import memory as MM
        self.assertEqual(MM.keywords("2026-05-12 Concierto Sala Óleo fotos"), ["concierto", "sala", "oleo"])

    def test_learns_after_two_choices(self):
        from workspace_context import memory as MM
        cfg = self.cfg()
        MM.record(cfg, os.path.join(self.root, "Concierto Rock"), "events:disco", "concierto-noche")
        self.assertEqual(MM.evidence(cfg, os.path.join(self.root, "Concierto Jazz")), [])   # una vez no basta
        MM.record(cfg, os.path.join(self.root, "Concierto Pop"), "events:disco", "concierto-noche")
        ev = MM.evidence(cfg, os.path.join(self.root, "Concierto Jazz"))
        self.assertEqual((ev[0].target, ev[0].source), ("events:disco", "memoria"))
        self.assertIn("concierto", ev[0].reason)
        self.assertEqual(MM.preferred_profile(cfg, os.path.join(self.root, "Concierto Jazz"), "events:disco"),
                         "concierto-noche")

    def test_frequent_wins(self):
        from workspace_context import memory as MM
        cfg = self.cfg()
        for _ in range(3):
            MM.record(cfg, os.path.join(self.root, "Gala"), "env:studio")
        MM.record(cfg, os.path.join(self.root, "Gala"), "env:edits")
        ev = MM.evidence(cfg, os.path.join(self.root, "Gala anual"))
        self.assertEqual([e.target for e in ev], ["env:studio"])   # una sola vez Edits no se sugiere

    def test_old_choices_weigh_less(self):
        from workspace_context import memory as MM
        cfg = self.cfg()
        for _ in range(3):
            MM.record(cfg, os.path.join(self.root, "Gala"), "env:studio", today="2024-01-01")
        for _ in range(3):
            MM.record(cfg, os.path.join(self.root, "Gala"), "env:edits", today="2026-12-01")
        ev = MM.evidence(cfg, os.path.join(self.root, "Gala"), today="2026-12-16")
        self.assertEqual(ev[0].target, "env:edits")

    def test_disabled_writes_nothing_and_suggests_nothing(self):
        from workspace_context import memory as MM
        cfg = self.cfg()
        MM.record(cfg, os.path.join(self.root, "Gala"), "env:studio")
        MM.record(cfg, os.path.join(self.root, "Gala"), "env:studio")
        MM.set_enabled(cfg, False)
        before = open(MM.path(cfg), encoding="utf-8").read()
        self.assertFalse(MM.record(cfg, os.path.join(self.root, "Gala"), "env:studio"))
        self.assertEqual(open(MM.path(cfg), encoding="utf-8").read(), before)
        self.assertEqual(MM.evidence(cfg, os.path.join(self.root, "Gala")), [])

    def test_forget_word_and_all(self):
        from workspace_context import memory as MM
        cfg = self.cfg()
        for _ in range(2):
            MM.record(cfg, os.path.join(self.root, "Gala Benefica"), "env:studio")
        self.assertTrue(MM.forget(cfg, "gala"))
        self.assertEqual({r["word"] for r in MM.summary(cfg)}, {"benefica"})
        MM.forget(cfg)
        self.assertEqual(MM.summary(cfg), [])
        self.assertTrue(MM.load(cfg)["enabled"])

    def test_damaged_file_is_set_aside(self):
        from workspace_context import memory as MM
        cfg = self.cfg()
        os.makedirs(os.path.dirname(MM.path(cfg)), exist_ok=True)
        open(MM.path(cfg), "w").write("{roto")
        self.assertEqual(MM.load(cfg)["words"], {})
        self.assertTrue(os.path.exists(MM.path(cfg) + ".dañado"))

    def test_picker_uses_memory_but_rules_win(self):
        import json
        from workspace_context import memory as MM
        from workspace_context import profiles as PR
        cfg = self.cfg()
        for _ in range(3):
            MM.record(cfg, os.path.join(self.root, "Gala"), "events:disco", "concierto-noche")
        p = WCU.ContextPicker(self.folder("Gala 2027"), PHO, deep=False, rules_dir=cfg, store=PR.Store(cfg))
        self.assertEqual((p.rec.target.id, p.rec.source), ("events:disco", "memoria"))
        self.assertFalse(p.rec.auto)                                     # la memoria nunca abre sola
        self.assertEqual(p.selected_profile()["id"], "concierto-noche")
        with open(os.path.join(cfg, "workspaces", "reglas.json"), "w", encoding="utf-8") as f:
            json.dump({"enabled": True, "rules": [{"name": "Galas", "when": {"name_contains": ["gala"]},
                                                    "then": {"target": "env:studio"}}]}, f)
        p = WCU.ContextPicker(self.folder("Gala 2028"), PHO, deep=False, rules_dir=cfg, store=PR.Store(cfg))
        self.assertEqual(p.rec.target.id, "env:studio")

    def test_open_folder_records_the_choice(self):
        from unittest import mock
        from workspace_context import memory as MM
        cfg = self.cfg()
        d = self.folder("Gala")
        h = _Host(os.path.join(self.root, "salida"))
        h._entitlements = lambda: PHO
        h.open_folder_in = lambda *a: None

        class Dlg:
            def __init__(self, parent, folder, ent, saved):
                self.picker = WCU.ContextPicker(folder, ent, deep=False)
                self.picker.select("env:studio")
                self.choice, self.profile = "studio", None

            def exec(self):
                return A.QDialog.Accepted

            def preset_choice(self):
                return SP.KEEP

            def session_type(self):
                return ""

        with mock.patch.object(A, "CFG_DIR", cfg), mock.patch.object(A, "ModeDialog", Dlg):
            A.Shell.open_folder(h, d)
        self.assertEqual([(r["word"], r["target"]) for r in MM.summary(cfg)], [("gala", "env:studio")])

    def test_memory_dialog(self):
        from unittest import mock
        from workspace_context import memory as MM
        cfg = self.cfg()
        MM.record(cfg, os.path.join(self.root, "Gala"), "env:studio")
        m = WCU.MemoryDialog(cfg)
        self.assertEqual(m.list.count(), 1)
        m.on.setChecked(False)
        self.assertFalse(MM.load(cfg)["enabled"])
        with mock.patch.object(WCU, "ask", lambda *a: True):
            m.forget_all()
        self.assertEqual(MM.summary(cfg), [])
