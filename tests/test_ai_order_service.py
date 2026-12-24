"""El motor de encargos con el contrato de la ventana (`ai_order`, D-253), con un proveedor falso y sin red: el
cartel de principio a fin, la ficha (D-252), las órdenes de la ventana y volver a abrir PhootFlow."""
import tests._qt_env  # noqa: E402,F401

import json
import os
import shutil
import tempfile
import time
import unittest

from PySide6.QtWidgets import QApplication

import ai_order as AO
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import keys as KY
from ai_system import order_service as OS
from ai_system import providers as PV
from tests import test_ai_errand as TE

APP = QApplication.instance() or QApplication([])


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


class Settings(dict):
    def value(self, k, d=None):
        return self.get(k, d)

    def setValue(self, k, v):
        self[k] = v


def poster_script():
    c = TE.call
    return [
        PV.Turn(stop=PV.TOOLS, calls=[c("graphics_formats", use="cartel para pegar en la calle")]),
        PV.Turn(stop=PV.TOOLS, calls=[c("brief", facts=[
            {"key": "what", "label": "Qué", "value": "Cartel de la fiesta de Nochevieja", "source": "said"},
            {"key": "where", "label": "Dónde", "value": "Pegado en la calle", "source": "guess"},
            {"key": "size", "label": "Medida", "value": "A3 vertical", "source": "guess"},
            {"key": "date", "label": "Fecha", "value": "", "source": "missing"}],
            questions=[{"id": "hour", "text": "¿A qué hora empieza?", "options": [
                {"value": "22:00", "label": "22:00"}, {"value": "23:00", "label": "23:00"}], "value": "23:00"}])]),
        PV.Turn(stop=PV.TOOLS, calls=[c("propose_ideas", ideas=[
            {"title": "Medianoche", "description": "Título grande dorado."},
            {"title": "Cuenta atrás", "description": "Solo letra."}])]),
        PV.Turn(stop=PV.TOOLS, calls=[
            c("graphics__doc__new", size="Póster A3", name="Cartel Nochevieja", background="#101418"),
            c("graphics__el__add_text", text="Nochevieja", role="title"),
            c("graphics__el__add_text", text="31 de diciembre · 23:00", role="body")]),
        PV.Turn(stop=PV.TOOLS, calls=[c("finish", summary="Cartel A3 con el título grande para leerse de lejos.")]),
    ]


def wait(o, phase, t=30):
    end = time.time() + t
    while time.time() < end:
        if o.state.phase == phase and (o.r.thread is None or not o.r.thread.is_alive() or phase == AO.WORKING):
            if not o.busy.locked():
                return True
        time.sleep(0.02)
    return False


