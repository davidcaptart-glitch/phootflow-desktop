"""ACADEMY D1: ejecutor guiado (estados, derechos, «Llévame», registro) y su panel."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import entitlements as EN  # noqa: E402
from academy import recipe as R  # noqa: E402
from academy import runner as RN  # noqa: E402
from academy import store as S  # noqa: E402
from actions.registry import Action  # noqa: E402

FAKE = {
    "graphics.object.group": Action("graphics.object.group", "graphics", "Agrupar", keys=("Ctrl+G",),
                                    effect="document", undo="history"),
    "graphics.tool.text": Action("graphics.tool.text", "graphics", "Texto", kind="tool", keys=("T",)),
    "graphics.gesture.alt_drag": Action("graphics.gesture.alt_drag", "graphics", "Duplicar arrastrando",
                                        kind="gesture", keys=("Alt+arrastrar",)),
    "vector.ai.trace": Action("vector.ai.trace", "vector", "Calcar", effect="document", undo="history",
                              grant="ai.vectorization"),
}


def recipe():
    return R.new_recipe("Prueba", result="Un logo", steps=[
        R.new_step("manual", env="vector", text_md="Mira el boceto"),
        R.new_step("automated", action="graphics.object.group", text_md="Agrupa"),
        R.new_step("assisted", env="graphics", action="graphics.tool.text"),
        R.new_step("automated", env="graphics", action="graphics.gesture.alt_drag"),
        R.new_step("automated", env="vector", action="vector.ai.trace"),
        R.new_step("assisted", env="graphics", action="graphics.de.mañana", text_md="Algo nuevo")])


class Machine(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.t = iter(range(1000))
        self.r = RN.Runner(recipe(), lookup=FAKE.get, log=self.log.append, clock=lambda: next(self.t))

    def test_flow(self):
        r = self.r
        self.assertEqual(r.status, RN.READY)
        c = r.start()
        self.assertEqual((r.status, c["i"], c["n"], c["first"]), (RN.RUNNING, 0, 6, True))
        r.done()
        r.skip()
        self.assertEqual(r.index, 2)
        r.back()
        self.assertEqual((r.index, r.states[1]), (1, RN.PENDING))
        r.goto(4)
        r.done()
        self.assertEqual(r.index, 5)
        r.done()
        self.assertEqual(r.index, 1)                     # vuelve a la primera pendiente
        r.pause()
        self.assertEqual(r.status, RN.PAUSED)
        r.done()                                         # seguir con un paso reanuda
        r.done()
        r.skip()
        self.assertEqual(r.status, RN.FINISHED)
        self.assertEqual(r.progress(), (6, 6))
        with self.assertRaises(RuntimeError):
            r.done()
        events = [e["event"] for e in self.log]
        self.assertEqual(events[0], "start")
        self.assertEqual(events[-1], "finish")
        self.assertEqual(self.log[-1]["skipped"], 1)          # «Atrás» devolvió el saltado a pendiente
        for e in self.log:                                # solo ids y hechos
            self.assertTrue(set(e) <= {"t", "recipe", "version", "event", "step", "kind", "action", "steps",
                                       "done", "skipped", "ok", "ran"}, e)

    def test_take_me(self):
        r = self.r
        self.assertEqual(r.take_me(0), {"env": "vector", "run": None, "hint": ""})
        tm = r.take_me(1)                                 # cambia el documento: no se lanza
        self.assertEqual((tm["env"], tm["run"]), ("graphics", None))     # entorno sacado de la acción
        self.assertIn("Agrupar", tm["hint"])
        self.assertIn("Ctrl+G", tm["hint"])
        self.assertEqual(r.take_me(2)["run"], "graphics.tool.text")       # solo vista: se lanza
        self.assertIsNone(r.take_me(3)["run"])                            # gesto
        self.assertIn("no existe", r.take_me(5)["hint"])
        self.assertEqual([p["kind"] for p in r.plan],
                         ["manual", "automated", "assisted", "manual", "automated", "manual"])

    def test_rights(self):
        ent = EN.Entitlements({"environment.graphics.access": None})
        r = RN.Runner(recipe(), lookup=FAKE.get, ent=ent, offered_by=lambda c: ["PhootFlow Complete"])
        why, offer = r.blocked(0)
        self.assertIn("Vector", why)
        self.assertEqual(offer, ["PhootFlow Complete"])
        self.assertEqual(r.blocked(1), ("", []))
        ent = EN.Entitlements({"environment.vector.access": None, "environment.graphics.access": None})
        r = RN.Runner(recipe(), lookup=FAKE.get, ent=ent)
        self.assertIn("Calcar", r.blocked(4)[0])                          # el derecho de la función
        x = R.new_recipe("X", requires={"grants": ["academy.runner"]}, steps=[R.new_step("manual", env="graphics",
                                                                                         text_md="a")])
        self.assertEqual(RN.Runner(x, lookup=FAKE.get, ent=ent).blocked(0), ("", []))   # código sin catálogo
        self.assertEqual(RN.Runner(recipe(), lookup=FAKE.get).blocked(0), ("", []))     # sin derechos: no se mira

    def test_cancel_empty_too_new(self):
        r = RN.Runner(R.new_recipe("Vacía"), lookup=FAKE.get, log=self.log.append)
        self.assertIsNone(r.start())
        self.assertEqual(r.status, RN.FINISHED)
        self.r.start()
        self.r.cancel()
        self.assertEqual(self.r.status, RN.CANCELLED)
        self.assertEqual(self.log[-1]["event"], "cancel")
        new = R.new_recipe("N", requires={"min_version": "9.0"}, steps=[R.new_step("manual", text_md="a")])
        self.assertTrue(RN.Runner(new, lookup=FAKE.get, app_version="0.4.0").too_new)

    def test_log_errors_do_not_stop(self):
        def bad(_):
            raise OSError("disco lleno")
        r = RN.Runner(recipe(), lookup=FAKE.get, log=bad)
        r.start()
        r.done()
        self.assertEqual(r.index, 1)

    def test_no_qt(self):
        code = "import sys, academy.runner; print(any(m.startswith('PySide6') for m in sys.modules))"
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "False", out.stderr)


class RunLog(unittest.TestCase):
    def test_logger_files_and_limit(self):
        d = tempfile.mkdtemp()
        try:
            st = S.Store(d)
            r = RN.Runner(recipe(), lookup=FAKE.get, log=st.run_logger("prueba"))
            r.start()
            r.done()
            runs = st.runs("prueba")
            self.assertEqual([e["event"] for e in runs[0]], ["start", "done"])
            with self.assertRaises(ValueError):
                st.run_logger("../fuera")
            with mock.patch.object(S, "RUNS", 3):
                for i in range(5):
                    st.run_logger("prueba")({"event": f"x{i}"})
            self.assertLessEqual(len(os.listdir(st.runs_dir)), 3)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Panel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.store = S.Store(os.path.join(self.d, "cfg"))
        import actions as A
        self.p = mock.patch.object(A, "get", FAKE.get)
        self.p.start()
        self.p2 = mock.patch.object(RN, "_KNOWN_GRANTS", RN._KNOWN_GRANTS)
        self.p2.start()

    def tearDown(self):
        self.p.stop()
        self.p2.stop()
        shutil.rmtree(self.d, ignore_errors=True)

    def host(self, ok=True):
        h = mock.Mock()
        h.switch.return_value = ok
        h._entitlements.return_value = EN.Entitlements(None)      # token antiguo: todo
        return h

    def test_panel_flow(self):
        from academy.ui.runner_panel import RunnerPanel
        h = self.host()
        r = self.store.save_recipe(recipe())
        p = RunnerPanel(self.store, r, host=h)
        self.assertIn("Paso 1 de 6", p.meta.text())
        self.assertFalse(p.b_back.isEnabled())
        self.assertTrue(p.take_me())
        h.switch.assert_called_with("vector")
        p.b_done.click()
        self.assertIn("Paso 2 de 6", p.meta.text())
        self.assertIn("Por ahora lo haces tú", p.hint.text())
        with mock.patch("actions.bind.run", return_value=True) as run:
            p.b_done.click()                                      # al 3: herramienta Texto
            p.take_me()
            run.assert_called_once_with("graphics.tool.text")
        p.steps.itemClicked.emit(p.steps.item(5))
        self.assertIn("Paso 6 de 6", p.meta.text())
        self.assertIn("acción desconocida", p.why.text())
        for _ in range(6):
            if p.run.status == RN.FINISHED:
                break
            p.b_done.click()
        self.assertEqual(p.run.status, RN.FINISHED)
        self.assertEqual(p.b_done.text(), "Cerrar")
        self.assertIn("Un logo", p.text.toPlainText())
        p.close()
        self.assertEqual(p.run.status, RN.FINISHED)                # terminada no se cancela
        log = self.store.runs(r["id"])[0]
        self.assertEqual(log[0]["event"], "start")
        self.assertIn("take_me", [e["event"] for e in log])

    def test_blocked_and_gate_refused(self):
        from academy.ui.runner_panel import RunnerPanel
        h = self.host(ok=False)
        h._entitlements.return_value = EN.Entitlements({"environment.graphics.access": None})
        p = RunnerPanel(self.store, self.store.save_recipe(recipe()), host=h)
        self.assertFalse(p.banner.isHidden())
        self.assertIn("Vector", p.banner_lab.text())
        self.assertFalse(p.b_take.isEnabled())
        p.b_done.click()
        self.assertTrue(p.banner.isHidden())
        with mock.patch("actions.bind.run") as run:
            self.assertFalse(p.take_me())                         # la puerta dijo que no: no se lanza nada
            run.assert_not_called()
        p.close()
        self.assertEqual(p.run.status, RN.CANCELLED)

    def test_shell_entry(self):
        import app as A
        from PySide6.QtWidgets import QWidget
        r = self.store.save_recipe(recipe())

        class FakeShell(QWidget):
            run_recipe = A.Shell.run_recipe

            def switch(self, env):
                return True

            def _entitlements(self):
                return EN.Entitlements(None)
        with mock.patch.object(A, "CFG_DIR", os.path.join(self.d, "cfg")):
            sh = FakeShell()
            panel = sh.run_recipe(r["id"])
            self.assertEqual(panel.run.recipe["id"], r["id"])
            with mock.patch.object(A.QInputDialog, "getItem", return_value=(r["name"], True)):
                again = sh.run_recipe()
            self.assertEqual(panel.run.status, RN.CANCELLED)     # el anterior se cierra
            again.close()


if __name__ == "__main__":
    unittest.main()
