"""El marco nuevo (dirección C, D-493) sobre la ventana real: apagado no existe; encendido, cada botón pulsa el de siempre;
se enciende y se apaga sin que cambie nada de lo abierto."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QEvent, QPoint, QRect, QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QWidget  # noqa: E402

import derechos as D  # noqa: E402
import shell_buttons as B  # noqa: E402
import shell_frame as F  # noqa: E402
import shell_wiring as SW  # noqa: E402
import theme as T  # noqa: E402
from tests.shell_frame_case import FrameCase, pump  # noqa: E402


class Switch(unittest.TestCase):
    def test_off_unless_asked(self):
        s = QSettings(os.path.join(tempfile.mkdtemp(), "x.ini"), QSettings.IniFormat)
        with mock.patch.dict(os.environ):
            os.environ.pop(F.ENV_VAR, None)
            self.assertFalse(F.wanted(s))
            s.setValue(F.KEY, True)
            self.assertTrue(F.wanted(s))
            os.environ[F.ENV_VAR] = "0"
            self.assertFalse(F.wanted(s))
            s.setValue(F.KEY, False)
            os.environ[F.ENV_VAR] = "1"
            self.assertTrue(F.wanted(s))

    def test_environments_come_from_derechos(self):
        order = ["events", "studio", "edits", "graphics", "vector", "flow", "fashion", "render", "forms", "sculpt"]
        for code, e in D.ENTORNOS_APP.items():
            self.assertEqual(F.modules_of(code, order), list(e["modulos"]))
        self.assertEqual(F.modules_of("", order), order)                       # todos juntos, sin repetir
        self.assertEqual(F.modules_of("PF-CRV", order, "celebration"), ["events", "studio", "edits", "flow"])      # el espacio manda
        self.assertEqual(F.modules_of("PF-CRV", order, "print3d"), ["forms", "sculpt", "render"])
        self.assertEqual(F.modules_of("PF-CRV", order, "jewelry"), ["forms", "sculpt", "render", "edits"])
        import workspaces.registry as R                        # es solo lo que se ve: la ficha, que manda en la licencia, no cambia
        self.assertEqual([(R.get("ws:" + k).requires, R.get("ws:" + k).optional_envs) for k in ("print3d", "jewelry")],
                         [((), ()), ((), ("edits", "fashion"))])

    def test_pen_and_touch_sizes(self):
        for mode, least in (("mouse", 34), ("pen", 36), ("touch", 44)):
            d = F.dims(mode)
            self.assertGreaterEqual(min(d["btn"], d["row"], B.FRAME[mode]["h"], B.SIZES[mode]["h"]), least, mode)
            self.assertGreater(d["group"], d["btn"])
            self.assertEqual(d["btn"], B.FRAME[mode]["h"])

    def test_contrast_on_white_and_black_photos(self):
        """El texto de los grupos se lee encima de una foto blanca y de una negra (4,5 como poco)."""
        for photo in (0, 1):
            under = B.under(photo, F.ALPHA / 255)
            for ink in (T.TEXT_STRONG, T.TEXT_SOFT, T.ACCENT_HOVER, T.MUTED):
                self.assertGreaterEqual(B.contrast(ink, under), 4.5, (ink, photo))


class Words(unittest.TestCase):
    """La pieza común de los botones: la palabra y su valor (D-497) en el color de su módulo (D-496)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_every_module_and_space_is_readable(self):
        import brand_icons as BI
        for k in (*BI.ACCENT, *("ws:" + w for w in BI.SPACE_GRADIENT), ""):
            c = B.color_of(k)
            self.assertGreaterEqual(B.contrast(B.INK, c), 4.5, k)                      # elegido
            for photo in (0, 1):
                self.assertGreaterEqual(B.contrast(B.ink_of(c), B.under(photo)), 4.5, (k, photo))      # el valor
        for code, e in D.ENTORNOS_APP.items():                 # D-503: un tono por módulo y entorno
            self.assertEqual(set(BI.BY_ENV[code]), set(e["modulos"]))
            for m in e["modulos"]:
                c = B.color_of(m, code)
                self.assertGreaterEqual(min(B.contrast(B.INK, c), B.contrast(c, B.under(0)), B.contrast(B.ink_of(c), B.under(1))), 4.5, (code, m))
        self.assertNotEqual(B.color_of("edits", "PF-PHO"), B.color_of("edits", "PF-CRV"))
        self.assertEqual(B.color_of("fashion", "PF-PHO"), BI.ACCENT["fashion"])         # sin tono en ese entorno, el de siempre
        self.assertEqual(B.color_of("studio"), BI.ACCENT["studio"])
        self.assertNotEqual(B.color_of("ws:tattoo"), B.color_of("vector"))

    def test_the_value_is_read_and_said(self):
        v = ["+0,35"]
        b = B.WordButton("Luz", lambda: v[0], "studio")
        self.assertEqual((b.value(), b.accessibleName()), ("+0,35", "Luz, +0,35"))
        v[0] = ""                                              # sin dato, solo la palabra
        b.sync()
        self.assertEqual((b.value(), b.accessibleName()), ("", "Luz"))

    def test_the_width_does_not_dance(self):
        b = B.WordButton("Luz", "0", "studio", samples=[("Luz", "−5,00"), ("Luz", "0")])
        w = b.sizeHint().width()
        for x in ("+1,11", "+0,35", "0", ""):
            b.set_value(x)
            self.assertEqual(b.sizeHint().width(), w, x)

    def test_chosen_is_a_shape_and_not_only_a_colour(self):
        b = B.WordButton("Luz", "0", "studio")
        b.resize(b.sizeHint())
        off = b.grab().toImage()
        b.set_on(True)
        im = b.grab().toImage()
        mid = im.height() // 2
        self.assertEqual(im.pixelColor(4, mid).name(), B.color_of("studio").lower())
        self.assertEqual(im.pixelColor(im.width() - 3, im.height() - 3), off.pixelColor(off.width() - 3, off.height() - 3))    # corte

    def test_letters_come_with_the_program_and_have_a_way_back(self):
        from PySide6.QtGui import QFontInfo
        before = self.app.font().family()
        self.assertTrue(T.load_ui_fonts())
        self.assertEqual(QFontInfo(T.ui_font(T.UI_TITLE, 17)).family(), "Oxanium")
        self.assertEqual(QFontInfo(T.ui_font(T.UI_TEXT, 13)).family(), "Red Hat Text")
        self.assertEqual(self.app.font().family(), before)     # la del programa no cambia: tampoco la de ningún documento
        from PySide6.QtGui import QFontMetricsF
        m = QFontMetricsF(T.ui_font(T.UI_TEXT, 26))
        self.assertAlmostEqual(m.horizontalAdvance("1111"), m.horizontalAdvance("0808"), 1)
        with mock.patch.dict(T._ui_loaded, {T.UI_TITLE: False}):
            self.assertEqual(T.ui_families(T.UI_TITLE), list(T.UI_FALLBACK))


