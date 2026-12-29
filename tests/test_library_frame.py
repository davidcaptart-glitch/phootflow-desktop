"""LIBRARY en el marco nuevo (`library_frame`): las tareas cambian de página, el panel lleva las piezas de siempre y al apagar todo vuelve."""
import os
import tempfile
import unittest

from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu, QPushButton

import library_frame as BF
import library_ui as LU
import shell_wiring as SW
from tests.shell_frame_case import FrameCase


class Library(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        d = tempfile.mkdtemp()
        for n, c in (("uno.jpg", "#a04030"), ("dos.jpg", "#3060a0"), ("tres.png", "#30a060")):
            im = QImage(900, 600, QImage.Format_RGB32)
            im.fill(QColor(c))
            im.save(os.path.join(d, n))
        SW.show_library(cls.sh)
        cls.v = v = cls.sh.library_screen
        v.sync_refresh = True
        v.cat.index_folder(d)
        cls.who = v.cat.create_entity("client", "Marta y Hugo", "")["ref"]
        cls.sh.switch("events")

    def deck(self):
        f = self.on()
        SW.show_library(self.sh)
        self.v.go("explore")
        QTest.qWait(150)
        return f, self.v.mc

    def test_icons_with_their_name(self):
        """D-512: cada tarea con su dibujo y su nombre, sin cortarse, con ratón, lápiz y dedo."""
        import shell_buttons as B
        _f, d = self.deck()
        self.assertEqual(set(d.icons), set(d.bt))
        self.assertFalse([n for n in d.icons.values() if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
        self.v.q.setText("retrato")
        d.sync()
        b = d.bt["search"]
        self.assertEqual((b._small(b.value()), b.accessibleName()), ("", "Buscar, retrato"))
        self.v.q.setText("")
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            QTest.qWait(80)
            self.assertFalse([k for k, x in d.bt.items() if x.isVisible() and x.width() < x.sizeHint().width()], mode)
        self.sh.menus.input.set_mode("auto", emit=True)

    def test_tasks_are_the_pages(self):
        f, d = self.deck()
        self.assertTrue(f.floats() and d.bar.isVisible())
        for k in BF.VIEWS:
            d.press(k)
            QTest.qWait(30)
            self.assertEqual(self.v.page, k)
            self.assertEqual([x for x in BF.VIEWS if d.is_on(x)], [k])
            self.assertEqual(d.nav.isVisible(), k == "entities")

    def test_search_and_filters(self):
        f, d = self.deck()
        d.press("pending")
        d.press("filters")
        self.assertEqual((self.v.page, d.at, d.value("filters")), ("explore", "filters", "Ninguno"))
        self.assertTrue(d.pages["filters"].isAncestorOf(self.v.kind) and self.v.publ.isVisible())
        self.v.publ.setChecked(True)
        self.v.related.append(self.who)
        self.v._fill_related()
        self.assertEqual(d.value("filters"), "2")
        d.no_filters()
        self.assertEqual((d.value("filters"), self.v.related, self.v.publ.isChecked()), ("Ninguno", [], False))
        d.press("search")
        self.v.q.setText("dos")
        self.v.refresh_results()
        self.assertEqual((self.v.results.count(), d.value("search")), (1, "dos"))
        self.v.q.clear()
        self.v.refresh_results()
        d.press("entities")                                              # Buscar y Filtros solo valen en Explorar
        self.assertNotIn(d.at, ("search", "filters"))

    def test_the_chosen_file(self):
        f, d = self.deck()
        d.press("filters")
        self.v.results.setCurrentRow(1)
        QTest.qWait(80)
        self.assertEqual(d.at, "file")
        self.assertTrue(self.v.panel.isVisible() and not d.none.isVisible())
        self.assertTrue(d.panel.isAncestorOf(self.v.panel))
        self.assertIn(d.panel.title.text(), ("uno", "dos", "tres"))
        self.v.pick_asset("no-existe")
        self.v.panel.show_asset(None)
        d.sync()
        self.assertTrue(d.none.isVisible() and not self.v.panel.isVisible())

    def test_big_cards_fill_the_row(self):
        f, d = self.deck()
        g = self.v.results
        for mode in ("touch", "pen", "auto"):
            self.sh.menus.input.set_mode(mode, emit=True)
            for _ in range(40):                                          # la barra y el panel cambian de sitio en varios pasos
                QTest.qWait(100)
                room, w = g.viewport().width(), g.gridSize().width()
                if room % w < 60:
                    break
            n = room // w
            self.assertLess(room - n * w, 60, mode)                      # sin el hueco de una ficha a la derecha
            self.assertEqual(g.visualItemRect(g.item(0)).top(), g.visualItemRect(g.item(min(n, g.count()) - 1)).top(), mode)
        self.assertGreater(g.gridSize().width(), 200)
        self.assertIn(d.about(g.item(0).data(0x0100))[0], ("studio", "edits"))      # un PNG se abre en Edits
        new = LU.AssetGrid(self.v)                                       # las que hace Library al abrir una entidad
        self.assertIsInstance(new.itemDelegate(), BF.Cards)
        new.deleteLater()

    def test_more_has_what_the_bar_does_not(self):
        f, d = self.deck()
        m = QMenu()
        d.fill_more(m)
        names = [a.text() for a in m.actions()]
        for n in ("Nueva entidad…", "Enlaces compartidos", "Volver a leer", "Archivo elegido"):
            self.assertIn(n, names)
        self.assertEqual([a.text() for a in d.adds.actions()], ["Una carpeta…", "Archivos sueltos…", "Escanear un objeto…", "Leer la biblioteca de Flow",
                                                                "Volver a leer los espacios", "Buscar duplicados"])

    def test_off_gives_everything_back(self):
        v = self.v
        self.f.set_on(False)
        SW.show_library(self.sh)
        v.go("explore")

        def look():
            g = v.results
            return [(type(w).__name__, w.parentWidget() and w.parentWidget().objectName(), w.isHidden()) for w in
                    (v.q, v.kind, v.sort, v.publ, v.sugg, v.client_sel, v.panel, v.tree, v.eq, v.pend_card, v.left_v.parentWidget(), v.panel.title)] + [
                g.gridSize(), type(g.itemDelegate()).__name__, v.panel.width(), v.layout().contentsMargins(), v.explore_v.contentsMargins(), v.explore_v.count(),
                v.loader.px, v.thumb_cache, v.center.minimumSize(), v.panel.b_open.styleSheet(), v.left_v.parentWidget().styleSheet(),
                sorted(b.text() for b in v.findChildren(QPushButton) if not b.isHidden())]
        QTest.qWait(80)
        before = look()
        f, d = self.deck()
        d.press("filters")
        d.press("entities")
        f.set_on(False)
        SW.show_library(self.sh)
        v.go("explore")
        QTest.qWait(120)
        self.assertIsNone(getattr(v, "mc", None))
        for a, b in zip(before, look()):
            self.assertEqual(a, b)

    def test_split_and_the_window_does_not_grow(self):
        f, d = self.deck()
        self.assertLessEqual(self.v.minimumSizeHint().height(), 620)
        self.sh.tabs.view_buttons["split"].click()
        QTest.qWait(200)
        self.assertTrue(d.bar.isVisible())
        self.sh.tabs.view_buttons["one"].click()
        QTest.qWait(150)
        SW.show_library(self.sh)
        QTest.qWait(60)
        self.assertTrue(d.bar.isVisible())


if __name__ == "__main__":
    unittest.main()
