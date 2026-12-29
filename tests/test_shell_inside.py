"""El interior de las pantallas en la dirección C (`shell_inside`): medidas, contraste y que se use también con el teclado."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtGui import QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget  # noqa: E402

import shell_buttons as B  # noqa: E402
import shell_inside as IN  # noqa: E402
import theme as T  # noqa: E402

APP = QApplication.instance() or QApplication([])


def photo(w=300, h=200):
    pm = QPixmap(w, h)
    pm.fill(Qt.gray)
    return IN.Photo(pm)


class Pieces(unittest.TestCase):
    def setUp(self):
        self.w = QWidget()
        self.v = QVBoxLayout(self.w)
        self.addCleanup(self.w.deleteLater)

    def show(self, size=(900, 600)):
        self.w.resize(*size)
        self.w.show()
        QTest.qWait(20)

    def test_dress_and_back(self):
        self.w.setStyleSheet("QLabel { color: red; }")
        IN.dress(self.w, "events", "photo")
        self.assertEqual(IN.tone_of(self.w), B.color_of("events", "photo"))
        one = self.w.styleSheet()
        IN.dress(self.w, "studio")
        self.assertNotEqual(one, self.w.styleSheet())
        self.assertNotIn(T.ACCENT, self.w.styleSheet())                  # magenta, solo la P y Exportar
        IN.dress(self.w, "")
        self.assertEqual((self.w.styleSheet(), self.w.property("inTone")), ("QLabel { color: red; }", None))

    def test_what_is_written_can_be_read(self):
        for ink in (T.TEXT_STRONG, T.TEXT_SOFT, T.DANGER_TEXT):
            for under in (T.SURFACE, T.SURFACE_2, T.SURFACE_3):
                self.assertGreaterEqual(B.contrast(ink, under), 4.5, (ink, under))
        for key in ("events", "studio", "edits", "graphics", "vector", "flow", "fashion"):
            self.assertGreaterEqual(B.contrast(T.CHROME, B.color_of(key)), 4.5, key)      # la palabra sobre lo elegido

    def test_wall_shows_all_whole(self):
        wall = IN.Wall()
        self.v.addWidget(wall)
        self.show()
        for n in (1, 7, 24, 30):
            ps = [(photo(200, 300) if i % 4 == 0 else photo(), "Uno" if i == 0 else "Dos" if i == 5 else "") for i in range(n)]
            wall.put(ps)
            QTest.qWait(10)
            self.assertEqual(wall.verticalScrollBar().maximum(), 0, n)
            gs = [p.geometry() for p, _t in ps]
            for i, a in enumerate(gs):
                self.assertAlmostEqual(a.width() / a.height(), ps[i][0].ratio(), delta=.03)
                self.assertFalse(any(a.intersects(b) for b in gs[i + 1:]))
        wall.put([(photo(), "") for _ in range(200)])
        self.assertGreater(wall.verticalScrollBar().maximum(), 0)
        self.assertGreaterEqual(min(p.height() for p, _t in wall.items), IN.Wall.LOW - 2)
        self.assertEqual(wall.step(0, 1, 0), 1)
        self.assertGreater(wall.step(0, 0, 1), 1)

    def test_slider(self):
        got = []
        s = IN.Slider("Volumen", -24, 6, 0)
        s.changed.connect(lambda v, end: got.append((v, end)))
        self.v.addWidget(s)
        IN.dress(self.w, "video")
        self.show((300, 80))
        QTest.keyClick(s, Qt.Key_Right)
        QTest.keyClick(s, Qt.Key_Home)
        self.assertEqual((s.value(), got), (-24, [(1, True), (-24, True)]))
        QTest.mouseDClick(s, Qt.LeftButton, pos=s.rect().center())
        self.assertEqual((s.value(), s.accessibleName(), s.height()), (0, "Volumen, 0", 44))

    def test_side_is_as_tall_as_what_it_holds(self):
        side = IN.Side("Ajustes")
        for i in range(3):
            side.body.addWidget(IN.text(f"Una línea de apoyo {i}"))
        self.v.addWidget(IN.aside(QWidget(), side))
        IN.dress(self.w, "events")
        self.show()
        low = side.height()
        self.assertLess(low, 200)
        side.body.addWidget(IN.notice("warn", "Falta algo", "Y esto es lo que pasa.", IN.button("Arreglar", lambda: None)))
        QTest.qWait(30)
        self.assertGreater(side.height(), low + 60)
        for i in range(40):
            side.body.addWidget(IN.text(f"Más {i}"))
        QTest.qWait(30)
        self.assertLessEqual(side.geometry().bottom(), self.w.height())
        self.assertGreater(side.sc.verticalScrollBar().maximum(), 0)

    def test_segments_do_not_cut_the_chosen_word(self):
        s = IN.Segments([("a", "20 fotos"), ("b", "24 fotos"), ("c", "30 fotos")], "b")
        self.v.addWidget(s)
        IN.dress(self.w, "events")
        self.show((290, 80))
        got = []
        s.changed.connect(got.append)
        s.b["c"].click()
        self.assertEqual((s.value(), got), ("c", ["c"]))
        self.assertTrue(all(b.width() >= b.sizeHint().width() for b in s.b.values()))
        s.none()
        self.assertEqual(s.value(), "")

    def test_a_notice_has_its_sign(self):
        for kind in ("ok", "warn", "error"):
            f = IN.notice(kind, "Dice esto")
            self.assertTrue(any(not lb.pixmap().isNull() for lb in f.findChildren(QLabel)), kind)
        self.assertEqual(IN.mark("warn", 16).deviceIndependentSize().toSize(), QSize(16, 16))


if __name__ == "__main__":
    unittest.main()
