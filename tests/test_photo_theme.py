"""Noche y día al momento en EVENTS, STUDIO y los espacios de fotos: lo que cada pieza guarda pintado se rehace (D-536)."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QListWidget, QVBoxLayout, QWidget

import theme as T
import theme_live as TL

app = QApplication.instance() or QApplication([])


def px(pm, x, y) -> str:
    return pm.toImage().pixelColor(x, y).name()


class Live(unittest.TestCase):
    def setUp(self):
        self.was = T.THEME["id"]
        TL.switch("noche")
        self.addCleanup(TL.switch, self.was)

    def test_photo_border_of_entregame(self):
        import events_pick_ui as EPK
        w = EPK.Pic(None, QSize(60, 60), T.WARN)
        self.addCleanup(w.deleteLater)
        TL.switch("dia")
        self.assertEqual(w.border, T.WARN)

    def test_page_ground_of_entregame(self):
        import events_pick_ui as EPK

        class Page(QWidget):
            theme_changed = EPK.PickBase.theme_changed
        w = Page()
        self.addCleanup(w.deleteLater)
        w.setAutoFillBackground(True)
        w.theme_changed()
        TL.switch("dia")
        self.assertEqual(w.palette().color(w.backgroundRole()).name(), QColor(T.BG).name())

    def test_setup_card_icon_reads_on_its_card(self):
        import session_setup_ui as SSU
        import shell_buttons as B
        w = SSU.OptionCard("sliders", "Boda", "Piel cálida")
        self.addCleanup(w.deleteLater)
        tone = B.color_of("events")
        w.setProperty("inDone", tone)
        w.retone(tone)
        for t in ("dia", "noche"):
            TL.switch(t)
            fresh = SSU.OptionCard("sliders", "Boda", "Piel cálida")
            self.addCleanup(fresh.deleteLater)
            fresh.retone(w.property("inDone"))
            self.assertEqual(w.ic.pixmap().toImage(), fresh.ic.pixmap().toImage(), t)

    def test_thumbs_while_exporting(self):
        import progress_panel as PP
        w = PP.ExportProgress(None, "Exportando")
        self.addCleanup(w.deleteLater)
        w.on_item("edit", "start", "a.jpg")
        w.on_item("edit", "done", "a.jpg")
        w.on_item("edit", "start", "b.jpg")
        TL.switch("dia")
        for lst, size in ((w.now, QSize(150, 106)), (w.done_list, QSize(96, 68))):
            self.assertEqual(px(lst.item(0).icon().pixmap(size), 2, 2), QColor(T.SURFACE).name())

    def test_drawings_of_a_strip(self):
        """Los encuadres de RETRATO: el que se ve cambia, y el guardado no vuelve con los colores de antes."""
        from portrait import framing as FRM
        from workspaces.strip_icons import LazyIcons

        class Strip(QWidget):
            def __init__(self):
                super().__init__()
                self.list = QListWidget()
                QVBoxLayout(self).addWidget(self.list)
        photo = QPixmap(20, 20)
        photo.fill(QColor(10, 200, 30))
        s = Strip()
        self.addCleanup(s.deleteLater)
        z = LazyIcons(s, FRM.pixmap)
        z.cache = {"4:5|Primer plano": FRM.pixmap("4:5|Primer plano"), "foto": photo}
        s.list.addItem("Primer plano")
        s.list.item(0).setIcon(QIcon(z.cache["4:5|Primer plano"]))
        TL.switch("dia")
        self.assertEqual(list(z.cache), ["foto"])
        self.assertEqual(s.list.item(0).icon().pixmap(FRM.pixmap("4:5|Primer plano").size()).toImage(), FRM.pixmap("4:5|Primer plano").toImage())


if __name__ == "__main__":
    unittest.main()
