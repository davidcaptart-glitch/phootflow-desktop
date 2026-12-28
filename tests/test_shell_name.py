"""El nombre del trabajo en el marco nuevo (D-500): lo abierto, los últimos trabajos, buscar y filtrar."""
import time
import unittest
from datetime import date
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import brand_icons as BI
import recent_works as RW
import shell_buttons as B
import shell_name as SN
import theme as T
from tests.shell_frame_case import FrameCase, pump

NOW = time.time()
ROWS = [RW._row("Boda de Marta y Hugo", "events", NOW, "a"), RW._row("Logo Panadería Alba", "vector", NOW - 60, "b"),
        RW._row("Cartel de primavera", "graphics", NOW - 40 * 86400, "c"), RW._row("Placa", "ws:engraving", NOW - 50 * 86400, "d")]


class Pure(unittest.TestCase):
    def test_places_and_filter(self):
        self.assertEqual(RW.places(ROWS), ["events", "graphics", "vector", "spaces"])
        self.assertEqual([r.name for r in RW.find(ROWS, place="spaces")], ["Placa"])
        self.assertEqual(RW.find(ROWS, "boda", place="vector"), [])
        self.assertEqual(len(RW.find(ROWS)), 4)

    def test_marks(self):
        self.assertEqual(SN.marks("Panadería Alba", "PANADERIA"), [(0, 9)])
        self.assertEqual(SN.marks("Boda", ""), [])
        self.assertEqual(SN.marks("Boda", "bo od"), [(0, 3)])

    def test_when(self):
        d = lambda *a: time.mktime((*a, 9, 5, 0, 0, 0, -1))       # noqa: E731
        t = date(2026, 12, 31)                                    # jueves
        self.assertEqual([SN.when_short(d(*x), t) for x in ((2026, 12, 31), (2026, 12, 28), (2026, 11, 14), (2025, 11, 14))],
                         ["9:05", "lunes", "14 nov", "14 nov 2025"])

    def test_signs_and_decision(self):
        self.app = QApplication.instance() or QApplication([])
        B_ = [B.WordButton("Aprobar", decision="yes"), B.WordButton("Descartar", decision="no")]
        self.assertEqual([b.color() for b in B_], [T.OK, T.DANGER])
        for b in B_:
            b.set_key("vector")                                    # su color es suyo, no del módulo
            self.assertNotEqual(b.color(), BI.ACCENT["vector"])
            self.assertGreaterEqual(B.contrast(b._ink, T.SURFACE), 4.5)
            self.assertGreaterEqual(B.contrast(B.INK, b.color()), 4.5)
            b.set_on(True)
            self.assertFalse(b.grab().isNull())
        for n in ("vista", "raton", "lapiz", "dedo", "mano", "encargo", "exportar", "historial", "deshacer", "rehacer", "atajos",
                  "colaboracion", "abrir", "trabajos", "lupa", "cerrar", "aprobar"):
            self.assertTrue(B.has_sign(n) and not B.sign(n).isNull(), n)


class Window(FrameCase):
    def setUp(self):
        super().setUp()
        c = self.sh.recent_works
        ps = [mock.patch.object(c, "refresh"), mock.patch.object(c, "all", list(ROWS)), mock.patch.object(c, "read", True)]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)

    def open(self, w=1500, h=900):
        self.sh.resize(w, h)
        self.sh.switch("vector")
        f = self.on()
        self.sh.recent_works.show_panel()                          # la orden de Ctrl+K y los enlaces del inicio
        pump()
        return f

    def names(self, f):
        return [x if isinstance(x, str) else x.name for x in f.works.model.items]

    def test_the_order_opens_the_name(self):
        f = self.open()
        self.assertEqual(f.pop_key, "name")
        self.assertIs(self.sh.focusWidget(), f.works.e_find)
        self.assertFalse(self.sh.recent_works.panel is not None and self.sh.recent_works.panel.isVisible())
        self.assertEqual(list(f.works.places), ["", "events", "graphics", "vector", "spaces"])
        self.assertIn("Boda de Marta y Hugo", self.names(f))

    def test_keys(self):
        f = self.open()
        w = f.works
        QTest.keyClicks(w.e_find, "alba")
        self.assertEqual([x for x in self.names(f) if x not in ("Hoy", "Ayer")], ["Logo Panadería Alba"])
        self.assertFalse(w.side.isVisible())
        QTest.keyClick(w.e_find, Qt.Key_Escape)                    # la primera borra; la segunda cierra
        self.assertEqual((w.e_find.text(), f.pop_key), ("", "name"))
        self.assertTrue(w.side.isVisible())
        a = w.list.currentIndex().data(Qt.UserRole)
        QTest.keyClick(w.e_find, Qt.Key_Down)
        b = w.list.currentIndex().data(Qt.UserRole)
        self.assertNotEqual(a, b)
        with mock.patch.object(self.sh.recent_works, "open") as go:
            QTest.keyClick(w.e_find, Qt.Key_Return)
        go.assert_called_once_with(b)
        self.assertIsNone(f.pop)
        f.open_pop("name")
        QTest.keyClick(f.works.e_find, Qt.Key_Escape)
        self.assertIsNone(f.pop)

    def test_filters(self):
        f = self.open()
        f.works.places["spaces"].click()
        self.assertEqual(self.names(f)[-1], "Placa")
        f.works.periods["today"].click()
        self.assertTrue(f.works.note.isVisible() and f.works.note.text())

    def test_nothing_open(self):
        self.sh.switch("studio")
        with mock.patch.object(self.f, "session", return_value=""), mock.patch("shell_wiring._doc_title", return_value=""):
            f = self.on()
            f.refresh()
            self.assertEqual(f.b_name.label(), "Abrir un trabajo")

    def test_small_and_fingers(self):
        f = self.open(1366, 690)
        self.sh.menus.input.set_mode("touch", emit=True)
        try:
            pump()
            f.open_pop("name")
            pump()
            self.assertTrue(f.root.rect().contains(f.pop.geometry()))
            self.assertLessEqual(f.pop.geometry().bottom(), f.low_left.y())
            self.assertGreaterEqual(f.works.e_find.height(), 54)
            self.assertTrue(all(b.height() >= 48 for b in f.works.periods.values()))
        finally:
            self.sh.menus.input.set_mode("auto", emit=True)

    def test_opens_and_closes_many_times(self):
        f = self.open()
        for _ in range(8):                                         # al cerrarlo se borraba dos veces y el programa caía
            f.close_pop()
            pump()
            f.open_pop("name")
            pump(2)

    def test_off_is_the_list_of_always(self):
        f = self.open()
        f.set_on(False)
        self.assertIsNone(self.sh.recent_works.opener)
        self.sh.recent_works.show_panel()
        self.assertTrue(self.sh.recent_works.panel.isVisible())
        self.sh.recent_works.close_panel()
        for w in (self.sh.history_host.strip, self.sh.history_host.collab_panel):
            self.assertIsNone(w.property("mcSheet"))


if __name__ == "__main__":
    unittest.main()
