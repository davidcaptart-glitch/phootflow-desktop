"""El encargo cuida los datos que dijo la persona (D-424), con cualquier modelo: cada cambio dice cuáles faltan y
«termina» no se acepta mientras falte alguno, como mucho DATA_TRIES veces. Proveedor falso, encargo inventado."""
import tests._qt_env  # noqa: E402,F401

import json
import unittest

from ai_system import errand as ER
from ai_system import providers as PV
from tests.test_ai_errand import Base, call, setUpModule, tearDownModule  # noqa: F401

TEXT = "Post de Instagram del mercadillo de Villaroca, el sábado 21, entrada 2 euros"


def ideas():
    return PV.Turn(stop=PV.TOOLS, calls=[call("propose_ideas", ideas=[
        {"title": "Claro", "description": "Fondo claro."}, {"title": "Oscuro", "description": "Fondo oscuro."}])])


def start(*texts):
    return PV.Turn(stop=PV.TOOLS, calls=[call("graphics__doc__new", size="Instagram cuadrado", name="Mercadillo")]
                   + [call("graphics__el__add_text", text=t, role="title" if i == 0 else "body") for i, t in enumerate(texts)])


def finish():
    return PV.Turn(stop=PV.TOOLS, calls=[call("finish", summary="Post del mercadillo.")])


def results(r):
    return [json.loads(p.text) for m in r.e.messages if m.role == PV.USER for p in m.parts if isinstance(p, PV.Result)]


class Data(Base):
    def go(self, script):
        r, prov, _ev = self.runner(script, text=TEXT)
        r.run_here()
        r.run_here("La 1")
        return r

    def test_finish_waits_for_the_missing_price(self):
        r = self.go([ideas(), start("Mercadillo de Villaroca", "Sábado 21"), finish(),
                     PV.Turn(stop=PV.TOOLS, calls=[call("graphics__el__add_text", text="Entrada 2 €", role="body", y=950)]),
                     finish()])
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)
        refused = [x for x in results(r) if str(x.get("text", "")).startswith("Aún no")]
        self.assertTrue(refused)
        self.assertIn("2 euros", refused[-1]["missing_data"])           # dice cuál falta
        self.assertNotIn("Villaroca", " ".join(refused[-1]["missing_data"]))

    def test_never_blocks_more_than_data_tries(self):
        r = self.go([ideas(), start("Mercadillo de Villaroca", "Sábado 21")] + [finish()] * (ER.DATA_TRIES + 1))
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)            # una lectura equivocada no impide terminar

    def test_nothing_missing_finishes_at_once(self):
        r = self.go([ideas(), start("Mercadillo de Villaroca", "Sábado 21 · entrada 2 €"), finish()])
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)
        self.assertFalse([x for x in results(r) if str(x.get("text", "")).startswith("Aún no")])

    def test_example_text_loop_ends_with_a_concrete_repair(self):
        """El modelo no quita el texto de ejemplo y repite «termina»: cada rechazo trae el arreglo concreto y, antes
        de rendirse, el programa oculta lo que sobra (se deshace, sigue en Capas) y lo dice en el resumen."""
        tpl = PV.Turn(stop=PV.TOOLS, calls=[call("graphics__doc__new", size="Tarjeta de visita", template="Tarjeta de visita",
                                                 name="Tarjeta")])
        r, _p, _ev = self.runner([ideas(), tpl] + [finish()] * (ER.FINISH_TRIES + ER.DATA_TRIES + 2),
                                 text="Una tarjeta de visita sencilla, decide tú los textos")
        r.run_here()
        r.run_here("La 1")
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)
        self.assertIn("siguen en Capas", r.e.summary)
        refused = [x for x in results(r) if str(x.get("text", "")).startswith("La comprobación tiene errores")]
        self.assertTrue(refused and "Arreglo concreto: graphics.el.hide" in refused[0]["text"])
        hidden = [e for pg in r.host.d["pages"] for e in pg["elements"] if e.get("hidden")]
        self.assertTrue(hidden)                                             # ocultos, no borrados

    def test_hidden_text_does_not_count(self):
        d = {"pages": [{"elements": [{"type": "text", "text": "2 €", "hidden": True}, {"type": "text", "text": "Hola"}]}]}
        self.assertEqual(ER.design_texts(d), ["Hola"])


if __name__ == "__main__":
    unittest.main()
