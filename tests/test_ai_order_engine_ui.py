"""La ventana del encargo de verdad (`ai_order_ui.OrderView`) con el motor de verdad (`ai_system.order_service`) y un
proveedor falso, sin red: del encargo a «Me lo quedo» pulsando sus botones, y parar, sin conexión, tope de gasto y
cerrar PhootFlow a medias."""
import tests._qt_env  # noqa: E402,F401

import os
import shutil
import tempfile
import threading
import time
import unittest

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

import ai_order as AO
import ai_order_ui as OU
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import keys as KY
from ai_system import order_service as OS
from ai_system import providers as PV
from tests import test_ai_errand as TE
from tests.test_ai_order_service import Settings, poster_script
from tests.test_ai_order_ui import button, pump, texts

APP = QApplication.instance() or QApplication([])
TEXT = "Un cartel para la fiesta de Nochevieja de la sala"


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


class Bridge(QObject):
    """Como `ai_order_host`: el motor avisa desde su hilo y la ventana se pinta en el suyo."""
    changed = Signal(object)


@unittest.skipUnless(KY.available(), "sin DPAPI")
class EngineWindow(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        os.environ[EN.TRIAL_ENV] = "1"
        self.s = Settings({EN.TRIAL_KEY: True})
        KY.Keys(self.cfg).set("anthropic", "sk-ant-PRUEBA-NO-ES-UNA-CLAVE-123456")
        BU.Budget(self.cfg).set_limits(1.0, 10.0)

    def tearDown(self):
        os.environ.pop(EN.TRIAL_ENV, None)
        shutil.rmtree(self.cfg, ignore_errors=True)

    def service(self, prov):
        return OS.Service(self.cfg, self.s, provider_fn=lambda s, c: prov, battery_ok=lambda m: True)

    def window(self, o):
        v = OU.OrderView(o)
        b = Bridge()
        b.changed.connect(v.set_state)
        o.listen(b.changed.emit)
        self.addCleanup(lambda: o.unlisten(b.changed.emit))
        v._bridge = b
        v.set_state(o.state)
        v.resize(1360, 780)
        v.show()
        self.addCleanup(v.deleteLater)
        return v

    def until(self, o, phase, t=20):
        ok = pump(lambda: o.state.phase == phase and not o.busy.locked()
                  and (o.r.thread is None or not o.r.thread.is_alive()), t)
        pump(t=0.15)                                           # que la ventana pinte el último aviso del motor
        return ok

    def test_from_the_order_to_keep_by_clicking(self):
        o = self.service(PV.FakeProvider(poster_script())).start(TEXT)
        v = self.window(o)
        self.assertTrue(self.until(o, AO.ASKING))
        c = v.conv
        self.assertIn("¿A qué hora empieza?", texts(c))
        c.q_btn[("hour", "22:00")].click()
        button(c, "Seguir").click()
        self.assertTrue(self.until(o, AO.CHOOSING))
        self.assertIn("lo supongo yo", texts(c.parts["facts"][0]))        # deducido, para corregirlo
        c.pick(o.state.ideas[0].id)
        button(c, "Hacer esta").click()
        self.assertTrue(self.until(o, AO.DONE), o.r.e.reason)
        self.assertTrue(pump(lambda: v.work.view.isVisible(), 5))
        self.assertIn("imprenta", texts(c.parts["delivery"][0]).lower())
        self.assertIn("US$", texts(v))
        button(c, "Me lo quedo").click()
        self.assertTrue(self.until(o, AO.KEPT))
        res = o.r.e.results[0]
        self.assertTrue(os.path.isfile(res["path"]) and os.path.isfile(res["pdf"]))

    def test_stop_offline_cap_and_closing_halfway(self):
        gate = threading.Event()
        script = poster_script()
        script[4:4] = [None]                                   # tras diseñar espera: se pulsa «Parar» mientras trabaja

        def fn(req):
            t = script.pop(0)
            if t is None:
                gate.wait(10)
                return PV.Turn(text="Sigo.", stop=PV.END)
            return t
        o = self.service(PV.FakeProvider(fn=fn)).start(TEXT)
        v = self.window(o)
        self.until(o, AO.ASKING)
        o.send("answer", values={"hour": "23:00"})
        self.until(o, AO.CHOOSING)
        o.send("choose", idea=o.state.ideas[0].id)
        self.assertTrue(pump(lambda: o.state.phase == AO.WORKING and o.state.pieces, 5))
        v.steps.stop_btn.click()                               # parar
        gate.set()
        self.assertTrue(self.until(o, AO.STOPPED))
        self.assertTrue(o.state.pieces)                        # lo hecho está guardado
        # cerrar PhootFlow a medias y volver: sigue parado, con su diseño
        again = self.service(PV.FakeProvider([PV.ProviderError(PV.NETWORK, "sin red")])).orders()
        self.assertEqual([x.state.phase for x in again], [AO.STOPPED])
        o2 = again[0]
        v2 = self.window(o2)
        self.assertTrue(o2.preview("doc", 128).startswith(b"\x89PNG"))
        button(v2.conv, "Seguir").click()                     # sin conexión
        self.assertTrue(self.until(o2, AO.PROBLEM))
        self.assertEqual(o2.state.problem.kind, "offline")
        self.assertTrue(pump(lambda: bool(v2.conv.parts.get("problem")), 5))
        self.assertIn("Lo hecho está guardado", o2.state.problem.left)
        # tope de gasto: se para antes de llamar y lo dice
        BU.Budget(self.cfg).set_limits(0.0001, 10.0)
        o2.r.p = PV.FakeProvider(poster_script())
        button(v2.conv.parts["problem"][0], "Seguir desde ahí").click()
        self.assertTrue(self.until(o2, AO.PROBLEM))
        self.assertEqual(o2.state.problem.kind, "cap")
        self.assertEqual(o2.r.p.requests, [])                  # no ha llamado


if __name__ == "__main__":
    unittest.main()
