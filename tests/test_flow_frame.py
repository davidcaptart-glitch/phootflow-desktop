"""FLOW en el marco nuevo (`flow_frame`): el selector, los dos paneles, la página encajada y que al apagar todo vuelve igual."""
import os
import tempfile
import unittest
from unittest import mock

from PIL import Image
from PySide6.QtCore import QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QLabel, QLineEdit, QMenu, QPushButton

import flow_layout as FLL
import flow_model as FM
import flow_store as FS
from tests.shell_frame_case import FrameCase, pump


def path_of(w, top):
    out, p = [], w.parentWidget()
    while p is not None and p is not top:
        out.append(p.objectName() or type(p).__name__)
        p = p.parentWidget()
    return out


class Flow(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dir = tempfile.mkdtemp()
        cls.photos = []
        for n in range(3):
            p = os.path.join(cls.dir, f"foto{n}.jpg")
            Image.new("RGB", (900, 600), (90 + n * 40, 120, 160)).save(p)
            cls.photos.append(p)
        cls.sh.switch("flow")
        cls.v = cls.sh.made("flow")
        cls.v.go_home()

    def setUp(self):
        super().setUp()
        for k in ("open", "pin", "part", "sel", "pin_sel"):
            self.sh.s.remove("marco/flow/" + k)
        self.sh.switch("flow")
        if self._testMethodName != "test_a_home":
            self.document()

    def tearDown(self):
        self.sh.menus.input.set_mode("auto", emit=True)
        pump()

    def document(self):
        v = self.v
        doc = FM.new_document("Boda", FM.MULTIPAGE, w=300, h=300, unit="mm", pages=6)
        v.load_doc(doc, FS.doc_path(v.cfg_dir, doc["id"]))
        recs = v.lib.import_files(self.photos)
        v.set_page(1)
        W, H = FM.page_size(v.doc, v.doc["pages"][1])
        v.place_asset(recs[0], QPointF(W / 2, H / 2))
        self.el = v.doc["pages"][1]["elements"][-1]
        self.choose()
        QTest.qWait(60)

    def choose(self, *ids):
        self.v.canvas.sel = list(ids)
        self.v.canvas.selection_changed.emit()
        pump()

    def deck(self):
        self.on()
        QTest.qWait(150)
        d = self.v.mc
        d.choose("lay")
        d.open("pages")
        return d

    def test_icons_with_their_name(self):
        """D-512: cada tarea con su dibujo y su nombre, sin cortarse, con ratón, lápiz y dedo."""
        import os

        import shell_buttons as B
        d = self.deck()
        self.assertEqual(set(d.icons), set(d.bt))
        names = [*d.icons.values()]
        self.assertFalse([n for n in names if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
        b = d.bt["design"]
        self.assertEqual((b._small(b.value()), b.accessibleName()), ("", "Diseño, Sin marca"))
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            QTest.qWait(60)
            for part, _w, _t in d.parts:
                d.choose(part)
                QTest.qWait(60)
                self.assertFalse([k for k, x in d.bt.items() if x.isVisible() and x.width() < x.sizeHint().width()], (mode, part))
        self.sh.menus.input.set_mode("auto", emit=True)

    def test_a_home(self):
        """El inicio de Flow no lleva mandos encima; al abrir un documento, sí."""
        self.on()
        QTest.qWait(150)
        d = self.v.mc
        self.assertFalse(self.v.marco_flota or d.bar.isVisible() or d.sel.isVisible() or d.chosen.isVisible())
        self.document()
        QTest.qWait(150)
        self.assertTrue(self.v.marco_flota and d.bar.isVisible() and d.sel.isVisible())
        self.v.go_home()
        self.sh.resize(1093, 614)                                       # 1366×768 al 125 %
        QTest.qWait(150)
        h = self.v.home_page                                            # el inicio nuevo (flow_home) se reparte solo
        self.assertEqual(self.sh.width(), 1093)
        self.assertLessEqual(h.minimumSizeHint().width(), h.width())    # cabe sin barra de lado
        narrow = h.templates.cols()
        self.assertGreaterEqual(narrow, 2)
        self.sh.resize(1800, 900)
        QTest.qWait(150)
        self.assertGreater(h.templates.cols(), narrow)
        self.assertFalse(d.bar.isVisible() or d.panel.isVisible())

    def test_everything_goes_back(self):
        v = self.v
        FLL.select_group(v, "design")
        self.choose(self.el["id"])
        v.canvas.fit()
        for mode in ("touch", "mouse", "auto"):                          # pasar por Táctil ya cambia el alto de la paleta, con marco o sin él
            self.sh.menus.input.set_mode(mode, emit=True)
        FLL._run_preflight(v)                                            # que no llegue a mitad de la prueba
        self.choose(self.el["id"])
        for row in v.fl_chk.values():                                    # el nombre del aviso toma su color en el repaso siguiente
            row.name.style().unpolish(row.name)
            row.name.style().polish(row.name)
        QTest.qWait(300)
        kinds = (QPushButton, QLabel, QCheckBox)

        def tree():
            root = v.editor
            return {w: ("" if w is self.v.state_lbl else w.text(), path_of(w, root), w.isVisibleTo(root), w.toolTip()) for k in kinds for w in root.findChildren(k)
                    if w.parentWidget() is not None and w.objectName() != "flTile"}
        before, look = tree(), v.grab().toImage()
        d = self.deck()
        for part, _w, tasks in d.parts:
            d.choose(part)
            for k in tasks:
                if k in ("photos", "text", "design", "check", "tech", "sizes", "gallery", "review", "notes"):
                    d.press(k)
                    pump()
        d.press("refs")
        for mode in ("touch", "pen"):
            self.sh.menus.input.set_mode(mode, emit=True)
            pump()
        self.sh.menus.input.set_mode("mouse", emit=True)
        self.sh.menus.input.set_mode("auto", emit=True)
        self.f.set_on(False)
        QTest.qWait(300)
        FLL.select_group(v, "design")
        QTest.qWait(200)
        after = tree()
        for k, was in before.items():
            self.assertEqual(after.get(k), was)
        self.assertEqual(v.grab().toImage(), look)                      # y se ve igual, al píxel

    def test_nothing_is_lost(self):
        """Cada botón de los grupos de siempre sale en alguna tarea, y lo de la barra de arriba, en su sitio nuevo."""
        v = self.v
        found = {b for key in ("pages", "photos", "text", "design", "production", "share") for b in v.fl_pages_ui[key].findChildren(QPushButton) if b.text()}
        old = {b.text() for b in found if not v.brand_panel.isAncestorOf(b)}      # la marca enseña unos u otros según la que haya
        d = self.deck()
        seen = set()

        def look():
            pump()
            seen.update(b.text() for b in d.panel.findChildren(QPushButton) if b.isVisibleTo(d.panel))
        for part, _w, tasks in d.parts:
            for k in (*tasks, "pages"):
                if k in ("photos", "text", "design", "check", "tech", "sizes", "gallery", "review", "notes", "pages"):
                    d.open(k)
                    look()
        tasks = {"Revisar (preflight)", "Fabricantes…", "Presupuesto…", "Exportar…"}
        d.open("photos")
        v.fl_photos_stack.setCurrentIndex(1)                             # Colecciones
        look()
        v.fl_photos_stack.setCurrentIndex(0)
        self.assertEqual(old - seen - tasks, set())
        m = QMenu()
        d.fill_more(m)
        words = [a.text() for a in m.actions()]
        for w in ("Mover la vista", "Panel de lo elegido", "Referencias", "Convertir la foto en vector…", "Versiones del documento…", "Exportar EPUB…", "Documentos de Flow",
                  "Márgenes y columnas…"):
            self.assertIn(w, words)
        self.assertEqual([b.text() for b in d.view_marks()], ["Doble página", "Cuadrícula", "Imán", "Vista previa"])

    def test_parts_and_tasks(self):
        d, v = self.deck(), self.v
        for part, _w, tasks in d.parts:
            d.choose(part)
            pump()
            self.assertEqual({k for k, b in d.bt.items() if b.isVisible()}, {*tasks, "pages", "more"})
        d.open("tech")                                                  # abrir una tarea lleva el selector con ella
        self.assertEqual(d.part, "print")
        self.assertTrue(d.is_on("tech"))
        FLL.select_group(v, "photos")                                   # lo que pide el propio Flow
        self.assertEqual((d.at, d.part), ("photos", "lay"))
        n = len(v.doc["pages"][v.page]["elements"])
        d.press("frame")
        self.assertEqual(len(v.doc["pages"][v.page]["elements"]), n + 1)
        QTest.qWait(80)
        self.assertTrue(d.fill.isVisible())                             # un marco vacío: se ofrece rellenarlo
        with mock.patch.object(FLL, "fill_album") as fill:
            d.fill_btn.click()
        fill.assert_called_once()
        v.undo()
        with mock.patch.object(v, "profiles_dialog") as maker, mock.patch.object(v, "present") as show:
            d.press("maker")
            d.press("present")
        maker.assert_called_once()
        show.assert_called_once()

    def test_the_chosen_panel(self):
        d, v = self.deck(), self.v
        self.assertTrue(d.chosen.isVisible() and d.size_box.isHidden())      # nada elegido: la página
        self.choose(self.el["id"])
        QTest.qWait(80)
        self.assertFalse(d.size_box.isHidden() or d.align_box.isHidden())
        self.assertLess(d.panel.geometry().right(), d.chosen.x())
        self.assertLessEqual(d.body_r.minimumSizeHint().width(), d.area_r.viewport().width())
        v.p_geo["x"].setValue(20)
        v.p_geo["x"].editingFinished.emit()
        self.assertAlmostEqual(self.el["x"], 20 * v.doc["dpi"] / 25.4, delta=1)
        d.chosen.shut.click()
        self.assertFalse(d.chosen.isVisible())
        FLL.toggle_right(v, True)
        self.assertTrue(d.chosen.isVisible())

    def test_the_chosen_panel_is_only_for_the_layout(self):
        d, v = self.deck(), self.v
        self.choose(self.el["id"])
        QTest.qWait(80)
        self.assertTrue(d.chosen.isVisible())
        for part in ("print", "share"):
            d.choose(part)
            QTest.qWait(60)
            self.assertFalse(d.chosen.isVisible())
        FLL.toggle_right(v, True)                                        # pedirlo a mano lleva a «Maquetar»
        self.assertEqual((d.part, d.chosen.isVisible()), ("lay", True))
        for e in d.chosen.findChildren(QLineEdit, "qt_spinbox_lineedit"):
            self.assertGreater(e.textMargins().left(), 0)

    def test_the_share_panel_is_as_tall_as_what_it_has(self):
        d = self.deck()
        for k in ("gallery", "notes"):
            d.open(k)
            QTest.qWait(80)
            self.assertLess(d.panel.height(), 560, k)

    def test_split_starts_without_the_panel(self):
        d = self.deck()
        self.sh.resize(1366, 768)
        d.open("photos")
        self.addCleanup(self.sh.tabs.view_buttons["one"].click)
        self.sh.tabs.view_buttons["split"].click()
        QTest.qWait(700)
        self.assertFalse(d.panel.isVisible())
        d.press("text")                                                  # se puede abrir
        QTest.qWait(80)
        self.assertEqual(d.at, "text")
        d.close()
        d._put_by = "photos"
        self.sh.tabs.view_buttons["one"].click()
        QTest.qWait(700)
        self.assertEqual(d.at, "photos")                                 # y al volver, como estaba

    def test_the_same_figures_in_both_places(self):
        import production as PR
        v = self.v
        self.choose(self.el["id"])
        QTest.qWait(400)
        said = v.fl_chk["dpi"].val.text()
        issue = next(i for i in v.print_issues() if i["code"] == "dpi")
        self.assertRegex(issue["message"], r"recomendado 300, mínimo 150")
        self.assertIn("mínimo 150" if issue["level"] == PR.ERROR else "recomendado 300", said)

    def test_the_page_is_fitted_between_the_panels(self):
        d, v = self.deck(), self.v
        for size in ((1500, 900), (1366, 768)):
            self.sh.resize(*size)
            for key in ("pages", "photos", ""):
                d.open(key) if key else d.close()
                QTest.qWait(120)
                c = v.canvas
                x0, y0 = c.mapTo(self.f.root, c.rect().topLeft()).toTuple()
                w, h = c.spread_size()
                left, right, top, low = x0 + c.off.x(), x0 + c.off.x() + w * c.scale, y0 + c.off.y(), y0 + c.off.y() + h * c.scale
                self.assertLess(right, d.chosen.x())
                self.assertLess(low, d.bar.y())
                self.assertGreater(top, self.f.left.geometry().bottom())
                if key:
                    self.assertGreater(left, d.panel.geometry().right())
        d.zoom("+")                                                      # si la has ampliado tú, no se mueve
        was = (v.canvas.scale, v.canvas.off.x())
        d.open("pages")
        QTest.qWait(80)
        self.assertEqual((v.canvas.scale, v.canvas.off.x()), was)

    def test_no_room_for_both(self):
        d = self.deck()
        self.sh.resize(1093, 614)                                       # 1366 al 125 %
        QTest.qWait(150)
        self.assertTrue(d.tight and d.panel.isVisible() and not d.chosen.isVisible())
        self.choose(self.el["id"])
        QTest.qWait(80)
        self.assertTrue(d.chosen.isVisible() and not d.panel.isVisible())
        d.press("photos")
        QTest.qWait(80)
        self.assertTrue(d.panel.isVisible() and not d.chosen.isVisible())

    def test_revise(self):
        d, v = self.deck(), self.v
        d.press("check")
        self.assertEqual(d.issues.count(), max(1, len(v.fl_issues)))
        i = next(i for i in range(d.issues.count()) if d._spot(d.issues.item(i))[1] == self.el["id"])
        v.set_page(0)
        d.issues.setCurrentRow(i)
        d.b_go.click()
        self.assertEqual((v.page, v.canvas.sel), (1, [self.el["id"]]))

    def test_pen_and_touch(self):
        d = self.deck()
        for mode in ("touch", "pen"):
            self.sh.menus.input.set_mode(mode, emit=True)
            QTest.qWait(150)
            gs = [g.geometry() for g in (d.bar, d.panel, d.chosen, d.sel) if g.isVisible()]
            for i, a in enumerate(gs):
                self.assertTrue(self.f.root.rect().contains(a), mode)
                self.assertFalse(any(a.intersects(b) for b in gs[i + 1:]), mode)


if __name__ == "__main__":
    unittest.main()
