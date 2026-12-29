"""SCULPT en el marco nuevo: el selector va con el pincel, cada tarea tiene su página, la IA se queda sola y al apagar todo vuelve."""
import os
import time
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget

import sculpt_frame as UF
import sculpt_panels as PN
import shell_wiring as SW
import vector_model as VM
from tests import sculpt_drawing as SD
from tests.shell_frame_case import FrameCase, pump


def wait(ms: int) -> None:
    """Como `qWait`, pero deja trabajar al hilo que calcula."""
    end = time.time() + ms / 1000
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(.002)


def state(ui) -> dict:
    """Dónde está cada pieza y con qué medidas."""
    out = {}
    for n in ("bar", "trip", "right", "tree", "none", "jewel", "step", "props_area", "color_area", "size", "size_lbl", "force", "fall", "edge", "edge_lbl", "fine", "foot", "views", "nav", "sym"):
        w = getattr(ui, n)
        p = w.parentWidget()
        lay = p.layout() if p is not None else None
        out[n] = (id(p), lay.indexOf(w) if lay is not None else -1, w.minimumSize().toTuple(), w.maximumSize().toTuple())
    out["dentro"] = (ui.props_area.widget() is ui.props, ui.color_area.widget() is ui.color_side)
    m = ui.viewer.parentWidget().layout().contentsMargins()
    out["m"] = (m.left(), m.top(), m.right(), m.bottom())
    out["cube"] = ui.viewer.cube_off
    return out


class Reparto(unittest.TestCase):
    def test_every_brush_has_its_place(self):
        have = set(UF.ROWS["brushes"]) | set(UF.ROWS["color"]) | {"mask", "symmetry", "subdivide", "reduce", "remesh", "puff", "lathe", "ribbon"} | set(UF.PLACE) | set(PN.LINES)
        self.assertEqual(have, {k for _g, ts in PN.GROUPS for k, *_r in ts})


