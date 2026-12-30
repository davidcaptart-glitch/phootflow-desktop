"""La ventana de MOTION: tocar el lienzo, la línea de tiempo, los paneles, deshacer, guardar, y dentro del programa con el marco nuevo."""
import os
import tempfile
import time
import unittest
from fractions import Fraction as F
from unittest import mock

import tests._qt_env  # noqa: F401

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

import motion.model as M
import motion.ops as O
import video_shell as VS
from motion.store import STORE
from motion.view import MotionView
from tests.shell_frame_case import FrameCase, pump


def drag(w, a, b, mods=Qt.NoModifier, drop=True):
    """Arrastrar de `a` a `b` (QPointF), en pasos."""
    def send(kind, p, bt, bts):
        QApplication.sendEvent(w, QMouseEvent(kind, p, w.mapToGlobal(p), bt, bts, mods))
    send(QMouseEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton)
    for i in (.3, .7, 1):
        send(QMouseEvent.MouseMove, a + (b - a) * i, Qt.NoButton, Qt.LeftButton)
    if drop:
        send(QMouseEvent.MouseButtonRelease, b, Qt.LeftButton, Qt.NoButton)


class View(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.cfg = tempfile.mkdtemp()
        v = self.v = MotionView(self.cfg)
        v.resize(1500, 900)
        v.show()
        c = v.act("Forma", O.add_shape, "rect", F(0), fill="#FF0000")
        v.act("Sitio", O.set_content, c["id"], w=400, h=200)
        self.id = c["id"]
        v.tl.choose([self.id])
        QTest.qWait(20)

    def tearDown(self):
        self.v.close()

    @property
    def c(self):
        return M.find(self.v.doc, self.id)

    def steps(self):
        return len(self.v.hist.undo_stack)

    # ------------------------------------------------------------- lienzo
    def test_drag_moves_and_the_magnet_finds_the_centre(self):
        s, n = self.v.stage, self.steps()
        mid = s.to_view(960, 540)
        drag(s, mid, mid + QPointF(100, 60), Qt.ControlModifier)
        x, y = self.c["base"]["pos"]
        self.assertAlmostEqual(x, 960 + 100 / s.scale(), 3)
        self.assertAlmostEqual(y, 540 + 60 / s.scale(), 3)
        self.assertEqual(self.steps(), n + 1)
        a = s.to_view(x, y)
        drag(s, a, s.to_view(960, 540) + QPointF(5, -4))             # cerca del centro: se pega
        self.assertEqual([round(q, 6) for q in self.c["base"]["pos"]], [960, 540])
        self.v.undo()
        self.assertAlmostEqual(self.c["base"]["pos"][0], x, 3)

    def test_a_chosen_text_is_grabbed_between_its_words(self):
        """El hueco entre dos palabras es del texto elegido, también con una forma debajo; un dedo coge desde más lejos."""
        from motion import stage as MS
        v, s = self.v, self.v.stage
        v.new_text("Costa Brava")
        t = v.tl.sel[0]
        x, y = M.find(v.doc, t)["base"]["pos"]
        gap = next(s.to_view(x + k, y) for k in range(-300, 300, 6) if v.painter.hit(v.doc, v.player.t, x + k, y, 0) == self.id)
        self.assertEqual(s.hit(gap), ("body", t))
        a = gap
        drag(s, a, a + QPointF(0, 120), Qt.ControlModifier)
        self.assertGreater(M.find(v.doc, t)["base"]["pos"][1], y + 50)
        v.undo()
        out = s.to_view(x, y + 95)                                    # fuera del texto manda lo que se ve
        self.assertEqual(s.hit(out), ("body", self.id))
        v.tl.choose([self.id])
        QTest.qWait(20)
        far = s.spots()[2] + QPointF(16, 16)
        self.assertIsNone(s.hit(far))
        with mock.patch.object(MS, "reach", return_value=1.8):
            self.assertEqual(s.hit(far)[0], "spot")

    def test_corner_and_turn(self):
        s = self.v.stage
        sp, mid = s.spots(), s.to_view(960, 540)
        drag(s, sp[2], mid + (sp[2] - mid) * 1.5)
        self.assertAlmostEqual(self.c["base"]["size"], 1.5)
        sp = s.spots()
        up = sp["turn"] - mid
        drag(s, sp["turn"], mid + QPointF(-up.y() + 3, up.x()))      # un cuarto de vuelta, y el imán lo clava
        self.assertAlmostEqual(self.c["base"]["rot"], 90)

    def test_with_points_touching_puts_one(self):
        v = self.v
        v.toggle_key("pos")
        v.player.seek(2)
        s, a = v.stage, v.stage.to_view(960, 540)
        drag(s, a, a + QPointF(150, 0), Qt.ControlModifier)
        self.assertEqual([k["t"] for k in self.c["keys"]["pos"]], [0, 2])
        self.assertEqual(self.c["keys"]["pos"][0]["v"], [960, 540])
        line, ks = s.path()
        self.assertEqual((len(line), len(ks)), (2, 2))
        v.player.seek(1)                                              # y el rombo del recorrido se arrastra
        q = s.path()[1][1][1]
        drag(s, q, q + QPointF(0, 80), Qt.ControlModifier)
        self.assertGreater(self.c["keys"]["pos"][1]["v"][1], 600)
        self.assertEqual(len(self.c["keys"]["pos"]), 2)

    def test_escape_leaves_it_as_it_was(self):
        s, n = self.v.stage, self.steps()
        a = s.to_view(960, 540)
        drag(s, a, a + QPointF(90, 0), drop=False)
        self.assertNotEqual(self.c["base"]["pos"], [960, 540])
        self.v._esc()
        self.assertEqual((self.c["base"]["pos"], self.steps()), ([960, 540], n))

    def test_a_group_is_one_thing_and_double_click_goes_in(self):
        v = self.v
        b = v.act("Otra", O.add_shape, "ellipse", F(0))["id"]
        v.act("Sitio", O.set_value, b, "pos", 0, [1500, 540])
        v.tl.choose([self.id, b])
        v.group()
        g = v.tl.sel[0]
        v.tl.choose([])
        s = v.stage
        QTest.mouseClick(s, Qt.LeftButton, pos=s.to_view(1500, 540).toPoint())
        self.assertEqual(v.tl.sel, [g])
        QTest.mouseDClick(s, Qt.LeftButton, pos=s.to_view(1500, 540).toPoint())
        self.assertEqual((v.tl.sel, g in v.tl.opened), ([b], True))
        v.show_page("")
        v._esc()
        self.assertEqual(v.tl.sel, [g])
        v.ungroup()
        self.assertEqual({c["parent"] for c in v.doc["layers"]}, {""})
        QTest.mouseClick(s, Qt.LeftButton, pos=s.to_view(100, 1000).toPoint())
        self.assertEqual(v.tl.sel, [])

    # ------------------------------------------------------------- línea de tiempo
    def test_bars_and_points_in_time(self):
        v, tl = self.v, self.v.tl
        tl.set_time(F(0), False)
        _c, _k, _d, y, h = tl.rows()[0]
        r = tl.bar(self.c, y, h)
        drag(tl, r.center(), r.center() + QPointF(tl.scale, 0), Qt.ControlModifier)
        self.assertEqual(self.c["start"], 1)
        r = tl.bar(self.c, y, h)
        drag(tl, QPointF(r.right() - 2, r.center().y()), QPointF(r.right() - 2 - tl.scale, r.center().y()), Qt.ControlModifier)
        self.assertEqual(self.c["dur"], 3)
        v.player.seek(1)
        v.toggle_key("rot")
        self.assertTrue(v.tl.key)
        row = next(q for q in tl.rows() if q[1] == "rot")
        y = row[3] + row[4] / 2
        QTest.mouseDClick(tl, Qt.LeftButton, pos=QPoint(round(tl.x(2)), int(y)))
        self.assertEqual([k["t"] for k in self.c["keys"]["rot"]], [0, 1])
        drag(tl, QPointF(tl.x(2), y), QPointF(tl.x(3), y), Qt.ControlModifier)
        self.assertEqual([k["t"] for k in self.c["keys"]["rot"]], [0, 2])
        self.assertEqual((tl.key[2], v.player.t), (3, 3))
        v.remove()                                                    # con un punto elegido, Supr quita el punto
        self.assertEqual(len(self.c["keys"]["rot"]), 1)

    def test_a_finger_catches_a_bar_end_from_further(self):
        from motion import timeline as MT
        tl = self.v.tl
        c, k, _d, y, h = next(r for r in tl.rows() if not r[1])
        p = QPointF(tl.bar(c, y, h).right() - 14, y + h / 2)
        self.assertEqual(tl.hit(p)[0], "body")
        with mock.patch.object(MT, "reach", return_value=1.8):
            self.assertEqual(tl.hit(p)[0], "right")

    def test_eye_and_order(self):
        v, tl = self.v, self.v.tl
        b = v.act("Otra", O.add_shape, "star", F(0))["id"]
        self.assertEqual(tl.rows()[0][0]["id"], b)                    # la de encima, arriba
        y = tl.rows()[0][3] + 10
        QTest.mouseClick(tl, Qt.LeftButton, pos=QPoint(190, int(y)))
        self.assertTrue(M.find(v.doc, b)["hidden"])
        v.tl.choose([self.id])
        v.raise_layer(1)
        self.assertEqual(tl.rows()[0][0]["id"], self.id)

    # ------------------------------------------------------------- paneles
    def test_moves_panel(self):
        v = self.v
        v.press("move")
        self.assertFalse(v.cards["letters"].isEnabled())              # no es un texto
        v.cards["slide"].click()
        self.assertTrue(v.player.playing)                             # se ve al momento
        v.player.stop()
        self.assertEqual((self.c["moves"]["in"]["kind"], v.bt["move"].value()), ("slide", "Deslizar"))
        n = self.steps()
        for x, final in ((.9, False), (1.1, False), (1.2, True)):
            v.rows["mdur"].changed.emit(x, final)
        self.assertEqual((self.c["moves"]["in"]["dur"], self.steps()), (1.2, n + 1))
        v.eases.b["bounce"].click()
        self.assertEqual((self.c["moves"]["in"]["ease"], v.l_curve.text()), ("bounce", "Curva · Rebote"))
        v.curve._put(0, .2, .9, True)
        self.assertEqual(self.c["moves"]["in"]["ease"][:2], [.2, .9])
        v.seg.b["loop"].click()
        v.cards["grow"].click()
        v.player.stop()
        self.assertFalse(v.curve.isVisible())
        self.assertTrue(v.amount[("loop", "grow")].isVisible())
        v.b_nomove.click()
        self.assertEqual(set(self.c["moves"]), {"in"})

    def test_written_values_and_curve_between_points(self):
        v = self.v
        v.press("keys")
        for e, text in zip(v.vals["pos"], ("300", "125,5 px")):
            e.setFocus()
            e.selectAll()
            QTest.keyClicks(e, text)
            e.editingFinished.emit()
        self.assertEqual(self.c["base"]["pos"], [300, 125.5])
        e = v.vals["op"][0]
        e.selectAll()
        QTest.keyClicks(e, "nada")
        e.editingFinished.emit()
        self.assertEqual((self.c["base"]["op"], e.text()), (1, "100 %"))
        v.diamonds["op"].click()
        v.player.seek(1)
        e.selectAll()
        QTest.keyClicks(e, "50")
        e.editingFinished.emit()
        self.assertEqual([k["v"] for k in self.c["keys"]["op"]], [1, .5])
        v.tl.choose_key(self.id, "op", F(0))
        v.press("ease")
        v.keases.b["linear"].click()
        self.assertEqual((self.c["keys"]["op"][0]["ease"], v.bt["ease"].value()), ("linear", "Recta"))
        v.tl.choose_key(self.id, "op", F(1))
        self.assertFalse(v.kcurve.isVisible())                        # el último no va a ningún sitio

    def test_text_is_written_in_one_step(self):
        v = self.v
        v.press("text")
        self.assertEqual((v.open_page, v._kind()), ("text", "text"))
        n, c = self.steps(), v.one()["id"]
        v.text.selectAll()
        QTest.keyClicks(v.text, "Hola")
        self.assertEqual((M.find(v.doc, c)["content"]["text"], self.steps()), ("Hola", n + 1))
        v.rows["font"].changed.emit(200, True)
        self.assertEqual(M.find(v.doc, c)["content"]["size"], 200)
        v.tl.choose([self.id])
        self.assertEqual(v.open_page, "shape")

    def test_photos_are_linked_and_a_bad_one_is_told(self):
        from PySide6.QtGui import QImage
        v, d = self.v, tempfile.mkdtemp()
        good, bad = os.path.join(d, "a.png"), os.path.join(d, "b.png")
        im = QImage(300, 200, QImage.Format_RGB32)
        im.fill(0x00FF00)
        im.save(good)
        open(bad, "w").close()
        v.bring([good, bad])
        end = time.time() + 20
        while v.reading is not None and time.time() < end:
            QApplication.processEvents()
        c = v.one()
        self.assertEqual(c["content"].get("path"), good, (v.ready, v._said, v.reading))
        self.assertAlmostEqual(c["w"] / c["h"], 1.5, 2)
        self.assertIn("b.png", v.l_notice.text())
        r = v.stage.picture()
        self.assertEqual(v.im.pixelColor(int(r.width() / 2), int(r.height() / 2)).green(), 255)
        v._said = None
        v._notices()
        self.assertNotIn("a.png", v.l_notice.text())
        os.rename(good, good + ".fuera")                  # se la llevan de su sitio con la animación abierta
        v.look()
        self.assertIn("a.png", v.l_notice.text())

    def test_what_is_put_between_two_pictures_is_seen(self):
        v = self.v
        v.player.t = F(7, 10)                             # al parar una muestra podía quedar entre dos imágenes
        v.new_shape("ellipse")
        self.assertTrue(M.on_air(v.one(), v.player.t))

    # ------------------------------------------------------------- lo demás
    def test_the_whole_view_keeps_nothing_hidden(self):
        """A cada tamaño, el lienzo no queda debajo del panel ni de la línea de tiempo."""
        v = self.v
        for w, h in ((1500, 900), (980, 620)):
            v.resize(w, h)
            for k in ("move", "keys", "time"):
                v.show_page(k)
                QTest.qWait(10)
                self.assertFalse(v.stage.geometry().intersects(v.panel.geometry()))
                self.assertFalse(v.line.geometry().intersects(v.panel.geometry()))
                self.assertLess(v.stage.geometry().bottom(), v.line.y())

    def test_play_stops_at_the_end(self):
        v = self.v
        v.act("Corta", O.trim, self.id, "right", F(-19, 5))
        v.player.seek(0)
        v.player.toggle()
        for _ in range(100):
            QTest.qWait(10)
            if not v.player.playing:
                break
        self.assertEqual(v.player.t, v.player.last())

    def test_saved_and_open_again(self):
        v = self.v
        v.act("Nombre", lambda d: d.update(name="Rótulo"))
        self.assertTrue(v.save())
        path = v.path
        v.new_doc()
        self.assertTrue(v.fresh and v.start.isVisible())
        self.assertTrue(v.open_path(path))
        self.assertEqual((v.doc["name"], len(v.doc["layers"])), ("Rótulo", 1))
        m = QMenu()
        v.fill_name(m)
        self.assertIn("Medida", [a.text() for a in m.actions()])
        v.act("Medida", O.set_size, 1080, 1920)
        r = v.stage.picture()
        self.assertAlmostEqual(r.width() / r.height(), 9 / 16, 2)
        v.close()
        self.assertEqual(STORE.load(self.cfg, v.doc["id"])["w"], 1080)


class Frame(FrameCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {VS.ENV_VAR: "1"})
        cls.env.start()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.env.stop()
        VS.turn(False)

    def test_in_the_frame(self):
        self.assertTrue(self.sh.switch("motion"))
        v = self.sh.made("motion")
        v.new_text("Marea Alta")
        v.show_page("")
        f = self.on()
        f.set_environment("PF-VID")
        self.sh.switch("motion")
        QTest.qWait(120)
        d = v.mc
        self.assertEqual([k for k, b in f.bar.buttons_.items() if not b.isHidden()], ["video", "motion", "podcast"])
        self.assertFalse(any(g.isVisible() for g in (v.left, v.right, v.low, v.bar, v.panel)))
        d.press("move")
        QTest.qWait(80)
        self.assertTrue(d.panel.isVisible() and v.cards["letters"].isVisible())
        self.assertFalse(v.stage.geometry().intersects(d.panel.geometry()))
        self.assertLess(v.line.geometry().right(), d.panel.x())
        self.assertEqual(d.value("bg"), "Transparente")
        self.assertTrue(d.can_undo())
        d.undo()
        self.assertTrue(v.fresh)
        d.close()
        f.set_on(False)
        pump()
        self.assertTrue(v.bar.isVisible() and v.mc is None)
        self.sh.switch("events")


class Off(FrameCase):
    """Apagado (como viene de fábrica), MOTION no se nombra en ningún sitio."""
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ)
        cls.env.start()
        os.environ.pop(VS.ENV_VAR, None)
        VS.turn(False)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.env.stop()

    def names_nothing(self, where, texts):
        texts = [str(t) for t in texts]
        self.assertTrue(texts, where)
        bad = [t for t in texts if "motion" in t.lower() or ".pfmotion" in t.lower()]
        self.assertEqual(bad, [], where)

    def test_nowhere(self):
        import shell_open as SO
        import shell_panes as SP
        import shell_welcome as SW
        import ui as UI
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QAbstractButton, QLabel
        sh = self.sh
        self.assertFalse(VS.on())
        self.names_nothing("carril", sh.env_btn)
        seen = []
        with mock.patch.object(UI, "CommandPalette", lambda _p, acts: seen.extend(acts) or mock.Mock()):
            sh.command_palette()
        self.names_nothing("Ctrl+K", [a[1] for a in seen])
        for q in ("motion", "animar un logo", "rótulo animado"):
            self.names_nothing("bienvenida: " + q, [*SW.search(q), "nada"])
        self.names_nothing("destinos", (SO.ENVS, SP.ENVS, SP.CHOICES))
        sh.switch("motion")                                           # apagado, quien lo pida se queda en Events
        self.assertEqual(sh.env, "events")
        self.assertIsNone(sh.made("motion"))

        def words():
            return [w.text() + " " + w.toolTip() for k in (QAbstractButton, QLabel) for w in sh.findChildren(k)] + [a.text() for a in sh.findChildren(QAction)]
        self.names_nothing("ventana de siempre", words())
        f = self.on()
        self.names_nothing("marco nuevo", words())
        self.names_nothing("marco: módulos", f.bar.buttons_)
        self.names_nothing("marco: Ctrl+K", f._palette())
        self.assertNotIn("PF-VID", f.env_rows if hasattr(f, "env_rows") else ())


if __name__ == "__main__":
    unittest.main()
