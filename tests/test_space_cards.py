"""Las fichas con foto de Bodas y Deporte: caben, se eligen, y la tabla sigue a un clic. Con dibujos propios, sin fotos reales."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QTextEdit, QVBoxLayout, QWidget

import workspaces.cards as WC


class TestCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def fill(self, w, h, n):
        c = WC.Cards("#ff77bb")
        self.addCleanup(c.deleteLater)
        c.resize(w, h)
        c.fill([WC.Item(str(i), "Ana", who=("Ana Prueba",)) for i in range(n)], "1")
        c.show()
        for _ in range(3):
            self.app.processEvents()
        return c

    def test_caben_sin_desplazar(self):
        for w, h, n in ((1380, 470, 3), (900, 560, 3), (760, 560, 5)):
            self.assertEqual(self.fill(w, h, n).verticalScrollBar().maximum(), 0, (w, h, n))

    def test_con_muchas_se_desplaza_y_la_elegida_se_conserva(self):
        c = self.fill(620, 300, 30)
        self.assertGreater(c.verticalScrollBar().maximum(), 0)
        self.assertGreaterEqual(c.gridSize().width(), WC.LOW)
        self.assertEqual(c.current(), "1")

    def test_lista_flotante_mide_lo_que_lleva(self):
        class Frame:
            class _sides:
                floating = True
        w = QWidget()
        self.addCleanup(w.deleteLater)
        h = QHBoxLayout(w)
        side, lst = QFrame(), QListWidget()
        v = QVBoxLayout(side)
        v.addWidget(QComboBox())
        v.addWidget(lst, 1)
        note = QLabel("Una nota larga que en una lista estrecha ocupa más de una línea, como la de Buscar fotos.")
        note.setWordWrap(True)
        v.addWidget(note)
        f = WC.FloatList(side, lst, "Prueba")
        h.addWidget(f)
        h.addWidget(QTextEdit(), 1)
        w.resize(1000, 800)
        w.show()
        f.follow(Frame)
        for i in range(12):
            lst.addItem(f"Fila {i}")
        for _ in range(4):
            self.app.processEvents()
        self.assertEqual(lst.verticalScrollBar().maximum(), 0)
        self.assertLess(f.height(), 700)


class TestSports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_el_registro_no_ensena_la_ruta_entera(self):
        from sports.view import short_paths
        for text, want in ((r"Lucía: 9 fotos copiadas a C:\Users\Ana Prueba\Mis fotos\Entrega\Lucía", "Lucía: 9 fotos copiadas a … › Entrega › Lucía"),
                           (r"Lucía: 1 foto copiada a \\NAS\club\Entrega\Lucía, 2 quitadas", "Lucía: 1 foto copiada a … › Entrega › Lucía, 2 quitadas"),
                           ("Infantil – Villar: enlazada /Users/ana/Fotos/Partido 1", "Infantil – Villar: enlazada … › Fotos › Partido 1"),
                           ("Infantil / Cadete: 3 confirmadas con ≥ 80 %", "Infantil / Cadete: 3 confirmadas con ≥ 80 %")):
            self.assertEqual(short_paths(text), want)

    def test_fichas_de_deporte(self):
        import sports.model as SM
        from sports.view import SportsView
        with tempfile.TemporaryDirectory() as tmp:
            v = SportsView(os.path.join(tmp, "cfg"))
            try:
                self.assertFalse(v.p_first.isHidden())           # sin club: un solo sitio, con su botón
                self.assertTrue(v.p_games.isHidden())
                d = v.create_club("Club Prueba", sports=["futbol"])
                t = SM.add(d, "teams", name="Infantil", sport="futbol", colors="azulgrana")
                SM.add(d, "athletes", name="Ana Prueba", number="7", teams=[t["id"]])
                v._refresh_all()
                x = v._athlete_card(d["athletes"][0])
                self.assertEqual((x.number, x.color, x.pic), ("7", "#1F4FB4", ""))
                tb = v.tables["athletes"]
                self.assertFalse(tb.cards.isHidden())
                tb.b_look.click()                                # la tabla de siempre, a un clic
                self.assertFalse(tb.t.isHidden())
                self.assertEqual(tb.t.rowCount(), 1)
                self.assertFalse(v.p_games.isHidden())
            finally:
                v.shutdown()
                v.deleteLater()


if __name__ == "__main__":
    unittest.main()
