"""Vistas Una / Dividida / Cuatro en el Shell y «Exportar lo que ves» (maqueta aprobada «B + C · vista dividida»)."""
import json
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen, fuentes y la carpeta temporal que se borra al salir)
os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestPanes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import entitlements as EN
        from PySide6.QtCore import QCoreApplication
        cls.qa = A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()
        for _ in range(3):
            QCoreApplication.processEvents()
        cls.A = A

    @classmethod
    def tearDownClass(cls):
        """El Shell se cierra (Shell.closeEvent para los módulos y la pantalla de Library): si sus hilos siguieran en
        marcha al salir, Qt tumbaría el proceso aunque las pruebas hayan pasado."""
        cls.sh.close()
        cls.sh.deleteLater()

    def setUp(self):
        self.p = self.sh.panes
        self.p.set_mode("one")
        self.sh.switch("events", quiet=True)

    def tearDown(self):
        self.p.set_mode("one")

    def test_instalado_y_botones(self):
        self.assertIsNotNone(self.p)
        self.assertTrue(all(b.isEnabled() for b in self.sh.tabs.view_buttons.values()))
        self.assertIs(self.sh.stack.currentWidget(), self.sh.events)

    def test_partir_la_vista_no_agranda_la_ventana(self):
        sh, p = self.sh, self.p
        wide = sh.minimumSizeHint().width()
        for mode in ("split", "quad"):
            p.set_mode(mode)
            __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.processEvents()
            self.assertLessEqual(sh.minimumSizeHint().width(), max(wide, 1366), mode)
            self.assertLessEqual(sh.minimumSizeHint().height(), 700, mode)
        views = [f.widget for f in p.host.frames if f.widget is not None]
        p.set_mode("one")
        self.assertTrue(views and all(sh.stack.indexOf(w) >= 0 for w in views))

    def test_dividida_con_las_vistas_reales(self):
        sh, p = self.sh, self.p
        sh.tabs.view_buttons["split"].click()
        self.assertIs(sh.stack.currentWidget(), p.host)
        envs = [f.env for f in p.host.frames]
        self.assertEqual(len(envs), 2)
        self.assertEqual(envs[0], "events")
        self.assertNotEqual(envs[1], "events")                  # un módulo solo en un panel
        self.assertIs(p.host.frames[0].widget, sh.events)
        self.assertEqual(sh.stack.indexOf(sh.events), -1)       # la vista vive en el panel
        # cambiar de módulo desde el carril activa su panel; uno que no está, entra en el activo
        sh.switch(envs[1], quiet=True)
        self.assertEqual(p.host.state["active"], 1)
        self.assertIs(sh.stack.currentWidget(), p.host)
        sh.switch("vector" if envs[1] != "vector" else "flow", quiet=True)
        self.assertIn(sh.env, [f.env for f in p.host.frames])
        # elegir en un panel lo que está en el otro deja ese otro vacío
        p.host.put(1, "events")
        self.assertEqual(p.host.frames[1].env, "events")
        self.assertEqual(p.host.frames[0].env, "")
        # se recuerda
        saved = json.loads(sh.s.value("views/state"))
        self.assertEqual(saved["mode"], "split")
        # volver a Una devuelve todas las vistas a su sitio
        sh.tabs.view_buttons["one"].click()
        for env in ("events", "studio", "edits", "graphics", "vector", "flow", "fashion"):
            self.assertGreaterEqual(sh.stack.indexOf(getattr(sh, env)), 0, env)
        self.assertIs(sh.stack.currentWidget(), getattr(sh, sh.env))

    def test_library_en_un_panel(self):
        import shell_wiring as SW
        sh, p = self.sh, self.p
        p.set_mode("split")
        p.host.put(1, "library")
        scr = sh.library_screen
        self.assertIs(p.host.frames[1].widget, scr)
        self.assertEqual(sh.stack.indexOf(scr), -1)              # una sola: vive en el panel
        self.assertEqual(p.host.state["panes"][1]["env"], "library")
        # pedirla desde el carril con Library en un panel la activa allí, no crea otra
        SW.show_library(sh)
        self.assertEqual(p.host.state["active"], 1)
        self.assertIs(sh.stack.currentWidget(), p.host)
        # lo que se abre desde ella va al otro panel; nunca la sustituye
        other = p.host.frames[0].env
        target = "vector" if other != "vector" else "flow"
        sh.switch(target, quiet=True)
        self.assertEqual(p.host.frames[0].env, target)
        self.assertEqual(p.host.frames[1].env, "library")
        # soltar desde LIBRARY en un panel lo abre en ese panel
        calls = []
        orig = scr.open_asset

        def fake_open(aid):
            calls.append(aid)
            sh.switch("graphics", quiet=True)
        scr.open_asset = fake_open
        try:
            p.host.open_here(0, {"id": "x", "path": "C:/no.json"})
        finally:
            scr.open_asset = orig
        self.assertEqual(calls, ["x"])
        self.assertEqual(p.host.frames[0].env, "graphics")
        # el exportar no cuenta LIBRARY
        self.assertEqual([t.env for t in p.plan(tempfile.mkdtemp())], ["graphics"])
        # volver a Una con Library activa: Library a pantalla completa, de vuelta en el stack
        p.host.activate(1)
        p.set_mode("one")
        self.assertIs(sh.stack.currentWidget(), scr)
        self.assertGreaterEqual(sh.stack.indexOf(scr), 0)
        # y de Una (viendo Library) a Dividida: Library entra en un panel
        p.set_mode("split")
        self.assertIn("library", [f.env for f in p.host.frames])

    def test_cuatro(self):
        self.sh.tabs.view_buttons["four"].click()
        envs = [f.env for f in self.p.host.frames]
        self.assertEqual(len(envs), 4)
        self.assertEqual(len(set(envs)), 4)

    def test_exportar_lo_que_ves(self):
        sh, p = self.sh, self.p
        called = []
        orig = type(sh).export_current
        type(sh).export_current = lambda self_: called.append(self_.env)
        try:
            p.export()                                          # en Una: el de siempre
            self.assertEqual(called, ["events"])
            p.set_mode("split")
            p.export()
            self.assertFalse(p.panel.isHidden())
            self.assertEqual(len(p.panel.rows), 3)             # dos paneles + «Todo lo que ves»
            tasks = p.plan(tempfile.mkdtemp())
            self.assertEqual(len(tasks), 2)
            other = next(t for t in tasks if t.env != "events")
            p.export_one(other)                                 # sin exportador común: el de su módulo
            self.assertEqual(called[-1], other.env)
            self.assertTrue(p.panel.isHidden())
        finally:
            type(sh).export_current = orig


if __name__ == "__main__":
    unittest.main()
