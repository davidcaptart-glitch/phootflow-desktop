"""VECTOR en el marco nuevo (`vector_frame`): Dibujo · Técnico, las herramientas de cada tarea, los paneles y que al apagar todo vuelva."""
import unittest
from unittest import mock

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QMenu, QTreeWidget

import vector_canvas as VC
import vector_dibujo as VD
import vector_frame as VF
import vector_layout as VL
import vector_model as VM
import vector_technical as VTE
from tests.shell_frame_case import FrameCase, pump


class Rows(unittest.TestCase):
    def test_every_tool_and_action_has_its_place(self):
        tools = {it[1] for row in VF.ROWS.values() for it in row if it[0] == "tool"}
        self.assertEqual(tools | set(VD.ALWAYS), {k for k in VC.TOOLS})
        from actions import registry as R
        R.load_builtin()
        ids = [a for row in VF.ROWS.values() for it in row for a in ([it[1]] if it[0] == "do" else it[3] if it[0] == "menu" else ()) if a and a[0] != "="]
        self.assertEqual([a for a in ids if R.get("vector." + a) is None], [])
        said = {"vector." + a for a in ids} | {"vector.tech.construction", "vector.tech.new_layer", "vector.tech.make", "vector.tech.make_normal",
                                              "vector.tech.contours", "vector.tech.to_forms", "vector.file.open_dxf", "vector.file.save_dxf"}
        self.assertEqual([a for a in VD.action_ids() if a not in said], [])


