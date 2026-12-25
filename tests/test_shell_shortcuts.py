"""Atajos propios (D-441), el motor: guardar, decir qué falta y llegar al sitio con la ventana real."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import shell_shortcuts as K  # noqa: E402
import shell_views as SV  # noqa: E402

RING = {"name": "Anillo solitario", "target": "ws:jewelry", "section": "design", "start": {"kind": "new", "value": "sol6"}}
INK = {"name": "Tatuaje 2D + 3D", "target": "ws:tattoo", "section": "body_mapping", "inner": "both", "start": {"kind": "new", "value": "forearm"}}


def only(*envs):
    """Una licencia que solo da esos módulos."""
    ok = {D.env_grant(e) for e in envs}
    return SimpleNamespace(allowed=lambda g, ahora=None: g in ok)


class Saved(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.st = K.Store(self.cfg)

    def names(self):
        return [x["name"] for x in K.Store(self.cfg).items]

    def test_add_rename_order_remove_and_undo(self):
        a, b, c = self.st.add(INK), self.st.add(RING), self.st.add({"target": "vector"})
        self.assertEqual(self.names(), ["Tatuaje 2D + 3D", "Anillo solitario", "Vector"])
        self.st.move(c["id"], 0)
        self.st.update(b["id"], name="  Pedida   de mano ", icon="gem")
        self.assertEqual(self.names(), ["Vector", "Tatuaje 2D + 3D", "Pedida de mano"])
        self.assertEqual(self.st.get(b["id"])["start"], {"kind": "new", "value": "sol6"})
        gone = self.st.remove(a["id"])
        self.assertEqual(self.names(), ["Vector", "Pedida de mano"])
        self.st.insert(gone, 1)
        self.assertEqual(self.names(), ["Vector", "Tatuaje 2D + 3D", "Pedida de mano"])

    def test_a_damaged_file_is_set_aside(self):
        with open(self.st.path, "w", encoding="utf-8") as f:
            f.write('{"items": [')
        st = K.Store(self.cfg)
        self.assertEqual(st.items, [])
        self.assertIn("apartado", st.note)
        st.add(RING)
        self.assertEqual(len([n for n in os.listdir(self.cfg) if "dañado" in n]), 1)

    def test_strange_entries_do_not_break_it_and_unknown_keys_stay(self):
        with open(self.st.path, "w", encoding="utf-8") as f:
            json.dump({"version": 9, "otra": 1, "items": [3, None, {"target": "nada"}, {"target": "vector", "views": {"mode": 7}, "windows": [4, {"env": "x"}],
                                                                                       "start": {"kind": "file"}, "futuro": [1]}]}, f)
        st = K.Store(self.cfg)
        self.assertEqual(len(st.items), 1)
        x = st.items[0]
        self.assertEqual((x["views"], x["windows"], x["start"]["kind"], x["futuro"]), (None, [], "stay", [1]))
        st.add(RING)
        with open(st.path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["otra"], 1)

    def test_if_the_disk_fails_the_list_is_the_one_on_disk(self):
        self.st.add(RING)
        with mock.patch("flow_store._write_json", side_effect=OSError("lleno")), self.assertRaises(OSError):
            self.st.add(INK)
        self.assertEqual([x["name"] for x in self.st.items], ["Anillo solitario"])

    def test_search_for_ctrl_k(self):
        self.st.add(INK)
        self.st.add(RING)
        self.assertEqual([x["name"] for x in self.st.search("joyeria")], ["Anillo solitario"])
        self.assertEqual([x["name"] for x in self.st.search("tatuaje 3d")], ["Tatuaje 2D + 3D"])


class WhatWillHappen(unittest.TestCase):
    def test_everything_there(self):
        for sc in (INK, RING):
            p = K.plan(sc)
            self.assertTrue(p.ok)
            self.assertEqual((p.target, p.notes), (sc["target"], []))

    def test_without_the_space_it_goes_to_its_module(self):
        p = K.plan(INK, only("graphics", "vector"))
        self.assertFalse(p.ok)
        self.assertIn(p.target, ("graphics", "vector"))
        self.assertEqual((p.start["kind"], p.section, p.inner), ("stay", "", ""))
        self.assertIn("Te llevo a", p.notes[0])

    def test_without_licence_it_stays_home(self):
        p = K.plan({"target": "vector"}, only("events"))
        self.assertEqual((p.ok, p.target), (False, ""))
        self.assertIn("licencia", p.notes[0])
        self.assertIn("pantalla de inicio", p.notes[0])

    def test_a_space_that_no_longer_exists(self):
        for ent in (None, only("vector")):
            p = K.plan({"target": "ws:inventado"}, ent)
            self.assertEqual((p.ok, p.target, len(p.notes)), (False, "", 1))

    def test_missing_file_and_missing_kind(self):
        p = K.plan({"target": "vector", "start": {"kind": "file", "value": r"Z:\no\logo.pfvector"}})
        self.assertEqual((p.target, p.start["kind"]), ("vector", "last"))
        self.assertIn("logo.pfvector", p.notes[0])
        p = K.plan({**RING, "start": {"kind": "new", "value": "ya-no"}})
        self.assertEqual((p.target, p.start["kind"], len(p.notes)), ("ws:jewelry", "stay", 1))

    def test_panels_and_windows_say_what_is_missing(self):
        v = SV.set_mode(SV.new("vector"), "split")
        v = SV.open_in(v, 1, "graphics")
        sc = {"target": "vector", "views": v, "windows": [{"env": "flow", "screen": "B", "rect": [0, 0, 800, 600]}, {"env": "edits"}]}
        p = K.plan(sc, only("vector", "flow"), screens={"A"})
        self.assertEqual([q["env"] for q in p.views["panes"]], ["vector", "graphics"])
        self.assertEqual([(w["env"], w["screen"], w["rect"]) for w in p.windows], [("flow", "", None)])
        self.assertEqual(len(p.notes), 3)

    def test_what_can_be_started(self):
        self.assertIn("sol6", {c[0] for c in K.choices("ws:jewelry")})
        for t in ("ws:tattoo", "graphics", "flow", "vector", "fashion", "forms", "sculpt", "render"):
            got = K.choices(t)
            self.assertTrue(got, t)
            self.assertEqual(len({c[0] for c in got}), len(got), t)
        for t in ("events", "studio", "edits", "library"):
            self.assertEqual(K.choices(t), [])


class RealWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.cfg = tempfile.mkdtemp()
        cls.ps = [mock.patch.object(A, "CFG_DIR", cls.cfg), mock.patch.object(A.Main, "load_models", lambda s: None),
                  mock.patch.object(A.Main, "check_update", lambda s, m: None), mock.patch.object(A.Shell, "remember_start", False)]
        for p in cls.ps:
            p.start()
        A.make_app()
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()
        cls.sh.resize(1500, 900)
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()                                # paneles y ventanas sueltas se instalan con la ventana ya en marcha

    @classmethod
    def tearDownClass(cls):
        cls.sh.close()
        for p in cls.ps:
            p.stop()
        shutil.rmtree(cls.cfg, True)

    def go(self, sc):
        r = K.run(self.sh, sc)
        self.assertEqual(r.notes, [])
        self.assertTrue(r.ok)
        self.assertEqual(self.sh.env, sc["target"])
        return r

    def test_a_ring_of_that_kind_each_time_and_the_last_one_untouched(self):
        self.go(RING)
        v = self.sh._ws_views()["ws:jewelry"]
        first, path = v.doc["id"], v.current_path()
        self.assertEqual((v.doc["ring"]["setting"]["count"], v.doc["ring"]["stone"]["w"], v.frame.current()), (6, 6.5, "design"))
        with open(path, "rb") as f:
            was = f.read()
        self.go(RING)
        self.assertNotEqual(v.doc["id"], first)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), was)
        here = K.capture(self.sh, "Este")
        self.assertEqual((here["target"], here["section"], here["start"]["kind"]), ("ws:jewelry", "design", "last"))
        self.go({**here, "start": {"kind": "file", "value": path}})
        self.assertEqual(v.doc["id"], first)
        self.go(here)                                               # «lo último» con algo abierto: se queda como está
        self.assertEqual(v.doc["id"], first)

    def test_tattoo_drawing_and_skin_at_once(self):
        from body3d import source as BS
        if not BS.ready():
            self.skipTest("sin los archivos del cuerpo")
        for spot in K.TATTOO_SPOTS:
            self.go({**INK, "start": {"kind": "new", "value": spot}})
            v = self.sh._ws_views()["ws:tattoo"]
            t = v.try3d
            self.assertEqual((v.frame.current(), t.mode), ("body_mapping", "both"))
            self.assertIsNotNone(t.placed())
            self.assertIs(t.vector, self.sh.vector)
        here = K.capture(self.sh)
        self.assertEqual((here["target"], here["section"], here["inner"]), ("ws:tattoo", "body_mapping", "both"))
        self.assertTrue(K.open_file(self.sh, "ws:tattoo").endswith(".pftattoo"))

    def test_without_the_body_files_it_says_so_and_leaves_nothing_behind(self):
        import tattoo.store as TS
        was = len(TS.list_projects(self.cfg))
        with mock.patch("body3d.source.ready", return_value=False):
            r = K.run(self.sh, INK)
        self.assertEqual((r.ok, r.target, len(TS.list_projects(self.cfg))), (False, "ws:tattoo", was))
        self.assertIn("cuerpo", r.notes[0])

    def test_two_panels_and_back_to_one(self):
        v = SV.open_in(SV.set_mode(SV.new("vector"), "split"), 1, "flow")
        sc = {"target": "vector", "views": dict(v, ratios=[0.6]), "start": {"kind": "new", "value": "Icono 512"}}
        self.go(sc)
        self.assertEqual([f.env for f in self.sh.panes.host.frames], ["vector", "flow"])
        self.assertEqual(self.sh.vector.doc["artboards"][0]["w"], 512)
        here = K.capture(self.sh)
        self.assertEqual(([p["env"] for p in here["views"]["panes"]], here["target"]), (["vector", "flow"], "vector"))
        self.go({"target": "flow", "start": {"kind": "new", "value": "menu"}})
        self.assertFalse(self.sh.panes.active())
        self.assertIsNone(K.capture(self.sh)["views"])

    def test_every_new_thing_opens_without_asking(self):
        """Uno de cada módulo: ninguno puede sacar un cuadro que pregunte."""
        from PySide6.QtWidgets import QDialog, QInputDialog
        no = mock.Mock(side_effect=AssertionError("ha preguntado"))
        with mock.patch.object(QInputDialog, "getText", no), mock.patch.object(QInputDialog, "getItem", no), mock.patch.object(QDialog, "exec", no):
            for t in ("graphics", "flow", "vector", "fashion", "forms", "sculpt", "render"):
                with self.subTest(t):
                    self.go({"target": t, "start": {"kind": "new", "value": K.choices(t, self.cfg)[0][0]}})

    def test_a_loose_window(self):
        self.addCleanup(self.sh.detach.dock_all)
        self.go({"target": "vector", "windows": [{"env": "flow", "screen": "", "rect": None}]})
        self.assertIn("flow", self.sh.detach.wins)
        here = K.capture(self.sh)
        self.assertEqual([w["env"] for w in here["windows"]], ["flow"])
        self.go(here)                                                # repetirlo no abre otra
        self.assertEqual(list(self.sh.detach.wins), ["flow"])
        self.go({"target": "vector", "views": SV.open_in(SV.set_mode(SV.new("vector"), "split"), 1, "flow")})   # y ahora, en su panel
        self.assertEqual(([f.env for f in self.sh.panes.host.frames], list(self.sh.detach.wins)), (["vector", "flow"], []))
        self.go({"target": "vector"})

    def test_a_section_that_needs_work_open_is_said(self):
        r = K.run(self.sh, {"target": "ws:jewelry", "section": "no-existe"})
        self.assertFalse(r.ok)
        self.assertEqual((r.target, len(r.notes)), ("ws:jewelry", 1))


if __name__ == "__main__":
    unittest.main()
