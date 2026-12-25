"""La medida que pide la persona la pone el programa (D-424, ai_system/sizes y errand._wanted_size). Frases y
encargos inventados."""
import tests._qt_env  # noqa: E402,F401

import json
import unittest

import graphics_engine as G
from ai_system import providers as PV
from ai_system import sizes as SZ
from tests.test_ai_errand import Base, call, setUpModule, tearDownModule  # noqa: F401


def want(*texts):
    w = SZ.wanted(list(texts), G.PRESETS)
    return w.default if w else None


class Wanted(unittest.TestCase):
    def test_named_sizes(self):
        self.assertEqual(want("Un post de LinkedIn para la ferina de empleo de Robledal"), "Post de LinkedIn")
        self.assertEqual(want("Banner web de la tienda de bicis Ruedas Altas"), "Banner web")
        self.assertEqual(want("Cabecera del boletín de correo de la asociación"), "Cabecera de email")
        self.assertEqual(want("Un cartel A4 para el tablón"), "A4 vertical")

    def test_the_answer_decides_over_the_request(self):
        self.assertIsNone(want("Algo para anunciar la feria del queso."))
        self.assertEqual(want("Algo para anunciar la feria del queso.", "Un cartel para el bar."), "Póster A3")
        self.assertIsNone(want("Un cartel que también sirva de post de Instagram"))     # dos medios: no decide
        self.assertEqual(want("Un cartel que también sirva de post de Instagram", "Sobre todo el cartel."), "Póster A3")

    def test_paper_or_screen_only(self):
        w = SZ.wanted(["Unas palabras en papel para la despedida"], G.PRESETS)
        self.assertTrue(w and all(G.preset_info(n)[4] == "mm" for n in w.names))

    def test_a_logo_inside_does_not_decide(self):
        self.assertEqual(want("Un cartel con el logo del club"), "Póster A3")

    def test_fits(self):
        w = SZ.wanted(["post para Instagram de la frutería"], G.PRESETS)
        self.assertTrue(SZ.fits(w, G.PRESETS, "Instagram vertical 4:5"))
        self.assertTrue(SZ.fits(w, G.PRESETS, width=1080, height=1080, unit="px"))
        self.assertFalse(SZ.fits(w, G.PRESETS, "Póster A3"))


class Errand(Base):
    def test_program_puts_the_named_size(self):
        open_ = PV.Turn(stop=PV.TOOLS, calls=[call("graphics__doc__new", size="Instagram cuadrado", name="Empleo")])
        ideas = PV.Turn(stop=PV.TOOLS, calls=[call("propose_ideas", ideas=[
            {"title": "Claro", "description": "Fondo claro."}, {"title": "Oscuro", "description": "Fondo oscuro."}])])
        r, _p, _ev = self.runner([ideas, open_, PV.Turn(stop=PV.END, text="Hecho.")],
                                 text="Un post de LinkedIn: buscamos camarero en Robledal")
        r.run_here()
        r.run_here("La 1")
        self.assertEqual(r.host.size_label(), "1200 × 1200 px")
        notes = [json.loads(p.text).get("size_note", "") for m in r.e.messages if m.role == PV.USER
                 for p in m.parts if isinstance(p, PV.Result)]
        self.assertTrue(any("Post de LinkedIn" in n for n in notes))

    def test_numbers_the_person_wrote_are_kept(self):
        open_ = PV.Turn(stop=PV.TOOLS, calls=[call("graphics__doc__new", width=800, height=300, unit="px", name="X")])
        ideas = PV.Turn(stop=PV.TOOLS, calls=[call("propose_ideas", ideas=[
            {"title": "Claro", "description": "Fondo claro."}, {"title": "Oscuro", "description": "Fondo oscuro."}])])
        r, _p, _ev = self.runner([ideas, open_, PV.Turn(stop=PV.END, text="Hecho.")],
                                 text="Un banner web de 800 × 300 para la tienda")
        r.run_here()
        r.run_here("La 1")
        self.assertEqual(r.host.size_label(), "800 × 300 px")


if __name__ == "__main__":
    unittest.main()