class Vector(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sh.switch("vector")
        cls.v = cls.sh.made("vector")
        cls.sh.switch("events")

    def deck(self):
        f = self.on()
        f.set_environment("PF-CRV")
        self.assertTrue(self.sh.switch("vector"))
        QTest.qWait(150)
        d = self.v.mc
        self.v.new_document(ask=False) if "ask" in self.v.new_document.__code__.co_varnames else self.v.new_document()
        QTest.qWait(100)
        d.press("select")
        d.open("layers")
        return d

    def click(self, *pts):
        c = self.v.canvas
        a = self.v.doc["artboards"][0]
        for x, y in pts:
            q = QPoint(*[int(z) for z in c.to_screen(a["x"] + x * a["w"], a["y"] + y * a["h"])])
            QTest.mouseMove(c, q)
            QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, q)
            QTest.qWait(30)

    def test_tasks_rows_and_keys(self):
        d, v = self.deck(), self.v
        self.assertFalse(any(w.isVisible() for w in (v.vx_palette, v.vx_layers_btn, v.vx_pill, v.vx_vcard, v.vx_prec)))
        self.assertTrue(d.is_on("select") and d.bar.isVisible() and not d.row.isVisible())
        z = v.canvas.zoom
        d.press("shapes")
        QTest.qWait(80)
        self.assertEqual((v.canvas.tool, d.row.isVisible(), d.value("shapes")), ("rect", True, "Rectángulo"))
        self.assertAlmostEqual(v.canvas.zoom, z, 4)                       # abrir una tarea no mueve el dibujo
        self.assertFalse(d.row.geometry().intersects(d.bar.geometry()))
        v.canvas.set_tool("pen")                                          # una tecla: la barra va con ella
        QTest.qWait(80)
        self.assertEqual((d.task, d.tb["pen"].isVisible(), d.tb["rect"].isVisible()), ("draw", True, False))
        d.press("shapes")
        self.assertEqual(v.canvas.tool, "rect")
        d.press("shapes")
        self.assertEqual((d.task, v.canvas.tool), ("", "select"))
        d.press("combine")
        with mock.patch("actions.bind.run") as run:
            d.tb["bool.unite"].click()
        run.assert_called_once_with("vector.bool.unite")
        self.assertEqual(d.value("combine"), "Unir")

    def test_icons_with_their_name(self):
        """D-512: cada tarea y cada herramienta de la fila, con su dibujo y su nombre, sin cortarse, con ratón, lápiz y dedo."""
        import os

        import shell_buttons as B
        d, v = self.deck(), self.v
        self.assertEqual((set(d.icons), set(VF.TOOL_ICON)), (set(d.bt), set(d.tb)))
        names = {*d.icons.values(), *VF.TOOL_ICON.values()}
        self.assertFalse([n for n in names if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
        d.press("shapes")
        v.canvas.set_tool("ellipse")
        pump()
        b = d.bt["shapes"]
        self.assertEqual((b.icon_name, b._small(b.value()), b.accessibleName()), ("elipse", "", "Formas, Elipse"))
        self.assertTrue(b.toolTip().startswith("Elipse\n"))
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            pump()
            for task in ("draw", "shapes", "nodes", "text", "color", "combine"):
                if d.task != task:
                    d.press(task)
                QTest.qWait(60)
                shown = [x for x in (*d.bt.values(), *d.tb.values(), d.rest) if x.isVisible()]
                self.assertFalse([x._word for x in shown if x.width() < x.sizeHint().width()], (mode, task))
        self.sh.menus.input.set_mode("auto", emit=True)
        d.press("select")

    def test_panels(self):
        d, v = self.deck(), self.v
        self.assertTrue(d.panel.isAncestorOf(v.tree) and v.tree.isVisible() and d.panel.isAncestorOf(v.vx_card))
        d.press("color")
        QTest.qWait(80)
        self.assertEqual((d.at, v.color_panel.isVisible(), v.canvas.tool), ("color", True, "eyedropper"))
        VL.toggle_dock(v, "history")                                      # Ventana › Historial
        self.assertEqual((d.at, v.host.docks["history"].isVisible(), v.history_panel.isVisible()), ("history", True, True))
        v.set_persona("export")
        self.assertEqual((d.at, v.export_panel.isVisible()), ("export", True))
        v.set_persona("vector")
        for k in VF.PAGES:
            d.open(k)
            QTest.qWait(40)
            page = d.pages[k]
            if hasattr(page, "viewport"):
                self.assertLessEqual(page.widget().minimumSizeHint().width(), page.viewport().width(), k)     # nada se corta por la derecha
        d.open("layers")
        v.canvas.set_tool("polygon")
        QTest.qWait(80)
        self.assertTrue(d.opt["shape"].isVisible() and v.f_sides.isVisible() and not d.opt["paint"].isVisible())
        d.aid["grid"].click()
        self.assertTrue(v.canvas.view_opt("grid"))
        d.aid["grid"].click()

    def test_batch_export_follows_the_drawing(self):
        """Otro dibujo llega con sus mesas marcadas; lo que se desmarca, sigue así; sin nada marcado, el botón lo dice."""
        d, v = self.deck(), self.v
        d.open("export")
        p = v.export_panel
        for size in ((300, 200), (640, 480)):
            v.set_document(VM.new_document(*size, "Otro"), v._unique_path("Otro"))
            QTest.qWait(60)
            self.assertEqual((p.count(), p.b_go.isEnabled()), (1, True), size)
        p.boards.item(0).setCheckState(Qt.Unchecked)
        self.assertEqual((p.b_go.isEnabled(), p.b_go.text()), (False, "Marca una mesa y un formato"))
        v.canvas.do("Mesa", lambda tx: tx.append(v.doc["artboards"], VM.artboard(800, 0, 100, 100, "Mesa 2")))
        QTest.qWait(60)
        self.assertEqual([p.boards.item(k).checkState() for k in range(2)], [Qt.Unchecked, Qt.Checked])

    def test_marked_icons_read_and_empty_symbols_speak(self):
        d, v = self.deck(), self.v
        d.open("symbols")
        self.assertTrue(v.symbols_panel.empty.isVisible() and not v.symbols_panel.list.isVisible())
        from PySide6.QtGui import QIcon
        import shell_buttons as SB
        b = next(x for x in d.panel.findChildren(QAbstractButton) if x.isCheckable() and not x.icon().isNull())
        im = b.icon().pixmap(b.iconSize(), QIcon.Normal, QIcon.On).toImage()
        seen = [im.pixelColor(x, y).lightness() for x in range(im.width()) for y in range(im.height()) if im.pixelColor(x, y).alpha() > 100]
        self.assertTrue(seen and max(seen) < 40, (seen, SB.INK))

    def test_technical_makes_its_layer_in_one_step(self):
        d, v = self.deck(), self.v
        h, n = v.history, len(VM.layers(v.doc))
        base = len(h.undo_stack)
        d.choose("tech")
        self.assertEqual(len(VM.layers(v.doc)), n)
        d.press("tdraw")
        self.assertTrue(d.tech())
        d.press("select")                                                 # sin dibujar: como si nada
        self.assertEqual((len(VM.layers(v.doc)), len(h.undo_stack), len(h.redo_stack)), (n, base, 0))
        d.press("tdraw")
        v.canvas.set_tool("tec_circle")
        QTest.qWait(80)
        self.click((.4, .4), (.5, .4))
        QTest.qWait(80)
        self.assertEqual((len(VM.layers(v.doc)), len(h.undo_stack), d.value("contours")), (n + 1, base + 1, "cerrado"))
        v.undo()
        self.assertEqual(len(VM.layers(v.doc)), n)                        # la capa y el círculo, de una vez
        v.redo()
        self.assertEqual(len(VM.layers(v.doc)), n + 1)
        tech = next(x for x in VM.layers(v.doc) if VTE.is_technical(x))
        plain = next(x for x in VM.layers(v.doc) if not VTE.is_technical(x))
        for lay, part in ((plain, "draw"), (tech, "tech")):               # el selector va con la capa elegida
            v.canvas.active_layer = lay["id"]
            v.canvas.selectionChanged.emit()
            self.assertEqual(d.part, part)
        d.choose("draw")
        self.assertFalse(d.tech())
        d.choose("tech")
        self.assertTrue(d.tech())
        d.press("constr")
        self.assertEqual(d.value("constr"), "sí")
        d.press("constr")

    def test_modes_split_and_more(self):
        d, sh = self.deck(), self.sh
        d.press("shapes")
        for mode in ("touch", "pen", "mouse"):
            sh.menus.input.set_mode(mode, emit=True)
            for _ in range(20):
                QTest.qWait(100)
                gs = [g.geometry() for g in (d.bar, d.row, d.panel)]
                if not any(gs[i].intersects(gs[j]) for i, j in ((0, 1), (0, 2), (1, 2))):
                    break
            else:
                self.fail(mode)
        sh.menus.input.set_mode("auto", emit=True)
        sh.tabs.view_buttons["split"].click()
        QTest.qWait(300)
        self.assertIs(d.host, self.v)
        if d.left_out:
            m = QMenu()
            d._fill_rest(m)
            self.assertEqual(len(m.actions()), len(d.left_out))
        sh.tabs.view_buttons["one"].click()
        QTest.qWait(200)
        m = QMenu()
        d.fill_more(m)
        for text in ("Objeto", "Alinear y repartir", "Reglas, guías y cuadrícula", "Convertir una imagen en vector…", "Capa técnica", "Paneles"):
            self.assertIn(text, [a.text() for a in m.actions()])

    def test_everything_goes_back(self):
        self.deck()
        self.f.set_on(False)
        pump(10)
        v = self.v

        def state():
            card = v.vx_layers
            return ([w.isVisible() for w in (v.vx_palette, v.vx_layers_btn, v.vx_prec, v.vx_layers)], card.isAncestorOf(v.tree), v.vx_card.parentWidget() is v.canvas,
                    v.vx_card.maximumWidth(), {k: x.widget().isAncestorOf(v.color_panel) or x.widget() is v.color_panel for k, x in v.host.docks.items()},
                    [v.ctx.groups[k].isAncestorOf(w) for k, w in (("shape", v.f_sides), ("paint", v.r_size), ("text", v.t_size), ("artboard", v.ab_x))],
                    v.canvas.pad, VC.ACTIVE, VL.GREEN, v.layout().contentsMargins().left(), v.t_size.maximumWidth(), len(v.findChildren(QTreeWidget)))
        was = state()
        self.assertTrue(was[1] and was[2] and all(was[5]))
        d = self.deck()
        for k in ("color", "contours", "layers"):
            d.open(k)
        self.f.set_on(False)
        pump(10)
        self.assertIsNone(v.mc)
        self.assertEqual(state(), was)
        v.canvas.set_tool("pen")
        self.assertTrue(v.vx_tool_btn["pen"].isVisible())
        VL.toggle_dock(v, "history")
        self.assertTrue(v.host.docks["history"].isVisible() and v.history_panel.isVisible())
        VL.toggle_dock(v, "history")

    def test_lent_to_a_workspace(self):
        self.deck()
        self.assertTrue(self.sh.switch("ws:tattoo"))
        QTest.qWait(150)
        self.assertTrue(self.sh.switch("vector"))
        QTest.qWait(150)
        self.assertTrue(self.v.mc.bar.isVisible())


if __name__ == "__main__":
    unittest.main()
