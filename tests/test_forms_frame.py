"""FORMS en el marco nuevo (`forms_frame`): el selector por tipo, las tareas de cada uno, las vistas, el croquis y que al apagar todo vuelva."""
import os
import time
import unittest

import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPainter, QPixmap, QRegion
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget

import forms_assembly_panels as FAP
import forms_frame as OF
import forms_panels as FPN
import forms_weld_view as FWV
import shell_frame_tasks as FT
from forms import doc as D
from forms import store as ST
from tests import forms_parts as P
from tests.shell_frame_case import FrameCase


class Sitio(unittest.TestCase):
    def test_drawing_is_only_inside_a_sketch(self):
        """D-514: en la pieza y en la chapa hay «Croquis»; dibujar, solo dentro."""
        draws = {"line", "rect", "circle", "arc", "polygon"}
        for k in ("piece", "sheet", "weld"):
            self.assertFalse(draws & {t for row in OF.ROWS[k].values() for t in row}, k)
            self.assertIn("sketch", {t for row in OF.ROWS[k].values() for t in row}, k)

    def test_every_tool_has_its_place(self):
        more = {k for _n, ks in OF.MORE for k in ks}
        have = {k for row in OF.ROWS["piece"].values() for k in row} | {k for row in OF.ROWS["sheet"].values() for k in row} | set(OF.BARS["surf"]) | more | set(OF.BARS["sketch"])
        self.assertEqual({k for k, x in FPN.INFO.items() if x[3]} - have, {"select", "erase", "to_sculpt", "to_render"})      # en «Más» y en «Archivo»
        self.assertEqual({k for _g, ts in FWV.TOOLS for k, *_r in ts} - {k for row in OF.ROWS["weld"].values() for k in row} - more, set())
        self.assertEqual({k for _g, ts in FAP.TOOLS for k, *_r in ts} - {k for row in OF.ROWS["asm"].values() for k in row}, set())
        import forms_sketch_card as SK
        self.assertEqual(set(SK.SE.KINDS) - set(OF.ROWS["sketch"]["rules"]), {"coincident", "point_on"})
        keys = {s[0] for s in OF.FormsDeck.specs if s}
        self.assertEqual({k for b in OF.BARS.values() for k in b} | {"select", "magnet", "more"}, keys)


@unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin ventanas")
class Forms(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sh.switch("forms")
        cls.v = cls.sh.made("forms")
        cls.said = []
        cls.v._warn = cls.v._info = cls.said.append
        cls.v._ask = lambda _t: True
        cls.sh.switch("events")

    def setUp(self):
        super().setUp()
        self.v.leave_assembly()
        self.v.new_doc()
        self.idle()

    def idle(self, more=60):
        QTest.qWait(more)
        end = time.time() + 60
        while time.time() < end and (self.v.busy or self.v.asm is not None and self.v.asm.busy):
            QTest.qWait(10)
        QTest.qWait(more)
        self.assertFalse(self.v.busy)

    def deck(self):
        f = self.on()
        f.set_environment("PF-3D")
        self.assertTrue(self.sh.switch("forms"))
        self.idle(150)
        d = self.v.mc
        self.assertIsInstance(d, OF.FormsDeck)
        return d

    def put(self, doc):
        self.v._set_doc(doc, False)
        self.v.started = True
        self.idle()
        self.v.ui.fit()
        self.v.changed.emit()
        self.idle(120)

    def piece(self):
        p, _s, _l = P.plate()
        d = D.new_form("Placa de anclaje", p)
        ST.STORE.save(self.v.cfg, d)
        self.put(d)
        return d

    def seen(self, d):
        return [k for k in d.order if k and not d.bt[k].isHidden() or k in d.hidden]

    def shot(self, name):
        if not os.environ.get("PF_CAPTURAS"):
            return
        QTest.qWait(700)
        sh = self.sh
        pm, p = sh.grab(), QPainter()
        p.begin(pm)
        for v in (x for x in sh.findChildren(QOpenGLWidget) if x.isVisible()):
            p.drawImage(v.mapTo(sh, QPoint()), v.grabFramebuffer())
            for c in (c for c in v.children() if isinstance(c, QWidget) and c.isVisible()):
                p.drawPixmap(c.mapTo(sh, QPoint()), c.grab())
        for g in self.f.groups() if self.f.on else ():
            if g.isVisible():
                pic = QPixmap(g.size())
                pic.fill(Qt.transparent)
                g.render(pic, QPoint(), QRegion(), QWidget.DrawChildren)
                p.drawPixmap(g.mapTo(sh, QPoint()), pic)
        p.end()
        pm.save(os.path.join(os.environ["PF_CAPTURAS"], name + ".png"))

    # ------------------------------------------------------------ pieza
    def test_icons_with_their_name(self):
        """D-512: cada tarea, cada herramienta de las filas y la cabecera del croquis, con su dibujo y su nombre, sin cortarse."""
        import os

        import shell_buttons as B
        self.addCleanup(lambda: self.sh.menus.input.set_mode("mouse", True))
        d, v = self.deck(), self.v
        self.assertEqual((set(d.icons), set(d.tb) - set(OF.ROW_ICON)), (set(d.bt), set()))
        self.assertFalse([n for n in {*d.icons.values(), *OF.ROW_ICON.values(), "de_frente", "dejarlo", "terminar"} if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
        self.piece()
        v.set_tool("fillet")
        d.sync()
        b = d.bt["combine"]
        self.assertEqual((b.icon_name, b._small(b.value()), b.accessibleName()), ("redondeo", "", "Combinar, Redondeo"))
        v.set_tool("select")
        fid = next(f["id"] for f in v.part["features"] if f["type"] == "sketch")
        for inside in (False, True):
            if inside:
                v.open_sketch(fid)
            for mode in ("mouse", "pen", "touch"):
                self.sh.menus.input.set_mode(mode, True)
                self.idle()
                for task in ("touch", "rules") if inside else ("place", "draw", "volume", "combine", "shop"):
                    if d.task != task:
                        d.press(task)
                    self.idle()
                    ws = [x for x in (*d.bt.values(), *d.tb.values(), d.rest, d.h_front, d.h_no, d.h_yes) if x.isVisible()]
                    self.assertFalse([x._word for x in ws if x.width() < x.sizeHint().width()], (mode, task))

    def test_piece_tasks_rows_and_views(self):
        d, v = self.deck(), self.v
        v.started = False
        v.ui.empty_show(True)
        self.idle()
        self.assertTrue(v.ui.empty.isVisible())
        self.assertFalse(d.has_panel())                                   # el inicio: aún no hay árbol
        self.shot("0_inicio")
        self.piece()
        ui = v.ui
        self.assertFalse(any(w.isVisible() for w in (ui.ctx, ui.tool_area, ui.bar, ui.views, ui.nav, ui.weld.tools)))
        self.assertEqual((d.part, d.real(), d.sel.isVisible(), d.panel.isVisible(), d.pinned()), ("piece", "piece", True, True, True))
        self.assertEqual(self.seen(d), ["select", *(k for k in OF.BARS["piece"] if k not in ("jadd", "jstone")), "magnet", "more"])       # las de Joyería, solo en una joya
        self.assertTrue(d.panel.isAncestorOf(ui.tree) and ui.tree.isVisible())
        self.assertEqual(d.panel.title.text(), "Operaciones")
        d.press("volume")
        self.idle()
        self.assertEqual((v.tool, d.task, d.value("volume"), d.row.isVisible(), d.is_on("volume")), ("push", "volume", "Empujar", True, True))
        self.assertFalse(d.row.geometry().intersects(d.bar.geometry()))
        self.shot("1_pieza")
        v.set_tool("fillet")                                              # una tecla: la barra va con ella, y las casillas están en el panel
        self.idle()
        self.assertEqual((d.task, d.value("combine")), ("combine", "Redondeo"))
        self.assertTrue(ui.opt_w["fillet.r"].isVisible() and d.panel.isAncestorOf(ui.opt_w["fillet.r"]) and ui.apply_btn.isVisible())
        self.shot("1_pieza_redondeo")
        v.set_tool("fold")                                                # lo que trae su botón en la tarjeta no lo lleva dos veces, y va en Chapa
        self.idle()
        self.assertEqual((d.part, d.task, ui.apply_btn.isHidden(), v.ui.bend_go.isVisible()), ("sheet", "flange", True, True))
        v.set_tool("fillet")
        self.idle()
        d.press("combine")
        self.assertEqual((v.tool, d.task), ("select", ""))
        # las vistas, junto al nombre
        self.assertTrue(d.v_box.isVisible() and self.f.left.isAncestorOf(d.v_box))
        for k, name in (("top", "top"), ("persp", "persp")):
            d.v_btn[k].click()
            self.idle()
            lay = ui.viewer.layout3d
            self.assertEqual((lay.mode, lay.cams[lay.active].view, d.v_btn[k].on), ("single", name, True))
        d.v_btn["quad"].click()
        self.idle(120)
        self.assertEqual((ui.viewer.layout3d.mode, d.bleed(), d.v_btn["quad"].on), ("quad", False, True))
        r = ui.viewer.mapTo(self.sh, QPoint(ui.viewer.width(), 0))
        self.assertLessEqual(r.x(), d.panel.mapTo(self.sh, QPoint(0, 0)).x())      # las cuatro, enteras a la vista
        self.shot("1_cuatro_vistas")
        d.v_btn["quad"].click()
        self.idle()
        self.assertEqual(ui.viewer.layout3d.mode, "single")
        m = QMenu()
        d.fill_more(m)
        self.assertLessEqual({"Repetir", "Gemas", "Acabar", "Vistas", "Archivo"}, {a.text() for a in m.actions()})
        self.assertIn("Alambre", [c.text() for c in d.view_marks()])

    def test_the_row_stays_in_forms(self):
        d = self.deck()
        self.piece()
        self.v.set_tool("fillet")
        self.idle()
        self.assertTrue(d.row.isVisible())
        self.assertTrue(self.sh.switch("graphics"))
        self.idle(150)
        self.assertFalse(d.row.isVisible())
        self.assertTrue(self.sh.switch("forms"))
        self.idle(150)
        self.assertTrue(d.row.isVisible())

    def test_the_piece_sits_in_the_gap(self):
        d = self.deck()
        self.piece()
        vw = self.v.v
        self.v.ui.fit()
        from forms_canvas import UP
        from render3d import gizmo as GZ
        q, ok = GZ.project(vw.layout3d.cams[vw.layout3d.active], vw.width(), vw.height(), [UP @ np.array([30.0, 20.0, 4.0])])
        self.assertTrue(ok[0])
        at = vw.mapTo(d.host, QPoint(round(float(q[0][0])), round(float(q[0][1]))))
        self.assertLess((at - d.hole.center()).manhattanLength(), 60)

    def test_another_type_asks_and_touches_nothing(self):
        d, v = self.deck(), self.v
        doc = self.piece()
        for part, new in (("weld", "Nueva soldada"), ("asm", "Nuevo ensamblaje")):
            d.picks[part].click()
            self.idle()
            self.assertTrue(d.card.isVisible() and d.picks["piece"].is_on() and not d.picks[part].is_on())
            self.assertEqual((d.c_new.text(), d.c_text.text(), d.c_with.isVisible()), (new, "Placa de anclaje se queda como está.", part == "asm"))
            self.assertEqual((v.s.doc["id"], v.asm), (doc["id"], None))
            self.shot("5_tarjeta_" + part)
        QTest.mouseClick(v.v, Qt.LeftButton, Qt.NoModifier, QPoint(420, 300))
        self.idle()
        self.assertFalse(d.card.isVisible())
        d.picks["sheet"].click()                                          # la misma pieza: enseña sus tareas y dice qué falta
        self.idle()
        self.assertEqual((d.part, d.card.isVisible(), self.seen(d)[1:-2]), ("sheet", False, list(OF.BARS["sheet"])))
        self.assertIn("Pestaña", v.ui.toast.text())
        d.picks["weld"].click()
        d.c_new.click()
        self.idle(150)
        self.assertEqual((d.real(), d.part, d.card.isVisible()), ("weld", "weld", False))

    # ------------------------------------------------------------ chapa, soldada y ensamblaje
    def test_sheet(self):
        from tests.test_forms_sheet import add, rect
        d, v = self.deck(), self.v
        doc = D.new_form("Bandeja")
        add(D.first(doc), rect(0, 0, 120, 80), "XY", 1.5)
        self.put(doc)
        d.picks["sheet"].click()
        d.press("flange")
        v.ui.fit()
        self.idle(120)
        self.assertEqual(v.tool, "flange")
        from forms_canvas import UP
        from render3d import gizmo as GZ
        lay = v.v.layout3d
        for mid in ((60, 0, 1.5), (120, 40, 1.5), (60, 80, 1.5), (0, 40, 1.5)):
            q, _ok = GZ.project(lay.cams[lay.active], v.v.width(), v.v.height(), UP @ np.array(mid, float))
            QTest.mouseClick(v.v, Qt.LeftButton, Qt.NoModifier, QPoint(round(float(q[0][0])), round(float(q[0][1]))))
        self.assertEqual(len(v.ui.flange.edges()), 4)
        v.ui.flange._type("flange.l", "25")
        self.idle(400)
        self.shot("2_chapa_pestana")
        v.apply()
        self.idle(300)
        self.assertEqual((d.real(), d.part), ("sheet", "sheet"))
        self.assertEqual((d.value("flange"), d.value("bends")), ("90°", "4"))
        self.shot("2_chapa")
        d.press("review")
        self.idle(400)
        self.assertEqual((v.tool, d.task, d.bleed()), ("unfold", "review", False))
        x = d.panel.mapTo(self.sh, QPoint(0, 0)).x()
        self.assertLessEqual(v.ui.sheet.pane.mapTo(self.sh, QPoint(v.ui.sheet.pane.width(), 0)).x(), x)
        self.shot("2_chapa_revisar")
        d.press("review")
        self.idle()
        self.assertEqual(v.tool, "select")

    def test_weld(self):
        from tests.test_forms_weld import table
        d, v = self.deck(), self.v
        self.put(table()[0])
        self.assertEqual((d.real(), d.part, self.seen(d)[1:-2]), ("weld", "weld", list(OF.BARS["weld"])))
        self.assertEqual([d.value(k) for k in ("w_lines", "w_members", "w_corners", "w_beads", "w_after")], ["11", "19", "Inglete", "–", "–"])
        d.press("w_members")
        self.idle(120)
        self.assertEqual((v.tool, v.ui.weld.tab, d.row.isVisible()), ("wl_member", "members", True))
        self.assertTrue(v.ui.tree.isVisible() and v.ui.weld.panel.isVisible())          # el árbol, siempre; debajo, lo de la tarea
        self.shot("3_soldada")
        d.press("w_list")
        self.idle(200)
        self.assertEqual((v.tool, d.bleed()), ("wl_list", False))
        self.shot("3_soldada_lista")
        d.press("w_after")
        self.idle()
        self.assertEqual((v.ui.weld.tab, d.task), ("after", "w_after"))

    def test_a_part_after_a_weld_has_its_whole_panel(self):
        """La soldada esconde lo de debajo del árbol: con una pieza después, vuelve."""
        from tests.test_forms_weld import table
        d, v = self.deck(), self.v
        self.put(table()[0])
        self.idle(120)
        self.assertFalse(v.ui.area.isVisible())
        v.new_doc()
        self.idle(120)
        self.assertTrue(v.ui.area.isVisible() and v.ui.tree.isVisible())
        self.assertLess(v.ui.tree.y(), 20)
        self.piece()
        self.idle(120)
        self.assertTrue(v.ui.props.isVisible())

    def test_assembly_and_back(self):
        from tests.test_forms_combine import box
        d, v = self.deck(), self.v
        self.piece()
        ids = []
        for name, z in (("Base", 20), ("Tapa", 5)):
            f = D.new_form(name)
            box(D.first(f), 0, 0, 60, 40, z)
            ST.STORE.save(v.cfg, f)
            ids.append(f["id"])
        d.picks["asm"].click()
        d.c_with.click()
        self.idle(200)
        a = v.asm
        self.assertIsNotNone(a)
        for n, f in enumerate(("", *ids), 1):
            if f:
                a.add_form(f)
            end = time.time() + 30
            while len(a.doc["copies"]) < n and time.time() < end:
                QTest.qWait(20)
            self.idle()
        self.assertEqual((d.real(), d.part, d.ui is a.ui, self.seen(d)[1:-2]), ("asm", "asm", True, list(OF.BARS["asm"])))
        add = a.ui.adder
        a.set_tool("add")
        self.idle(120)
        self.assertIsNotNone(add._in_old.now)                             # la tarjeta flotante, con lo del marco
        add.shut()
        self.idle()
        self.assertTrue(d.panel.isAncestorOf(a.ui.tree) and a.ui.tree.isVisible() and not v.ui.right.isVisible())
        self.assertFalse(any(w.isVisible() for w in (a.ui.ctx, a.ui.tool_area, a.ui.bar, a.ui.views, a.ui.nav)))
        self.assertEqual((d.value("a_add"), d.value("a_join"), d.value("a_clash"), d.panel.title.text()), ("3", "0", "", "Piezas"))
        d.press("a_join")
        self.idle()
        self.assertEqual((a.tab, d.task, d.row.isVisible()), ("unir", "a_join", True))
        self.shot("4_ensamblaje")
        d.press("a_clash")
        for _ in range(100):
            self.idle(100)
            if a.hits is not None:
                break
        left = sum(not x["accepted"] for x in a.hits["pairs"])
        self.assertEqual(d.value("a_clash"), str(left))                    # los choques, no las claves del resultado
        d.press("a_list")
        self.idle(200)
        self.assertEqual((a.tool, d.bleed()), ("list", False))
        self.shot("4_ensamblaje_lista")
        a.set_tool("select")
        a.select([a.doc["copies"][-1]["id"]])
        self.assertTrue(a.edit_here())                                    # la pieza, dentro de su ensamblaje: Cancelar y Terminar, arriba
        self.idle(200)
        self.assertIsNotNone(v.inside)
        self.assertEqual((d.ui is v.ui, d.head.isVisible(), d.sel.isVisible(), d.h_name.text()), (True, True, False, "Editando «Tapa»"))
        self.assertFalse(v.inside.band.isVisible() or v.inside.keys.isVisible())
        self.shot("4_ensamblaje_editar")
        d.h_no.click()
        self.idle(200)
        a = v.asm
        self.assertEqual((v.inside, d.ui is a.ui, d.part), (None, True, "asm"))
        self.assertTrue(v.leave_assembly())
        self.idle(150)
        self.assertEqual((d.ui is v.ui, d.part), (True, "piece"))
        self.assertTrue(v.ui.right.isVisible() and d.panel.isAncestorOf(v.ui.right))

    # ------------------------------------------------------------ croquis
    def test_open_sketch_has_its_own_bar(self):
        d, v = self.deck(), self.v
        self.piece()
        fid = next(f["id"] for f in v.part["features"] if f["type"] == "sketch")
        self.assertTrue(v.open_sketch(fid))
        self.idle(150)
        self.assertEqual(self.seen(d), ["select", *OF.BARS["sketch"], "more"])
        self.assertTrue(d.head.isVisible() and not d.sel.isVisible() and not v.ui.sk_head.isVisible())
        self.assertEqual(d.h_name.text(), v.op_name(fid))
        n = len(v.v.open.sk["constraints"])
        self.assertEqual((d.value("cota"), d.value("rules")), ("Todas", str(n)))
        d.press("rules")
        self.idle()
        self.assertEqual((d.row.isVisible(), v.tool, d.is_on("rules")), (True, "select", True))
        self.shot("6_croquis")
        d.press("touch")
        self.idle()
        self.assertEqual((v.tool, v.skt is not None), ("trim", True))
        self.assertTrue({"line", "rect", "circle", "arc", "polygon", "touch", "cota", "rules", "magnet"} <= set(OF.BARS["sketch"]))
        self.assertEqual((d.h_front.isVisible(), d.h_yes.word()), (True, "Salir del croquis"))
        d.press("line")
        self.idle()
        self.assertEqual((v.tool, d.is_on("line"), d.row.isVisible()), ("line", True, False))
        d.h_yes.click()
        self.idle(120)
        self.assertEqual((v.skt, d.head.isVisible(), d.sel.isVisible(), d.part), (None, False, True, "piece"))
        v.open_sketch(fid)
        self.idle()
        d.h_no.click()
        self.idle()
        self.assertIsNone(v.skt)

    def test_small_window_and_other_hands(self):
        self.addCleanup(lambda: self.sh.menus.input.set_mode("mouse", True))
        d = self.deck()
        self.piece()
        self.v.set_tool("fillet")
        for mode in ("mouse", "touch", "pen"):
            self.sh.menus.input.set_mode(mode, True)
            for w, h in ((1366, 768), (1920, 1040)):
                self.sh.resize(w, h)
                self.idle(150)
                gs = [g for g in (d.bar, d.row, d.sel, d.panel) if g.isVisible()]
                for i, g in enumerate(gs):
                    self.assertTrue(d.host.rect().contains(g.geometry()), (mode, w, g.accessibleName(), g.geometry()))
                    for o in gs[i + 1:]:
                        self.assertFalse(g.geometry().intersects(o.geometry()), (mode, w, g.accessibleName(), o.accessibleName()))
            self.shot("8_" + mode)

    def test_a_long_name_gives_way_to_the_selector(self):
        d, v = self.deck(), self.v
        self.piece()
        v.s.doc["name"] = "Soporte de la barandilla de la terraza, lado del jardín"
        for w in (1500, 1420, 1920):
            self.sh.resize(w, 900)
            self.f.refresh()
            self.f.place()
            self.idle(200)
            self.assertEqual(d.sel.y(), self.f.left.y(), w)                # arriba, a la altura del nombre
            self.assertGreater(d.sel.x(), self.f.left.geometry().right())
            self.assertLess(d.sel.geometry().right(), self.f.right.x())
            self.assertIn("terraza", self.f.b_name.toolTip())             # entero, al pasar por encima
            if w == 1500:
                self.shot("9_nombre_largo")

    def test_the_selector_and_the_sketch_stay_on_top(self):
        """A 1366, ni el selector ni lo que se edita bajan a hacer una tercera fila: se estrechan y, con el dedo, queda un botón con las demás."""
        d, v = self.deck(), self.v
        self.piece()
        for mode in ("mouse", "touch", "pen"):
            self.sh.menus.input.set_mode(mode, True)
            self.sh.resize(1366, 768)
            self.idle(200)
            self.assertEqual(d.sel.y(), self.f.left.y(), mode)
            self.assertGreater(d.sel.x(), self.f.left.geometry().right())
            self.assertLess(d.sel.geometry().right(), self.f.right.x())
            seen = [k for k, b in d.picks.items() if b.isVisible()]
            self.assertEqual(seen, ["piece"] if mode == "touch" else list(d.picks), mode)
            if mode == "touch":                                           # los otros tipos, en su desplegable
                d.picks["piece"].click()
                self.idle(50)
                self.assertEqual([a.text() for a in d._sel_menu.actions()], [b.word() for b in d.picks.values()])
                self.assertEqual([a.isChecked() for a in d._sel_menu.actions()], [True, False, False, False, False])
                d._sel_menu.close()
        v.open_sketch(next(f["id"] for f in v.part["features"] if f["type"] == "sketch"))
        for mode in ("mouse", "touch"):
            self.sh.menus.input.set_mode(mode, True)
            self.idle(200)
            self.assertEqual(d.head.y(), self.f.left.y(), mode)
            self.assertLess(d.head.geometry().right(), self.f.right.x())
            self.assertTrue(d.h_no.isVisible() and d.h_yes.isVisible() and d.bt["touch"].isVisible(), mode)      # «Retocar», a la vista
            self.assertIn("Salir del croquis", (d.h_yes.word(), d.h_yes.toolTip().split(":")[0]), mode)             # entero, o en la ayuda si no cabe
        v.cancel_sketch()
        self.sh.menus.input.set_mode("mouse", True)

    def test_sections_fold_and_remember(self):
        from forms_frame import Section
        d, v = self.deck(), self.v
        self.piece()
        ui, s = v.ui, self.sh.s
        order = ("mat", "color", "params")
        secs = lambda: {k: next(x for x in ui.props.findChildren(Section) if x.key == k and not x.isHidden()) for k in order}
        now = secs()
        self.assertEqual([x.isChecked() for x in now.values()], [False] * 3)
        self.assertEqual((now["mat"].note.text(), now["params"].note.text()), ("Sin material", str(len(v.part["params"]))))
        self.assertTrue(ui.mat_now.isHidden() and ui.color_box.isHidden() and ui.new_param[0].isHidden() is False and not ui.new_param[0].isVisible())
        now["mat"].click()
        self.idle()
        self.assertTrue(ui.mat_now.isVisible())
        ui._fill_props()                                                  # se rehace con cada cambio: se queda como estaba
        self.idle()
        self.assertEqual([x.isChecked() for x in secs().values()], [True, False, False])
        self.shot("9_apartados")
        v.set_tool("bucket")                                              # el bote necesita los colores
        self.idle()
        self.assertTrue(ui.color_box.isVisible())
        v.set_tool("select")
        self.idle()
        self.assertFalse(ui.color_box.isVisible())
        # el árbol crece con sus operaciones y no deja sin sitio a lo de debajo
        few, p = ui.tree.height(), P.plate()[0]
        p["features"] += [{"id": f"m{k}", "type": "move", "by": [0.0, 0.0, 1.0]} for k in range(9)]
        v._set_doc(D.new_form("Muchas", p), False)
        self.idle(200)
        self.assertGreater(ui.tree.height(), few + 200)
        self.assertGreaterEqual(ui.area.height(), 110)
        self.shot("9_muchas_operaciones")
        ui = v.ui
        self.f.set_on(False)
        self.idle(200)
        self.assertEqual(ui.props.findChildren(Section), [])
        self.assertTrue(ui.mat_now.isVisible() and ui.color_box.isVisible() and ui.color_box.title.isVisible())

    # ------------------------------------------------------------ apagado
    def look(self, ui):
        """Dónde está y cómo se ve cada mando de siempre."""
        ws = {k: getattr(ui, k) for k in ("ctx", "ctx2", "tool_area", "bar", "right", "views", "nav", "std", "tree", "area", "opt_area", "opt_box", "apply_btn", "r_title",
                                          "trip", "viewer", "measure", "empty", "sk_head", "work")}
        ws.update(weld_seg=ui.weld.seg, weld_tools=ui.weld.tools, weld_panel=ui.weld.panel, strip=ui.folds[0].strip, pin=ui.folds[0].pin_btn)
        out = {k: (w.parentWidget(), w.isHidden(), w.geometry().getRect() if w.isVisible() else None, w.objectName(), w.minimumWidth(), w.maximumWidth()) for k, w in ws.items() if w is not None}
        lay = ui.right.layout()
        out["order"] = [lay.itemAt(i).widget() for i in range(lay.count())]
        out["own"] = sorted(k for k in ("options", "place", "fit_options", "_views", "flip_magnet", "opt_lay", "opt_box") if k in ui.__dict__)
        out["margins"] = (ui.work.layout().contentsMargins().left(), ui.work.layout().contentsMargins().right(), lay.contentsMargins().left())
        out["options"] = sorted(ui.opt_w)
        return out

    def test_off_is_as_always(self):
        v = self.v
        self.assertIsNone(getattr(v, "mc", None))
        self.sh.switch("forms")
        self.piece()
        v.set_tool("fillet")
        self.idle(150)
        v.ui.fit()
        v.ui.place()
        was, cam = self.look(v.ui), v.v.layout3d.cams[0].yaw
        self.shot("7_apagado_antes")
        d = self.deck()
        self.piece()
        for tool in ("push", "linear", "fillet"):
            v.set_tool(tool)
            self.idle()
        self.assertFalse(v.ui.ctx.isVisible())
        self.assertIsNotNone(d.ui)
        self.f.set_on(False)
        self.idle(200)
        v.ui.fit()
        v.ui.place()
        self.assertIsNone(v.mc)
        self.assertFalse(any(k in v.ui.viewer.__dict__ for k in ("_fit_views",)))
        self.assertEqual((v.ui.viewer.cube_off, v.v.layout3d.cams[0].yaw), ((0, 0), cam))
        now = self.look(v.ui)
        self.shot("7_apagado_despues")
        self.maxDiff = None
        for k in was:
            self.assertEqual(now[k], was[k], k)


if __name__ == "__main__":
    unittest.main()
