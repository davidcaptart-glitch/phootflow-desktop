"""RENDER en el marco nuevo: reparto, el panel de siempre dentro, vistas que no mueven la cámara y apagado idéntico."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLabel, QMenu, QPushButton, QWidget  # noqa: E402

import shell_frame_tasks as FT  # noqa: E402
from tests import test_render_view as TR  # noqa: E402
from tests.shell_frame_case import FrameCase, pump  # noqa: E402


def state(ui) -> dict:
    """Dónde está cada pieza y con qué medidas."""
    out = {}
    for w in [ui.left, ui.right, ui.center, ui.bar, ui.tree, ui.tools, ui.views, ui.pills, *ui.page.values(), *ui.outs.values(), ui.secs, ui.o_box, ui.l_box, ui.c_box, ui.c_region,
              ui.c_f, ui.c_ev, ui.prog, ui.e_kind, ui.c_name]:
        p = w.parentWidget()
        lay = p.layout() if p is not None else None
        out[id(w)] = (id(p), lay.indexOf(w) if lay is not None else -1, w.minimumSize().toTuple(), w.maximumSize().toTuple(), w.isHidden(), w.text() if hasattr(w, "text") else "")
    m = ui.center.parentWidget().layout().contentsMargins()
    return {"w": out, "m": (m.left(), m.top(), m.right(), m.bottom()), "tab": ui.tab}


class RenderFrameTest(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.f.set_environment("PF-3D")
        cls.sh.switch("render")
        cls.v = cls.sh.made("render")
        pump(20)
        cls.before = state(cls.v.ui)
        cls.v.import_file(TR.model(os.path.join(cls.cfg, "pieza.glb")))
        for _ in range(100):
            QTest.qWait(50)
            if not cls.v.empty:
                break
        cls.v.ready("white")

    def setUp(self):
        super().setUp()
        self.sh.resize(1366, 768)
        self.on()
        self.f.set_environment("PF-3D")
        self.assertTrue(self.sh.switch("render"))
        QTest.qWait(150)
        self.d = self.v.mc
        self.d.choose("scene")
        self.d.open("pieces")

    def test_icons_with_their_name(self):
        """D-512: cada tarea y cada herramienta de la fila, con su dibujo y su nombre, sin cortarse, con ratón, lápiz y dedo."""
        import shell_buttons as B
        d = self.d
        self.assertEqual(set(d.icons), set(d.bt))
        rows = {k: b for _g, bs in d.rows.values() for k, b in bs.items()}
        self.assertEqual(set(d.row_icons), set(rows))
        names = {*d.icons.values(), *d.row_icons.values()}
        self.assertFalse([n for n in names if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
        b = d.bt["env"]
        self.assertEqual((b._small(b.value()), b.accessibleName()), ("", "Entorno, " + d.value("env")))
        self.assertEqual((B._over("#E4E886"), B._over("#8E98FF")), (B.INK, "#FFFFFF"))     # sobre un color claro, el toque va en oscuro
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            QTest.qWait(60)
            for part, tasks in (("scene", ("place",)), ("image", ("size", "quality"))):
                d.choose(part)
                for task in tasks:
                    if d.task != task:
                        d.press(task)
                    QTest.qWait(60)
                    self.assertFalse([k for k, x in (*d.bt.items(), *rows.items()) if x.isVisible() and x.width() < x.sizeHint().width()], (mode, task))
        self.sh.menus.input.set_mode("auto", emit=True)
        d.press("select")

    def test_every_task_opens_its_page(self):
        d = self.d
        for part, keys in (("scene", ("pieces", "lights", "materials", "env")), ("image", ("camera", "size", "focus", "expo", "output", "results"))):
            d.choose(part)
            for k in keys:
                if d.at != k:
                    d.press(k)
                QTest.qWait(30)
                self.assertEqual((d.at, d.part), (k, part))
                self.assertEqual([p for p, w in d.pages.items() if not w.isHidden()], [k])
        self.assertLessEqual(self.sh.minimumSizeHint().width(), 1366)

    def test_old_names_still_lead_to_their_page(self):
        for tab, page in (("light", "lights"), ("materials", "materials"), ("camera", "camera"), ("result", "results"), ("scene", "pieces")):
            self.v.ui.show_tab(tab)
            self.assertEqual((self.d.at, self.v.ui.tab), (page, tab))

    def test_place_and_ratio_rows(self):
        d, v = self.d, self.v
        d.press("place")
        self.assertEqual(v.tool(), "move")
        d.rows["place"][1]["scale"].click()
        self.assertEqual(v.tool(), "scale")
        self.assertFalse(d.rows["place"][0].isHidden())
        d.press("select")
        self.assertEqual(v.tool(), "select")
        d.choose("image")
        d.press("size")
        d.rows["size"][1]["1:1"].click()
        self.assertEqual(v.shot()["size"][0], v.shot()["size"][1])
        self.assertEqual(d.value("size"), "1:1")

    def test_plan_view_does_not_move_the_camera(self):
        v, d = self.v, self.d
        v.look_through(True)
        QTest.qWait(60)
        before = dict(v.shot()["view"])
        for k in ("top", "front", "iso"):
            d.look(k)
            QTest.qWait(40)
            self.assertFalse(v.through)
            self.assertEqual(v.shot()["view"], before)
        d.look("persp")
        self.assertTrue(v.through)
        self.assertEqual(v.shot()["view"], before)

    def test_frame_of_the_shot_is_never_covered(self):
        v, d = self.v, self.d
        v.look_through(True)
        d.sync()
        before = dict(v.shot()["view"])
        r = v.viewer.frame().toRect()
        self.assertTrue(d.free.contains(r), (d.free, r))
        self.assertEqual(v.shot()["view"], before)

    def test_more_menu(self):
        m = QMenu()
        self.d.fill_more(m)
        words = [a.text() for a in m.actions()]
        for w in ("Vistas", "Archivo", "Añadir"):
            self.assertIn(w, words)

    def test_off_is_as_before(self):
        self.f.set_on(False)
        QTest.qWait(200)
        self.assertIsNone(self.v.mc)
        self.assertEqual((self.v.viewer.clear, self.v.viewer.cube_off), ((0, 0), (0, 0)))
        self.v.ui.show_tab("scene")
        now = state(self.v.ui)
        self.assertEqual(now["m"], self.before["m"])
        for k, was in self.before["w"].items():
            self.assertEqual(now["w"][k][:4], was[:4])
        self.assertFalse(self.v.findChildren(QWidget, "mcPanel"))

    def test_la_tarjeta_de_empezar_va_vestida_y_vuelve(self):
        """Sin magenta con el marco encendido, con todo su texto a la vista; apagado, la de siempre."""
        import theme as T
        f = self.v.ui.empty
        css = f.styleSheet()
        self.assertIn(T.UI_TEXT, css)
        for pink in (T.ACCENT, T.VIOLET):
            self.assertNotIn(pink.lower(), css.lower())
        f.show()
        self.v.ui.place()
        pump()
        for b in f.findChildren(QPushButton):
            self.assertGreaterEqual(b.width(), b.fontMetrics().horizontalAdvance(b.text()) + 8, b.text())
        self.assertIn("Escena con la que empezar", [w.text() for w in f.findChildren(QLabel)])
        self.f.set_on(False)
        self.assertEqual((f.styleSheet(), f.width()), ("", 470))
        self.assertIn("ESCENA CON LA QUE EMPEZAR", [w.text() for w in f.findChildren(QLabel)])
        f.hide()


class RegisteredTest(unittest.TestCase):
    def test_env(self):
        self.assertIn("render", FT.ENVS)


if __name__ == "__main__":
    unittest.main()
