"""D10: lo que Studio y Edits comparten. `studio_layout.BarSlider` y `studio.FilmDelegate` son la API pública de
Studio que Edits hereda; crear la vista de Edits no deja cambiada ninguna clase de Studio (solo la sustituye
mientras se construye, para que los reguladores de las capas nocturnas salgan con el color de Edits)."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class EditsStudioContract(unittest.TestCase):
    def test_edits_builds_on_studio_public_classes(self):
        import edits_layout as EL
        import studio as ST
        import studio_layout as SL
        self.assertTrue(issubclass(EL.EditsBar, SL.BarSlider))
        self.assertTrue(issubclass(EL.LibDelegate, ST.FilmDelegate))

    def test_making_the_view_leaves_studio_untouched(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        import edits as ED
        import edits_layout as EL
        import studio as ST
        import studio_layout as SL
        slider, bar, film = ST.SliderRow, SL.BarSlider, ST.FilmDelegate
        with tempfile.TemporaryDirectory() as cfg:
            v = EL.make_view(cfg)
            try:
                self.assertIs(ST.SliderRow, slider, "studio.SliderRow vuelve a ser el de Studio")
                self.assertIs(SL.BarSlider, bar)
                self.assertIs(ST.FilmDelegate, film)
                self.assertIs(ED.SliderRow, EL.EditsBar, "Edits sí usa su regulador")
            finally:
                v.shutdown()


class DevelopLikeStudio(unittest.TestCase):
    def test_render_base_passes_display_and_native_like_studio(self):
        import cv2
        import numpy as np
        import edits_engine as EE
        import studio_engine as SE
        calls = []
        orig = SE.render
        SE.render = lambda *a, **kw: calls.append(kw) or orig(*a, **kw)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                p = os.path.join(tmp, "foto.jpg")
                cv2.imwrite(p, np.full((300, 450, 3), 128, np.uint8))
                out = EE.render_base(p, {}, full=False, max_px=200)
        finally:
            SE.render = orig
        self.assertEqual(calls[-1]["display"], True, "un JPEG se revela con la curva de foto ya revelada")
        self.assertEqual(calls[-1]["native"], 450)
        self.assertLess(float(np.abs(out - 128 / 255.0).max()), 0.03, "un gris neutro sale igual")


if __name__ == "__main__":
    unittest.main()
