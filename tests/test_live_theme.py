"""Directo cambia de noche a día con todo abierto (D-536): sus botones y avisos quedan como si se hubieran abierto así, y la sala no cambia."""
from tests import _qt_env  # noqa: F401  (antes que nada)

import unittest

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

import theme as T
import theme_live as TL
from live import ui_kit as K
from live import view as V
from live import wall_view as WV
from live.receive_view import Bar

app = QApplication.instance() or QApplication([])


def shot(w) -> QImage:
    w.resize(260, w.sizeHint().height() if w.minimumHeight() != w.maximumHeight() else w.height())
    return w.grab().toImage()


class Cambia(unittest.TestCase):
    def tearDown(self):
        TL.switch(T.NIGHT)

    def test_pieces_end_like_new_ones(self):
        make = [lambda: K.BigButton("Pausar", "pause"), lambda: K.BigButton("Conservar", "check", "P", T.OK), lambda: K.BigButton("Fin", "refresh", "", T.DANGER),
                lambda: K.Note("warn", "Aún sin probar", "Texto"), lambda: K.Note("no", "No puede"), lambda: K.Note("plain", "Nada"), lambda: Bar(.4, T.OK)]
        old = [f() for f in make]
        night = [shot(w) for w in old]
        TL.switch(T.DAY)
        for w, f, was in zip(old, make, night):
            self.assertEqual(shot(w), shot(f()), type(w).__name__)
            self.assertNotEqual(shot(w), was, type(w).__name__)
        TL.switch(T.NIGHT)
        for w, was in zip(old, night):
            self.assertEqual(shot(w), was, type(w).__name__)

    def test_red_dot_icon(self):
        a = V._dot_icon("eye").pixmap(18, 18).toImage()
        TL.switch(T.DAY)
        self.assertNotEqual(V._dot_icon("eye").pixmap(18, 18).toImage(), a)

    def test_the_room_never_changes(self):
        def room(light):
            st = WV.Stage()
            st.name, st.size = "Boda de Clara y Hugo", QSize(960, 540)
            pm = QPixmap(200, 60)
            pm.fill(QColor("#336699"))
            st.logo, st.logo_light = pm, light
            st.qr = st.net_qr = K.qr_image("https://example.com")
            im = QImage(960, 540, QImage.Format_RGB32)
            im.fill(QColor("#444444"))
            p = QPainter(im)
            from PySide6.QtCore import QRectF
            r = QRectF(0, 0, 960, 540)
            st._title(p, r, app.font())
            st._code(p, r)
            st._logo(p, r)
            p.end()
            return im
        night = room(False), room(True)
        TL.switch(T.DAY)
        self.assertEqual((room(False), room(True)), night)


if __name__ == "__main__":
    unittest.main()
