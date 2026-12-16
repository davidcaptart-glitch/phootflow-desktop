"""Registro común de acciones (actions/) y su piloto en Graphics: ids, teclas sin conflictos, las mismas teclas
que antes de la migración, menús, ayuda y Ctrl+K. Sin fotos ni red."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtGui import QKeySequence, QShortcut  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import actions as A  # noqa: E402
import actions.bind as AB  # noqa: E402
from actions.registry import Action  # noqa: E402

# Las teclas que Graphics instalaba con QShortcut antes del registro (shortcut_table con función) y las de sus
# menús: la migración no puede perder ni cambiar ninguna.
OLD_SHORTCUTS = {
    "Ctrl+Shift+Z", "Ctrl+C", "Ctrl+X", "Ctrl+V", "Ctrl+D", "Delete", "Backspace", "Ctrl+A", "Escape", "Ctrl+G",
    "Ctrl+Shift+G", "Ctrl+Shift+L", "Ctrl+]", "Ctrl+[", "Ctrl+Shift+]", "Ctrl+Shift+[", "Ctrl+Up", "Ctrl+Down",
    "Ctrl+Shift+Up", "Ctrl+Shift+Down", "Ctrl+B", "Ctrl+I", "Ctrl+U", "Ctrl+Shift+K", "Ctrl+>", "Ctrl+<",
    "Ctrl++", "Ctrl+=", "Ctrl+-", "V", "A", "P", "T", "R", "M", "C", "L", "H", "Z", "Left", "Right", "Up", "Down",
    "Shift+Left", "Shift+Right", "Shift+Up", "Shift+Down"}
OLD_MENU = {"Ctrl+S", "Ctrl+E", "Ctrl+Z", "Ctrl+Y", "Ctrl+Shift+O", "Ctrl+0", "Ctrl+1", "Ctrl+'", "Ctrl+Shift+P",
            "F11", "Ctrl+Shift+I", "?"}


def _seq(k):
    return QKeySequence(k).toString(QKeySequence.PortableText)


class Registry(unittest.TestCase):
    def test_builtin_valid_and_ordered(self):
        ids = [a.id for a in A.actions()]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("graphics", A.envs())
        self.assertIn("shell", A.envs())
        self.assertEqual(A.get("graphics.object.group").keys, ("Ctrl+G",))
        self.assertIsNone(A.get("graphics.no.existe"))

    def test_no_conflicts(self):
        self.assertEqual(A.conflicts(), [])

    def test_conflict_detected_with_keymap(self):
        # un perfil que diera Ctrl+G a «Desagrupar» chocaría con «Agrupar»
        c = A.conflicts({"graphics.object.ungroup": ("Ctrl+G",)})
        self.assertEqual(len(c), 1)
        self.assertEqual(set(c[0][2]), {"graphics.object.group", "graphics.object.ungroup"})
        # y con las del Shell, que valen en todos los entornos
        c = A.conflicts({"graphics.object.group": ("Ctrl+K",)})
        self.assertTrue(any("shell.palette" in ids for _, _, ids in c))

    def test_normalize_key(self):
        n = A.normalize_key
        self.assertEqual(n("shift+ctrl+g"), "Ctrl+Shift+G")
        self.assertEqual(n("Ctrl++"), "Ctrl++")
        self.assertEqual(n("Ctrl+'"), "Ctrl+'")
        self.assertEqual(n("F11"), "F11")
        self.assertEqual(n("Shift+Left"), "Shift+Left")

    def test_register_rejects(self):
        bad = [Action("Graphics.X", "graphics", "x"),                      # mayúsculas
               Action("graphics", "graphics", "x"),                        # sin punto
               Action("vector.x.y", "graphics", "x"),                      # id de otro entorno
               Action("nada.x", "nada", "x"),                              # entorno desconocido
               Action("graphics.t.x", "graphics", "x", kind="magia"),
               Action("graphics.t.x", "graphics", "x", grant="ai.inventado"),
               Action("graphics.t.x", "graphics", " "),
               Action("graphics.t.x", "graphics", "x", keys="Ctrl+X")]    # cadena, no tupla
        for a in bad:
            with self.assertRaises(ValueError, msg=a.id):
                A.register(a)
        with self.assertRaises(ValueError):   # mismo id, otra definición
            A.register(Action("graphics.object.group", "graphics", "Otra cosa"))
        A.register(A.get("graphics.object.group"))   # la misma: no pasa nada

    def test_ws_and_grant(self):
        a = A.register(Action("tattoo.prueba.x", "ws:tattoo", "Prueba", grant="ai.vectorization"))
        self.assertEqual(A.get("tattoo.prueba.x"), a)

    def test_display_keys(self):
        self.assertEqual(AB.display_keys(("Delete", "Backspace")), "Supr · Retroceso")
        self.assertEqual(AB.display_keys(("Ctrl+Shift+Z",)), "Ctrl+Mayús+Z")


class GraphicsPilot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import graphics
        cls.tmp = tempfile.TemporaryDirectory()
        cls.v = graphics.GraphicsView(os.path.join(cls.tmp.name, "cfg"))

    @classmethod
    def tearDownClass(cls):
        cls.v.deleteLater()
        cls.tmp.cleanup()

    def test_every_action_bound(self):
        self.assertEqual(AB.missing("graphics"), [])
        self.assertEqual(set(self.v.action_handlers()),
                         {a.id for a in A.actions("graphics") if a.kind != "gesture"})

    def test_same_keys_as_before(self):
        shortcuts = {s.key().toString(QKeySequence.PortableText)
                     for s in self.v.editor.findChildren(QShortcut)}
        menu_keys = {k.toString(QKeySequence.PortableText) for a in self.v.actions() for k in a.shortcuts()}
        self.assertEqual({_seq(k) for k in OLD_SHORTCUTS | OLD_MENU} - (shortcuts | menu_keys), set())
        self.assertEqual({_seq(k) for k in OLD_MENU} - menu_keys, set())
        # «Rehacer» lleva las dos teclas en el menú (Ctrl+Mayús+Z ya no es un QShortcut aparte)
        self.assertIn(_seq("Ctrl+Shift+Z"), menu_keys)
        self.assertFalse(shortcuts & menu_keys)   # ninguna tecla instalada dos veces

    def test_autorepeat_only_where_it_was(self):
        rep = {s.key().toString(QKeySequence.PortableText)
               for s in self.v.editor.findChildren(QShortcut) if s.autoRepeat()}
        self.assertEqual(rep, {_seq(k) for k in ("Left", "Right", "Up", "Down", "Shift+Left", "Shift+Right",
                                                  "Shift+Up", "Shift+Down", "Ctrl+>", "Ctrl+<")})

    def test_run_through_registry(self):
        self.v.set_tool("select")
        self.assertTrue(AB.run("graphics.tool.pen"))
        self.assertEqual(self.v.canvas.tool, "pen")
        AB.run("graphics.tool.select")
        self.assertFalse(AB.run("graphics.gesture.wheel"))

    def test_help_and_palette(self):
        rows = dict(AB.help_rows(("graphics", "shell")))
        self.assertEqual(rows["Agrupar"], "Ctrl+G")
        self.assertEqual(rows["Buscar una acción"], "Ctrl+K")
        self.assertIn("Duplicar arrastrando", rows)          # los gestos salen en la ayuda
        went = []
        entries = AB.palette_entries(go=went.append)
        names = [e[1] for e in entries]
        self.assertTrue(any(n.startswith("Graphics › Agrupar") for n in names))
        self.assertFalse(any("Duplicar arrastrando" in n for n in names))   # ni gestos
        self.assertFalse(any("Mover a la derecha" in n for n in names))     # ni flechas
        pen = next(e for e in entries if e[1].startswith("Graphics › Pluma"))
        pen[3]()
        self.assertEqual(went, ["graphics"])
        self.assertEqual(self.v.canvas.tool, "pen")
        AB.run("graphics.tool.select")


if __name__ == "__main__":
    unittest.main()
