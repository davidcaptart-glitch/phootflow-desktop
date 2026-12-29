"""SCULPT en el marco nuevo: el selector va con el pincel, cada tarea tiene su página, la IA se queda sola y al apagar todo vuelve."""
import os
import time
import unittest

import tests._qt_env  # noqa: F401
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

if __name__ == "__main__":
    unittest.main()
