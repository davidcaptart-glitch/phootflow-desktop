"""G6 y G7: las casillas de Ver (Imán y Vista avanzada) hacen algo y no queda la función de plantillas sin uso."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])


class MenuTogglesTest(unittest.TestCase):
    def test_view_toggles_are_wired(self):
        import graphics
        with tempfile.TemporaryDirectory() as cfg:
            v = graphics.GraphicsView(cfg)
            self.assertTrue(v.snap_cb.isCheckable() and v.adv_act.isCheckable())
            v.snap_cb.trigger()
            self.assertFalse(v.canvas.snap_on, "Imán apagado desde el menú")
            v.snap_cb.trigger()
            self.assertTrue(v.canvas.snap_on)
            was = v.adv_act.isChecked()
            v.adv_act.trigger()
            self.assertEqual(not v.tools_col.isHidden(), not was, "Vista avanzada enseña o esconde las herramientas")
            v.adv_act.trigger()
            self.assertEqual(v.adv_act.isChecked(), was)
            self.assertFalse(hasattr(graphics.GraphicsView, "template_icon"), "G7: sin la función duplicada")
            v.deleteLater()


if __name__ == "__main__":
    unittest.main()