@unittest.skipUnless(KY.available(), "sin DPAPI")
class OrderServiceTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        os.environ[EN.TRIAL_ENV] = "1"
        self.s = Settings({EN.TRIAL_KEY: True})
        KY.Keys(self.cfg).set("anthropic", "sk-ant-PRUEBA-NO-ES-UNA-CLAVE-123456")
        BU.Budget(self.cfg).set_limits(1.0, 10.0)
        self.prov = PV.FakeProvider(poster_script())
        self.svc = OS.Service(self.cfg, self.s, provider_fn=lambda s, c: self.prov, battery_ok=lambda m: True)

    def tearDown(self):
        os.environ.pop(EN.TRIAL_ENV, None)
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_off_unless_everything_is_there(self):
        self.assertTrue(self.svc.ready())
        os.environ.pop(EN.TRIAL_ENV)
        self.assertFalse(self.svc.ready())                       # instalación normal: no se ofrece
        os.environ[EN.TRIAL_ENV] = "1"
        self.svc.mode = lambda: "manual"
        self.assertFalse(self.svc.ready())
        self.svc.mode = lambda: "hybrid"
        self.svc.battery_ok = lambda m: False
        self.assertFalse(self.svc.ready())

    def test_draft(self):
        d = self.svc.draft("Un cartel para la fiesta de Nochevieja")
        self.assertTrue(d.can)
        self.assertIn("$", d.cap)                                 # la moneda que es verdad
        self.assertIn("Este encargo, como mucho", d.cap)           # cuánto puede costar, antes de encargar
        self.assertIn("fotos tapadas en gris", d.egress.text)
        d = self.svc.draft("Un flyer para la fiesta y luego mándalo por correo a mis clientes")
        self.assertTrue(d.can)
        self.assertIn("no envía correos", d.what)                 # antes de encargar, no después
        d = self.svc.draft("Edita el vídeo de la boda")
        self.assertFalse(d.can)

    def test_what_it_says_before_ordering_is_short(self):
        """Lámina IAChat8 (D-354): lo que avisa antes de encargar, corto y sin repetirse; si no hay nada, nada."""
        cases = {
            "Hazme el cartel de Nochevieja y mándalo por correo a los socios":
                "Hago el diseño. PhootFlow no envía correos: eso lo haces tú.",
            "Hazme el cartel de Nochevieja y un vídeo para las historias": "Hago el diseño. El vídeo, aún no.",
            "Hazme el cartel de Nochevieja": "",
            "Un post para Instagram y publícalo en instagram":
                "Hago el diseño. PhootFlow no publica en tus redes: eso lo haces tú.",
        }
        for text, what in cases.items():
            d = self.svc.draft(text)
            self.assertTrue(d.can, text)                         # informa, no frena
            self.assertEqual(d.what, what, text)
        d = self.svc.draft("Un rótulo para la furgoneta")
        self.assertTrue(d.what.startswith("Hago el diseño. Ponerlo sobre la plantilla del vehículo"), d.what)
        self.assertEqual(d.what.count("tú"), 0)

    def test_poster_end_to_end(self):
        o = self.svc.start("Un cartel para la fiesta de Nochevieja de la sala")
        self.assertTrue(wait(o, AO.ASKING))
        st = o.state
        self.assertEqual([f.key for f in st.facts], ["what", "where", "size", "date"])
        self.assertTrue(st.facts[1].assumed)                      # deducido: se enseña para corregirlo
        self.assertEqual(st.facts[3].value, "Falta")
        self.assertEqual(st.questions[0].options, (("22:00", "22:00"), ("23:00", "23:00")))
        o.send("answer", values={"hour": "23:00"}, rest=True)
        self.assertTrue(wait(o, AO.CHOOSING))
        self.assertEqual(len(o.state.ideas), 2)
        o.send("choose", idea="1")
        self.assertTrue(wait(o, AO.DONE))
        st = o.state
        self.assertEqual(st.pieces[0].title, "Cartel Nochevieja")
        self.assertIn("297 × 420", st.pieces[0].size.replace(",", "."))
        self.assertTrue(st.delivery and "imprenta" in st.delivery.uses[0].title.lower())
        self.assertTrue(st.spend.order.startswith("≈") and "$" in st.spend.order)
        self.assertEqual(st.egress.state, "sent")
        png = o.preview("doc", 256)
        self.assertTrue(png and png.startswith(b"\x89PNG"))
        # lo que salió al proveedor: la respuesta de la ficha como respuesta a su pregunta
        sent = json.dumps([[getattr(p, "text", "") for m in q.messages for p in m.parts] for q in self.prov.requests],
                          ensure_ascii=False)
        self.assertIn("23:00", sent)
        # se cierra PhootFlow y se vuelve a abrir: «Por validar»
        svc2 = OS.Service(self.cfg, self.s, provider_fn=lambda s, c: PV.FakeProvider([]), battery_ok=lambda m: True)
        again = svc2.orders()
        self.assertEqual([x.state.phase for x in again], [AO.DONE])
        self.assertTrue(again[0].preview("doc", 128).startswith(b"\x89PNG"))
        again[0].send("keep")
        self.assertTrue(wait(again[0], AO.KEPT))
        res = again[0].r.e.results[0]
        self.assertTrue(os.path.isfile(res["path"]) and os.path.isfile(res["pdf"]))
        self.assertEqual(os.path.dirname(res["path"]), os.path.join(self.cfg, "diseños"))

    def test_editing_one_owner_and_undo(self):
        o = self.svc.start("Un cartel para la fiesta de Nochevieja de la sala")
        wait(o, AO.ASKING)
        o.send("answer", values={"hour": "22:00"})
        wait(o, AO.CHOOSING)
        o.send("choose", idea="2")
        self.assertTrue(wait(o, AO.DONE))
        o.send("editing", piece="doc")
        end = time.time() + 10
        while not o.state.pieces[0].open_ready and time.time() < end:
            time.sleep(0.02)
        p = o.state.pieces[0]
        self.assertTrue(p.open_ready and os.path.isfile(p.path))
        o.send("edited", piece="doc")
        end = time.time() + 10
        while o.r.e.handed and time.time() < end:
            time.sleep(0.02)
        self.assertFalse(o.r.e.handed)
        o.send("undo")
        self.assertTrue(wait(o, AO.UNDONE))
        self.assertTrue(os.path.isdir(os.path.join(self.cfg, "ia", "encargos", "eliminados")))

    def test_cannot(self):
        o = self.svc.start("Revela las fotos RAW de la boda")
        self.assertEqual(o.state.phase, AO.PROBLEM)
        self.assertTrue(o.state.problem.text)


if __name__ == "__main__":
    unittest.main()