class Sculpt(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.f.set_environment("PF-3D")
        cls.sh.switch("sculpt")
        cls.v = cls.sh.made("sculpt")
        cls.said = []
        cls.v._warn = cls.v._info = cls.said.append
        pump(20)
        path = os.path.join(cls.cfg, "Brote" + VM.EXT)
        VM.save(SD.character(), path)
        cls.v.import_drawing(path)
        cls.idle()
        cls.v.set_step(False)
        cls.v.set_brush("inflate")
        cls.idle()
        cls.before = state(cls.v.ui)

    @classmethod
    def idle(cls, ms=60):
        for _ in range(2):
            wait(ms)
            end = time.time() + 60
            while cls.v.busy and time.time() < end:
                wait(5)

    def setUp(self):
        super().setUp()
        self.sh.resize(1366, 768)
        self.on()
        self.f.set_environment("PF-3D")
        self.assertTrue(self.sh.switch("sculpt"))
        self.idle()
        self.d = self.v.mc
        self.d.choose("sculpt")
        self.d.open("parts")
        self.idle(20)

    def test_icons_with_their_name(self):
        """D-512: cada tarea y cada herramienta de las filas, con su dibujo y su nombre, sin cortarse, con ratón, lápiz y dedo."""
        import shell_buttons as B
        d = self.d
        self.assertEqual(set(d.icons), set(d.bt))
        rows = {k: b for _g, bs in d.rows.values() for k, b in bs.items()}
        self.assertEqual(set(d.row_icons), set(rows))
        self.assertFalse([n for n in {*d.icons.values(), *d.row_icons.values()} if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
        self.v.set_brush("flatten")
        self.idle(20)
        b = d.bt["brushes"]
        end = time.time() + 10
        while b.icon_name != "aplanar" and time.time() < end:             # con el PC ocupado, la barra tarda más en ponerse al día
            self.idle(20)
        self.assertEqual((b.icon_name, b._small(b.value()), b.accessibleName()), ("aplanar", "", "Pinceles, Aplanar"))
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            pump(5)
            for part, tasks in (("sculpt", ("brushes", "mask")), ("build", ("create", "shapes", "line", "place")), ("paint", ("color",))):
                d.choose(part)
                for task in tasks:
                    if d.task != task:
                        d.press(task)
                    self.idle(10)
                    self.assertFalse([k for k, x in (*d.bt.items(), *rows.items()) if x.isVisible() and x.width() < x.sizeHint().width()], (mode, task))
        self.sh.menus.input.set_mode("auto", emit=True)
        d.choose("sculpt")
        self.v.set_brush("inflate")

    def test_el_nombre_de_una_parte_se_escribe_en_su_fila(self):
        """Sin ninguna ventana: Intro lo guarda y Esc deja el de antes."""
        import sculpt_panels as PN
        v, pid = self.v, self.v.model.doc["parts"][0]["id"]
        v._name = lambda *_a: self.fail("ha abierto una ventana")
        self.addCleanup(v.__dict__.pop, "_name", None)
        was = v.model.doc["parts"][0]["name"]
        for text, key, want in (("Otra", Qt.Key_Escape, was), ("Gorro", Qt.Key_Return, "Gorro")):
            v.rename_part(pid)
            e = next(x for x in self.sh.findChildren(PN.PartName) if not x.over)
            self.assertTrue(e.isVisible() and e.parentWidget().rect().contains(e.geometry()))
            self.assertEqual(e.text(), was)
            e.setText(text)
            QTest.keyClick(e, key)
            self.idle(60)
            self.assertEqual(v.model.doc["parts"][0]["name"], want)

    def test_las_cuatro_vistas_llegan_a_los_bordes(self):
        v, d = self.v, self.d
        d.open("parts")
        d.quad(True)
        self.idle(120)
        vw = v.viewer
        self.assertEqual((vw.width(), vw.height()), (v.width(), v.height()))
        self.assertLess(vw.layout3d.rx, .5)                                  # el cruce, en medio de lo que deja libre el panel
        vw.layout3d.rx = .7                                                  # movido a mano: se queda
        d.close()
        self.idle(60)
        self.assertEqual(vw.layout3d.rx, .7)
        vw.layout3d.rx = vw.layout3d.ry = .5
        d.quad(False)

    def test_the_selector_follows_the_brush(self):
        v, d = self.v, self.d
        v.set_brush("paint")
        self.idle()
        self.assertEqual((d.part, d.at, d.task), ("paint", "color", "color"))
        v.set_brush("clay")
        self.idle(20)
        self.assertEqual((d.part, d.value("brushes")), ("sculpt", "Arcilla"))
        d.choose("build")
        self.assertEqual((d.part, v.kind, v.ui.tab), ("build", "", "vector"))
        d.choose("sculpt")
        self.assertEqual(v.kind, "clay")

    def test_every_task_opens_its_page(self):
        d = self.d
        for part, keys in (("sculpt", ("size", "force", "fall", "parts")), ("build", ("depth", "mesh", "parts")), ("paint", ("size", "edge", "parts"))):
            d.choose(part)
            for k in keys:
                if d.at != k:
                    d.press(k)
                wait(10)
                self.assertEqual(d.at, k)
                self.assertEqual([p for p, w in d.pages.items() if not w.isHidden()], [UF.PAGE.get(k, k)])
                self.assertFalse(self.v.ui.tree.isHidden())
        self.assertLessEqual(self.sh.minimumSizeHint().width(), 1366)

    def test_placing_parts_from_the_bar(self):
        v, d = self.v, self.d
        d.choose("build")
        d.press("place")
        self.assertEqual((v.viewer.tool, d.task, d.value("place")), ("move", "place", "Mover"))
        d.press("shapes")
        self.assertEqual((v.viewer.tool, d.task), ("select", "shapes"))
        v.set_brush("clay")
        v.press("rotate")                                    # con su tecla, desde un pincel
        self.idle(20)
        self.assertEqual((d.part, d.task, v.viewer.tool, v.kind), ("build", "place", "rotate", ""))
        d.choose("sculpt")
        self.assertEqual((v.viewer.tool, v.kind), ("select", "clay"))

    def test_the_guided_depth_step(self):
        self.v.set_step(True)
        self.assertEqual((self.d.at, self.v.ui.step.isHidden()), ("depth", False))
        self.v.set_step(False)
        self.assertEqual(self.d.part, "sculpt")
        self.assertTrue(self.v.ui.step.isHidden())

    def test_rows_never_touch_the_panel(self):
        d = self.d
        for mode in ("mouse", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            wait(200)
            g = d.rows["brushes"][0]
            self.assertFalse(g.isHidden())
            self.assertFalse(g.geometry().intersects(d.panel.geometry()), mode)
            self.assertFalse(g.geometry().intersects(d.bar.geometry()), mode)
        self.sh.menus.input.set_mode("auto", emit=True)

    def test_creating_with_ai_leaves_only_that(self):
        d, c = self.d, self.v.create
        c.shade.card("Prueba", 400)
        c._open()
        wait(60)
        self.assertTrue(d.bar.isHidden() and d.panel.isHidden())
        c._hide()
        wait(60)
        self.assertFalse(d.bar.isHidden())

    def test_only_its_own_views_by_the_name(self):
        self.sh.switch("render")
        wait(100)
        r = self.sh.made("render").mc
        self.assertEqual((r.v_box.isHidden(), self.d.v_box.isHidden()), (False, True))
        self.sh.switch("sculpt")
        wait(100)
        self.assertEqual((r.v_box.isHidden(), self.d.v_box.isHidden()), (True, False))
        SW.show_settings(self.sh)                                        # en Ajustes, ninguna
        wait(100)
        self.assertTrue(r.v_box.isHidden() and self.d.v_box.isHidden())
        self.sh.switch("sculpt")
        wait(100)
        self.assertFalse(self.d.v_box.isHidden())

    def test_the_mask_row_masks(self):
        v = self.v
        self.d.choose("sculpt")
        v.set_brush("clay")
        self.d.press("mask")
        self.idle()
        self.assertEqual(v.kind, "mask")                              # al abrir la fila ya se pinta la máscara, no con el pincel de antes
        self.d.choose("paint")
        self.idle()
        self.assertNotEqual(v.kind, "mask")

    def test_joining_fits_in_its_card(self):
        v, ui = self.v, self.v.ui
        self.addCleanup(v.join_end)
        v.select(v.model.doc["parts"][0]["id"])
        self.d.choose("build")
        self.d.open("parts")
        v.join_start()
        self.idle(700)
        for b in ui.join.findChildren(QWidget):
            if b.isVisible() and b.parentWidget() is ui.join:
                self.assertLessEqual(b.geometry().bottom(), ui.join.height(), b.objectName())
        self.assertGreaterEqual(ui.join.height(), ui.join.minimumSizeHint().height())
        for h in (768, 700):                                          # en una ventana baja el panel se desplaza y los cuatro botones no se pisan
            self.sh.resize(1366, h)
            self.idle(100)
            bs = list(ui.join.ops.values())
            self.assertFalse([(a.text(), b.text()) for a in bs for b in bs if a is not b and a.geometry().intersects(b.geometry())], h)
            self.assertGreaterEqual(ui.join.does.height(), ui.join.does.sizeHint().height())

    def test_without_a_figure_the_menu_says_so(self):
        v = self.v
        kept = v.snapshot()

        def off():
            m = QMenu()
            v.ui.fill_file(m)
            return {a.text().split("\t")[0] for a in m.actions() if a.text() and not a.isEnabled()}
        three = {"Llevar a IMPRESIÓN 3D", "Guardar una versión", "Duplicar la figura"}
        self.assertFalse(off() & three)
        try:
            v.new_doc()
            self.assertLessEqual(three, off())
        finally:
            v._put(kept)
            self.idle()

    def test_a_new_figure_while_joining(self):
        v = self.v
        kept = v.snapshot()
        try:
            v.select(v.model.doc["parts"][0]["id"])
            v.set_brush("")
            v.join_start()
            self.idle()
            self.assertIsNotNone(v.joining)
            v.new_doc()
            self.idle()
            self.assertIsNone(v.joining)
        finally:
            v._put(kept)
            self.idle()

    def test_the_detail_only_when_it_does_something(self):
        v, ui = self.v, self.v.ui
        ui.sync()
        self.assertTrue(ui.fine.isEnabled())
        kept = v.snapshot()
        try:
            v.new_doc()
            v.add_basic("sphere")
            self.idle()
            self.assertFalse(ui.fine.isEnabled())
            self.assertIn("su propia malla", ui.fine.toolTip())
        finally:
            v._put(kept)
            self.idle()
        self.assertTrue(ui.fine.isEnabled())

    def test_more_menu(self):
        m = QMenu()
        self.d.fill_more(m)
        words = [a.text() for a in m.actions()]
        for w in ("Vistas", "Parte elegida", "Poner al día con su dibujo", "Archivo"):
            self.assertIn(w, words)

    def test_off_is_as_before(self):
        self.d.press("mesh")
        self.d.press("size")
        self.f.set_on(False)
        wait(200)
        v = self.v
        self.assertIsNone(v.mc)
        self.assertEqual(state(v.ui), self.before)
        self.assertFalse(v.findChildren(QWidget, "mcPanel"))
        self.assertEqual(v.ui.parts_lbl.text(), "PARTES · la de arriba, delante")
        v.pick_tab("color")
        self.idle()
        self.assertFalse(v.ui.color_area.isHidden())
        v.pick_tab("brush")
        self.assertFalse(v.ui.tree.isHidden())


    def test_crear_con_ia_y_los_dialogos_van_vestidos(self):
        import sculpt_ai_ui as AU
        import theme as T
        shade = next(c for c in self.v.children() if isinstance(c, AU.Create)).shade
        self.on()
        self.sh.switch("sculpt")
        shade.card("Prueba", 400)
        shade.open()
        pump()
        self.assertNotIn(T.ACCENT.lower(), shade.styleSheet().lower().split("exports")[0])
        shade.hide()
        self.f.set_on(False)
        shade.open()
        pump()
        self.assertEqual(shade.styleSheet(), AU.QSS + AU.EXTRA)
        shade.hide()

    def test_las_ventanas_nuevas_solo_con_el_marco(self):
        """Abrir, exportar, color y atajos: con el marco, vestidas; apagado, las de siempre."""
        import sculpt_actions as SA
        import sculpt_windows as WN
        import theme as T
        from sculpt import store as ST
        v, seen = self.v, []

        def use(cls, act):
            def go(d):
                d.show()
                wait(300)
                self.assertTrue(d.property("inTone"))
                self.assertEqual(d.grab().toImage().pixelColor(4, 4).name(), T.SURFACE.lower())      # la hoja entra de verdad
                seen.append(cls.__name__)
                return act(d)
            return mock.patch.object(cls, "exec", go)

        ST.save(v.cfg, v.model)
        two = ST.duplicate(v.cfg, v.model, "Otra figura")
        rows = [r for r in ST.listing(v.cfg) if r["id"] != v.model.doc["id"]]
        self.f.set_on(True)
        pump()

        def pick(d):
            end = time.time() + 20
            it = d.items[two.doc["id"]]
            while it.icon().pixmap(40).toImage().pixelColor(20, 20).alpha() == 0 and time.time() < end:
                wait(50)
            self.assertGreater(it.icon().pixmap(40).toImage().pixelColor(20, 20).alpha(), 0)         # su dibujo ha llegado
            d.find.setText("no hay")
            self.assertFalse(d.ok.isEnabled())
            d.find.setText("OTRA")
            self.assertTrue(d.ok.isEnabled())
            d.go()
            return 1
        with use(WN.Open, pick), mock.patch.object(v, "open_id") as to:
            v.open_dialog()
        to.assert_called_once_with(two.doc["id"])
        self.assertEqual(len(rows), len(WN.Open(v, rows).items))

        def stl(d):
            d.pick[".stl"].click()
            for b in d.pick.values():
                self.assertGreaterEqual(b.height(), b.layout().totalHeightForWidth(b.width()))       # la frase, entera
            return 1
        with use(WN.Export, stl), mock.patch.object(v, "_save_path", return_value="") as path:
            v.export_dialog()
        self.assertTrue(path.call_args[0][1].endswith(".stl"))
        self.assertEqual(path.call_args[0][2], "STL (*.stl)")

        def mix(d):
            self.assertEqual(d.color, "#C04A32")
            d.hex.setText("#12")
            d._typed("#12")
            self.assertFalse(d.ok.isEnabled())
            d._typed("#336699")
            return 1
        with use(WN.Color, mix):
            self.assertEqual(v._color("#C04A32"), "#336699")
        with mock.patch.object(WN.Color, "exec", lambda _d: 0):
            self.assertEqual(v._color("#C04A32"), "")
        SA.show_help(v)
        pump()
        d = next(x for x in v.findChildren(WN._Window) if x.isVisible())
        self.assertLessEqual(d.height(), 700)
        d.close()
        self.assertEqual(seen, ["Open", "Export", "Color"])
        self.f.set_on(False)
        with mock.patch.object(v, "_pick", return_value=-1) as old, mock.patch.object(v, "_color_full", return_value="") as full, \
                mock.patch.object(v, "_save_path", return_value="") as path:
            v.open_dialog()
            v._color("#C04A32")
            v.export_dialog()
        old.assert_called_once()
        full.assert_called_once()
        self.assertEqual(path.call_args[0][2], "GLB (*.glb);;OBJ (*.obj);;3MF (*.3mf);;STL (*.stl)")

    def test_lo_creado_con_ia_deja_sitio_a_la_barra_de_abajo(self):
        import numpy as np

        import sculpt_ai_ui as AU
        from tests.test_sculpt_create import made
        n = []
        w = AU.Look(self.v, {"rgba": np.zeros((8, 8, 4), np.uint8)}, made(), "a.png", (("Quedármela", n.clear, True), ("Descartar", n.clear, False)))
        w.fit()
        self.assertGreaterEqual(w.side.contentsMargins().bottom(), 70)
        self.assertGreater(w.side.contentsMargins().top(), 16)
        self.assertNotIn(PN.ACCENT.lower(), w.tip.styleSheet().lower())
        self.f.set_on(False)
        w.fit()
        self.assertEqual((w.side.contentsMargins().bottom(), w.tip.styleSheet()), (14, ""))
        w.done()

    def test_ningun_color_a_mano_en_las_ventanas(self):
        import re
        with open("sculpt_windows.py", encoding="utf-8") as f:
            self.assertEqual(re.findall(r"#[0-9A-Fa-f]{6}|\brgba?\(", f.read()), [])


if __name__ == "__main__":
    unittest.main()
