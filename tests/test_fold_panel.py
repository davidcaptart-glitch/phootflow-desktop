"""Paneles plegables comunes (fold_panel) y su uso en Events, Studio, Edits y Vector."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

KEYS = [f"fold/{k}/{x}" for k in ("test.p", "events.strip", "studio.left", "edits.photos", "vector.layers",
                                   "studio.refs", "edits.refs", "vector.refs", "graphics.refs", "flow.refs",
                                   "fashion.refs")
        for x in ("open", "pin")]


class _Saved:
    """Guarda y repone las claves de QSettings que tocan las pruebas."""

    def __enter__(self):
        from PySide6.QtCore import QSettings
        self.s = QSettings("PhootFlow", "PhootFlow")
        self.old = {k: self.s.value(k) for k in KEYS}
        return self

    def __exit__(self, *a):
        for k, v in self.old.items():
            if v is None:
                self.s.remove(k)
            else:
                self.s.setValue(k, v)


class TestFold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.qa = A.make_app()

    def setUp(self):
        self.saved = _Saved().__enter__()
        for k in KEYS:
            self.saved.s.remove(k)

    def tearDown(self):
        self.saved.__exit__()

    def _host(self):
        from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget
        host = QWidget()
        h = QHBoxLayout(host)
        inner = QVBoxLayout()
        h.addLayout(inner)
        panel = QWidget()
        panel.edit = QLineEdit(panel)
        inner.addWidget(panel)
        h.addWidget(QWidget(), 1)
        return host, inner, panel

    def test_tira_fijar_y_tocar(self):
        import fold_panel as FP
        host, inner, panel = self._host()
        f = FP.Fold("test", "p", panel, "Panel", "left")
        self.assertIs(FP.find_layout(panel), inner)
        self.assertIsNotNone(f.strip)
        self.assertEqual(inner.indexOf(f.strip), 0)
        host.show()
        self.assertTrue(panel.isVisible())
        self.assertFalse(f.strip.isVisible())
        f.touch()                                   # sin fijar: tocar el lienzo lo pliega, sin recordarlo
        self.assertFalse(panel.isVisible())
        self.assertTrue(f.strip.isVisible())
        self.assertIsNone(self.saved.s.value("fold/test.p/open"))
        f.strip.clicked.emit()
        self.assertTrue(panel.isVisible())
        f.pin_btn.setChecked(True)                  # fijado: tocar no lo pliega
        f.touch()
        self.assertTrue(panel.isVisible())
        f.fold_btn.click()                          # «‹» sí, y se recuerda
        self.assertFalse(panel.isVisible())
        self.assertFalse(FP._bool(self.saved.s.value("fold/test.p/open"), True))
        from PySide6.QtWidgets import QWidget
        g = FP.Fold("test", "p", QWidget(), "Otro")  # el estado se recuerda por módulo y clave
        self.assertTrue(g.pinned())
        self.assertFalse(g.is_open())

    def test_tab_y_campos_de_texto(self):
        import fold_panel as FP
        host, _inner, panel = self._host()
        f = FP.Fold("test", "p", panel, "Panel")
        FP.install_tab(host, [f])
        host.show()
        FP.tab([f])
        self.assertFalse(f.is_open())
        self.assertTrue(f.by_tab)
        FP.tab([f])
        self.assertTrue(f.is_open())
        self.assertTrue(FP._is_text(panel.edit))
        f.set_enabled(False)                        # deshabilitado: siempre a la vista y sin «Fijar ‹»
        FP.tab([f])
        self.assertTrue(panel.isVisible())
        self.assertTrue(f.pin_btn.isHidden())

    def test_tab_al_escribir_pasa_al_campo_siguiente(self):
        """La tecla de verdad: antes el atajo se llamaba a sí mismo sin fin y el programa se cerraba."""
        import fold_panel as FP
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget
        host = QWidget()
        lay = QVBoxLayout(host)
        a, b = QLineEdit(), QLineEdit()
        lay.addWidget(a)
        lay.addWidget(b)
        f = FP.Fold("test", "p", QWidget(host), "Panel")
        sc = FP.install_tab(host, [f])
        host.show()
        host.activateWindow()
        a.setFocus()
        QApplication.processEvents()
        QTest.keyClick(host.windowHandle(), Qt.Key_Tab)
        self.assertIs(QApplication.focusWidget(), b)
        self.assertTrue(f.is_open())                # no pliega nada
        self.assertTrue(sc.isEnabled())
        host.close()

    def test_legado_y_many(self):
        import fold_panel as FP
        from PySide6.QtWidgets import QWidget
        self.saved.s.setValue("test/legacy_open", "0")
        try:
            f = FP.Fold("test", "p", QWidget(), "P", legacy_open="test/legacy_open")
            self.assertFalse(f.is_open())
        finally:
            self.saved.s.remove("test/legacy_open")
        ws = [QWidget(), QWidget()]
        for w in ws:
            w.show()
        m = FP.Many(lambda: ws)
        FP.tab([m])
        self.assertFalse(any(w.isVisible() for w in ws))
        FP.tab([m])
        self.assertTrue(all(w.isVisible() for w in ws))


class TestModules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = _Saved().__enter__()
        for k in KEYS:
            cls.saved.s.remove(k)
        import app as A
        import entitlements as EN
        cls.qa = A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.resize(1440, 900)
        cls.sh.show()

    @classmethod
    def tearDownClass(cls):
        cls.saved.__exit__()

    def test_events_tira(self):
        import events_layout as EL
        m = self.sh.events
        f = m.ev_fold
        self.assertTrue(f.pinned())                 # por defecto, fijada
        EL.set_mode(m, "loupe")
        f.touch()
        self.assertTrue(f.is_open())
        f.set_open(False)
        self.assertTrue(m.ev_strip.isHidden())
        EL.set_mode(m, "grid")                      # en Rejilla es el contenido
        self.assertFalse(m.ev_strip.isHidden())
        self.assertTrue(f.fold_btn.isHidden())
        EL.set_mode(m, "loupe")
        self.assertTrue(m.ev_strip.isHidden())
        f.set_open(True)
        self.assertIs(m.fold_tab.parent(), m)

    def test_studio_izquierda(self):
        import studio_layout as SL
        from PySide6.QtWidgets import QMenu
        v = self.sh.studio
        f = v.st_fold
        self.assertFalse(f.pinned())
        f.set_open(True)
        self.assertFalse(v.st_left.isHidden())
        f.touch()
        self.assertTrue(v.st_left.isHidden())
        self.assertFalse(f.strip.isHidden())
        SL._toggle_side(v, "left")
        self.assertTrue(f.is_open())
        menu = QMenu()
        acts = SL.fill_window_menu(v, menu)
        self.assertTrue(acts[0].isChecked())
        f.set_open(False)

    def test_edits_fotos(self):
        import edits_layout as EDL
        v = self.sh.edits
        f = v.ed_fold
        EDL.toggle_left(v, True)
        self.assertFalse(v.ed_left.isHidden())
        self.assertIn(f.pin_btn, v.ed_left.findChildren(type(f.pin_btn)))
        EDL.toggle_left(v)
        self.assertTrue(v.ed_left.isHidden())
        self.assertFalse(f.strip.isHidden())
        f.strip.clicked.emit()
        self.assertTrue(f.is_open())

    def test_vector_capas_y_paneles(self):
        import fold_panel as FP
        import vector_layout as VL
        v = self.sh.vector
        VL.toggle_layers(v, True)
        self.assertFalse(v.vx_layers.isHidden())
        self.assertIn("▾", v.vx_layers_btn.text())
        self.assertIsNone(v.vx_fold.strip)          # flotante: su botón hace de tira
        v.vx_fold.touch()
        self.assertTrue(v.vx_layers.isHidden())
        VL.toggle_layers(v, True)
        FP.tab(v.fold_panels)
        self.assertTrue(v.vx_layers.isHidden())
        FP.tab(v.fold_panels)
        self.assertFalse(v.vx_layers.isHidden())
        VL.toggle_layers(v, False)


if __name__ == "__main__":
    unittest.main()
