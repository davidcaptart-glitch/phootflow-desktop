"""Las pantallas de antes con la cara nueva (`shell_inside_old`): apagado, nada cambia; al apagarlo, todo vuelve; y sin magenta salvo en Exportar."""
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtCore import QCoreApplication, QEvent, Qt  # noqa: E402
from PySide6.QtGui import QColor, QIcon, QPixmap  # noqa: E402
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QInputDialog, QLabel, QListWidget, QMenu, QMessageBox,  # noqa: E402
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

APP = QApplication.instance() or QApplication([])
import shell_buttons as B
import shell_inside_old as OLD  # noqa: E402
import theme as T  # noqa: E402

TONE = "#F2913D"
PINK = re.compile(r"F50D8A|F6309B|DE0A7C|FF3DA3|C90A71|7B2FF7|245\s*,\s*13\s*,\s*138", re.I)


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
        self.assertIn(f"color: {T.INK}", q)
        self.assertNotIn("white", q)

    def test_modern_without_selectors(self):
        self.assertEqual(OLD.modern(f"color: {T.ACCENT}; font-size: 11pt;", TONE), f"color: {B.tone_of(TONE)}; font-size: 15px;")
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
        QTest.qWait(150)                                      # con otras ventanas abiertas antes, la primera foto salía a medio pintar
        self.plain = self.state()

    def test_the_icon_of_a_chip_box_is_ink_when_on(self):
        """Qt pinta siempre el dibujo «apagado» de una casilla: gris sobre el color lleno no se leía."""
        c = QCheckBox("EXIF")
        c.setObjectName("chip")
        pm = QPixmap(16, 16)
        pm.fill(QColor("#888888"))
        c.setIcon(QIcon(pm))
        c.setChecked(True)
        self.d.layout().addWidget(c)
        own = c.icon().cacheKey()

        def color():
            return c.icon().pixmap(16, 16).toImage().pixelColor(8, 8).name()
        self.fc.on = True
        OLD.wear(self.d, "events")
        pump()
        self.assertEqual(color(), T.INK.lower())
        c.setChecked(False)
        self.assertEqual(color(), "#888888")
        c.setChecked(True)
        self.assertEqual(color(), T.INK.lower())
        OLD.take_off(self.d)
        self.assertEqual(c.icon().cacheKey(), own)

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
        self.assertEqual(self.out.grab().toImage().pixelColor(4, self.out.height() // 2).name().lower(), T.ACCENT_FILL.lower())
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
        self.assertEqual((late.text(), late.styleSheet()), ("Llega después", f"color: {B.tone_of(TONE)};"))
        self.assertEqual(self.own.styleSheet(), f"color: {B.tone_of(TONE)};")

    def test_another_module(self):
        self.fc.on = True
        OLD.wear(self.d)
        self.fc.key_ = "vector"
        self.d.hide()
        self.d.show()
        pump()
        self.assertEqual(self.d.property("inTone"), "#5FB4FF")
        self.assertIn(B.tone_of("#5FB4FF"), self.own.styleSheet())

    def test_coming_back_the_owner_is_known_late(self):
        """Al volver de «Módulos», la pantalla se enseña antes de que el marco sepa de quién es: el color llega igual."""
        self.fc.on = True
        OLD.wear(self.d)
        self.d.hide()
        self.fc.key_ = ""
        self.d.show()
        self.fc.key_ = "events"
        pump()
        self.assertEqual(self.d.property("inTone"), TONE)

    def test_a_message_and_a_question_are_dressed_and_go_back(self):
        box = QMessageBox(QMessageBox.Question, "Borrar", "¿Borrar el preset?", QMessageBox.Yes | QMessageBox.No, self.win)
        OLD.ask(box)
        self.assertFalse(box.property("inTone"))                     # apagado: como siempre
        self.fc.on = True
        OLD.ask(box)
        self.assertEqual(box.property("inTone"), TONE)
        box.show()
        pump()
        for b in box.buttons():                                      # el elegido va en negrita: su palabra cabe entera
            self.assertGreaterEqual(b.width() - 34, b.fontMetrics().horizontalAdvance(b.text().replace("&", "")))
        box.close()
        name = QInputDialog(self.win)
        OLD.ask(name)
        name.show()
        pump()
        self.assertGreaterEqual(name.width(), 360)
        name.close()
        own = QDialog(self.win)
        OLD.ask(own)                                                 # una ventana de un módulo, también sin que la llame nadie
        self.assertTrue(own.property("inTone"))
        for key in OLD.OWN:                                          # las de Forms, Sculpt, Render, Video y Motion, su sesión
            with mock.patch.object(self.fc, "key", lambda k=key: k):
                own = QDialog(self.win)
                OLD.ask(own)
                self.assertFalse(own.property("inTone"), key)

    def test_names_and_their_keys_in_columns(self):
        d = QDialog(self.win)
        lst = QListWidget()
        for a in ("Desagrupar\tCtrl+Mayús+G", "Negrita\tCtrl+B"):
            lst.addItem(a)
        QVBoxLayout(d).addWidget(lst)
        was = lst.itemDelegate()
        self.fc.on = True
        OLD.wear(d)
        d.show()
        pump()
        self.assertIsInstance(lst.itemDelegate(), OLD.Columns)
        self.assertGreaterEqual(lst.sizeHintForColumn(0), lst.fontMetrics().horizontalAdvance("DesagruparCtrl+Mayús+G") + 40)
        d.grab()
        self.fc.on = False
        d._in_old.sync()
        self.assertIs(lst.itemDelegate(), was)
        d.close()

    def test_long_sentences_in_a_list_take_two_lines(self):
        d = QDialog(self.win)
        lst = QListWidget()
        lst.addItem("Recomendación: configura las especificaciones de tu fabricante, " * 4)
        QVBoxLayout(d).addWidget(lst)
        d.resize(400, 300)
        self.fc.on = True
        OLD.wear(d)
        d.show()
        pump()
        self.assertTrue(lst.wordWrap())
        d.close()

    def test_a_button_menu_is_not_dressed_twice(self):
        """El menú de un botón de la pantalla: al repasarla no coge la letra de los títulos."""
        self.fc.on = True
        m = QMenu(self.own)
        m.addAction("Proyectos")
        OLD.wear(self.d)
        OLD.menu(m)
        was = m.styleSheet()
        self.assertIn("font-size: 15px", was)
        self.d.hide()
        self.d.show()
        pump()
        next(k for k in OLD.KEPT if k.w is self.d).fresh()
        self.assertEqual(m.styleSheet(), was)

    def test_the_icon_of_the_main_button_is_ink_after_switching(self):
        """Al pasar de noche a día con la pantalla abierta: el dibujo del botón principal, en la tinta que se lee, sin esperar a volver a enseñarla."""
        import icons as I
        import theme_live as TL
        self.fc.on = True
        self.ok.setIcon(I.icon("check"))
        OLD.wear(self.d)
        pump()
        # el marco de mentira no es un objeto de Qt: no se le puede quitar y poner de los que escuchan
        off = mock.patch.object(TL, "_filters", list)
        self.addCleanup(off.stop)
        self.addCleanup(TL.switch, T.THEME["id"])
        off.start()
        for tid in (T.DAY, T.NIGHT):
            TL.switch(tid)                                  # sin dejar pasar nada: lo primero que se pinta ya va bien
            im = self.ok.icon().pixmap(self.ok.iconSize()).toImage()
            c = max((im.pixelColor(x, y) for x in range(im.width()) for y in range(im.height())), key=lambda c: c.alpha())      # el trazo es fino: su punto más lleno
            ink = QColor(B.on_fill(next(k for k in OLD.KEPT if k.w is self.d).now[0]))
            self.assertGreater(c.alpha(), 150)
            self.assertLess(max(abs(a - b) for a, b in zip(c.getRgb()[:3], ink.getRgb()[:3])), 4, (tid, c.name(), ink.name()))

    def test_what_is_hidden_is_not_dressed_twice(self):
        """El botón de noche y día deja para después lo que no se ve: un repaso entre medias no lo viste encima de lo de antes."""
        import theme_live as TL
        self.fc.on = True
        self.own.setStyleSheet(f"QLabel {{ color: {T.WARN}; font-size: 11px; }}")
        OLD.wear(self.d)
        pump()
        self.own.hide()
        off = mock.patch.object(TL, "_filters", list)
        self.addCleanup(off.stop)
        self.addCleanup(TL.switch, T.THEME["id"])
        off.start()
        was, k = self.own.styleSheet(), next(k for k in OLD.KEPT if k.w is self.d)
        TL.switch(T.DAY, later=True)
        self.assertTrue(TL.pending(self.own))
        k.fresh()
        TL.finish()
        self.assertEqual(self.own.styleSheet(), OLD.modern(f"QLabel {{ color: {T.WARN}; font-size: 11px; }}", *k.now))
        TL.switch(T.NIGHT, later=True)
        TL.finish()
        self.assertEqual(self.own.styleSheet(), was)

    def test_a_menu_goes_and_comes_back(self):
        m = QMenu(self.win)
        m.addAction("Renombrar")
        m.setStyleSheet(f"QMenu::item:selected {{ color: {T.ACCENT}; }}")
        own = m.styleSheet()
        OLD.menu(m)
        self.assertEqual(m.styleSheet(), own)
        self.fc.on = True
        OLD.ask(m)
        self.assertIsNone(PINK.search(m.styleSheet()))
        once = m.styleSheet()
        OLD.menus(self.win, True)                                    # dos veces no lo cambia dos veces
        self.assertEqual(m.styleSheet(), once)
        OLD.menus(self.win, False)
        self.assertEqual(m.styleSheet(), own)

    def test_it_grows_to_what_it_measures(self):
        d = QDialog(self.win)
        f = QFormLayout(d)
        f.addRow(QLabel("Calidad"), QComboBox())
        for i in range(8):
            f.addRow(QCheckBox(f"opción {i}"))
        d.resize(300, 60)
        self.fc.on = True
        OLD.wear(d)
        d.show()
        pump()
        self.assertGreaterEqual(d.height(), f.minimumSize().height())
        self.assertGreaterEqual(f.itemAt(0, QFormLayout.LabelRole).widget().height(), 34)      # el nombre, centrado con su campo
        d.close()

    def test_propagate_in_two_columns_only_with_the_frame(self):
        import propagate as P
        import studio_layout as STL
        cols = {}
        for on in (False, True):
            self.fc.on = on
            d = STL.PropagateDialog(self.win, "foto", [], "C:/x/a.jpg")
            d.show()
            pump()
            cols[on] = d.grid.columnCount(), d.height()
            self.assertEqual(len(d.checks), len(P.STUDIO_GROUPS))
            self.assertEqual(d.groups(), {g for g, _l, _k, o in P.STUDIO_GROUPS if o})
            d.close()
        self.assertEqual((cols[False], cols[True][0]), ((1, 520), 2))

    def test_a_window_still_being_built_is_left_alone(self):
        """La revisión de Events se maximiza lo primero: vestida a medio hacer, su `retone` buscaba piezas que aún no tenía y no se abría."""
        class D(QDialog):
            def retone(self, _tone):
                self.side.setFixedWidth(300)
        self.fc.on = True
        d = D(self.win)
        OLD.ask(d)
        self.assertFalse(d.property("inTone"))
        d.side = QLabel("x")
        QVBoxLayout(d).addWidget(d.side)
        OLD.ask(d)
        self.assertEqual(d.side.width(), 300)
        d.close()

    def test_a_long_name_shows_its_beginning(self):
        from PySide6.QtWidgets import QLineEdit
        d = QDialog(self.win)
        a, b = QLineEdit("La boda de primavera de Marta y Hugo en la ermita de San Bartolomé"), QLineEdit("Corto")
        lay = QVBoxLayout(d)
        for x in (a, b):
            x.setFixedWidth(200)
            lay.addWidget(x)
        for x in (a, b):
            x.setFocusPolicy(Qt.NoFocus)
        d.show()
        self.assertFalse(OLD._LONG.cut(a))                                # apagado, el campo de siempre
        self.fc.on = True
        OLD.wear(d)
        pump()
        self.assertTrue(OLD._LONG.cut(a) and not OLD._LONG.cut(b))
        self.assertEqual(a.text()[-9:], "Bartolomé")                      # solo cambia lo que se ve
        d.grab()
        d.close()

    def test_a_card_that_calls_text_its_label(self):
        """Las tarjetas de «¿Cómo quieres editar?» guardan su etiqueta en `self.text`: la revisión del botón Exportar se rompía."""
        d = QDialog(self.win)
        b = QPushButton(d)
        b.text = QLabel("Exportar", b)
        QVBoxLayout(d).addWidget(b)
        self.fc.on = True
        OLD.wear(d)
        d.show()
        pump()
        self.assertIsNotNone(d.property("inTone"))
        d.close()


if __name__ == "__main__":
    unittest.main()
