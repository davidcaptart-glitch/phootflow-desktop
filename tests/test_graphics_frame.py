"""GRAPHICS en el marco nuevo (`graphics_frame`): el selector, el panel, la barra junto a lo elegido y que al apagar todo vuelve igual."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QLabel, QMenu, QPushButton, QToolButton

import graphics_canvas as GC
import graphics_engine as G
import graphics_frame as GF
import graphics_layout as GL
from actions import registry as R
from tests.shell_frame_case import FrameCase, pump


def path_of(w, top):
    out, p = [], w.parentWidget()
    while p is not None and p is not top:
        out.append(p.objectName() or type(p).__name__)
        p = p.parentWidget()
    return out


def _spot(*rest):
    from PySide6.QtCore import QRect
    import graphics_frame as GF
    box, hole = QRect(500, 700, 620, 110), QRect(120, 80, 1500, 880)
    q = GF.near_spot(box, hole, [QRect(*r) for r in rest], 600, 60, 30)
    assert hole.contains(q) and not q.intersects(box), q
    return q, box


class NearBar(unittest.TestCase):
    """La barra de lo elegido no tapa lo que hay alrededor."""

    def test_above_when_free(self):
        q, box = _spot()
        self.assertLess(q.bottom(), box.top())

    def test_it_never_covers_another_text(self):
        from PySide6.QtCore import QRect
        text, line, foot, photo = (500, 560, 180, 130), (500, 840, 620, 2), (500, 860, 460, 30), (700, 180, 420, 500)
        for rest in ((text,), (text, line), (text, line, foot, photo)):
            q, _box = _spot(*rest)
            self.assertFalse(any(q.intersects(QRect(*r)) for r in rest), (rest, q))

    def test_on_a_small_screen_not_over_the_face(self):
        """1366 × 768 con el panel de capas abierto: medidas de verdad."""
        from PySide6.QtCore import QRect
        rest = [QRect(*r) for r in ((354, 602, 408, 25), (354, 593, 408, 2), (354, 404, 132, 88), (354, 352, 129, 51), (354, 123, 125, 47), (489, 120, 273, 367))]
        q = GF.near_spot(QRect(353, 503, 409, 71), QRect(114, 78, 886, 598), rest, 603, 54, 30)
        self.assertFalse(any(q.intersects(z) for z in rest[1:]), q)
        self.assertLessEqual((q & rest[0]).height(), 6)

    def test_with_no_room_a_line_before_a_text(self):
        from PySide6.QtCore import QRect
        text = (120, 80, 1500, 615)
        q, _box = _spot(text, (120, 840, 1500, 2), (120, 900, 1500, 60))
        self.assertFalse(q.intersects(QRect(*text)))


class Graphics(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dir = tempfile.mkdtemp()
        cls.photo = os.path.join(cls.dir, "foto.jpg")
        Image.new("RGB", (900, 600), (90, 120, 160)).save(cls.photo)
        cls.f.set_environment("PF-CRV")
        cls.sh.switch("graphics")
        cls.v = cls.sh.made("graphics")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.dir, True)

    def setUp(self):
        super().setUp()
        for k in ("open", "pin", "part"):
            self.sh.s.remove("marco/graphics/" + k)
        self.sh.switch("graphics")
        self.document()

    def tearDown(self):
        self.sh.menus.input.set_mode("auto", emit=True)
        pump()

    def document(self):
        v = self.v
        d = G.design_from_preset("Instagram vertical 4:5")
        G.ensure_pages(d)
        photo, text = G.image_el(d, self.photo, 1.5), G.text_el(d, "Marta y Hugo")
        photo.update(x=100, y=100, w=880, h=500)
        text.update(x=100, y=800, w=880, h=150)
        d["elements"] += [G.shape_el(d, "rect"), photo, text]
        d["elements"][0].update(x=40, y=1100, w=300, h=150)
        self.shape, self.img, self.text = d["elements"]
        v._start(d)
        v.set_tool("select")
        QTest.qWait(60)

    def pick(self, *els):
        self.v.rebuild(select=[e["id"] for e in els])
        QTest.qWait(80)

    def deck(self):
        self.on()
        QTest.qWait(150)
        d = self.v.mc
        d.choose("design")
        return d

    def near_words(self, d):
        return [w.text() for k in (QPushButton, QToolButton) for w in d.near.findChildren(k) if w.isVisible() and w.text()]

    def test_small_buttons_grow_for_the_finger_and_the_pen(self):
        d, was = self.deck(), self.sh.tablet_btn.styleSheet()
        for mode, need in (("pen", 36), ("touch", 44)):
            self.sh.menus.input.set_mode(mode, emit=True)
            d.open("layers")
            QTest.qWait(300)
            small = {"fijar la barra": self.f.bar.pin, "tablet": self.sh.tablet_btn, "fijar el panel": d.panel.pin, "cerrar": d.panel.shut}
            self.assertEqual([k for k, b in small.items() if min(b.width(), b.height()) < need], [], mode)
        self.f.set_on(False)
        self.assertEqual(self.sh.tablet_btn.styleSheet(), was)        # apagado, el botón de siempre

    def doc(self):
        return G.json.dumps({k: x for k, x in self.v.d.items() if k not in ("modified", "updated", "page")}, sort_keys=True)

    def test_one_undo_for_many(self):
        """Cierre 29/12: animar o dar opacidad a varios a la vez es un paso, y la medida que ya tiene no se vuelve a pedir."""
        d = self.deck()
        self.pick(self.shape, self.text)
        was, n = self.doc(), len(self.v.undo_st)
        d.animate("fade")
        self.assertEqual([e.get("anim") for e in self.v.selected()], ["fade", "fade"])
        self.assertEqual(len(self.v.undo_st), n + 1)
        self.v.undo()
        self.assertEqual(self.doc(), was)
        n = len(self.v.undo_st)
        d.resize("Instagram vertical 4:5")
        self.assertEqual(len(self.v.undo_st), n)
        d.resize("Story / Reel")
        d.resize("Story / Reel")                                          # doble clic
        self.assertEqual(len(self.v.undo_st), n + 1)

    def test_nothing_to_do_is_off_and_says_so(self):
        d = self.deck()
        d.choose("adapt")
        for page, on in (("versions", {"version_new"}), ("series", {"team_series"})):
            d.open(page)
            pump()
            bs = {str(b.property("aid")).rsplit(".", 1)[-1]: b.isEnabled() for b in d.own[page].findChildren(QPushButton) if b.property("aid")}
            self.assertEqual({k for k, x in bs.items() if x}, on, page)
        h = self.v.action_handlers()
        for k in ("versions_export", "version_main", "version_update", "series_versions_undo"):
            with mock.patch.object(self.v, "_nothing") as said:
                h["graphics.file." + k]()
            said.assert_called_once()

    def test_icons_with_their_name(self):
        """D-512: cada tarea con su dibujo y su nombre, sin cortarse, con ratón, lápiz y dedo."""
        import os

        import shell_buttons as B
        d = self.deck()
        self.assertEqual(set(d.icons), set(d.bt))
        self.assertFalse([n for n in d.icons.values() if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
        b = d.bt["brand"]
        self.assertEqual(b._small(b.value()), "")
        self.assertTrue(b.toolTip().startswith("Sin marca\n"))
        self.assertEqual(b.accessibleName(), "Marca, Sin marca")
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            pump()
            for part, _w, _t in d.parts:
                d.choose(part)
                pump()
                self.assertFalse([k for k, x in d.bt.items() if x.isVisible() and x.width() < x.sizeHint().width()], (mode, part))

    def test_home(self):
        """El inicio de Graphics no lleva mandos encima; al abrir un diseño, sí."""
        d, v = self.deck(), self.v
        self.assertTrue(v.marco_flota and d.bar.isVisible() and d.sel.isVisible())
        self.pick(self.text)
        v.open_home()
        QTest.qWait(150)
        self.assertFalse(v.marco_flota or d.bar.isVisible() or d.sel.isVisible() or d.panel.isVisible() or d.near.isVisible())
        v.open_editor()
        QTest.qWait(150)
        self.assertTrue(v.marco_flota and d.bar.isVisible())

    def test_everything_goes_back(self):
        v = self.v
        GL.select(v, "text")
        for mode in ("touch", "mouse", "auto"):
            self.sh.menus.input.set_mode(mode, emit=True)
        self.pick()
        v.canvas.fit()
        QTest.qWait(400)
        kinds = (QPushButton, QToolButton, QLabel, QCheckBox)

        def tree():
            root = v.editor
            return {w: (w.text() if w.isVisibleTo(root) else "", path_of(w, root), w.isVisibleTo(root), w.toolTip()) for k in kinds for w in root.findChildren(k)
                    if "ElementsPanel" not in path_of(w, root)              # lo que contesta internet
                    and not (v.taskbar.isAncestorOf(w) or v.props_area.isAncestorOf(w) or v.brand_panel.isAncestorOf(w) or v.layers.isAncestorOf(w))}
        before, look, accent = tree(), v.grab().toImage(), GC.ACCENT
        wide = v.width()

        def own():                                                       # lo que cambia mientras dura el marco
            return [obj.__dict__.get(n) for obj in (v.gl_left, v.gl_right, v.tools_col, v.right_tabs, v.canvas, v.taskbar, v.refs_fold, v, GL)
                    for n in ("setVisible", "setCurrentIndex", "fit", "set_zoom", "update_for", "set_open", "commit", "load_design", "set_tool", "show_pages")]
        mine = own()
        d = self.deck()
        for part, _w, tasks in d.parts:
            d.choose(part)
            for k in (*tasks, "pages", "layers", "refs"):
                if k != "preview":
                    d.open(k)
                    pump()
        self.pick(self.text)
        for mode in ("touch", "pen", "mouse", "auto"):
            self.sh.menus.input.set_mode(mode, emit=True)
            pump()
        self.f.set_on(False)
        self.pick()
        GL.select(v, "text")
        QTest.qWait(400)
        v.canvas.fit()
        after = tree()
        for k, was in before.items():
            self.assertEqual(after.get(k), was)
        self.assertEqual((GC.ACCENT, v.width()), (accent, wide))
        self.assertEqual(own(), mine)
        self.assertEqual([v.right_tabs.tabText(i) for i in range(2)], ["Propiedades", "Capas"])
        self.assertEqual(v.grab().toImage(), look)                      # y se ve igual, al píxel

    def test_every_order_exists(self):
        """Los botones y el menú llaman a acciones del registro, y están enlazadas."""
        from actions import bind as AB
        ids = [a for items in (*GF.FOOT.values(), GF.FX_PHOTO, GF.FX_TEXT, GF.FX_ANY, GF.SERIES, GF.VERSIONS, GF.TEAM) for _t, a in items if a not in GF.PAGES]
        ids += [GF.P + "pathfinder." + k for k in G.PATHFINDER] + [GF.P + x for x in ("group", "edit_in_vector", "update_vector")]
        ids += [GF.A + "to_garment", "graphics.view.grid", "graphics.window.layer_info"]
        for a in ids:
            self.assertIsNotNone(R.get(a), a)
            self.assertIn(a, AB._HANDLERS)

    def test_nothing_is_lost(self):
        """Todo lo del carril y los paneles de siempre sale en alguna tarea o en «Más»."""
        v = self.v
        d = self.deck()
        seen = set()
        for part, _w, tasks in d.parts:
            for k in (*tasks, "pages", "layers", "refs", "mine", "sizes"):
                if k != "preview":
                    d.open(k)
                    pump()
                    seen.add(v.tabs.currentIndex() if k in GF.TABS else k)
        d.open("photos")
        d.photo_btn["uploads"].click()
        seen.add(v.tabs.currentIndex())
        self.assertEqual({i for i in seen if isinstance(i, int)}, set(v.gl_index.values()))
        m = QMenu()
        d.fill_more(m)
        words = [a.text() for a in m.actions()]
        for w in ("Mover la vista", "Lupa", "Referencias", "Información de la capa", "Equipo", "Llevar a una prenda…", "Retícula y guías…", "Atajos de teclado", "Inicio de Graphics"):
            self.assertIn(w, words)
        self.assertEqual([b.text() for b in d.view_marks()], ["Imán"])

    def test_parts_and_tasks(self):
        d, v = self.deck(), self.v
        for part, _w, tasks in d.parts:
            d.choose(part)
            QTest.qWait(150)                                            # con el equipo cargado, los grupos de abajo tardan en colocarse
            self.assertEqual({k for k, b in d.bt.items() if b.isVisible()}, {"select", *tasks, "pages", "layers", "more"})
        d.open("versions")                                              # abrir una tarea lleva el selector con ella
        self.assertEqual((d.part, d.is_on("versions")), ("adapt", True))
        d.press("draw")
        self.assertEqual(v.canvas.tool, "pen")
        v.set_tool("rect")
        QTest.qWait(80)
        self.assertEqual(d.value("draw"), "Rectángulo")
        d.press("select")
        self.assertEqual(v.canvas.tool, "select")
        d.press("draw")                                                 # recuerda la última
        self.assertEqual(v.canvas.tool, "rect")
        with mock.patch.object(v, "preview_animation") as show:
            d.press("preview")
        show.assert_called_once()

    def test_what_graphics_opens_by_itself(self):
        d, v = self.deck(), self.v
        for key, at in (("styles", "styles"), ("tools", "draw"), ("uploads", "photos"), ("photos", "photos")):
            GL.select(v, key)
            self.assertEqual(d.at, at)
        self.assertTrue(d.photo_btn["photos"].isChecked())
        GL.toggle_right(v, True)
        self.assertEqual(d.at, "layers")
        self.assertTrue(v.layers.isVisible() and v.props_area.isVisible())
        GL.show_pages(v, True)
        self.assertEqual(d.at, "pages")
        self.assertTrue(v.page_strip.isVisible())

    def test_values(self):
        d, v = self.deck(), self.v
        self.assertEqual([d.value(k) for k in ("size", "bg", "layers", "pages", "photos", "versions", "anim", "brand")],
                         ["1080 × 1350", v.d["bg"].upper(), "3", "1 de 1", "1", "1", "3 s", "Sin marca"])
        v.page_op("add")
        self.assertEqual(d.value("pages"), "2 de 2")
        self.assertEqual(d.value("photos"), "1")                         # las de todas las páginas

    def test_near_the_selection(self):
        d, v = self.deck(), self.v
        self.pick()
        self.assertFalse(d.near.isVisible())
        self.pick(self.text)
        self.assertTrue(d.near.isVisible())
        words = self.near_words(d)
        self.assertTrue({"N", "K", "S", "Animar", "···"} <= set(words))
        self.assertNotIn("Transparencia", words)
        d.b_wide.click()
        self.assertIn("Transparencia", self.near_words(d))
        self.pick(self.img)
        self.assertTrue({"Recortar", "Editar foto", "Cambiar", "Quitar fondo"} <= set(self.near_words(d)))
        with mock.patch.object(v, "change_photo") as change:
            next(b for b in d.near.findChildren(QPushButton) if b.text() == "Cambiar").click()
        change.assert_called_once_with(self.img)
        self.pick(self.text, self.img)
        self.assertIn("Agrupar", self.near_words(d))
        for key in ("", "layers"):                                      # nunca detrás del panel ni de las barras
            d.open(key) if key else d.close()
            for el in (self.text, self.img, self.shape):
                self.pick(el)
                g = d.near.geometry()
                self.assertTrue(self.f.root.rect().contains(g))
                self.assertFalse(any(w.isVisible() and g.intersects(w.geometry()) for w in (d.panel, d.bar, d.sel)))

    def test_the_short_bar_sticks_to_what_is_chosen(self):
        """Centrada con lo elegido y pegada a ello; mejor encima, y sin tapar a otro si hay otro sitio."""
        d, c = self.deck(), self.v.canvas
        d.close()
        for el in (self.text, self.img, self.shape):
            self.pick(el)
            it = next(i for i in c.sc.items() if getattr(i, "el", None) is el)
            q = c.mapFromScene(it.mapRectToScene(QRectF(0, 0, el["w"], el["h"]))).boundingRect()
            q.moveTopLeft(c.viewport().mapTo(d.host, q.topLeft()))
            g = d.near.geometry()
            if d.hole.left() + 8 < g.left() and g.right() < d.hole.right() - 8:
                self.assertLess(abs(g.center().x() - q.center().x()), 4)
            gap = max(q.top() - g.bottom(), g.top() - q.bottom())
            self.assertTrue(gap < 34, gap)

    def test_styles_and_sizes_read_well(self):
        d, v = self.deck(), self.v
        d.press("styles")
        QTest.qWait(400)
        s = v.styles.list
        self.assertTrue(s.isWrapping() and s.count() > 2)
        self.assertGreaterEqual(s.height(), -(-s.count() // 2) * s.gridSize().height())
        d.press("size")
        QTest.qWait(100)
        it = d.sizes.item(d.size_now)
        self.assertEqual(it.data(Qt.UserRole + 1)[:2], (v.d["w"], v.d["h"]))
        self.assertIn("×", it.data(Qt.AccessibleTextRole))
        self.assertLess(d.sizes.sizeHintForRow(0), d.sizes.sizeHintForRow(1))
        for k in ("brand", "pages", "refs"):                             # sin un hueco vacío debajo
            d.press(k)
            QTest.qWait(60)
            self.assertLess(d.need_h(d.panel.width()), 900, k)

    def test_the_advanced_view_is_in_more(self):
        m = QMenu()
        self.deck().fill_more(m)
        a = next(x for x in m.actions() if x.text() == "Vista avanzada")
        self.assertEqual(a.isChecked(), self.v.adv_act.isChecked())

    def test_the_pages_of_the_panel(self):
        d, v = self.deck(), self.v
        d.open("bg")
        d.set_bg("#102030")
        self.assertEqual((v.d["bg"], d.value("bg")), ("#102030", "#102030"))
        v.undo()
        self.assertNotEqual(v.d["bg"], "#102030")
        self.pick(next(e for e in v.d["elements"] if e["type"] == "text"))
        d.open("fx")
        self.assertTrue(d.fx_box["textfx"].isEnabled())
        self.assertFalse(d.fx_box["image"].isEnabled())
        d.fx_btn["shadow"].click()
        self.assertEqual(v.selected()[0]["tfx"]["type"], "shadow")
        d.open("anim")
        d.anim_btn["rise"].click()
        self.assertEqual(v.selected()[0]["anim"], "rise")
        d.dur.setValue(9)
        self.assertEqual(G.page_duration(GL._page(v)), 4.5)
        self.assertEqual(d.value("anim"), "4,5 s")
        d.open("pages")
        QTest.qWait(80)
        d.notes.setPlainText("Falta la hora")
        d._save_note()
        self.assertEqual(GL._page(v)["notes"], "Falta la hora")
        d.page_btn["add"].click()
        QTest.qWait(80)
        self.assertEqual(d.notes.toPlainText(), "")                     # la nota es de cada página
        d.open("size")
        with mock.patch.object(v, "resize_design") as one, mock.patch.object(v, "copy_resized") as copy:
            d.resize("Story / Reel")
            d.size_btn[1].click()
            d.resize("Story / Reel")
        one.assert_called_once_with("Story / Reel")
        copy.assert_called_once_with("Story / Reel")

    def test_the_page_is_fitted_in_the_hole(self):
        d, v = self.deck(), self.v
        for size in ((1500, 900), (1366, 768)):
            self.sh.resize(*size)
            for key in ("layers", "text", ""):
                d.open(key) if key else d.close()
                QTest.qWait(150)
                c = v.canvas
                box = c.mapFromScene(c.page()).boundingRect()
                at = c.viewport().mapTo(self.f.root, box.topLeft())
                self.assertLess(at.y() + box.height(), d.bar.y() + 2)
                self.assertGreater(at.y(), self.f.left.geometry().bottom())
                self.assertGreater(at.x(), self.f.bar.geometry().right())
                if key:
                    self.assertLess(at.x() + box.width(), d.panel.x())
        d.zoom("+")                                                      # si la has ampliado tú, no se mueve
        was = d._where()
        d.open("text")
        QTest.qWait(100)
        self.assertEqual(d._where(), was)

    def test_click_on_the_page(self):
        """Se elige y se arrastra igual que siempre, también debajo de donde había paneles."""
        d, v = self.deck(), self.v
        self.pick()
        c = v.canvas
        p = c.mapFromScene(QPointF(540, 300))
        QTest.mouseClick(c.viewport(), Qt.LeftButton, pos=p)
        QTest.qWait(80)
        self.assertEqual([e["id"] for e in v.selected()], [self.img["id"]])
        self.assertTrue(d.near.isVisible())

    def test_pen_and_touch(self):
        d = self.deck()
        d.open("text")
        for mode in ("touch", "pen"):
            self.sh.menus.input.set_mode(mode, emit=True)
            QTest.qWait(150)
            gs = [g.geometry() for g in (d.bar, d.panel, d.sel) if g.isVisible()]
            for i, a in enumerate(gs):
                self.assertTrue(self.f.root.rect().contains(a), mode)
                self.assertFalse(any(a.intersects(b) for b in gs[i + 1:]), mode)


if __name__ == "__main__":
    unittest.main()
