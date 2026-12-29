"""Fase 2 del estilo común: menús con Ratón / Lápiz / Táctil, pestañas de la sesión, selector y pantalla de
espacios, y los logos de los espacios (brand_icons, familia C con su módulo)."""
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from PySide6.QtWidgets import (QApplication, QLineEdit, QMenu, QPushButton, QToolButton, QVBoxLayout,  # noqa: E402
                               QWidget)

import brand_icons as BI  # noqa: E402
import shell_bars as SB  # noqa: E402
import shell_spaces as SS  # noqa: E402

APP = QApplication.instance() or QApplication([])


class _Ent:
    """Derechos de prueba: deja todo."""

    def allowed(self, *_a, **_k):
        return True

    def __getattr__(self, name):
        return lambda *a, **k: True


class TestSpaceLogos(unittest.TestCase):
    def test_svg_of_every_space(self):
        from PySide6.QtCore import QByteArray
        from PySide6.QtSvg import QSvgRenderer
        for k in BI.SPACES:
            self.assertIn(BI.SPACE_BASE[k], BI.MODULES)
            for muted in (False, True):
                r = QSvgRenderer(QByteArray(BI.svg(k, 32, muted).encode()))
                self.assertTrue(r.isValid(), k)
            self.assertFalse(BI.pixmap(k, 24).isNull())

    def test_live_logo(self):
        # «PhootFlow en directo» (D-243): rojo de grabación, sobre Events, con el punto lleno de «REC»
        self.assertEqual(BI.SPACE_GRADIENT["live"], ("#D81B2A", "#FF6E5E"))
        self.assertEqual(BI.SPACE_BASE["live"], "events")
        s = BI.svg("live", 48)
        self.assertIn('fill="#fff"', s)
        self.assertEqual(SS.color(type("W", (), {"id": "ws:live"})()), "#D81B2A")

    def test_catalog_spaces_have_logo(self):
        import workspaces.registry as R
        R.load_builtin()
        for w in R.catalog():
            self.assertIn(SS.short_id(w), BI.SPACES, w.id)


