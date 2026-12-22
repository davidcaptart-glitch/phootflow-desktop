"""ACADEMY E1: perfiles de atajos (academy/shortcuts.py, actions/keymap.py) y su editor (shortcuts_ui.py)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAction, QKeySequence, QShortcut  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

APP = QApplication.instance() or QApplication([])

from academy import shortcuts as SC  # noqa: E402
from actions import bind as AB  # noqa: E402
from actions import keymap as KM  # noqa: E402
from actions import registry as R  # noqa: E402

R.load_builtin()


def _keys(widget) -> set:
    return {s.key().toString() for s in widget.findChildren(QShortcut)}


class Profiles(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        SC.activate(self.cfg)

    def tearDown(self):
        KM.set_active(None)
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_default_changes_nothing(self):
        self.assertEqual(SC.active_id(self.cfg), "phootflow")
        self.assertIn("phootflow", SC.profiles(self.cfg))
        for a in R.actions():
            self.assertEqual(AB.keys_for(a.id), a.keys if a.kind != "gesture" else ())

    def test_profile_changes_keys_for_and_menus(self):
        p = SC.new_profile(self.cfg, "Mío", inspired_by="Illustrator")
        self.assertEqual(p["id"], "mio")
        p = SC.set_keys(p, "graphics.object.group", ["ctrl+alt+g"])
        SC.save(self.cfg, p)
        self.assertEqual(AB.keys_for("graphics.object.group"), R.get("graphics.object.group").keys)  # no activo
        SC.set_active(self.cfg, "mio")
        self.assertEqual(AB.keys_for("graphics.object.group"), ("Ctrl+Alt+G",))
        act = AB.menu_action(QAction("Agrupar"), "graphics.object.group")
        self.assertEqual([k.toString() for k in act.shortcuts()], ["Ctrl+Alt+G"])
        self.assertEqual(dict(SC.help_rows(["graphics"]))[R.get("graphics.object.group").name], "Ctrl+Alt+G")
        # sin tecla
        SC.save(self.cfg, SC.set_keys(SC.get(self.cfg, "mio"), "graphics.object.group", []))
        self.assertEqual(AB.keys_for("graphics.object.group"), ())
        # volver a la de por defecto la quita del perfil
        p = SC.set_keys(SC.get(self.cfg, "mio"), "graphics.object.group", R.get("graphics.object.group").keys)
        self.assertNotIn("graphics.object.group", p["bindings"])
        # leído del disco, como al abrir PhootFlow
        KM.set_active(None)
        KM._LOADED = False
        with unittest.mock.patch.object(KM, "default_cfg", return_value=self.cfg):
            SC.save(self.cfg, SC.set_keys(SC.get(self.cfg, "mio"), "graphics.object.group", ["F9"]))
            KM._LOADED = False
            self.assertEqual(AB.keys_for("graphics.object.group"), ("F9",))

    def test_conflicts_refused(self):
        p = SC.new_profile(self.cfg, "Choque")
        undo = R.get("graphics.edit.undo") or next(a for a in R.actions("graphics") if "Ctrl+Z" in a.keys)
        self.assertIn(undo.id, SC.clashes(p, "graphics.object.group", "Ctrl+Z"))
        with self.assertRaises(SC.ShortcutError):
            SC.save(self.cfg, SC.set_keys(p, "graphics.object.group", ["Ctrl+Z"]))
        self.assertEqual(SC.new_conflicts(SC.get(self.cfg, "choque")), [])
        # una tecla de otro módulo no choca
        self.assertEqual(SC.clashes(p, "graphics.object.group", "Ctrl+Shift+F12"), [])

    def test_fixed_keys_are_said(self):
        fixed = [a for a in R.actions() if a.keys and a.kind != "gesture" and not SC.editable(a)]
        self.assertTrue(all(a.via == "host" for a in fixed))
        self.assertIn("vector", {a.env for a in fixed})
        v = next(a for a in fixed if a.env == "vector")
        with self.assertRaises(SC.ShortcutError):
            SC.set_keys({"bindings": {}}, v.id, ["F9"])
        # un perfil importado con una de Vector la conserva, pero no se aplica
        path = os.path.join(self.cfg, "x.pfatajos")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"id": "phootflow", "name": "Importado", "bindings": {v.id: ["F9"], "otro.modulo": ["F8"]}}, f)
        p = SC.import_file(self.cfg, path)
        self.assertNotEqual(p["id"], "phootflow")                         # nunca pisa
        self.assertEqual(p["bindings"]["otro.modulo"], ["F8"])           # lo desconocido se conserva
        SC.set_active(self.cfg, p["id"])
        self.assertEqual(AB.keys_for(v.id), v.keys)

    def test_vector_window_and_tools_follow_the_profile(self):
        import vector
        import vector_canvas as VC
        self.assertTrue(SC.editable(R.get("vector.object.group")))
        self.assertTrue(SC.editable(R.get("vector.tool.pen")))
        self.assertFalse(SC.editable(R.get("vector.edit.delete")))
        p = SC.set_keys(SC.get(self.cfg, "phootflow"), "vector.object.group", ["Ctrl+Alt+F7"])
        p = SC.set_keys(p, "vector.tool.pen", ["Shift+F6"])
        p = dict(p, id="mio", name="Mío")
        SC.save(self.cfg, p)
        SC.set_active(self.cfg, "mio")
        self.addCleanup(lambda: (KM.set_active(None), VC.apply_profile()))
        with tempfile.TemporaryDirectory() as d:
            v = vector.VectorView(d)
            keys = {s.key().toString(QKeySequence.PortableText): s for s in v.findChildren(QShortcut)}
            self.assertIn("Ctrl+Alt+F7", keys)
            self.assertNotIn("Ctrl+G", keys)
            self.assertEqual(VC.TOOLS["pen"][1], "Shift+F6")
            from PySide6.QtCore import QEvent
            from PySide6.QtGui import QKeyEvent
            v.canvas.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_F6, Qt.ShiftModifier))
            self.assertEqual(v.canvas.tool, "pen")
            v.canvas.set_tool("select")
            v.canvas.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_P, Qt.NoModifier))
            self.assertEqual(v.canvas.tool, "select")          # la P ya no es la pluma en este perfil
            v.save_timer.stop()
            v.deleteLater()

    def test_export_delete_restore(self):
        p = SC.set_keys(SC.get(self.cfg, "phootflow"), "studio.view.zoom" if R.get("studio.view.zoom") else
                        next(a.id for a in R.actions("studio") if a.keys), ["F9"])
        SC.save(self.cfg, p)
        self.assertEqual(SC.get(self.cfg, "phootflow")["origin"], "modificado")
        out = SC.export(self.cfg, "phootflow", os.path.join(self.cfg, "perfil"))
        self.assertTrue(out.endswith(".pfatajos"))
        self.assertTrue(SC.delete(self.cfg, "phootflow"))
        self.assertEqual(SC.get(self.cfg, "phootflow")["bindings"], {})


class HostWindows(unittest.TestCase):
    """Flow y Fashion ponen sus teclas con keys_for: el perfil las cambia de verdad."""

    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        p = SC.new_profile(self.cfg, "Ventanas")
        p = SC.set_keys(p, "flow.file.present", ["F7"])
        p = SC.set_keys(p, "fashion.file.save_version", ["Ctrl+Alt+S"])
        SC.save(self.cfg, p)
        SC.set_active(self.cfg, p["id"])

    def tearDown(self):
        KM.set_active(None)
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_flow(self):
        import flow
        v = flow.FlowView(self.cfg)
        try:
            keys = _keys(v.editor)
            self.assertIn("F7", keys)
            self.assertNotIn("F5", keys)
            self.assertIn("Ctrl+Z", keys)
        finally:
            v.deleteLater()

    def test_fashion(self):
        import fashion
        v = fashion.FashionView(self.cfg)
        try:
            keys = {s.key().toString() for s in v.findChildren(QShortcut) if s.parent() is v}
            self.assertIn("Ctrl+Alt+S", keys)
            self.assertNotIn("Ctrl+S", keys)
            self.assertTrue({"Ctrl+Z", "Ctrl+Y", "Ctrl+Shift+Z"} <= keys)
        finally:
            v.shutdown()
            v.deleteLater()


class Editor(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        SC.activate(self.cfg)

    def tearDown(self):
        KM.set_active(None)
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_edit_a_row(self):
        import shortcuts_ui as SU
        ed = SU.ShortcutsEditor(self.cfg)
        ed._ask_text = lambda *a, **k: "Pruebas"
        ed.new()
        self.assertEqual(SC.active_id(self.cfg), "pruebas")
        ed.search.setText("Agrupar")
        ed.module.setCurrentIndex(ed.module.findData("graphics"))
        i = next(i for i, r in enumerate(ed.rows) if r["id"] == "graphics.object.group")
        ed._ask_keys = lambda aid: ["Ctrl+Alt+G"]
        ed.edit_row(i)
        self.assertEqual(AB.keys_for("graphics.object.group"), ("Ctrl+Alt+G",))
        i = next(i for i, r in enumerate(ed.rows) if r["id"] == "graphics.object.group")
        self.assertTrue(ed.rows[i]["changed"])
        ed.table.setCurrentCell(i, 0)
        ed.reset_row()
        self.assertEqual(AB.keys_for("graphics.object.group"), R.get("graphics.object.group").keys)
        # una de Vector: se avisa y no se cambia
        msgs = []
        ed._info = msgs.append
        ed.search.setText("")
        ed.module.setCurrentIndex(ed.module.findData("vector"))
        j = next(j for j, r in enumerate(ed.rows) if not r["editable"])
        ed.edit_row(j)
        self.assertEqual(msgs, [SC.FIXED_WHY])

    def test_key_dialog_blocks_clash(self):
        import shortcuts_ui as SU
        dlg = SU.KeyDialog({"bindings": {}}, "graphics.object.group")
        dlg.edits[0].setKeySequence(QKeySequence("Ctrl+Z"))
        self.assertTrue(dlg.problems())
        self.assertFalse(dlg.box.button(dlg.box.StandardButton.Ok).isEnabled())
        dlg.edits[0].setKeySequence(QKeySequence("Ctrl+Alt+F11"))
        self.assertEqual(dlg.keys(), ["Ctrl+Alt+F11"])
        self.assertTrue(dlg.box.button(dlg.box.StandardButton.Ok).isEnabled())


if __name__ == "__main__":
    unittest.main()
