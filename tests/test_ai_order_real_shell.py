"""El encargo a la IA con el Shell de verdad, cuyos módulos se crean la primera vez que se entra (`Shell.made`,
`shell_wiring.view_built`): desde la bienvenida, el encargo trabaja sin crear ninguno, la ventana lateral, retocar a
mano (abre el módulo, que aún no existía, con la pieza) y volver. Motor de verdad con un proveedor falso: sin red."""
import os
import shutil
import tempfile
import unittest

from tests import _qt_env  # noqa: F401

os.environ.setdefault("APPDATA", tempfile.mkdtemp())

import app as A                                   # noqa: E402
import ai_order as AO                             # noqa: E402
import ai_order_host as AOH                       # noqa: E402
import entitlements as EN                         # noqa: E402
import shell_welcome as W                         # noqa: E402
import shell_welcome_host as SWH                  # noqa: E402
from ai_system import budget as BU                # noqa: E402
from ai_system import entry as EY                 # noqa: E402
from ai_system import keys as KY                  # noqa: E402
from ai_system import order_service as OS         # noqa: E402
from ai_system import providers as PV             # noqa: E402
from tests import test_ai_errand as TE            # noqa: E402
from tests.test_ai_order_service import Settings, poster_script  # noqa: E402
from tests.test_ai_order_ui import pump           # noqa: E402

APP = A.make_app()
TEXT = "Un cartel para la fiesta de Nochevieja de la sala"
KEY = "sk-ant-PRUEBA-NO-ES-UNA-CLAVE-123456"


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