class Window(FrameCase):
    def test_off_is_the_shell_of_always(self):
        s = self.sh
        self.assertFalse(self.f.on)
        self.assertTrue(s.rail.isVisible() and s.menus.isVisible() and s.tabs.isVisible())
        self.assertEqual(self.f.col.getContentsMargins(), (0, 0, 0, 0))
        self.assertEqual([g for g in s.findChildren(F.Group) if not g.isHidden()], [])

    def test_on_and_off_leave_everything_in_place(self):
        s = self.sh
        order = lambda: [[lay.itemAt(i).widget() for i in range(lay.count())] for lay in (s.menus.extra, s.menus.layout())]  # noqa: E731
        shown = lambda: [w.isHidden() for ws in order() for w in ws if w is not None]                                        # noqa: E731
        before, seen, box, view = order(), shown(), s.tabs._notice_box, s.stack.currentWidget()
        for _ in range(3):
            f = self.on()
            self.assertFalse(s.rail.isVisible() or s.menus.isVisible() or s.tabs.isVisible())
            self.assertTrue(f.left.isVisible() and f.right.isVisible())
            for k in ("p", "env", "name", "view", "mode"):
                f.open_pop(k)
            f.open_pop("p")
            f.set_on(False)
            pump()
            self.assertEqual(order(), before)
            self.assertEqual(shown(), seen)
            self.assertIs(s.tabs._notice_box, box)
            self.assertIs(s.stack.currentWidget(), view)
            self.assertEqual(s.findChildren(F.Group), [])

    def test_the_window_menu_brings_back_the_old_look(self):
        s = self.sh
        menu = next(a.menu() for a in s.menus.menubar.actions() if a.text() == "Ventana")
        back = lambda: [a for a in menu.actions() if a.text() == "Volver a la imagen de siempre"]      # noqa: E731
        self.assertEqual(back(), [])                          # apagado, el menú de siempre
        F.set_on(s, True)
        pump()
        back()[0].trigger()
        pump()
        self.assertFalse(self.f.on)
        self.assertFalse(F.wanted(s.s))
        self.assertEqual(back(), [])

    def test_the_switch_in_settings(self):
        s = self.sh
        SW.show_settings(s, "general")
        pump(12)
        b = s.settings_screen.w_marco
        self.assertFalse(b.isChecked())
        b.click()
        QTest.qWait(200)
        self.assertTrue(self.f.on and F.wanted(s.s) and b.isChecked())
        self.assertTrue(b.isVisible())                                  # sigues en Ajustes, en el mismo sitio
        F.set_on(s, False)
        pump(12)
        self.assertFalse(b.isChecked() or self.f.on)

    def test_each_module_remembers_its_pinned_panel(self):
        """De fábrica, lo de NORMAS_C; después, lo que se eligió en cada uno, sin mezclarse."""
        s, f = self.sh, self.on()
        want = {"events": False, "studio": False, "edits": True, "vector": True, "fashion": True, "graphics": False, "flow": False}
        decks = {}
        for env in want:
            s.s.remove(f"marco/{env}/pin")
            self.addCleanup(s.s.remove, f"marco/{env}/pin")
            s.switch(env)
            pump(12)
            decks[env] = next(d for d in F.FT.decks(s) if d.env == env)
        self.assertEqual({k: d.pinned() for k, d in decks.items()}, want)        # Graphics y Flow, solo desde 1600 px
        decks["edits"].set_pinned(False)
        decks["studio"].set_pinned(True)
        self.assertEqual({k: d.pinned() for k, d in decks.items()}, {**want, "edits": False, "studio": True})

    def test_a_moving_canvas_does_not_repaint_the_groups_each_time(self):
        """Mientras se mueve, su última imagen; con el foco dentro o al parar, al momento."""
        f = self.on()
        g = f.right
        n = []
        with mock.patch.object(F.Kept, "drawSource", lambda e, p: n.append(e.group), create=True):
            self.addCleanup(g.update)
            with mock.patch.object(F.Kept, "in_use", lambda s: False), mock.patch.object(F.Kept, "EVERY", 60), mock.patch.object(F.Kept, "NEAR", 60):
                for _ in range(12):
                    g.update()
                    pump(1)
                self.assertLessEqual(n.count(g), F.Kept.RUN + 2)
                self.assertGreater(n.count(g), 0)
                g.graphicsEffect()._rest()                                  # al parar, uno de verdad
                k = n.count(g)
                pump(2)
                self.assertGreater(n.count(g), k)
            k = n.count(g)
            with mock.patch.object(F.Kept, "in_use", lambda s: True):
                for _ in range(6):
                    g.update()
                    pump(1)
            self.assertGreaterEqual(n.count(g) - k, 6)

    def test_module_bar_uses_the_same_door(self):
        s = self.sh
        s.s.setValue(F.PIN_KEY, False)
        f = self.on()
        f.toggle("p")
        self.assertTrue(f.bar.isVisible() and f.pop.isVisible())
        f.bar.buttons_["vector"].click()
        pump()
        self.assertEqual(s.env, "vector")
        self.assertIsNone(f.pop)                              # al entrar se cierra
        self.assertFalse(f.bar.isVisible())
        self.assertTrue(f.bar.buttons_["vector"].isChecked())
        with mock.patch.object(s, "switch", return_value=False) as sw:
            f.bar.buttons_["studio"].click()
            sw.assert_called_with("studio")                   # la puerta de siempre; no entra
        self.assertTrue(f.bar.buttons_["vector"].isChecked())
        self.assertFalse(f.bar.buttons_["studio"].isChecked())

    def test_library_academy_settings_and_home(self):
        import shell_welcome_host as WH
        s, f = self.sh, self.on()
        f.bar.library.click()
        pump()
        self.assertIs(s.stack.currentWidget(), s.library_screen)
        self.assertTrue(f.bar.library.property("on"))
        self.assertIn("Library", f.b_name.accessibleName())
        f.bar.settings.click()
        pump()
        self.assertIs(s.stack.currentWidget(), s.settings_screen)
        f.bar.home.click()
        pump()
        self.assertTrue(WH.is_shown(s))
        with mock.patch.object(s, "open_academy"):
            got = []
            s.rail.academy.connect(lambda: got.append(1))
            f.bar.academy.click()
            self.assertEqual(got, [1])

    def test_the_free_licence_is_asked_first(self):
        import entorno_gratuito_ui as EGU
        f, asked, keep = self.on(), [], EGU.pick
        self.addCleanup(setattr, EGU, "pick", keep)
        was = f.environment()
        other = next(c for c in ("PF-CRV", "PF-PHO") if c != was)
        EGU.pick = lambda _sh, code, done: asked.append((code, done)) or True      # pregunta: lo lleva él
        f._pick_env(other)
        self.assertEqual(([c for c, _d in asked], f.environment()), ([other], was))
        asked[0][1]()                                                    # concedido
        self.assertEqual(f.environment(), other)
        EGU.pick = lambda *_a: False                                     # no hay nada que preguntar
        f._pick_env("PF-FSH")
        self.assertEqual(f.environment(), "PF-FSH")

    def test_environment_filters_without_closing(self):
        s, f = self.sh, self.on()
        s.switch("graphics")
        f.bar.env.click()
        self.assertEqual(f.pop_key, "env")
        self.assertEqual([r.full for r in f.env_rows.values()][:4], [e["nombre"] for e in D.ENTORNOS_APP.values()])
        self.assertTrue(all(not f.env_rows[n].isEnabled() for n in F.SOON))
        f.env_rows["PF-PHO"].click()
        pump()
        self.assertEqual((f.pop_key, f.bar.env.text_), ("", "Photography"))
        self.assertGreaterEqual(f.bar.env.height(), 54)
        f.toggle("p")
        vis = [k for k, b in f.bar.buttons_.items() if not b.isHidden()]
        self.assertEqual(set(vis), set(D.ENTORNOS_APP["PF-PHO"]["modulos"]))
        self.assertNotEqual((s.env, f.in_module()), ("graphics", True))         # deja paso a lo suyo, y sigue abierto
        self.assertIn("graphics", [k for k, *_x in f.opened()])
        self.assertEqual(f.c_env.full, "Photography")
        self.sh.s.setValue(F.ENV_KEY, "")                      # «todos», de antes: se lee como si no hubiera ninguno
        self.assertIn(f.environment(), D.ENTORNOS_APP)

    def shown(self):
        return [k for k, b in self.f.bar.buttons_.items() if not b.isHidden()]

    def test_a_space_brings_its_modules(self):
        s, f = self.sh, self.on()
        f.set_environment("PF-3D")
        s.switch("ws:dtf")
        f.refresh()
        self.assertEqual(set(self.shown()), {"graphics", "vector", "fashion"})
        self.assertNotEqual(f.bar.env.text_, "3D Design")
        s.switch("vector")                                    # uno de los suyos: sigue siendo su barra, y se puede volver
        f.refresh()
        self.assertEqual(set(self.shown()), {"graphics", "vector", "fashion"})
        f.open_pop("env")
        f.c_back.click()
        self.assertEqual(s.env, "ws:dtf")
        import shell_wiring as SW
        SW.leave_space(s)
        self.assertEqual((f.space(), f.bar.env.text_), ("", "3D Design"))
        s.switch("ws:dtf")
        f.refresh()
        f.set_environment("PF-CRV")                           # el espacio es de ese entorno: se queda delante, con la barra del entorno
        self.assertEqual((s.env, f.bar.env.text_), ("ws:dtf", "Graphic Design"))

    def test_shared_modules_change_colour(self):
        import brand_icons as BI
        s, f = self.sh, self.on()
        s.switch("edits")
        for code in ("PF-PHO", "PF-CRV"):
            f.set_environment(code)
            self.assertEqual((s.env, f.bar.buttons_["edits"].color, f.b_view.color()), ("edits", *[BI.BY_ENV[code]["edits"][0]] * 2))
        self.assertEqual(f.shade("studio"), "PF-PHO")         # lo que no es del entorno, como en su casa
        now = BI.pixmap("edits", 20).toImage()
        self.assertEqual(now, BI.pixmap("edits", 20, env="PF-CRV").toImage())           # fuera del marco, también
        f._notes()["vector|" + os.path.normcase("C:/x/a.pfvector")] = "PF-FSH"
        self.assertEqual((BI.env_of_work("vector", "C:/x/a.pfvector"), BI.env_of_work("vector")), ("PF-FSH", "PF-CRV"))
        f._where = None
        f.set_on(False)
        self.assertIsNone(BI.SCHEME)
        self.assertEqual((BI.env_now("edits"), BI.env_of_work("edits")), ("", ""))
        self.assertNotEqual(BI.pixmap("edits", 20).toImage(), now)                      # apagado, el de siempre

    def test_panes_wear_the_frame(self):
        import shell_frame_views as FV
        s, f = self.sh, self.on()
        s.switch("studio")
        s.panes.set_mode("split")
        host = s.panes.host
        host.put(1, "edits")
        pump()
        a, b = host.frames
        for p in (a, b):
            self.assertFalse(p.name.isVisible() or p.menu_btn.isVisible())            # la cabecera de siempre, escondida
            self.assertTrue(p.mc["btn"].isVisible())
            self.assertEqual(host.split.handleWidth(), FV.GAP)
        host.activate(0)
        self.assertEqual((a.edge, b.edge), (B.color_of("studio", f.shade("studio")), ""))
        host.activate(1)
        self.assertEqual((a.edge, b.edge), ("", B.color_of("edits", f.shade("edits"))))
        self.assertIn("enfocado", b.mc["btn"].accessibleName())
        with mock.patch.object(b.menu, "exec") as ex:                                 # la misma lista de módulos de antes
            b.mc["btn"].click()
        ex.assert_called_once()
        self.assertTrue(all(p.mc["group"] in f.groups() for p in (a, b)))
        f.set_on(False)
        self.assertEqual((b.mc, b.edge, b.head.objectName(), b.head.height()), (None, "", "paneHead", 38))
        self.assertTrue(b.name.isVisible() and b.menu_btn.isVisible() and b.focus.isVisible() and not a.focus.isVisible())
        s.panes.set_mode("one")
        self.assertFalse(s.edits.autoFillBackground())                                # de vuelta, sin el fondo en blanco del panel

    def test_loose_window_wears_the_frame(self):
        s, f = self.sh, self.on()
        s.switch("studio")
        w = s.detach.detach("studio")
        s.detach.activated("studio")                                                  # la suelta, delante
        self.assertIsNotNone(w)
        pump()
        self.assertEqual((s.env, f.env), (w.env, s.detach.main_env()))                # cada ventana dice lo que enseña ella
        self.assertNotEqual(f.env, w.env)
        f.refresh()
        self.assertTrue(f.bar.buttons_[f.env].isChecked() and not f.bar.buttons_[w.env].isChecked())
        self.assertNotEqual(f.b_name.accessibleName(), w.mc["btn"].text())
        self.assertFalse(w.bar.dock.isVisible())
        words = w.mc["words"]
        self.assertEqual(words[1].text(), "Devolver a la principal")
        self.assertTrue(all(x.accessibleName() for x in words[1:]))
        f.set_on(False)
        self.assertTrue(w.bar.dock.isVisible() and w.bar.name.isVisible())
        self.assertEqual((w.mc, w.bar.height()), (None, 38))
        f.set_on(True)
        w.mc["words"][1].click()
        pump()
        self.assertEqual(s.detach.wins, {})

    def test_opening_something_changes_the_environment(self):
        s, f = self.sh, self.on()
        self.assertEqual([F.home_of(m) for m in ("edits", "flow", "vector", "fashion", "forms")],
                         ["PF-PHO", "PF-PHO", "PF-CRV", "PF-FSH", "PF-3D"])
        s.switch("events")
        f.refresh()
        f.set_environment("PF-PHO")
        s.switch("vector")                                    # no es de Photography: a la casa de Vector
        f.refresh()
        self.assertEqual(f.environment(), "PF-CRV")
        f.set_environment("PF-PHO")                           # vuelve a lo último de Photography
        self.assertEqual((s.env, f.environment()), ("events", "PF-PHO"))
        with mock.patch.object(f, "_here", return_value="C:/x/logo.pfvector"):
            f.set_environment("PF-FSH")
            s.switch("vector")                                # está en Style: no cambia, y se apunta
            f.refresh()
            self.assertEqual(f.environment(), "PF-FSH")
            f.set_environment("PF-3D")
            s.switch("vector")
            f.refresh()
            self.assertEqual(f.environment(), "PF-FSH")       # donde se trabajó por última vez
        f._where = None
        self.assertEqual(f.work_env("vector", "C:/x/logo.pfvector"), "PF-FSH")
        self.assertEqual(f.work_env("vector", "C:/x/otro.pfvector"), "PF-CRV")

    def test_environment_from_the_p_and_ctrl_k(self):
        from actions import bind as AB
        f = self.on()
        f.bar.pin.setChecked(False)
        f.toggle("p")
        f.c_env.click()
        self.assertTrue(f.bar.isVisible())
        f.env_rows["PF-3D"].click()
        self.assertEqual(f.pop_key, "p")                      # suelta: se vuelve al menú, con los módulos nuevos a la vista
        self.assertEqual(set(self.shown()), {"forms", "sculpt", "render"})
        self.assertNotIn("Entorno: Todos mis entornos", [e[1] for e in AB.palette_entries()])
        got = {e[1]: e[3] for e in AB.palette_entries()}
        got["Entorno: Style"]()
        self.assertEqual(f.environment(), "PF-FSH")
        f.set_on(False)
        self.assertNotIn("Entorno: Style", [e[1] for e in AB.palette_entries()])

    def test_nothing_to_export_at_home(self):
        import shell_welcome_host as WH
        s, f = self.sh, self.on()
        self.assertTrue(f.b_export.isVisible())
        f.go_home()
        pump()
        self.assertTrue(WH.is_shown(s))
        self.assertFalse(f.b_export.isVisible() or f.b_hist.isVisible())
        self.assertEqual(f.b_name.label(), "Abrir un trabajo")
        s.switch("vector")
        pump()
        self.assertTrue(f.b_export.isVisible())

    def test_p_menu_has_all_the_old_menus_and_the_account(self):
        s, f = self.sh, self.on()
        f.toggle("p")
        pump()
        old = [a.text() for a in s.menus.menubar.actions() if a.isVisible()]
        self.assertEqual(list(f.menu_rows), old)
        self.assertTrue(f.pop.isAncestorOf(s.user.button))
        f.menu_rows["Archivo"].click()
        m = QApplication.activePopupWidget()
        self.assertIsNotNone(m)
        self.assertIn("Salir", [a.text() for a in m.actions()])
        m.close()

    def test_name_lists_open_work_and_next_steps(self):
        s, f = self.sh, self.on()
        s.switch("graphics")
        s.switch("vector")
        pump()
        f.toggle("name")
        self.assertIn("graphics", f.open_rows)
        self.assertTrue(f.open_rows["vector"].property("on"))
        self.assertEqual(list(f.next_rows), s.tabs.next_keys)
        for r in f.open_rows.values():
            self.assertGreaterEqual(r.height(), 46)
        f.open_rows["graphics"].click()
        pump()
        self.assertEqual(s.env, "graphics")
        f.toggle("name")
        f._close_tab("vector")
        pump()
        self.assertNotIn("vector", s.tabs.tabs)
        self.assertIsNotNone(s.made("vector"))                # no se cierra nada

    def test_looking_never_creates_a_module(self):
        s, f = self.sh, self.on()
        gone = next((k for k in s.LAZY_VIEWS if s.made(k) is None), None)
        if gone is None:
            self.skipTest("todos los módulos están ya creados")
        s.tabs.set_route([gone])
        f.toggle("name")
        self.assertIn(gone, f.open_rows)
        self.assertIsNone(s.made(gone))

    def test_view_mode_and_export(self):
        s, f = self.sh, self.on()
        f.toggle("view")
        self.assertTrue(f.view_cards["one"].isChecked())
        f.view_cards["split"].click()
        pump()
        self.assertEqual(s.panes.host.mode(), "split")
        self.assertTrue(f.left.isVisible())
        s.panes.set_mode("one")
        pump()
        f.toggle("view")
        self.assertTrue(f.c_windows.isEnabled())
        with mock.patch.object(s.detach, "detach") as dt:
            f.c_detach.click()
            dt.assert_called_once()
        got = []
        s.rail.export_clicked.disconnect()
        s.rail.export_clicked.connect(lambda: got.append(1))
        f.b_export.click()
        self.assertEqual(got, [1])

    def test_input_and_ai_modes(self):
        import ai_mode as AM
        s, f = self.sh, self.on()
        f.toggle("mode")
        self.assertTrue(f.ai_cards[AM.get(s.s)].isChecked())
        f.input_cards["touch"].click()
        pump()
        self.assertEqual(s.menus.input.mode, "touch")
        self.assertEqual(f.left.height(), F.dims("touch")["group"])
        f.toggle("mode")
        self.assertGreaterEqual(min(b.height() for b in f.input_cards.values()), 44)
        self.assertGreaterEqual(min(b.height() for b in f.bar.buttons() if b is not f.bar.pin), 44)
        f.input_cards["auto"].click()
        pump()
        self.assertEqual(f.left.height(), F.dims("mouse")["group"])
        f.toggle("mode")
        f.ai_cards["manual"].click()
        self.assertEqual(AM.get(s.s), "manual")
        s.menus.input.set_mode("mouse", emit=True)
        s.menus.input.set_mode("auto", emit=True)

    def undealt(self):
        """Un módulo como si aún no estuviera repartido (hoy lo están todos)."""
        import shell_frame_tasks as FT
        p = mock.patch.object(FT, "ENVS", tuple(e for e in FT.ENVS if e != "sculpt"))
        p.start()
        self.addCleanup(lambda: (self.f.set_on(False), p.stop()))
        self.sh.switch("sculpt")

    def test_only_one_thing_open_and_a_click_outside_closes_it(self):
        self.undealt()                                               # solo los grupos del marco
        f = self.on()
        f.toggle("view")
        f.toggle("mode")
        self.assertEqual(f.pop_key, "mode")
        pump()
        self.assertEqual(sum(not g.isHidden() for g in f.root.findChildren(F.Group) if g not in (f.left, f.right, f.bar, f.notice, f.low_left, f.low_right)), 1)
        QTest.mouseClick(self.sh.stack.currentWidget(), Qt.LeftButton, pos=QPoint(400, 600))
        self.assertIsNone(f.pop)
        f.toggle("p")
        QTest.keyClick(self.sh, Qt.Key_Escape)
        self.assertIsNone(f.pop)

    def test_pinned_the_first_time(self):
        f = self.on()
        self.assertTrue(f.pinned() and f.bar.isVisible())      # sin nada guardado, a la vista
        f.toggle("name")
        self.assertFalse(f.pop.geometry().intersects(f.bar.geometry()))

    def test_colour_follows_the_module(self):
        s, f = self.sh, self.on()
        for k in ("vector", "graphics"):
            s.switch(k)
            pump()
            f.refresh()
            for w in (f.b_name, f.b_view, f.b_mode):
                self.assertEqual(w.color(), B.color_of(k, "PF-CRV"))
        self.assertEqual(f.bar.buttons_["vector"].color, B.color_of("vector", "PF-CRV"))      # en la barra, cada uno el suyo
        self.assertIn("Una", f.b_view.toolTip())              # el valor, en la ayuda y para el lector de pantalla; nunca en otra línea
        self.assertIn("Ratón", f.b_mode.accessibleName())
        self.assertEqual({w.height() for w in f.words() if w.isVisible()}, {34})
        for w in f.words():
            self.assertTrue(w._icon and w.accessibleName(), w.text())          # todos con su dibujo y su nombre
        f.bar.settings.click()
        pump()
        f.refresh()
        self.assertEqual((f.b_name.color(), f.bar.settings.color), (T.TEXT_STRONG,) * 2)           # Ajustes no es de ningún módulo

    def test_pin_makes_room(self):
        s = self.sh
        s.s.setValue(F.PIN_KEY, False)
        f = self.on()
        x0 = s.stack.mapTo(s, QPoint(0, 0)).x()
        f.toggle("p")
        f.bar.pin.click()
        f.close_pop()
        pump()
        self.assertTrue(f.bar.isVisible())
        self.assertGreaterEqual(s.stack.mapTo(s, QPoint(0, 0)).x(), f.bar.geometry().right())
        f.set_on(False)
        f.set_on(True)                                        # se recuerda
        pump()
        self.assertTrue(f.bar.isVisible())
        f.bar.pin.click()
        pump()
        self.assertFalse(f.bar.isVisible())
        self.assertEqual(s.stack.mapTo(s, QPoint(0, 0)).x(), x0)

    def test_tab_hides_all_but_the_p(self):
        s, f = self.sh, self.on()
        w = s.stack.currentWidget()
        w.setFocus()
        folds = [x for x in w.fold_panels if x.is_open()]
        QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_Tab)
        pump()
        self.assertTrue(f.tucked)
        self.assertTrue(f.left.isVisible() and f.b_p.isVisible())
        self.assertFalse(f.b_name.isVisible() or f.right.isVisible() or f.low_right.isVisible())
        self.assertFalse(any(x.is_open() for x in folds))
        self.assertEqual(f.col.contentsMargins().top(), 0)
        QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_Tab)
        pump()
        self.assertTrue(f.right.isVisible() and f.low_right.isVisible())
        self.assertTrue(all(x.is_open() for x in folds))
        f.tuck(True)
        f.b_p.click()                                         # sin saber la tecla: la P los trae
        self.assertFalse(f.tucked)

    def test_tab_stays_with_text_and_with_a_canvas_that_wants_it(self):
        s, f = self.sh, self.on()
        w = s.stack.currentWidget()
        e = QLineEdit(w)
        e.show()
        s.activateWindow()
        e.setFocus()
        pump()
        self.assertIs(QApplication.focusWidget(), e)
        QTest.keyClick(e, Qt.Key_Tab)
        self.assertFalse(f.tucked)
        e.deleteLater()

        class Canvas(QWidget):
            got = 0

            def event(self, ev):
                if ev.type() in (QEvent.ShortcutOverride, QEvent.KeyPress) and ev.key() == Qt.Key_Tab:
                    self.got += ev.type() == QEvent.KeyPress
                    ev.accept()
                    return True
                return super().event(ev)
        c = Canvas(w)
        c.setFocusPolicy(Qt.StrongFocus)
        c.show()
        c.setFocus()
        QTest.keyClick(c, Qt.Key_Tab)
        self.assertFalse(f.tucked)
        self.assertEqual(c.got, 1)
        c.deleteLater()

    def test_tab_moves_the_focus_in_settings(self):
        f = self.on()
        f.bar.settings.click()
        pump()
        QTest.keyClick(self.sh, Qt.Key_Tab)
        self.assertFalse(f.tucked)

    def test_groups_with_the_keyboard(self):
        s = self.sh
        s.s.setValue(F.PIN_KEY, False)
        s.switch("edits")
        f = self.on()
        s.activateWindow()
        pump()
        f.next_group(1)
        self.assertIs(QApplication.focusWidget(), f.b_p)
        QTest.keyClick(f.b_p, Qt.Key_Right)
        self.assertIs(QApplication.focusWidget(), f.b_name)
        f.next_group(1)
        self.assertTrue(f.right.isAncestorOf(QApplication.focusWidget()))
        f.b_view.setFocus()
        QTest.keyClick(f.b_view, Qt.Key_Return)
        self.assertEqual(f.pop_key, "view")
        f.next_group(-1)
        self.assertTrue(f.pop.isAncestorOf(QApplication.focusWidget()))
        QTest.keyClick(QApplication.focusWidget(), Qt.Key_Escape)
        self.assertIs(QApplication.focusWidget(), f.b_view)   # vuelve a quien lo abrió
        s.switch("edits")
        pump()
        self.assertFalse(f._keys[1].isEnabled())              # Mayús+F6 es «Calar» en Edits

    def test_every_icon_button_says_its_name(self):
        f = self.on()
        for k in ("p", "env", "name", "view", "mode"):
            f.open_pop(k)
            pump()
            for g in f.groups():
                for b in g.buttons():
                    if not f.extras_has(b):
                        self.assertTrue(b.accessibleName() or b.text(), (k, b.objectName()))

    def test_nothing_overlaps_or_grows_the_window(self):
        """Franja: ningún grupo pisa la zona de trabajo ni a otro, también en 1366 y en táctil."""
        self.undealt()                                               # los repartidos flotan: test_studio_frame, test_events_frame y test_edits_frame
        s, f = self.sh, self.on()
        f.set_pinned(True)
        for mode in ("mouse", "touch"):
            s.menus.input.set_mode(mode, emit=True)
            for w, h in ((1920, 1080), (1366, 768), (1093, 614)):          # la última: 1366 al 125 %
                for _ in range(2):                                     # la barra fijada suelta su sitio al estrechar
                    s.resize(w, h)
                    f.refresh()
                    pump()
                if w > 1100:
                    self.assertEqual((s.width(), s.height()), (w, h))
                self.assertLessEqual(s.width(), max(w, 1196))          # 1196: lo que ya pedía la ventana de siempre
                self.assertEqual(f.bar.isVisible(), s.width() >= F.PIN_MIN)
                gs = [g.geometry() for g in (f.left, f.right, f.bar, f.low_left, f.low_right) if g.isVisible()]
                work = QRect(s.stack.mapTo(f.root, QPoint(0, 0)), s.stack.size())
                for i, a in enumerate(gs):
                    self.assertTrue(f.root.rect().contains(a), (mode, w, i))
                    self.assertFalse(a.intersects(work), (mode, w, i))
                    self.assertFalse(any(a.intersects(b) for b in gs[i + 1:]), (mode, w, i))
                for k in ("p", "env", "name", "view", "mode"):
                    f.open_pop(k)
                    pump()
                    self.assertTrue(f.root.rect().contains(f.pop.geometry()), (mode, w, k))
        s.menus.input.set_mode("auto", emit=True)

    def test_a_view_that_floats_takes_the_whole_window(self):
        s, f = self.sh, self.on()
        w = s.stack.currentWidget()
        f.set_pinned(False)
        w.marco_flota = True
        try:
            f.refresh()
            pump()
            self.assertEqual(s.stack.mapTo(f.root, QPoint(0, 0)), QPoint(0, 0))
            self.assertEqual(f.left.pos(), QPoint(16, 16))
            self.assertTrue(f.left.isVisible())
            self.assertIsNot(f.root.childAt(f.left.geometry().center()), None)
            under = f.root.childAt(QPoint(f.left.x() + 40, f.left.geometry().bottom() + 8))      # en la sombra
            self.assertNotIsInstance(under, F.Shade)           # el ratón la atraviesa
        finally:
            del w.marco_flota

    def test_notices_get_their_own_group(self):
        s, f = self.sh, self.on()
        s.tabs.set_notice(QLabel("La IA ha terminado"))
        pump()
        self.assertTrue(f.notice.isVisible())
        self.assertFalse(f.notice.geometry().intersects(f.right.geometry()))
        f.set_on(False)
        pump()
        self.assertEqual(s.tabs._notice_box.count(), 1)       # vuelve a las pestañas
        f.set_on(True)
        s.tabs.set_notice(None)
        pump()
        self.assertFalse(f.notice.isVisible())


if __name__ == "__main__":
    unittest.main()
