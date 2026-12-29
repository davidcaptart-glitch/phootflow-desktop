"""Las pantallas de antes con la cara nueva (`shell_inside_old`): apagado, nada cambia; al apagarlo, todo vuelve; y sin magenta salvo en Exportar."""
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtGui import QColor, QIcon, QPixmap  # noqa: E402
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QLabel, QPushButton, QScrollArea,  # noqa: E402
                               QVBoxLayout, QWidget)

APP = QApplication.instance() or QApplication([])
import shell_inside_old as OLD  # noqa: E402
import theme as T  # noqa: E402

TONE = "#F2913D"
PINK = re.compile(r"F50D8A|FF3DA3|C90A71|7B2FF7|245\s*,\s*13\s*,\s*138", re.I)


class Frame:
    on, mode, key_ = True, "mouse", "events"

    def key(self):
        return self.key_

    def color(self, k):
        return TONE if k == "events" else "#5FB4FF"


def pump():
    for _ in range(4):
        QCoreApplication.processEvents()


class Texto(unittest.TestCase):
    def test_modern(self):
        q = OLD.modern(T.QSS, TONE)
        self.assertIsNone(PINK.search(q))
        self.assertGreaterEqual(min(float(m) for m in re.findall(r"font-size: ([\d.]+)px", q)), 13)
        self.assertNotIn("font-size: 9pt", q)
        self.assertEqual(q.count("{"), re.sub(r"/\*.*?\*/", "", T.QSS, flags=re.S).count("{"))         # ni una regla de menos

    def test_modern_text_on_the_tone_is_dark(self):
        q = OLD.modern(f"QPushButton#x {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT}, stop:1 {T.VIOLET}); color: white; }}", TONE)
        self.assertIn(f"background: {TONE}", q)
        self.assertIn(f"color: {T.CHROME}", q)
        self.assertNotIn("white", q)

    def test_modern_without_selectors(self):
        self.assertEqual(OLD.modern(f"color: {T.ACCENT}; font-size: 11pt;", TONE), f"color: {TONE}; font-size: 15px;")
        self.assertEqual(OLD.modern("", TONE), "")

    def test_touch_is_taller(self):
        q = OLD.modern("QPushButton#a { min-height: 30px; max-height: 34px; } QLabel { min-height: 30px; }", TONE, "touch")
        self.assertEqual(re.findall(r"height: (\d+)px", q), ["46", "46", "30"])

    def test_sentence(self):
        for a, b in (("CÓMO LO VERÁ EL CLIENTE", "Cómo lo verá el cliente"), ("MEJORAR CON IA", "Mejorar con IA"), ("ESTILO B/N DE ESTA FOTO", "Estilo B/N de esta foto"),
                     ("AJUSTES DE STUDIO", "Ajustes de Studio"), ("¿DÓNDE TRABAJAMOS?", "¿Dónde trabajamos?"), ("IA", "IA"), ("Igual", "Igual")):
            self.assertEqual(OLD.sentence(a), b)


class Pantalla(unittest.TestCase):
    def setUp(self):
        self.win = QWidget()
        self.win.frame_c = self.fc = Frame()
        self.fc.on = False
        self.d = QDialog(self.win)
        v = QVBoxLayout(self.d)
        self.t = QLabel("CARPETA DE ANTES")
        self.t.setObjectName("cardTitle")
        self.own = QLabel("aviso")
        self.own.setStyleSheet(f"color: {T.ACCENT}; font-size: 8pt;")
        self.num, self.ok, self.out = QDoubleSpinBox(), QPushButton("Aceptar"), QPushButton("Exportar")
        for b in (self.ok, self.out):
            b.setObjectName("primary")
        pm = QPixmap(16, 16)
        pm.fill(QColor("white"))
        self.ok.setIcon(QIcon(pm))
        self.out.setProperty("exports", True)
        self.inner = QWidget()
        self.inner.lay = QVBoxLayout(self.inner)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(self.inner)
        for w in (self.t, self.own, self.num, QComboBox(), QCheckBox("x"), sc, self.ok, self.out):
            v.addWidget(w)
        self.d.show()
        pump()
        self.plain = self.state()

    def tearDown(self):
        self.d.close()
        self.win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def state(self):
        return ([(w.styleSheet(), w.text() if hasattr(w, "text") else "") for w in [self.d, *self.d.findChildren(QWidget)]], self.ok.icon().cacheKey(),
                self.num.findChild(QWidget, "qt_spinbox_lineedit").textMargins().left(), self.d.grab().toImage())

    def test_off_nothing_changes(self):
        OLD.wear(self.d)
        pump()
        self.assertEqual(self.state(), self.plain)
        self.assertEqual(OLD.tone(self.own), T.ACCENT)

    def test_on_and_back(self):
        self.fc.on = True
        OLD.wear(self.d)
        pump()
        self.assertEqual(self.t.text(), "Carpeta de antes")
        for w in [self.d, *self.d.findChildren(QWidget)]:
            for rule in w.styleSheet().split("}"):
                if PINK.search(rule):
                    self.assertIn("exports", rule)
        self.assertEqual(self.ok.grab().toImage().pixelColor(4, self.ok.height() // 2).name().lower(), TONE.lower())
        self.assertEqual(self.out.grab().toImage().pixelColor(4, self.out.height() // 2).name().lower(), T.ACCENT.lower())
        self.assertGreaterEqual(self.ok.height(), 34)
        self.assertEqual(OLD.tone(self.own), TONE)
        self.fc.on = False
        OLD.wear(self.d)
        pump()
        self.assertEqual(self.state()[:3], self.plain[:3])

    def test_checked_icon_takes_the_module_colour(self):
        import ui as UI
        b = UI.icon_button("eye", "x", checkable=True)
        b.setChecked(True)
        self.inner.lay.addWidget(b)
        own = b.icon().cacheKey()
        self.assertTrue(OLD._pink(b.icon(), b.iconSize()))
        self.fc.on = True
        OLD.wear(self.d)
        pump()
        self.assertFalse(OLD._pink(b.icon(), b.iconSize()))
        self.fc.on = False
        OLD.wear(self.d)
        self.assertEqual(b.icon().cacheKey(), own)

    def test_what_comes_later(self):
        self.fc.on = True
        OLD.wear(self.d)
        late = QLabel("LLEGA DESPUÉS")
        late.setStyleSheet(f"color: {T.ACCENT};")
        self.inner.lay.addWidget(late)
        self.own.setStyleSheet(f"color: {T.VIOLET};")
        pump()
        self.assertEqual((late.text(), late.styleSheet()), ("Llega después", f"color: {TONE};"))
        self.assertEqual(self.own.styleSheet(), f"color: {TONE};")

    def test_another_module(self):
        self.fc.on = True
        OLD.wear(self.d)
        self.fc.key_ = "vector"
        self.d.hide()
        self.d.show()
        pump()
        self.assertEqual(self.d.property("inTone"), "#5FB4FF")
        self.assertIn("#5FB4FF", self.own.styleSheet())


if __name__ == "__main__":
    unittest.main()
