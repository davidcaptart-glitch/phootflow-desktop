"""«Superficies» en la ventana (D-555): empezar por una forma, tirar, cerrarla, Ctrl+Z y volver a abrirla."""
import unittest

import numpy as np

import forms_free_card as FR
from forms import doc as D
from forms import subd as S
from tests import forms_parts as P
from tests.shell_frame_case import FrameCase, pump


@unittest.skipUnless(P.HAS, P.WHY)
class Window(FrameCase):
    def setUp(self):
        import shell_frame
        import shell_frame_tasks as FT
        super().setUp()
        shell_frame.set_on(self.sh, True)
        self.f.set_environment("PF-3D")
        self.sh.switch("forms")
        self.v = self.sh.made("forms")
        self.v._set_doc(D.new_form(""), False)
        pump(5)
        self.deck = FT.here(self.f)

    def still(self):
        import time
        t = time.time()
        while time.time() - t < 60:
            pump(2)
            if not self.v.busy:
                pump(3)
                return
        self.fail("no acaba")

    def test_round(self):
        v, d = self.v, self.deck
        d.picks["surf"].click()
        pump(3)
        self.assertEqual((d.bar_of(), v.tool), ("surf", FR.TOOL))
        self.assertEqual(set(v.ui.card) & set(S.SHAPES), set(S.SHAPES))
        v.ui.card["tube"].click()
        self.still()
        f = FR.feature(v.part, v.sel)
        self.assertTrue(v.s.shown["body"]["open"])
        self.assertEqual(v.file_ready(True), D.OPEN)
        L = v.v.grips
        self.assertIsInstance(L, FR.Stretch)
        before = f["cage"]
        c = S.Pull(before, (34, 0, 160), 0, False, 0, "turn").to(np.array([0, 0, 40.]))
        v.free_set("Estirar", cage=c)
        self.still()
        self.assertAlmostEqual(v.s.shown["body"]["bbox"][1][2], 200, delta=.6)
        d.bt["fr_wall"].click()
        self.still()
        self.assertNotIn("open", v.s.shown["body"])
        self.assertTrue(v.s.shown["body"]["valid"])
        self.assertEqual(v.file_ready(True), "")
        v.undo()
        self.still()
        self.assertTrue(v.s.shown["body"]["open"])
        v.undo()
        self.still()
        self.assertEqual(FR.feature(v.part, v.sel)["cage"], before)
        v.redo()
        self.still()
        self.assertAlmostEqual(v.s.shown["body"]["bbox"][1][2], 200, delta=.6)

    def test_soon_is_said_and_not_a_button(self):
        self.deck.picks["surf"].click()
        pump(2)
        self.assertFalse(set(self.deck.bt) & {"skin", "cut_surface", "join_surface"})
        from PySide6.QtWidgets import QMenu
        m = QMenu()
        self.deck.fill_more(m)
        soon = next(a.menu() for a in m.actions() if a.menu() and a.text() == "Próximamente")
        self.assertEqual([a.isEnabled() for a in soon.actions()], [False] * len(FR.SOON))

    def test_views_fold_when_narrow(self):
        self.sh.resize(1366, 768)
        pump(5)
        self.deck.sync()
        self.assertTrue(self.deck.v_fold.isVisibleTo(self.deck.v_box))
        self.sh.resize(1920, 1000)
        pump(5)
        self.deck.sync()
        self.assertFalse(self.deck.v_fold.isVisibleTo(self.deck.v_box))


if __name__ == "__main__":
    unittest.main()
