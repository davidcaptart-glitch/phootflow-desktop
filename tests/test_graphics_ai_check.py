"""graphics.doc.check ve lo que un diseño entregado no puede tener: el texto de ejemplo de la plantilla sin cambiar,
textos que se montan (también los que se salen de su caja), una forma que tapa un texto, el mismo texto dos veces y
marcos de foto vacíos. Y un diseño limpio no da errores. Sin red."""
import tests._qt_env  # noqa: E402,F401

import unittest

from PySide6.QtWidgets import QApplication

import graphics_ai_core as C

APP = QApplication.instance() or QApplication([])


def rules(d, sev=None):
    return [i["rule"] for i in C.check(d, C.Ctx())["issues"] if sev is None or i["severity"] == sev]


class Check(unittest.TestCase):
    def blank(self):
        return C.new_design(C.Ctx(), size="Instagram cuadrado", brand=False)

    def test_clean_design_has_no_errors(self):
        d = self.blank()
        C.add_text(d, C.Ctx(), "Café Lumbre abre el lunes", role="title", y=200)
        C.add_text(d, C.Ctx(), "Te esperamos a partir de las nueve", y=600)
        self.assertEqual(rules(d, "error"), [])

    def test_template_text_left_is_an_error_until_changed(self):
        d = C.new_design(C.Ctx(), template="Tarjeta de visita", brand=False)
        self.assertIn("template_text", rules(d, "error"))
        for pg in d["pages"]:
            for e in pg["elements"]:
                if e.get("type") == "text":
                    C.set_text(d, C.Ctx(), e["id"], f"Laura Gil {e['id'][:4]}")
        self.assertNotIn("template_text", rules(d))

    def test_left_over_template_text_can_be_hidden_not_deleted(self):
        """La IA no borra: un texto de ejemplo que sobra se oculta (vacío o graphics.el.hide) y sigue en Capas."""
        d = C.new_design(C.Ctx(), template="Historia de boda", size="Story / Reel", brand=False)
        texts = [e for pg in d["pages"] for e in pg["elements"] if e.get("type") == "text"]
        n = sum(len(pg["elements"]) for pg in d["pages"])
        C.set_text(d, C.Ctx(), texts[0]["id"], "Rebajas del 30 %")
        C.set_text(d, C.Ctx(), texts[1]["id"], "")
        for e in texts[2:]:
            C.hide(d, C.Ctx(), e["id"])
        self.assertNotIn("template_text", rules(d))
        self.assertEqual(sum(len(pg["elements"]) for pg in d["pages"]), n)
        self.assertTrue(all(e["hidden"] for e in texts[1:]))
        with self.assertRaises(C.ToolError):
            C.hide(d, C.Ctx(), texts[1]["id"])
        before = dict(texts[0])
        with self.assertRaises(C.ToolError) as cm:                  # «quitarlo» llevándolo fuera no vale
            C.set_box(d, C.Ctx(), texts[0]["id"], x=-100000, y=-100000, w=0.01)
        self.assertIn("graphics.el.hide", str(cm.exception))
        self.assertEqual((texts[0]["x"], texts[0]["y"]), (before["x"], before["y"]))

    def test_template_text_that_was_asked_for_is_fine(self):
        d = C.new_design(C.Ctx(), template="Tarjeta de visita", brand=False)
        asked = C.Ctx(wanted="Tarjeta para Laura Gil, Fotografía de eventos; en la espalda TU MARCA, "
                             "Tu nombre y 600 000 000 correo@ejemplo.com www.tuweb.com")
        self.assertNotIn("template_text", [i["rule"] for i in C.check(d, asked)["issues"]])

    def test_letters_falling_on_other_text(self):
        d = self.blank()
        a = C.add_text(d, C.Ctx(), "Horario de verano", role="title", y=100)["id"]
        el = next(e for e in d["pages"][0]["elements"] if e["id"] == a)
        el["h"] *= 0.4                                     # la caja se queda corta: las letras se salen de ella
        C.add_text(d, C.Ctx(), "Abierto de nueve a dos", y=el["y"] + el["h"] + 2)
        self.assertIn("overlap", rules(d, "error"))

    def test_shape_covering_text(self):
        d = self.blank()
        C.add_text(d, C.Ctx(), "Ver ahora mismo", y=500)
        C.add_shape(d, C.Ctx(), "rect", x=0, y=450, w=1080, h=200, fill="#000000")
        self.assertIn("covered_text", rules(d, "error"))

    def test_shape_behind_text_is_fine(self):
        d = self.blank()
        C.add_shape(d, C.Ctx(), "rect", x=0, y=450, w=1080, h=200, fill="#000000")
        C.add_text(d, C.Ctx(), "Ver ahora mismo", y=500, color="#FFFFFF")
        self.assertNotIn("covered_text", rules(d))

    def test_repeated_text_and_empty_frame(self):
        d = self.blank()
        C.add_text(d, C.Ctx(), "Corte y peinado", y=100)
        C.add_text(d, C.Ctx(), "Corte y peinado", y=700)
        d["pages"][0]["elements"].append({"id": "hueco1", "type": "image", "x": 100, "y": 300, "w": 300, "h": 300,
                                          "path": "", "name": "Foto (hueco)"})
        self.assertIn("repeated_text", rules(d, "warn"))
        self.assertIn("empty_frame", rules(d, "info"))       # al exportar no sale: no es un problema del diseño


