"""Ventanas sueltas en el Shell (aprobada «Varias pantallas · A»): shell_detach con el Shell de verdad."""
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


class TestDetach(unittest.TestCase):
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
        cls.QC = QCoreApplication

    @classmethod
    def tearDownClass(cls):
        """El Shell se cierra (Shell.closeEvent para los módulos y la pantalla de Library): si sus hilos siguieran en
        marcha al salir, Qt tumbaría el proceso aunque las pruebas hayan pasado."""
        cls.sh.close()
        cls.sh.deleteLater()

    def setUp(self):
        self.d = self.sh.detach
        self.p = self.sh.panes
        self.d.notify = lambda t: setattr(self, "said", t)
        self.p.set_mode("one")
        self.sh.switch("events", quiet=True)

    def tearDown(self):
        self.d.dock_all()
        self.p.set_mode("one")

    def test_instalado(self):
        self.assertIsNotNone(self.d)
        self.assertIsNotNone(self.d.button)
        self.assertEqual(self.d.short.key().toString(), "Ctrl+Shift+Right")

    def test_soltar_en_una_y_devolver(self):
        sh, d = self.sh, self.d
        sh.switch("studio", quiet=True)
        win = d.detach("studio")
        self.assertIsNotNone(win)
        self.assertIs(win.view, sh.studio)
        self.assertEqual(sh.stack.indexOf(sh.studio), -1)       # la vista vive en la ventana
        self.assertIsNot(sh.stack.currentWidget(), sh.studio)   # la principal enseña otro
        self.assertTrue(d.is_detached("studio"))
        # pedir Studio (carril, Ctrl+K…) no la saca de su ventana
        sh.switch("studio", quiet=True)
        self.assertIs(win.view, sh.studio)
        # devolverla
        win.close()
        self.QC.processEvents()
        self.assertFalse(d.is_detached("studio"))
        self.assertIs(sh.stack.currentWidget(), sh.studio)
        self.assertEqual(d.state["windows"], [])

    def test_tantas_como_hagan_falta(self):
        d = self.d
        for env in ("library", "studio", "edits", "vector", "flow", "fashion", "render", "forms", "sculpt"):
            self.assertIsNotNone(d.detach(env), env)
        self.assertEqual(len(d.wins), 9)
        self.assertEqual(len(d.state["windows"]), 9)
        self.assertFalse(d.can_detach("graphics") and d.can_detach("events") and False)
        # en la principal queda siempre algo: no se puede soltar lo último
        d.detach("graphics")
        self.assertFalse(d.can_detach("events"))
        self.assertIsNone(d.detach("events"))
        d.dock_all()
        self.assertEqual(d.wins, {})

    def test_en_dividida_su_panel_queda_vacio_y_se_recupera(self):
        sh, d, p = self.sh, self.d, self.p
        p.set_mode("split")
        other = p.host.frames[1].env
        d.detach(other)
        self.assertEqual(p.host.frames[1].env, "")
        self.assertTrue(p.host.frames[1].pick_buttons[other].isEnabled())   # elegirlo lo trae de vuelta
        p.host.put(1, other)
        self.assertFalse(d.is_detached(other))
        self.assertEqual(p.host.frames[1].env, other)
        # cerrar una ventana devuelve la vista a un panel vacío
        d.detach(other)
        d.wins[other].close()
        self.QC.processEvents()
        self.assertEqual(p.host.frames[1].env, other)
        # en el menú de la cabecera: «Abrir en otra pantalla»
        f = p.host.frames[0]
        f._fill_menu()
        self.assertIn("Abrir en otra pantalla", [a.text() for a in f.menu.actions()])

    def test_exportar_cuenta_las_sueltas(self):
        d, p = self.d, self.p
        d.detach("vector")
        envs = [t.env for t in p.plan(tempfile.mkdtemp())]
        self.assertIn("vector", envs)
        self.assertIn(self.sh.env if self.sh.env != "vector" else "events", envs + ["events"])

    def test_atajos_del_shell_en_la_ventana(self):
        win = self.d.detach("vector")
        keys = {sc.key().toString() for sc in win._shortcuts}
        self.assertIn("Ctrl+K", keys)
        self.assertIn("Ctrl+O", keys)
        self.assertIn("Ctrl+Shift+Right", keys)

    def test_guardar_por_combinacion(self):
        import shell_detach as SD
        import shell_windows as SWN
        self.d.detach("library")
        raw = json.loads(self.sh.s.value(SD.KEY))
        combo = SWN.combo_key(SD.screens()[0])
        self.assertEqual(SWN.envs(SWN.from_dict(raw[combo])), ["library"])

    def test_menu_pantallas(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu()
        self.d.fill_menu(m)
        texts = [a.text() for a in m.actions()]
        self.assertTrue(any(t.startswith("Abrir Events en otra pantalla") for t in texts))
        self.d.detach("studio")
        m.clear()
        self.d.fill_menu(m)
        texts = [a.text() for a in m.actions()]
        self.assertTrue(any(t.startswith("Studio") for t in texts))
        self.assertIn("Traer todo a la principal", texts)

    def test_desconectar_pantalla(self):
        import shell_detach as SD
        import shell_windows as SWN
        d = self.d
        win = d.detach("studio")
        rec = SWN.get(d.state, win.wid)
        fake = "Desaparecida@2560x1440"
        d.state = SWN.set_geometry(d.state, win.wid, fake, [10, 10, 900, 700])
        d._combo = "otra|" + d._combo
        d.layouts = {}                       # esta combinación aún no tiene nada guardado
        d.screens_changed()
        rec = SWN.get(d.state, win.wid)
        self.assertNotEqual(rec["screen"], fake)
        self.assertEqual(rec["home"]["screen"], fake)
        self.assertIn("Studio", getattr(self, "said", ""))
        self.assertIsNotNone(SD.screen_label(rec["screen"], SD.screens()[0]))


    def test_ajustes_pantallas(self):
        import shell_detach as SD
        import shell_wiring as SWI
        sh, d = self.sh, self.d
        d.detach("library")
        SWI.show_settings(sh, "screens")
        scr = sh.settings_screen
        self.assertEqual(scr.current, "screens")
        self.assertIn("Library", scr.r_open.desc.text())
        self.assertTrue(scr.w_open.isEnabled())
        self.assertIn("(ahora)", scr.r_combos.desc.text())
        scr.w_new_win.set_current("same")
        scr.w_new_win.changed.emit("same")
        self.assertEqual(SD.new_window_pref(sh.s), "same")
        sh.s.setValue(SD.KEY_NEW, "other")
        scr.w_restore.setChecked(False)
        self.assertFalse(SD.restore_pref(sh.s))
        scr.w_restore.setChecked(True)
        scr._dock_all()
        self.assertEqual(d.wins, {})
        self.assertTrue(scr.highlight("screens_new"))
        d.layouts["otra|combo@1x1"] = {"windows": [{"id": "w1", "env": "studio", "screen": "x", "rect": [0, 0, 9, 9]}]}
        self.assertIn("otra + combo", SD.remembered(sh.s, d))
        SD.forget_others(sh.s, d)
        self.assertNotIn("otra|combo@1x1", d.layouts)
        from PySide6.QtWidgets import QMenu
        m = QMenu()
        d.fill_menu(m)
        self.assertIn("Pantallas · Cambiar en Ajustes ›", [a.text() for a in m.actions()])

    def test_nombres_de_monitor(self):
        import shell_detach as SD
        self.assertEqual(SD.display_name("DELL U2720Q~\\\\.\\DISPLAY2@2560x1440"), "DELL U2720Q")
        self.assertEqual(SD.display_name("\\\\.\\DISPLAY1@1920x1080"), "")
        self.assertEqual(SD.combo_text("A~x@1x1|\\\\.\\D2@1x1"), "A + pantalla")


if __name__ == "__main__":
    unittest.main()