@unittest.skipUnless(KY.available(), "sin DPAPI")
class RealShell(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        os.environ[EY.TRIAL_ENV] = "1"
        self.addCleanup(os.environ.pop, EY.TRIAL_ENV, None)
        KY.Keys(self.cfg).set("anthropic", KEY)
        BU.Budget(self.cfg).set_limits(1.0, 10.0)
        A.Shell.remember_start = False
        A.Shell.PREWARM_AFTER_MS = 10 ** 8       # sin preparar de antemano el último módulo: aquí se mira quién crea qué
        self.sh = sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh.apply_rights()
        sh.s.setValue("ai/mode", "autonomous")        # la bienvenida de pedírselo todo es la del modo IA (D-461)
        self.sv = OS.Service(self.cfg, Settings({EY.TRIAL_KEY: True}), lambda: "hybrid",
                             provider_fn=lambda s, c: PV.FakeProvider(poster_script()), battery_ok=lambda m: True)
        AO.set_service(self.sv)
        self.addCleanup(AO.set_service, None)
        sh.resize(1400, 900)
        sh.show()
        self.addCleanup(self._close)

    def _close(self):
        for o in list(getattr(self.sv, "_orders", {}).values()):
            try:
                o.send("stop")
            except Exception:
                pass
        self.sh.close()
        APP.processEvents()

    def until(self, o, phase, t=30):
        ok = pump(lambda: o.state.phase == phase and not o.busy.locked()
                  and (o.r.thread is None or not o.r.thread.is_alive()), t)
        pump(t=0.15)
        return ok

    def order(self):
        lazy = [e for e in self.sh.LAZY_VIEWS if self.sh.made(e) is None]
        self.assertIn("graphics", lazy)
        SWH.show(self.sh)
        scr = self.sh.welcome
        scr.search.setText(TEXT)
        scr.order()
        c = AOH.ctl(self.sh)
        self.assertTrue(c.shown())
        o = c.orders[c.current]
        self.assertTrue(self.until(o, AO.ASKING), o.state.problem)
        o.send("answer", values={"hour": "23:00"})
        self.assertTrue(self.until(o, AO.CHOOSING))
        o.send("choose", idea=o.state.ideas[0].id)
        self.assertTrue(self.until(o, AO.DONE), o.state.problem)
        for env in lazy:                     # encargar y trabajar no crea ningún módulo: el motor trabaja en archivos
            self.assertIsNone(self.sh.made(env), env)
        return c, o

    def test_order_side_window_and_retouch_in_a_module_not_made_yet(self):
        c, o = self.order()
        pump(t=0.2)
        c.detach()                                   # la ventana lateral con el trabajo
        self.assertIsNotNone(c.win)
        self.assertTrue(c.win.isVisible())
        c.dock()
        self.assertIsNone(c.win)
        piece = o.state.pieces[0]
        c.retouch(piece.id)
        self.assertTrue(pump(lambda: self.sh.made("graphics") is not None, 15))
        g = self.sh.made("graphics")
        self.assertIs(self.sh.stack.currentWidget(), g)       # el módulo, creado al pedirlo, a la vista
        path = o.state.piece(piece.id).path
        self.assertTrue(path and os.path.isfile(path))
        self.assertEqual(g.d.get("id"), os.path.splitext(os.path.basename(path))[0])   # el diseño del encargo
        self.assertIn("Nochevieja", [e.get("text") for p in g.d["pages"] for e in p.get("elements", p.get("els", [])) if e.get("text")])
        c.show()                                      # volver al encargo
        self.assertTrue(c.shown())

    def test_attachment_level_and_compare_with_modules_not_made(self):
        from PIL import Image
        from tests.test_ai_deepseek import ACK, Fake
        from ai_system import anthropic_api as AN
        from ai_system import openai_api as OA
        provs = {"anthropic": lambda: Fake("anthropic", AN.PRICES, False, poster_script()),
                 "openai": lambda: Fake("openai", OA.PRICES, False, poster_script())}
        self.sv = OS.Service(self.cfg, Settings(dict(ACK, **{EY.TRIAL_KEY: True, EY.PROVIDER_KEY: "anthropic"})),
                             lambda: "hybrid", provider_fn=lambda s, c: provs["anthropic"](),
                             provider_of=lambda pid, c: provs[pid]() if pid in provs else None,
                             battery_ok=lambda m: True, local_ok=lambda: False)
        AO.set_service(self.sv)
        lazy = [e for e in self.sh.LAZY_VIEWS if self.sh.made(e) is None]
        self.assertTrue(lazy)
        SWH.show(self.sh)
        scr = self.sh.welcome
        box = scr.search
        foto = os.path.join(self.cfg, "foto.jpg")
        Image.new("RGB", (96, 64), (180, 40, 40)).save(foto)
        box.setText(TEXT)
        box.add([foto])
        self.assertTrue(pump(lambda: not box.tray.reading, 10))
        self.assertTrue(box.level_btn.isVisibleTo(scr))          # el nivel, a la vista
        scr._level("anthropic:balanced")
        scr.order()
        c = AOH.ctl(self.sh)
        o = c.orders[c.current]
        self.assertTrue(self.until(o, AO.ASKING), o.state.problem)
        self.assertTrue(o.state.files)                             # la foto adjunta, en la ficha
        o.send("answer", values={"hour": "23:00"})
        self.assertTrue(self.until(o, AO.CHOOSING))
        o.send("choose", idea=o.state.ideas[0].id)
        self.assertTrue(self.until(o, AO.DONE), o.state.problem)
        c.repeat("openai:cheap")                                   # «Probar con otro nivel»
        self.assertTrue(c.view.comparing)
        o2 = [x for i, x in c.orders.items() if x is not o][0]
        self.assertTrue(self.until(o2, AO.DONE), o2.state.problem)
        pump(t=0.3)
        self.assertEqual(len(c.view.rows()), 2)
        for env in lazy:
            self.assertIsNone(self.sh.made(env), env)               # comparar tampoco crea módulos
        c._compare_act(o2.state.id, "keep", {})
        self.assertTrue(self.until(o2, AO.KEPT))
        self.assertTrue(pump(lambda: o.state.phase == AO.UNDONE, 10), o.state.phase)


if __name__ == "__main__":
    unittest.main()