class TemplateTexts(unittest.TestCase):
    def test_reading_template_texts_paints_no_background(self):
        """Para saber los textos de ejemplo no se pinta ningún fondo a tamaño real (el de «Equipo de la temporada»
        costaba 23 s la primera vez y hacía fallar los encargos de GRAPHICS en una máquina lenta)."""
        import champions as CH
        sizes = []
        real = CH.paint
        C._TPL_TEXTS = None
        try:
            CH.paint = lambda pw, ph, *a, **k: sizes.append(max(pw, ph)) or real(pw, ph, *a, **k)
            texts = C.template_texts()
        finally:
            CH.paint = real
            C._TPL_TEXTS = None
        self.assertLessEqual(max(sizes, default=0), C.TEXTS_SIDE)
        self.assertIn("equipo 1", texts)                       # lo de la plantilla del equipo sigue contando
        self.assertIn("cd local categoria infantil", texts)

    def test_hide_examples_in_one_step_keeps_them_in_layers(self):
        d = C.new_design(C.Ctx(), template="Tarjeta de visita", brand=False)
        before = sum(len(pg["elements"]) for pg in d["pages"])
        self.assertIn("template_text", rules(d, "error"))
        fix = next(i for i in C.check(d, C.Ctx())["issues"] if i["rule"] == "template_text")["fix"]
        self.assertEqual(fix["tool"], "graphics.el.hide")                    # un arreglo concreto, con su id
        r = C.hide_examples(d, C.Ctx())
        self.assertGreater(r["count"], 0)
        self.assertNotIn("template_text", rules(d))
        self.assertEqual(sum(len(pg["elements"]) for pg in d["pages"]), before)   # ocultos, no borrados
        with self.assertRaises(C.ToolError):
            C.hide_examples(d, C.Ctx())


class Fonts(unittest.TestCase):
    def test_a_template_never_leaves_a_font_that_is_not_installed(self):
        import graphics_engine as G
        ctx = C.Ctx()
        ctx.fonts = {"segoe ui", "georgia", "arial"}
        for tid in G.TEMPLATES:
            d = C.new_design(ctx, template=tid, brand=False)
            for pg in d["pages"]:
                for e in pg["elements"]:
                    if e.get("type") == "text":
                        self.assertIn(e["font"].lower(), ctx.fonts, f"{tid}: {e['font']}")
            self.assertNotIn("font_missing", [i["rule"] for i in C.check(d, ctx)["issues"]], tid)

    def test_family_and_style_count_as_installed(self):
        """Sin ventana Qt da «Arial Black» como un estilo de Arial; para el programa es una fuente que está."""
        fams = C.fonts_available()
        if "arial" in fams:
            self.assertTrue(any(f.startswith("arial ") for f in fams))


if __name__ == "__main__":
    unittest.main()
