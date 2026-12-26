"""Selector Manual · Híbrido · IA (ai_mode + ai_mode_ui): guardar, limpiar, barra de menús, Ctrl+K y Ajustes."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class _Dict:
    def __init__(self, d=None):
        self.d = dict(d or {})

    def value(self, k, default=None):
        return self.d.get(k, default)

    def setValue(self, k, v):
        self.d[k] = v


class Nucleo(unittest.TestCase):
    def test_por_defecto_hibrido(self):
        import ai_mode as AM
        self.assertEqual(AM.DEFAULT, AM.HYBRID)
        self.assertEqual(AM.get(_Dict()), "hybrid")
        self.assertEqual(AM.get(_Dict({AM.KEY: "nada"})), "hybrid")
        self.assertEqual(AM.get(_Dict({AM.KEY: " MANUAL "})), "manual")

    def test_guardar(self):
        import ai_mode as AM
        s = _Dict()
        self.assertEqual(AM.put(s, "autonomous"), "autonomous")
        self.assertEqual(s.d["ai/mode"], "autonomous")
        self.assertEqual(AM.put(s, "x"), "hybrid")

    def test_que_se_ve(self):
        import ai_mode as AM
        self.assertTrue(AM.shows_assistant("hybrid"))
        self.assertFalse(AM.shows_assistant("manual"))
        self.assertFalse(AM.shows_assistant("autonomous"))
        self.assertTrue(AM.shows_indicator("autonomous"))
        self.assertFalse(AM.shows_indicator("hybrid"))

    def test_siguiente(self):
        import ai_mode as AM
        self.assertEqual([AM.next_mode(m) for m in AM.KEYS], ["hybrid", "autonomous", "manual"])

    def test_nombres(self):
        import ai_mode as AM
        self.assertEqual([AM.NAMES[k] for k in AM.KEYS], ["Manual", "Híbrido", "IA"])


class _Shell:
    def __init__(self, d):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QWidget
        import shell_bars as SB
        self.s = QSettings(os.path.join(d, "s.ini"), QSettings.IniFormat)
        self.menus = SB.MenuStrip()
        self.w = QWidget()


class Interfaz(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _install(self, mode=None):
        import ai_mode_ui as AMU
        from PySide6.QtWidgets import QWidget
        d = tempfile.mkdtemp()

        class Sh(QWidget):
            pass
        sh = Sh()
        base = _Shell(d)
        sh.s, sh.menus = base.s, base.menus
        if mode:
            sh.s.setValue("ai/mode", mode)
        AMU.install(sh)
        return sh

    def test_en_la_barra_de_menus(self):
        sh = self._install()
        self.assertIs(sh.ai_mode_seg.parent(), sh.menus)
        self.assertEqual(sh.ai_mode, "hybrid")
        self.assertTrue(sh.ai_mode_seg.buttons["hybrid"].isChecked())
        self.assertEqual([b.text() for b in sh.ai_mode_seg.buttons.values()], ["Manual", "Híbrido", "IA"])

    def test_lee_lo_guardado(self):
        sh = self._install("manual")
        self.assertTrue(sh.ai_mode_seg.buttons["manual"].isChecked())

    def test_pulsar_guarda_y_avisa(self):
        import ai_mode_ui as AMU
        sh = self._install()
        got = []
        AMU.on_change(sh, got.append)
        sh.ai_mode_seg.buttons["autonomous"].click()
        self.assertEqual(sh.s.value("ai/mode"), "autonomous")
        self.assertEqual(got, ["autonomous"])
        self.assertEqual(sh.ai_mode, "autonomous")

    def test_elegir_avisa_aunque_ya_este(self):
        sh = self._install("autonomous")
        got = []
        sh.ai_mode_seg.chosen.connect(got.append)
        sh.ai_mode_seg.buttons["autonomous"].click()
        self.assertEqual(got, ["autonomous"])

    def test_set_mode_mueve_el_selector(self):
        import ai_mode_ui as AMU
        sh = self._install()
        AMU.set_mode(sh, "manual")
        self.assertTrue(sh.ai_mode_seg.buttons["manual"].isChecked())
        self.assertEqual(sh.s.value("ai/mode"), "manual")

    def test_un_oyente_que_falla_no_para(self):
        import ai_mode_ui as AMU
        sh = self._install()
        got = []
        AMU.on_change(sh, lambda m: 1 / 0)
        AMU.on_change(sh, got.append)
        AMU.set_mode(sh, "manual")
        self.assertEqual(got, ["manual"])

    def test_menu_con_ajustes(self):
        sh = self._install()
        m = sh.ai_mode_seg.menu()
        texts = [a.text() for a in m.actions() if not a.isSeparator()]
        self.assertEqual(len(texts), 4)
        self.assertIn("Cambiar en Ajustes ›", texts[-1])
        self.assertTrue(texts[1].startswith("Híbrido"))

    def test_ctrl_k(self):
        import ai_mode_ui as AMU
        from actions import bind as AB, registry as R
        sh = self._install()
        for k in ("manual", "hybrid", "autonomous"):
            a = R.get("shell.ai.mode." + k)
            self.assertIsNotNone(a)
            self.assertEqual(a.env, R.SHELL)
        AB.run("shell.ai.mode.manual")
        self.assertEqual(AMU.current(sh), "manual")

    def test_tecla(self):
        sh = self._install("manual")
        sh._ai_mode_shortcut.activated.emit()
        self.assertEqual(sh.s.value("ai/mode"), "hybrid")


class Ajustes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_fila_en_ia_y_modelos(self):
        import app_settings_ui as ASU
        from PySide6.QtCore import QSettings
        cfg = tempfile.mkdtemp()

        class Sh:
            s = QSettings(os.path.join(cfg, "s.ini"), QSettings.IniFormat)
        scr = ASU.SettingsScreen(cfg, Sh())
        scr.w_ai_mode.buttons["manual"].click()
        self.assertEqual(Sh.s.value("ai/mode"), "manual")
        scr._refresh_ai()
        self.assertTrue(scr.w_ai_mode.buttons["manual"].isChecked())


if __name__ == "__main__":
    unittest.main()
