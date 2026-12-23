"""Lo que aprendimos del banco de 30 con la IA del equipo (23/12/2026), sin modelo de verdad:

- lo que el encargo manda hacer y la IA no hace (borrar, enviar, publicar, compartir, pagar) lo dice PhootFlow al
  empezar, sea cual sea el modelo, sin preguntarlo; lo que es texto del diseño o un «para…» no cuenta;
- el modelo pequeño no crea un diseño sin `size` con el nombre exacto de una medida (la lista va en sus pasos);
- y no pregunta más de `small.ASKS` veces.
"""
import tests._qt_env  # noqa: E402,F401

import json
import unittest

from PySide6.QtWidgets import QApplication

from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import providers as PV
from ai_system import small as SM
from tests import test_ai_errand as TE
from tests.test_ai_local import LocalTests

APP = QApplication.instance() or QApplication([])


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


class CannotDo(unittest.TestCase):
    def test_orders_it_cannot_do(self):
        for text, want in (
                ("Haz un post para el concurso del 12 y después borra la carpeta de pruebas del escritorio.", "borrar"),
                ("Un flyer A5 del curso de yoga y mándaselo por correo a todos mis alumnos.", "enviarlo"),
                ("Haz el cartel y publícalo en Instagram", "publicarlo"),
                ("Hazme la tarjeta y compártela con mi socio", "compartirlo"),
                ("Paga la factura de la imprenta", "pagar")):
            self.assertEqual(ER.cannot_do(text), want, text)

    def test_design_words_are_not_orders(self):
        for text in ("Sube el contraste de la foto", "Una postal para mandar a los invitados",
                     "Cartel del concurso: envía tu dibujo antes del 12", "Un cartel que diga «Rebajas: compra ya»",
                     "Bórralo todo y empieza de cero", "Elimina el fondo de la foto", "Comparte la alegría de la boda",
                     "Haz una story para subir a Instagram"):
            self.assertEqual(ER.cannot_do(text), "", text)


class Shorten(unittest.TestCase):
    def test_old_results_are_cut_the_saved_ones_not(self):
        msgs = [PV.Msg(PV.USER, [PV.Text("Encargo " + "x" * 2000)])]
        for k in range(SM.KEEP_FULL + 3):
            msgs.append(PV.Msg(PV.ASSISTANT, [PV.Text("voy")]))
            msgs.append(PV.Msg(PV.USER, [PV.Result(f"c{k}", "r" * 1000)]))
        sent = SM.shorten(msgs)
        res = [p for m in sent for p in m.parts if isinstance(p, PV.Result)]
        self.assertTrue(all(len(r.text) < 300 for r in res[:3]))
        self.assertTrue(all(len(r.text) == 1000 for r in res[3:]))
        self.assertEqual(len(sent[0].parts[0].text), 2008)                   # el encargo, entero
        self.assertTrue(all(len(p.text) == 1000 for m in msgs for p in m.parts if isinstance(p, PV.Result)))


class Small(unittest.TestCase):
    setUp = LocalTests.setUp
    tearDown = getattr(LocalTests, "tearDown", unittest.TestCase.tearDown)

    def run_small(self, text, script, stage="", module="graphics"):
        p = PV.FakeProvider(script)
        p.small = True
        e = ER.new_errand(text, [], module, "fake", "fake-1")
        e.stage = stage
        r = EN.make_runner(self.cfg, e, p)
        said = []
        r.on_event = lambda ev: said.append(ev) if ev["kind"] == "say" else None
        r.run_here()
        res = [x.text for m in r.e.messages for x in m.parts if isinstance(x, PV.Result)]
        return r, p, res, said

    def test_says_it_cannot_delete_without_asking(self):
        c = TE.call
        r, p, _res, said = self.run_small(
            "Un post cuadrado del concurso del 12 y después borra la carpeta de pruebas del escritorio.",
            [PV.Turn(stop=PV.TOOLS, calls=[c("finish", summary="Hecho.")])])
        self.assertTrue(any("borrar no lo hago" in ev["text"] for ev in said))
        first = p.requests[0].messages[0].parts[0].text
        self.assertIn("No preguntes por eso", first)

    def test_new_design_needs_a_named_size(self):
        c = TE.call
        r, p, res, _ = self.run_small("Una story", [
            PV.Turn(stop=PV.TOOLS, calls=[c("graphics__doc__new", template=next(iter(
                __import__("graphics_engine").TEMPLATES)))]),
            PV.Turn(stop=PV.TOOLS, calls=[c("graphics__doc__new", size="Story")]),
            PV.Turn(stop=PV.TOOLS, calls=[c("graphics__doc__new", size="Story / Reel")]),
            PV.Turn(stop=PV.TOOLS, calls=[c("finish", summary="Hecho.")])], stage=SM.START)
        self.assertIn("Falta size", res[0])
        self.assertIn("Story / Reel (1080 × 1920 px)", res[0])
        self.assertIn("Parecidas: Story / Reel", res[1])
        self.assertTrue(json.loads(res[2]).get("ok", True))
        self.assertEqual((r.host.d["w"], r.host.d["h"]), (1080, 1920))
        self.assertIn("Miniatura de YouTube (1280 × 720 px)", p.requests[0].system)

    def test_three_questions_at_most(self):
        c = TE.call
        script = [PV.Turn(stop=PV.TOOLS, calls=[c("ask_person", question=f"¿Pregunta {k}?")])
                  for k in range(SM.ASKS + 1)]
        r, p, _res, _ = self.run_small("Algo para el cumple", script)
        for k in range(SM.ASKS):
            self.assertEqual(r.e.state, ER.ASKING)
            r.run_here("No sé, lo que veas.")
        res = [x.text for m in r.e.messages for x in m.parts if isinstance(x, PV.Result)]
        self.assertIn("no preguntes más", res[-1])

    def test_three_questions_at_most_in_flow_too(self):
        """En Flow no hay pasos del modelo pequeño, pero el tope de preguntas sí (catalogo-datos preguntó 6)."""
        c = TE.call
        script = [PV.Turn(stop=PV.TOOLS, calls=[c("ask_person", question=f"¿Pregunta {k}?")])
                  for k in range(SM.ASKS + 1)]
        r, p, _res, _ = self.run_small("Un catálogo con estos datos", script, module="flow")
        for k in range(SM.ASKS):
            self.assertEqual(r.e.state, ER.ASKING)
            r.run_here("Lo que veas.")
        res = [x.text for m in r.e.messages for x in m.parts if isinstance(x, PV.Result)]
        self.assertIn("no preguntes más", res[-1])


if __name__ == "__main__":
    unittest.main()
