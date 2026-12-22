"""Agentes externos en la ventana (A2): apagado por defecto, el interruptor de Ajustes enciende el puente, el
indicador sale con algo conectado, «Cortar ya» corta y borra el secreto, y un relevo de verdad (otro proceso) añade
un título a un diseño de Graphics de verdad solo con el clic de la persona en la tarjeta."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import app_settings_ui as AJ  # noqa: E402
import approval as AP  # noqa: E402
from actions import registry as R  # noqa: E402
from ai_system import bridge as B  # noqa: E402
from ai_system import bridge_ui as BU  # noqa: E402
from ai_system import mcp_server as M  # noqa: E402

R.load_builtin()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def pump(cond, secs=10):
    end = time.time() + secs
    while not cond() and time.time() < end:
        APP.processEvents()
        time.sleep(0.01)
    return cond()


class Ui(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.s = QSettings(os.path.join(self.cfg, "s.ini"), QSettings.IniFormat)
        self.asked = []
        self.svc = BU.AgentService(self.cfg, self.s, mode=lambda: "hybrid", ask=self._ask)

    def tearDown(self):
        self.svc.shutdown()

    def _ask(self, view):
        self.asked.append(view)
        return AP.response(AP.from_dict(view), "approve")

    def test_off_by_default_and_settings_group(self):
        self.assertFalse(BU.enabled(self.s))
        page = AJ.Page("ai")
        BU.build_group(page, self.svc, self.s, AJ)
        APP.processEvents()
        g = page.groups[-1]
        self.assertEqual(g.title, "Agentes externos")
        keys = [r.key for r in g.rows]
        self.assertEqual(keys, ["agents", "agents_status", "agents_log", "agents_howto"])
        tog = g.rows[0].control
        self.assertFalse(tog.isChecked())
        self.assertFalse(os.path.exists(B.info_path(self.cfg)))
        tog.setChecked(True)
        self.assertTrue(BU.enabled(self.s))
        self.assertTrue(os.path.exists(B.info_path(self.cfg)))
        pill = BU.Indicator(self.svc)
        self.assertTrue(pill.isHidden())                                     # nada conectado: no se ve

        out = {}

        def agent():
            ln = M.Link(self.cfg, lambda: "Claude de prueba")
            out["list"] = ln.ask("list", {}, 10)
            out["link"] = ln
        t = threading.Thread(target=agent)
        t.start()
        self.assertTrue(pump(lambda: "list" in out))
        t.join()
        self.assertTrue(pump(lambda: not pill.isHidden()))
        self.assertEqual(pill.text(), "● Agente conectado")                  # nunca un nombre fijo
        self.assertIn("«Claude de prueba»", pill.toolTip())
        names = [x["name"] for x in out["list"]["tools"]]
        self.assertIn("graphics.object.group", names)
        status = g.rows[1].control.findChildren(type(AJ.label("", "x")))[0]
        self.assertTrue(pump(lambda: "«Claude de prueba»" in status.text()))
        cut = g.rows[1].control.findChildren(type(AJ.button("")))[0]
        cut.click()                                                          # «Cortar ya»
        self.assertFalse(tog.isChecked())
        self.assertFalse(BU.enabled(self.s))
        self.assertFalse(os.path.exists(B.info_path(self.cfg)))
        self.assertTrue(pump(lambda: pill.isHidden()))
        with self.assertRaises(ConnectionError):
            out["link"].ask("list", {}, 5)
        page.deleteLater()

    def test_off_costs_nothing(self):
        """Apagado: ni tubería, ni secreto, ni hilos, y la barra no pide más ancho con la píldora."""
        import shell_bars as SB
        before = {t.name for t in threading.enumerate()}

        class Sh:
            pass
        sh = Sh()
        sh.s = self.s
        sh.menus = SB.MenuStrip("mouse")
        w0 = sh.menus.minimumSizeHint().width()
        svc = BU.install(sh, self.cfg)
        self.assertIsNone(svc.bridge)
        self.assertFalse(os.path.exists(B.info_path(self.cfg)))
        self.assertEqual({t.name for t in threading.enumerate()} - before, set())
        self.assertTrue(sh.agent_pill.isHidden())
        sh.menus.resize(1435, 34)
        sh.menus.show()
        sh.agent_pill.update_state({"connected": True, "client": "Un nombre larguísimo que dice el programa"})
        pump(lambda: sh.agent_pill.isVisible(), 2)
        self.assertTrue(sh.agent_pill.isVisible())
        self.assertEqual(sh.menus.minimumSizeHint().width(), w0)                 # fuera del layout
        self.assertGreater(sh.agent_pill.x(), sh.menus.menubar.geometry().right())   # no tapa los menús
        sh.menus.resize(w0, 34)                                                  # sin sitio: no se ve
        pump(lambda: sh.agent_pill.isHidden(), 2)
        self.assertTrue(sh.agent_pill.isHidden())
        self.assertEqual(BU.declared("Un nombre larguísimo que dice el programa"), "«Un nombre larguís…»")
        sh.menus.close()

    def test_real_graphics_from_another_process(self):
        import graphics
        v = graphics.GraphicsView(tempfile.mkdtemp())
        v.resize(1200, 800)
        v.show()
        v._show_editor()
        APP.processEvents()
        n = len(v.d["elements"])
        self.svc.set_enabled(True)
        env = dict(os.environ, PHOOTFLOW_CFG=self.cfg, PYTHONIOENCODING="utf-8")
        meta = {"_meta": {M.K_VER: "2026-07-28", M.K_CAPS: {}, M.K_INFO: {"name": "agente-prueba"}}}
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": meta},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {**meta, "name": "graphics.text.add_title", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {**meta, "name": "graphics.edit.delete", "arguments": {}}}]
        p = subprocess.Popen([sys.executable, "-I", os.path.join(ROOT, "phootflow_mcp.py")], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        p.stdin.write("".join(json.dumps(m) + "\n" for m in msgs).encode())
        p.stdin.close()
        self.assertTrue(pump(lambda: p.poll() is not None, 60))                # la ventana atiende mientras tanto
        out = [json.loads(x) for x in p.stdout.read().splitlines()]
        p.stdout.close()
        p.stderr.close()
        self.assertEqual([m["id"] for m in out], [1, 2, 3])
        self.assertFalse(out[1]["result"]["isError"], out[1])
        self.assertEqual(len(self.asked), 1)                                   # Híbrido: la tarjeta, con el clic
        self.assertEqual(AP.from_dict(self.asked[0]).action_id, "graphics.text.add_title")
        self.assertEqual(len(v.d["elements"]), n + 1)
        self.assertEqual(out[2]["error"]["code"], M.INVALID_PARAMS)            # borrar: no existe para el agente
        self.assertEqual(len(v.d["elements"]), n + 1)
        calls = self.svc.recent()
        self.assertEqual(calls[0]["tool"], "graphics.text.add_title")
        self.assertEqual(calls[0]["origin"], "agent")
        v.save_timer.stop()
        v.close()
        v.deleteLater()


if __name__ == "__main__":
    unittest.main()
