"""La ayuda de la mascota (D-538): contesta con lo que hay, dice «no lo sé» y no inventa. Sin ventana y sin red."""
import tempfile
import unittest

import tests._qt_env  # noqa: F401
import assistant_help as H
from actions import registry as R


class Ayuda(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from academy.store import Store
        cls.st = Store(tempfile.mkdtemp())

    def ask(self, text, env=""):
        return H.ask(text, env, self.st)

    def test_finds_the_tool(self):
        for text, env, aid in (("¿Cómo añado un título?", "graphics", "graphics.text.add_title"), ("quitar el fondo de una foto", "graphics", "graphics.object.remove_bg"),
                               ("alinear al centro", "vector", "vector.align.hcenter"), ("¿Dónde está la pluma?", "vector", "vector.tool.pen"),
                               ("quitar una persona de la foto", "edits", "edits.edit.remove_click"), ("como entrego 120 fotos", "events", "events.session.pick_exact")):
            a = self.ask(text, env)
            self.assertEqual((a.kind, a.action), ("action", aid), text)
            self.assertTrue(a.steps and a.recipe, text)
        self.assertEqual(self.ask("alinear al centro en Graphics", "vector").env, "graphics")      # se nombra el módulo: allí

    def test_finds_the_guide_and_the_recipe(self):
        a = self.ask("¿Cómo escribo un texto en un círculo?", "vector")
        self.assertEqual((a.kind, a.guide), ("guide", "vector-texto-trazado-simbolos"))
        self.assertIn("trazado", " ".join(a.steps))
        self.assertIsNone(a.recipe)
        self.assertEqual(self.ask("título con sombra", "graphics").kind, "recipe")

    def test_says_it_does_not_know(self):
        for text in ("hazme un café", "¿Cómo hago un reloj cuántico?", "cómo hago la declaración de la renta"):
            a = self.ask(text, "graphics")
            self.assertEqual((a.kind, a.recipe, a.action), ("none", None, ""), text)
            self.assertIn("no lo sé", a.text)
        self.assertEqual(self.ask("mándalo por correo", "graphics").kind, "out")
        self.assertEqual(self.ask("", "graphics").kind, "none")
        a = self.ask("Pon el precio más grande", "graphics")                  # a medias: propone, no lo hace
        self.assertEqual(a.kind, "maybe")
        self.assertIn("Letra más grande", a.options)
        self.assertEqual(self.ask("hola").kind, "chat")

    def test_every_hint_has_an_answer(self):
        for env, hs in H.HINTS.items():
            for h in hs:
                self.assertTrue(self.ask(h, env).knows, (env, h))
                self.assertLessEqual(len(h), 36, h)

    def test_offers_only_what_exists_and_can_be_pressed(self):
        for a in R.actions():
            if H._shown(a):
                got = H._of_action(a, a.env)
                self.assertFalse(a.never, a.id)
                step = got.recipe["steps"][0] if got.recipe else None
                if a.approval_level == "confirm" and step:                    # lo que hay que confirmar, se confirma
                    self.assertTrue(step["confirm"], a.id)

    def test_the_licence_is_respected(self):
        import entitlements as EN
        a = H.ask("agrupar", "vector", self.st, EN.Entitlements({}))
        self.assertEqual((a.kind, a.recipe), ("out", None))

    def test_reads_like_a_person(self):
        self.assertTrue(H.asks("cómo pongo un texto") and H.asks("¿se puede imprimir?"))
        self.assertFalse(H.asks("pon un texto"))
        self.assertEqual(H.greeting("el diseño «Otoño»"), "¡Hola! ¿Qué hacemos con «Otoño»?")
        self.assertEqual(H.greeting(""), "¡Hola! ¿Qué hacemos hoy?")
        self.assertEqual(H.sections("## 1. Uno\n- a **b**\n  sigue\n- c\n"), [("Uno", ["a b sigue", "c"])])


if __name__ == "__main__":
    unittest.main()
