"""FASHION en el marco nuevo (`fashion_frame`): las tareas enseñan las piezas de siempre, la prenda va al hueco libre y al apagar todo vuelve."""
import unittest

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QMenu

import fashion_frame as MF
import fashion_layout as FL
from tests.shell_frame_case import FrameCase


class Fashion(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sh.switch("fashion")
        cls.v = v = cls.sh.fashion
        while v.doc is None:                                              # el proyecto de siempre se abre al momento
            QTest.qWait(20)
        if v.cur() is None:
            v.add_from_catalog("tee-classic")
        cls.sh.switch("events")

    def deck(self):
        f = self.on()
        self.sh.switch("fashion")
        QTest.qWait(150)
        f.tuck(False)
        return f, self.v.mc

    def test_icons_with_their_name(self):
        """D-512: cada tarea con su dibujo y su nombre, sin cortarse, con ratón, lápiz y dedo."""
        import os

        import shell_buttons as B
        d = self.deck()[1]
        self.assertEqual(set(d.icons), set(d.bt))
        names = [*d.icons.values(), *(b.icon_name for b in d.tb.values())]
        self.assertFalse([n for n in names if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
        b = d.bt["model"]
        self.assertEqual((b._small(b.value()), b.accessibleName()), ("", "Modelo, " + d.value("model")))
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            QTest.qWait(60)
            for part, _w, _t in d.parts:
                d.choose(part)
                QTest.qWait(60)
                self.assertFalse([k for k, x in d.bt.items() if x.isVisible() and x.width() < x.sizeHint().width()], (mode, part))
        self.sh.menus.input.set_mode("auto", emit=True)

    def test_every_action_has_its_place(self):
        """Ninguna función desaparece: cada acción de Fashion está en una tarea, en una fila, en un panel, en «Más», en «Vista» o en la P."""
        from actions import registry as R
        f, d = self.deck()
        src = open(MF.__file__, encoding="utf-8").read()
        d.open("layers")
        for b in (*(self.v.llist.parentWidget().findChildren(QAbstractButton)), self.v.b_back, self.v.b_twin, self.v.b_trim, self.v.b_update):
            self.assertTrue(d.pages["layers"].isAncestorOf(b))              # lo de cada capa, con sus botones de siempre
        there = {"fashion." + x for x in (
            "edit.undo", "edit.redo",                                      # abajo a la izquierda, como en todos
            "file.new", "file.duplicate",                                  # la P › Archivo
            "garment.remove", "garment.rename", "art.image",               # los botones de siempre, en Modelo e Imagen
            "art.shape", "art.pattern", "art.trim", "window.collections")}  # la fila de Formas y Colecciones
        for a in R.actions("fashion"):
            if a.id.startswith(("fashion.view.", "fashion.layer.")) or a.id in there:
                continue
            self.assertIn('"' + a.id[len("fashion."):] + '"', src, a.id)

    def test_tasks_and_panels(self):
        f, d = self.deck()
        self.assertTrue(f.floats() and d.bar.isVisible())
        where = {"model": (self.v.glist, self.v.mat, self.v.size), "fabric": (self.v.mat,), "color": (), "size": (), "drape": (),
                 "image": (self.v.fa_page["print"],), "layers": (self.v.llist, *self.v.fa_tech.values()), "tech": tuple(self.v.fa_tech.values()),
                 "measures": (self.v.ptree, self.v.seams, self.v.hlist, self.v.size), "view": (self.v.light, self.v.fov, self.v.light_ang)}
        for k, ws in where.items():
            d.open(k)
            QTest.qWait(20)
            self.assertEqual((d.at, d.pages[k].isVisible()), (k, True))
            self.assertEqual(sum(w.isVisible() for w in d.pages.values()), 1)
            for w in ws:
                self.assertTrue(d.pages[k].isAncestorOf(w), (k, w.objectName()))
        d.open("model")
        self.v._set_scope(None)
        self.assertEqual(d.value("size"), self.v.cur()["size"])
        d.press("model")
        self.assertFalse(d.panel.isVisible())
        d.press("model")
        self.assertTrue(d.panel.isVisible())

    def test_text_and_layers_share_the_controls(self):
        import fashion_design as DZ
        f, d = self.deck()
        v = self.v
        g = v.cur()
        new = DZ.add_jersey(g, v.pieces_of(g), name="Olmo", number="7")
        v.sel_layer = new[0]["id"]
        v.commit("Dorsal", what="art")
        QTest.qWait(60)
        self.assertEqual((d.value("jersey"), d.value("layers")), ("7", str(len(DZ.layers(g)))))
        d.choose("print")
        d.press("text")
        self.assertTrue(d.pages["text"].isAncestorOf(v.text_box) and v.text_box.isVisible())
        d.press("layers")
        self.assertTrue(d.pages["layers"].isAncestorOf(v.text_box) and v.style_box.isVisible())
        v.undo()

    def test_shapes_row(self):
        f, d = self.deck()
        d.choose("print")
        self.assertFalse(d.row.isVisible())
        d.press("shapes")
        QTest.qWait(30)
        self.assertTrue(d.row.isVisible() and d.is_on("shapes"))
        self.assertLess(d.row.geometry().bottom(), d.bar.y())
        d.choose("garment")
        QTest.qWait(30)
        self.assertFalse(d.row.isVisible())

    def test_every_shape_button_adds_something(self):
        """«Forma», «Textura» y «Ribete» abren su menú y lo elegido llega a la prenda (`Deck._shape` ya era otra cosa y no respondían)."""
        f, d = self.deck()
        v = self.v
        d.choose("print")
        d.press("shapes")
        menus, was = [], d._pop
        d._pop = lambda m, *_a: menus.append(m)
        try:
            for key in ("shape", "stripes", "pattern", "trim"):
                n, k = len(MF.DZ.layers(v.cur())), len(menus)
                d.tb[key].click()
                if key != "stripes":
                    self.assertEqual(len(menus), k + 1, key)
                    menus[-1].actions()[0].trigger()
                self.assertEqual(len(MF.DZ.layers(v.cur())), n + 1, key)
                v.undo()
        finally:
            d._pop = was

    def test_empty_project_invites_to_start(self):
        """Sin prendas, las del catálogo a la vista: un clic pone la primera y vuelve la prenda; al quitarla, otra vez el principio."""
        import fashion_doc as FD
        f, d = self.deck()
        v, old = self.v, self.v.doc
        try:
            v.set_doc(FD.new_project("Vacío"), new=True)
            QTest.qWait(120)
            s = d.start
            self.assertTrue(d.showing_start() and s.isVisible())
            self.assertFalse(d.showing_collections())
            self.assertEqual([b.accessibleName() for b in s.cards], [v.catalog.item(i).text() for i in range(v.catalog.count())])
            self.assertTrue(s.b_open.isVisible())
            d.press("collections")
            QTest.qWait(60)
            self.assertTrue(d.showing_collections())
            d.press("collections")
            QTest.qWait(60)
            self.assertTrue(d.showing_start())
            s.cards[1].click()
            QTest.qWait(120)
            self.assertEqual(v.cur()["garment"], s.cards[1].property("gid"))
            self.assertFalse(d.showing_start())
            v.undo()
            QTest.qWait(120)
            self.assertTrue(d.showing_start())
            f.set_on(False)                                              # sin el marco nuevo, lo de siempre
            self.assertIs(v.fa_work.currentWidget(), v.fa_garment_col)
        finally:
            v.set_doc(old, new=True)

    def test_turning_the_light(self):
        """El regulador «Girar la luz» daba un error en cada paso y no movía nada."""
        self.deck()
        v = self.v
        was = v.light_ang.value()
        v.light_ang.setValue(was + 25)
        self.assertEqual(v.cur()["view"]["light_angle"], float(was + 25))
        v.light_ang.setValue(was)

    def test_the_garment_goes_to_the_free_hole(self):
        f, d = self.deck()
        v = self.v
        v.set_view_mode("3d")
        d.open("view")
        QTest.qWait(80)
        a, t, b, c = d.pad3
        self.assertGreater(b, .15)
        hole = MF.Hole(v.viewer.cam, d)
        p, look = hole.matrices(v.viewer.width() / v.viewer.height())
        x = p @ look @ np.append(v.viewer.cam.target, 1.0)
        self.assertAlmostEqual(x[0] / x[3], a - b, places=4)               # lo que mira la cámara, en el centro del hueco
        self.assertAlmostEqual(x[1] / x[3], c - t, places=4)
        o, ray = v.viewer.cam.ray((a + 1 - b) / 2 * 1000, (t + 1 - c) / 2 * 800, 1000, 800)
        to = v.viewer.cam.target - o
        self.assertGreater(float(np.dot(ray, to / np.linalg.norm(to))), .9999)   # y ahí es donde se toca
        v.set_view_mode("split")

    def test_collections_and_back(self):
        f, d = self.deck()
        d.choose("make")
        d.press("collections")
        QTest.qWait(50)
        self.assertTrue(FL.collections_shown(self.v) and d.is_on("collections"))
        self.assertFalse(d.panel.isVisible())
        d.press("measures")
        QTest.qWait(50)
        self.assertFalse(FL.collections_shown(self.v))
        self.assertEqual(d.at, "measures")

    def test_tab_once(self):
        f, d = self.deck()
        d.open("model")
        self.v.canvas.setFocus()
        for tucked in (True, False):                                      # una pulsación = un cambio, aunque Fashion tuviera la suya
            QTest.keyClick(self.v.canvas, Qt.Key_Tab)
            QTest.qWait(30)
            self.assertEqual((f.tucked, d.bar.isVisible()), (tucked, not tucked))

    def test_more_has_what_the_bar_does_not(self):
        f, d = self.deck()
        d.hidden = ["mobile"]
        m = QMenu()
        d.fill_more(m)
        said = " ".join(a.text() for a in m.actions())
        d.sync()
        for x in ("Móvil", "Referencias", "variante", "GLB", "Vídeo", "versión", "Versiones", "Proyectos"):
            self.assertIn(x, said)

    def test_off_gives_everything_back(self):
        v = self.v
        self.sh.frame_c.set_on(False)
        self.sh.switch("fashion")
        QTest.qWait(80)

        def photo():
            ws = (v.fa_ctx, v.fa_left, v.fa_tools_box, v.fa_nav, v.glist, v.catalog, v.mat, v.size, v.llist, v.text_box, v.style_box, v.fa_clear, v.light,
                  v.fov, v.refs, v.canvas, v.viewer, v.fa_piece_lbl, *v.fa_page.values(), *v.fa_tech.values(), *v.fa_dots)
            return [(w.objectName(), w.parentWidget(), w.isHidden(), w.minimumSize(), w.maximumSize()) for w in ws] + \
                [v.fa_pages.indexOf(w) for w in v.fa_page.values()] + [v.fa_pat.layout().contentsMargins(), v.fa_group]
        names = ("matrices", "ray"), ("grab_image",), ("draw",)
        before = photo()
        self.deck()
        for k in MF.PAGES:
            v.mc.open(k)
        self.sh.frame_c.set_on(False)
        QTest.qWait(80)
        for a, b in zip(before, photo()):
            self.assertEqual(a, b)
        for o, ns in zip((v.viewer.cam, v.viewer, v.viewer.r), names):
            for n in ns:
                self.assertNotIn(n, vars(o))
        self.assertEqual(FL.select_group.__module__, "fashion_layout")

    def test_the_window_does_not_grow(self):
        f, d = self.deck()
        for w, h in ((1366, 768), (1920, 1080)):
            self.sh.resize(w, h)
            QTest.qWait(80)
            for k in MF.PAGES:
                d.open(k)
                QTest.qWait(10)
                self.assertLessEqual(self.sh.minimumSizeHint().width(), 1366, k)
                self.assertLessEqual(self.sh.minimumSizeHint().height(), 768, k)


if __name__ == "__main__":
    unittest.main()
