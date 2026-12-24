"""«¿Qué hace cada módulo?» (aprobada: A «Escaparate» con el encendido de la B): datos sin Qt y la pantalla."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import module_cards as MC  # noqa: E402
import modules_art as ART  # noqa: E402
import modules_help as H  # noqa: E402


class DataTest(unittest.TestCase):
    def test_entries_from_cards(self):
        es = H.entries()
        self.assertEqual([e.module for e in es if not e.place], [m for m in MC.cards() if MC.card(m).get("kind") != "place"])
        self.assertEqual(es[-1].module, "library")             # Library al final: guarda lo de todos
        for e in es:
            c = MC.card(e.module)
            self.assertIn(e.tagline[1:], c["tagline"])         # el texto es el de la ficha, sin copiarlo
            self.assertFalse(e.tagline.startswith("Próximamente"))
        self.assertEqual({e.module for e in es if e.state == "soon"}, set())

    def test_like_never_invented(self):
        for m, c in MC.cards().items():
            like = H.like_of(c)
            if c.get("compare", {}).get("like"):
                self.assertEqual(like, c["compare"]["like"])
            elif c.get("coming_from"):
                self.assertEqual(like, c["coming_from"][0]["program"])
            else:
                self.assertEqual(like, "")
        self.assertEqual(H.like_of({"name": "X"}), "")

    def test_lit_only_lights(self):
        lit = H.lit("quiero hacer las invitaciones de la comunión")
        self.assertEqual(lit.modules, ["graphics"])
        self.assertEqual(H.lit("hola").modules, [])               # una palabra no enciende nada
        ask = H.lit("quiero arreglar esta foto")
        self.assertEqual(ask.kind, "ask")
        d = H.doubt(ask.route)
        self.assertEqual({m for m, _l, _s in d.options}, {"studio", "edits"})
        self.assertTrue(d.question.endswith("?"))

    def test_reason_quotes_what_was_written(self):
        lit = H.lit("quiero hacer las invitaciones de la comunión")
        self.assertIn("«invitaciones»", lit.reason)              # la palabra escrita, no la raíz «invitacion»
        self.assertNotIn("«invitacion»", lit.reason)
        r = MC.route("Quitar los GRANOS de la cara")
        self.assertIn("«granos»", r.reason)
        self.assertEqual(MC.said_words("la comunión, ¿vale?"), {"la": "la", "comunion": "comunión", "vale": "vale"})

    def test_tutorials_exist(self):
        for m in ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "library"):
            t = H.tutorial_of(m)
            self.assertIsNotNone(t, m)
            self.assertTrue(t["id"].startswith(m + "-"), t["id"])
        self.assertTrue(H.tutorial_of("sculpt")["id"].startswith("sculpt-"))

    def test_art_is_svg(self):
        for m in MC.cards():
            for done in (False, True):
                s = ART.scene(m, done, 120, 60)
                self.assertTrue(s.startswith("<svg") and s.endswith("</svg>"))
                self.assertNotIn("<svg", s[4:])                  # QtSvg no lee <svg> anidados


class ScreenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _screen(self, ent=None):
        import modules_help_ui as U
        self.opened, self.tut = [], []
        s = U.ModulesScreen(self.opened.append, self.tut.append, lambda: ent)
        s.resize(1360, 820)
        return s

    def test_showcase_and_light(self):
        s = self._screen()
        self.assertEqual(set(s.cards), set(MC.cards()))
        s.want.setText("quiero hacer las invitaciones de la comunión")
        s._relight()
        self.assertEqual(s.cards["graphics"]._fx.opacity(), 1.0)
        self.assertLess(s.cards["studio"]._fx.opacity(), 1.0)
        self.assertEqual(self.opened, [])                        # «Quiero…» nunca abre nada
        s.want.setText("")
        s._relight()
        self.assertTrue(all(c._fx.opacity() == 1.0 for c in s.cards.values()))
        q, opts = H.filters()
        m = next(iter(opts))
        s.chips[m].setChecked(True)
        self.assertEqual(s.lit.modules, [m])

    def _buttons(self, s):
        from PySide6.QtWidgets import QPushButton
        return {b.text(): b for b in s.card_scroll.widget().findChildren(QPushButton)}

    def test_card(self):
        s = self._screen()
        s.cards["studio"].picked.emit("studio")
        self.assertEqual(s.page(), "card")
        self.assertIn("Studio", s.tab_title())
        b = self._buttons(s)
        b["Abrir Studio"].click()
        self.assertEqual(self.opened, ["studio"])
        acad = next(x for t, x in b.items() if "Academy" in t)
        acad.click()
        self.assertEqual(self.tut, [H.tutorial_of("studio")["id"]])
        b["Edits ›"].click()                                     # «Cuándo no» lleva a la ficha del que toca
        self.assertEqual(s.current, "edits")

    def test_soon_has_no_open(self):
        s = self._screen()
        c = MC.card("sculpt")
        old, c["state"] = c["state"], "soon"                     # hoy no hay ninguno por llegar: se finge
        self.addCleanup(c.__setitem__, "state", old)
        s.show_card("sculpt")
        self.assertFalse(any(t.startswith("Abrir") for t in self._buttons(s)))

    def test_example_goes_to_want(self):
        s = self._screen()
        s.show_card("vector")
        ex = MC.card("vector")["examples"][0]
        self._buttons(s)["«" + ex + "»"].click()
        self.assertEqual(s.page(), "all")
        self.assertEqual(s.want.text(), ex)
        self.assertEqual(self.opened, [])

    def test_locked_is_readable(self):
        import modules_help as HH
        orig = HH.MC.access
        HH.MC.access = lambda m, ent=None: ("lock", "No está en tu licencia.") if m == "fashion" else orig(m, ent)
        try:
            s = self._screen()
            s.show_card("fashion")
            op = self._buttons(s)["Abrir Fashion"]
            self.assertFalse(op.isEnabled())
            from PySide6.QtWidgets import QLabel
            texts = [w.text() for w in s.card_scroll.widget().findChildren(QLabel)]
            self.assertTrue(any("No está en tu licencia." in t for t in texts))
        finally:
            HH.MC.access = orig

    def test_differences_zoom_is_real(self):
        s = self._screen()
        s.show_page("diff")
        s.show()
        self.app.processEvents()
        self.assertEqual(set(s.diff_pics), set(ART.DIFF))

        def colors(m):
            img = s.diff_pics[m].zoom_pixmap(96).toImage()
            return {img.pixel(x, y) for x in range(0, 96, 2) for y in range(0, 96, 2)}
        pix, vec = colors("edits"), colors("vector")
        self.assertLessEqual(len(pix), 36)                       # bloques de 16 px: pocos colores, se ven los cuadros
        self.assertGreater(len(vec), len(pix))                   # vuelto a dibujar: el borde se suaviza
        img = s.diff_pics["edits"].zoom_pixmap(96).toImage()
        self.assertEqual(img.pixel(1, 1), img.pixel(14, 14))     # un píxel de la foto = un cuadro de 16 × 16
        st = s.diff_pics["studio"]
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtCore import QEvent
        ev = QMouseEvent(QEvent.MouseButtonPress, QPointF(st.width() * .2, 20), QPointF(st.width() * .2, 20),
                         Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        st.mousePressEvent(ev)
        self.assertAlmostEqual(st.split, 0.2, places=1)          # la cortina antes/después se arrastra

    def test_which_one_in_screen(self):
        s = self._screen()
        s.want.setText("quiero arreglar esta foto")
        s._relight()
        card = s.doubt_card
        self.assertIsNotNone(card)
        self.assertEqual(set(card.options), {"studio", "edits"})
        card.options["edits"].click()                            # lleva a la ficha, nunca abre el módulo
        self.assertEqual((s.page(), s.current, self.opened), ("card", "edits", []))
        s.want.setText("quiero arreglar esta foto")
        s._relight()
        s.doubt_card.diff.click()
        self.assertEqual(s.page(), "diff")
        s.want.setText("un logo para mi estudio")
        s._relight()
        self.assertIsNone(s.doubt_card)

    def test_which_one_in_palette(self):
        import ui
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QWidget
        import modules_help as HH
        opened = []
        HH.set_opener(lambda m, page: opened.append((m, page)) or True)
        try:
            host = QWidget()
            acts = [("studio", "Ir a Studio", "", lambda: None), ("edits", "Ir a Edits", "", lambda: None)]
            pal = ui.CommandPalette(host, acts)
            pal.edit.setText("quiero arreglar esta foto")
            items = [pal.list.item(i) for i in range(pal.list.count())]
            self.assertTrue(items[0].text().endswith("?"))
            self.assertEqual(items[0].flags(), Qt.NoItemFlags)   # la pregunta no se elige
            self.assertEqual(pal.list.currentRow(), 1)
            self.assertEqual(items[-1].text(), "Ver la diferencia ›")
            pal.list.setCurrentRow(pal.list.count() - 1)
            pal.run()
            self.assertEqual(opened, [(None, "diff")])
        finally:
            HH.set_opener(None)

    def test_which_one_in_welcome(self):
        import shell_welcome_ui as WU
        from PySide6.QtWidgets import QPushButton
        w = WU.WelcomeScreen()
        w.style = "search"                                       # la C «Describe o suelta», sin guardarla
        w.rebuild()
        got = []
        w.act.connect(lambda k, d: got.append((k, d)))
        w._fill_hits("quiero arreglar esta foto")
        diff = [b for b in w.findChildren(QPushButton) if b.objectName() == "wcDiff"]
        self.assertEqual(len(diff), 1)
        diff[0].click()
        self.assertEqual(got[-1], ("modules", "diff"))

    def test_shell_wiring(self):
        from PySide6.QtWidgets import QStackedWidget, QWidget
        import shell_wiring as SW

        class FakeShell(QWidget):
            def __init__(self):
                super().__init__()
                self.stack = QStackedWidget(self)
                self.switched = []

            def switch(self, env):
                self.switched.append(env)
                return True

        sh = FakeShell()
        self.assertTrue(SW.show_modules(sh, "edits"))
        self.assertIs(sh.stack.currentWidget(), sh.modules_screen)
        self.assertEqual(sh.modules_screen.current, "edits")
        SW._open_module(sh, "edits")
        self.assertEqual(sh.switched, ["edits"])
        self.assertTrue(SW.show_modules(sh))                    # la segunda vez, la misma pantalla
        self.assertEqual(sh.stack.count(), 1)

    def test_action_registered(self):
        from actions import registry as R
        R.load_builtin()
        a = R.get("shell.modules.open")
        self.assertIsNotNone(a)


class SpaceHelp(unittest.TestCase):
    def test_question_mark_and_f1_open_its_card(self):
        import module_cards as MC
        import modules_help as H
        import modules_help_ui as U
        import workspaces.space_help as SHELP
        import workspaces.view_kit as VK
        from PySide6.QtGui import QShortcut
        opened, got = [], []
        scr = U.ModulesScreen(on_open=got.append)
        before = H._OPENER["fn"]
        H.set_opener(lambda m, page: opened.append(m) or scr.show_card(m))
        try:
            for target in MC.spaces():
                fr = VK.WorkspaceFrame(target[3:])
                b = SHELP.install(fr)
                b.click()
                self.assertEqual((opened[-1], scr.page(), scr.current), (target, "card", target))
                fr.findChildren(QShortcut)[-1].activated.emit()
                self.assertEqual(len(opened), 2)
                next(x for x in scr.card_scroll.widget().findChildren(U.QPushButton)
                     if x.objectName() == "mhPrimary").click()
                self.assertEqual(got[-1], target)
                opened.clear()
                fr.deleteLater()
        finally:
            H.set_opener(before)
            scr.deleteLater()


if __name__ == "__main__":
    unittest.main()
