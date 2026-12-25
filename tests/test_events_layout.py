"""Events con la distribución aprobada (events_layout): ajustes de la sesión y piezas de la maqueta."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import events_layout as EVL  # noqa: E402


class TestAdjustments(unittest.TestCase):
    def test_no_adjustment_keeps_style(self):
        st = {"contrast": 0.3}
        self.assertIs(EVL.with_adj(st, dict(EVL.ADJ_DEFAULT)), st)

    def test_adjustments_add_to_style(self):
        s = EVL.with_adj({"contrast": 0.3, "warmth": 1.0}, {"ev": 0.35, "contrast": 12, "warmth": 2.0, "grain": 20})
        self.assertAlmostEqual(s["contrast"], 0.42)
        self.assertAlmostEqual(s["warmth"], 3.0)
        self.assertAlmostEqual(s["grain_s"], 20)
        self.assertIn("ev_bias", s)

    def test_preview_stays_a_picture(self):
        import types
        import numpy as np
        import engine as E
        a = np.full((8, 8, 3), 100, np.uint8)
        out = EVL.preview_adj(types.SimpleNamespace(E=E), a, {"ev": 0.35}, E.Photo("x"))
        self.assertEqual(out.dtype, np.uint8)
        self.assertTrue(100 < out.mean() < 150, out.mean())

    def test_labels_like_the_mockup(self):
        self.assertEqual(EVL.fmt_adj("ev", 0.35), "+0,35 EV")
        self.assertEqual(EVL.fmt_adj("contrast", 12), "+12")
        self.assertEqual(EVL.fmt_adj("grain", 20), "Suave")
        self.assertEqual(EVL.fmt_adj("warmth", 0), "Neutra")


class TestWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.qa = A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()

    def test_mockup_pieces(self):
        m = self.sh.events
        texts = [b.text() for b in m.ev_mode_btn.values()]
        self.assertEqual(texts, ["Lupa", "Rejilla", "Comparar 2"])
        self.assertEqual([b.text() for b in (m.ev_ok, m.ev_no, m.ev_level, m.ev_bw, m.ev_ai)],
                         ["Aprobar", "Descartar", "Enderezar", "B/N", "Mejorar con IA"])
        self.assertEqual(list(m.ev_sliders), ["ev", "contrast", "warmth", "grain"])
        self.assertEqual(m.ev_radial.width(), 300)
        self.assertEqual([k for k, *_ in m.ev_radial.ITEMS],
                         ["approve", "crop", "bw", "undo", "studio", "discard"])
        # los pasos siguen vivos fuera de la vista (menú Sesión)
        self.assertFalse(m.b_an.isVisibleTo(m))

    def test_modes(self):
        m = self.sh.events
        for mode in ("grid", "compare", "loupe"):
            EVL.set_mode(m, mode)
            self.assertTrue(m.ev_mode_btn[mode].isChecked())


    def test_references_panel(self):
        m = self.sh.events
        self.assertEqual(m.refs.module, "events")
        self.assertFalse(m.refs_fold.is_open())                 # plegado por defecto
        self.assertIn(m.refs_fold, m.fold_panels)               # Tab lo pliega con la tira
        import tempfile
        d = tempfile.mkdtemp()
        m.src.setText(d)                                        # otra sesión: su tablero
        self.assertEqual(os.path.normcase(m.refs.board.project), os.path.normcase(os.path.abspath(d)))
        m.src.setText("")


if __name__ == "__main__":
    unittest.main()