class TestBars(unittest.TestCase):
    def test_input_mode(self):
        m = SB.InputMode("pen")
        got = []
        m.changed.connect(got.append)
        self.assertEqual(m.mode, "pen")
        m.buttons["touch"].click()
        self.assertEqual((m.mode, got), ("touch", ["touch"]))
        self.assertEqual(SB.input_mode_qss("mouse"), "")
        self.assertIn("44px", SB.input_mode_qss("touch"))

    def test_heights_come_back_from_touch(self):
        """De Táctil a Ratón, un mando con su alto puesto lo recupera (Qt lo deja en 0 al quitar el `min-height`)."""
        app = QApplication.instance()
        sheet, mode, base = app.styleSheet(), app.property("inputMode"), app.property("inputBase")
        self.addCleanup(lambda: (app.setStyleSheet(sheet), app.setProperty("inputMode", mode), app.setProperty("inputBase", base)))
        qss = "QPushButton { padding: 3px; }"
        SB.apply_input_mode("mouse", qss)
        w = QWidget()
        lay = QVBoxLayout(w)

        def make():
            out = [QPushButton("fijo"), QPushButton("mínimo"), QPushButton("libre"), QToolButton(), QLineEdit()]
            out[0].setFixedHeight(48)
            out[1].setMinimumHeight(60)
            out[3].setFixedHeight(22)
            out[4].setFixedHeight(30)
            for b in out:
                lay.addWidget(b)
            return out
        bs = make()
        w.show()
        app.processEvents()

        def low(them):
            return [b.minimumHeight() for b in them]
        was = low(bs)
        self.assertEqual(was, [48, 60, 0, 22, 30])
        for m in ("touch", "pen", "mouse"):
            SB.apply_input_mode(m, qss)
            app.processEvents()
            if m == "touch":
                new = make()                                   # nacen con el modo puesto
                app.processEvents()
            if m != "mouse":
                self.assertGreaterEqual(min(low(bs)[:4]), SB.MIN_HIT[m])
                self.assertGreaterEqual(bs[1].minimumHeight(), 60)      # ni entonces encoge el que ya era más alto
        self.assertEqual(low(bs), was)
        self.assertEqual([low(new)[i] for i in (0, 2, 3, 4)], [48, 0, 22, 30])
        bs[0].setFixedHeight(40)                                # lo que cambie después manda
        for m in ("pen", "mouse"):
            SB.apply_input_mode(m, qss)
        self.assertEqual(bs[0].minimumHeight(), 40)
        w.close()

    def test_only_what_is_seen_is_restyled(self):
        """Pasar a Lápiz o Táctil no rehace la hoja de toda la aplicación: lo que no se ve toma su tamaño al enseñarse, y lo pierde al volver."""
        from PySide6.QtWidgets import QDialog, QStackedWidget
        app = QApplication.instance()
        sheet, mode, base = app.styleSheet(), app.property("inputMode"), app.property("inputBase")
        self.addCleanup(lambda: (SB.apply_input_mode("mouse", ""), app.setStyleSheet(sheet), app.setProperty("inputMode", mode), app.setProperty("inputBase", base)))
        qss = "/* { */ QPushButton { padding: 3px; }\nQPushButton#chip { min-height: 18px; }"
        SB.apply_input_mode("mouse", qss)
        w = QWidget()
        lay, st = QVBoxLayout(w), QStackedWidget()
        top = QPushButton("arriba")
        lay.addWidget(top)
        lay.addWidget(st)
        st.setProperty(SB.STACK, True)
        st.currentChanged.connect(lambda _i: SB.spread(w))
        pages, bs, chips = [], [], []
        for i in range(2):
            pg = QWidget()
            pg.setStyleSheet("QPushButton { color: red; }")
            v = QVBoxLayout(pg)
            bs.append(QPushButton("uno"))
            chips.append(QPushButton("chip"))
            chips[-1].setObjectName("chip")
            v.addWidget(bs[-1])
            v.addWidget(chips[-1])
            st.addWidget(pg)
            pages.append(pg)
        w.show()
        app.processEvents()
        with mock.patch.object(type(app), "setStyleSheet", side_effect=AssertionError("toda la aplicación")):
            SB.apply_input_mode("touch", qss)
            self.assertGreaterEqual(min(top.minimumHeight(), bs[0].minimumHeight()), 44)
            self.assertLess(chips[0].minimumHeight(), 44)                    # el que tiene su alto en la hoja base lo conserva
            self.assertEqual((bs[1].minimumHeight(), pages[1].styleSheet()), (0, "QPushButton { color: red; }"))
            st.setCurrentIndex(1)
            self.assertGreaterEqual(bs[1].minimumHeight(), 44)
            d = QDialog(w)
            QVBoxLayout(d).addWidget(QPushButton("dentro"))
            d.show()
            self.assertGreaterEqual(d.findChild(QPushButton).minimumHeight(), 44)
            d.close()
            SB.apply_input_mode("mouse", qss)
            self.assertEqual((top.minimumHeight(), bs[1].minimumHeight(), pages[1].styleSheet()), (0, 0, "QPushButton { color: red; }"))
            st.setCurrentIndex(0)
            self.assertEqual((bs[0].minimumHeight(), pages[0].styleSheet()), (0, "QPushButton { color: red; }"))
        w.close()

    def test_many_modules_never_widen_the_window(self):
        t = SB.SessionTabs()
        t.set_session("Boda")
        t.resize(1300, 42)
        t.show()
        t.show_module("events")
        t.resize(t.width(), 42)
        self.assertEqual(t.tight, 0)
        for k in SB.SESSION_MODULES + SB.DOC_MODULES:
            t.show_module(k, "Un nombre bastante largo de " + k)
        for _ in range(3):
            APP.processEvents()
        self.assertLessEqual(t.minimumSizeHint().width(), 1300)
        self.assertGreater(t.tight, 0)
        self.assertFalse(t.tabs[SB.DOC_MODULES[-1]].name.isHidden())   # el actual conserva su nombre
        self.assertIn("Un nombre", t.tabs["graphics"].toolTip())
        t.resize(3000, 42)
        APP.processEvents()
        self.assertEqual(t.tight, 0)
        self.assertFalse(t.tabs["graphics"].name.isHidden())
        t.close()

    def test_con_todo_abierto_cabe_en_1366(self):
        """Con el estilo de la aplicación, que es más ancho: 1366 menos los 76 del carril."""
        import app as A
        old = APP.styleSheet()
        A.make_app()
        self.addCleanup(APP.setStyleSheet, old)
        for cur in SB.DOC_MODULES:
            t = SB.SessionTabs()
            t.set_session("Boda de Ana y Luis")
            t.resize(1290, 42)
            t.show()
            for k in (*SB.SESSION_MODULES, *SB.DOC_MODULES, cur):
                t.show_module(k, "Un nombre bastante largo de " + k)
            for _ in range(4):
                APP.processEvents()
            self.assertLessEqual(t.minimumSizeHint().width(), 1290, cur)
            self.assertEqual([k for k, x in t.tabs.items() if not x.name.isHidden()], [cur])
            self.assertFalse(t.tabs[cur].close.isHidden())
            t.resize(3000, 42)
            APP.processEvents()
            self.assertFalse(any(x.close.isHidden() for x in t.tabs.values()))
            t.close()

    def test_new_session_leaves_no_old_chip_on_top(self):
        t = SB.SessionTabs()
        t.resize(1300, 42)
        t.show()
        t.show_module("render")
        APP.processEvents()
        old = t.chips["render"]
        t.reset()
        t.show_module("render")
        APP.processEvents()                 # aún no se ha borrado: no puede tapar la pestaña
        self.assertTrue(old.isHidden())
        self.assertIsNot(t.session.childAt(20, 16), old)
        t.close()

    def test_session_tabs_journey(self):
        t = SB.SessionTabs()
        t.set_session("Boda")
        self.assertIn("Boda", t.pill.text())
        t.show_module("events")
        t.show_module("studio")
        t.show_module("vector", "Logo club")
        t.show_module("events")
        self.assertEqual(t.order, ["events", "studio", "vector"])
        self.assertEqual(list(t.tabs), ["vector"])          # solo los módulos con documento propio
        self.assertEqual(t.tabs["vector"].name.text(), "Logo club")
        self.assertTrue(t.session.property("active"))
        self.assertEqual(set(t.chips), {"events", "studio", "vector"})
        t.show_module("vector")
        self.assertTrue(t.tabs["vector"].property("active"))
        self.assertFalse(t.session.property("active"))
        t.show_module("")  # un espacio: nada activo
        self.assertFalse(t.session.property("active"))
        self.assertFalse(t.view_buttons["split"].isEnabled())
        t.reset()
        self.assertEqual((t.tabs, t.order, t.chips), ({}, [], {}))


class TestSpaces(unittest.TestCase):
    def test_screen_and_menu(self):
        s = SS.SpacesScreen()
        s.resize(1300, 800)
        s.show_for(_Ent(), ["tattoo"], "tattoo")
        self.assertTrue(s.cards)
        pins = []
        s.pins_changed.connect(pins.append)
        first = next(iter(s.cards.values()))
        if first.pin.isVisible() or first.st != "soon":
            first.pin.setChecked(not first.pin.isChecked())
            self.assertTrue(pins)
        chosen = []
        m = QMenu()
        SS.fill_menu(m, _Ent(), ["tattoo"], "", chosen.append, lambda: chosen.append("none"),
                     lambda: chosen.append("all"))
        texts = [a.text() for a in m.actions()]
        self.assertEqual(texts[-1], "Ver todos los espacios…")
        m.actions()[-1].trigger()
        self.assertEqual(chosen, ["all"])


if __name__ == "__main__":
    unittest.main()
