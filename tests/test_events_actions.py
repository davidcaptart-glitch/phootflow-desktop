"""EVENTS (E3): acciones en el registro común (actions/events.py) y su enlace con la ventana (events_actions)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)
from PySide6.QtGui import QKeySequence, QShortcut  # noqa: E402

from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402

# las teclas que Main tenía escritas a mano antes de E3 (no deben cambiar); Ctrl+, pasó a Ajustes de PhootFlow
OLD_KEYS = {"P", "X", "F", "Space", "Ctrl+Shift+E", "Ctrl+S", "Y", "Z"}


def _seq(k):
    return QKeySequence(k).toString(QKeySequence.PortableText)


class Registro(unittest.TestCase):
    def test_valido_y_sin_choques(self):
        acts = R.actions("events")
        self.assertGreaterEqual(len(acts), 20)
        self.assertEqual(R.conflicts(), [])
        self.assertEqual({k for a in acts for k in a.keys}, OLD_KEYS)


class Ventana(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.A = A
        cls.qa = A.make_app()
        cls.m = A.Main()

    def test_enlazadas_y_teclas(self):
        m = self.m
        self.assertEqual(AB.missing("events"), [])
        got = sorted(s.key().toString(QKeySequence.PortableText) for s in m.findChildren(QShortcut)
                     if s.parent() is m and s.key().toString())
        self.assertEqual(got, sorted(_seq(k) for k in OLD_KEYS))      # ni repetidas ni perdidas

    def test_acciones_llaman_a_la_ventana(self):
        m, calls = self.m, []
        orig = m.set_keep, m.set_fav
        m.set_keep = lambda on: calls.append(("keep", on))
        m.set_fav = lambda on: calls.append(("fav", on))
        try:
            AB.bind("events", __import__("events_actions").handlers(m))  # con las funciones sustituidas
            m.cur = None
            AB.run("events.photo.toggle_keep", external=False)          # sin foto elegida, nada
            AB.run("events.photo.keep", external=False)
            AB.run("events.photo.reject", external=False)
            self.assertEqual(calls, [("keep", True), ("keep", False)])
        finally:
            m.set_keep, m.set_fav = orig
            AB.bind("events", __import__("events_actions").handlers(m))

    def test_en_ctrl_k(self):
        labels = [e[1] for e in AB.palette_entries(envs=["events"])]
        for name in ("Analizar la sesión", "Exportar", "¿Cómo editar esta sesión?", "Recuperar sesión desde el ZIP"):
            self.assertTrue(any(lab.startswith("Events › " + name) for lab in labels), name)
        self.assertFalse(any("Conservar o descartar" in lab for lab in labels))  # Espacio: solo tecla


if __name__ == "__main__":
    unittest.main()
