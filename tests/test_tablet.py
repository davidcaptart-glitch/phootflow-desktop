"""La tablet como pantalla y lápiz (D-416), con una tablet simulada en este PC. Sin fotos, sin red y sin adb de verdad."""
import tests._qt_env  # noqa: F401  (antes que Qt)

import http.client
import socket
import subprocess
import time
import unittest
from unittest import mock

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPointingDevice
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QHBoxLayout, QListWidget, QMenu, QPushButton, QVBoxLayout, QWidget)

import tablet_core as TC
import tablet_ui as TU
from tests.tablet_client import TabletClient

app = tests._qt_env.app()


def until(fn, s=8.0):
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        if fn():
            return True
        time.sleep(.002)
    return False


class Pad(QWidget):
    """Un lienzo que quiere el lápiz."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(400, 400)
        self.setMouseTracking(True)
        self.got, self.pm, self.was = [], QPixmap(1600, 1100), None
        self.pm.fill(QColor("#101418"))

    def tabletEvent(self, e):
        self.got.append((e.type(), e.position(), e.pressure(), e.xTilt(), e.pointerType(), e.button(), e.buttons()))
        if e.buttons() & Qt.LeftButton and self.was is not None:
            p = QPainter(self.pm)
            p.setPen(QPen(QColor("#F50D8A"), 1 + e.pressure() * 20, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(self.was, e.position())
            p.end()
            self.update()
        self.was = e.position()
        e.accept()

    def paintEvent(self, _e):
        QPainter(self).drawPixmap(0, 0, self.pm)


class Old(QWidget):
    """Un lienzo que solo sabe de ratón, con su rueda para ampliar."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 300)
        self.setMouseTracking(True)
        self.got = []

    def _add(self, n, e):
        self.got.append((n, e.position(), e.button(), e.buttons()))

    def mousePressEvent(self, e): self._add("press", e)
    def mouseMoveEvent(self, e): self._add("move", e)
    def mouseReleaseEvent(self, e): self._add("release", e)
    def mouseDoubleClickEvent(self, e): self._add("double", e)
    def wheelEvent(self, e): self.got.append(("wheel", e.angleDelta().y()))
    def contextMenuEvent(self, e): self.got.append(("menu",))


class Main(QWidget):
    def __init__(self):
        super().__init__()
        h = QHBoxLayout(self)
        self.pad, self.old, self.b, self.combo, self.list = Pad(), Old(), QPushButton("Clic"), QComboBox(), QListWidget()
        self.combo.addItems(["uno", "dos", "tres"])
        self.list.addItems([str(i) for i in range(200)])
        self.clicks = []
        self.b.clicked.connect(lambda: self.clicks.append(1))
        h.addWidget(self.pad, 1)
        v = QVBoxLayout()
        for w in (self.old, self.b, self.combo, self.list):
            v.addWidget(w)
        h.addLayout(v)
        self.resize(1200, 800)


class FakeAdb:
    def __init__(self, devices="ABC\tdevice", running=False):
        self.calls, self.devices, self.on = [], devices, running

    def __call__(self, a, **_kw):
        self.calls.append(a[1:])
        out = "List of devices attached\n" + self.devices + "\n" if a[1] == "devices" else ""
        return subprocess.CompletedProcess(a, 0, out.encode(), b"")

    def adb(self):
        return TC.Adb("adb", run=self, running=lambda: self.on)


class Base(unittest.TestCase):
    def setUp(self):
        self.w = Main()
        self.w.show()
        app.processEvents()
        p = mock.patch.object(TC, "PORT", 0)                # cualquier puerto libre
        p.start()
        self.addCleanup(p.stop)
        real = TC.Link
        q = mock.patch.object(TC, "Link", lambda on, address: real(on, address, 0))
        q.start()
        self.addCleanup(q.stop)
        self.f = FakeAdb()
        self.t = TU.Tablet(self.w, adb=self.f.adb(), look=lambda a: {"public": False, "wall": "ok"}, address=lambda: "127.0.0.2")
        self.cs = []
        self.addCleanup(self._end)

    def _end(self):
        for c in self.cs:
            c.close()
        self.t.close()
        for w in QApplication.topLevelWidgets():
            w.close()
        app.processEvents()

    def client(self, key=None, **kw):
        c = TabletClient(self.t.link.port, key or self.t.link.token, **kw)
        self.cs.append(c)
        return c

    def join(self, **kw):
        self.t.cable()
        self.assertTrue(until(lambda: self.t.state == self.t.WAIT))
        c = self.client(**kw)
        self.assertTrue(until(lambda: self.t.state == self.t.ASK))
        self.t.accept(True)
        self.assertTrue(until(lambda: c.pic is not None and self.t.state == self.t.ON))
        return c

    def n(self, w, dx=0, dy=0):
        """El centro de un control, en 0..1 de la imagen."""
        p, r = w.mapToGlobal(w.rect().center() + QPoint(dx, dy)), self.t.screen.rect
        return (p.x() - r.x()) / (r.width() - 1), (p.y() - r.y()) / (r.height() - 1)

    def idle(self, s=.15):
        until(lambda: False, s)


class Pairing(Base):
    def test_off_until_asked(self):
        self.assertIsNone(self.t.link)
        self.assertEqual(self.t.state, "off")

    def test_same_number_and_accept(self):
        self.t.cable()
        until(lambda: self.t.state == "wait")
        c = self.client()
        self.assertTrue(until(lambda: self.t.state == "ask" and c.said("wait")))
        self.assertEqual(c.said("wait")["n"], self.t.ask[0])
        self.idle()
        self.assertIsNone(c.pic)                            # sin aceptar no sale ni un píxel
        c.pen("down", *(.2, .5))
        self.idle()
        self.assertEqual(self.w.pad.got, [])                # ni entra nada

    def test_refused_gets_new_code(self):
        self.t.cable()
        until(lambda: self.t.state == "wait")
        was = self.t.link.token
        c = self.client()
        until(lambda: self.t.state == "ask")
        self.t.accept(False)
        self.assertTrue(until(lambda: self.t.link.token != was and c.said("no")))
        self.assertEqual(self.t.state, "wait")

    def test_code_works_once(self):
        c = self.join()
        d = self.client()
        self.assertTrue(until(lambda: d.said("no")))
        self.assertIsNone(d.pic)
        self.assertEqual(self.t.state, "on")
        self.assertFalse(c.closed)

    def test_comes_back_with_its_key(self):
        c = self.join()
        key = c.said("ok")["k"]
        c.close()
        self.assertTrue(until(lambda: self.t.state == "lost"))
        d = self.client(key)
        self.assertTrue(until(lambda: self.t.state == "on" and d.pic is not None))

    def test_close_ends_everything(self):
        c = self.join()
        port, key = self.t.link.port, c.said("ok")["k"]
        self.assertGreater(len(key), 40)
        self.t.close()
        self.assertTrue(until(lambda: c.closed))
        self.assertIsNotNone(c.said("bye"))

        def dead():
            try:
                socket.create_connection(("127.0.0.1", port), .5).close()
                return False
            except OSError:
                return True
        self.assertTrue(until(dead))
        self.assertTrue(until(lambda: ["-s", "ABC", "reverse", "--remove", f"tcp:{port}"] in self.f.calls and ["kill-server"] in self.f.calls))

    def test_other_pages_and_names_out(self):
        self.t.cable()
        until(lambda: self.t.state == "wait")
        p, tok = self.t.link.port, self.t.link.token
        self.assertEqual(self.client(origin="http://otra.example").status, 400)
        self.assertEqual(self.client(host="otra.example").status, 404)
        for path, host, want in ((f"/t/{tok}", f"localhost:{p}", 200), ("/t/otra", f"localhost:{p}", 404), ("/", f"localhost:{p}", 404), (f"/t/{tok}", "x", 404)):
            h = http.client.HTTPConnection("127.0.0.1", p, timeout=5)
            h.request("GET", path, headers={"Host": host})
            self.assertEqual(h.getresponse().status, want, (path, host))
            h.close()

    def test_guessing_closes(self):
        self.t.cable()
        until(lambda: self.t.state == "wait")
        for _ in range(TC.BAD):
            if self.t.link is None:
                break
            c = self.client("x" * 24)
            until(lambda: c.closed or self.t.link is None)
        self.assertTrue(until(lambda: self.t.link is None))
        self.assertEqual(self.t.why, "bad")

    def test_code_expires(self):
        self.t.cable()
        until(lambda: self.t.state == "wait")
        self.t.link.born -= TC.TOKEN_LIFE + 1
        self.assertTrue(until(lambda: self.t.state == "off"))
        self.assertEqual(self.t.why, "old")

    def test_public_network_refused(self):
        self.t._look = lambda a: {"public": True}
        self.t.wifi()
        self.assertTrue(until(lambda: self.t.state == "off"))
        self.assertEqual((self.t.why, self.t.link), ("public", None))

    def test_only_private_addresses(self):
        with self.assertRaises(ValueError):
            TC.Link(lambda *_a: None, "8.8.8.8")

    def test_wifi(self):
        self.t.wifi()
        self.assertTrue(until(lambda: self.t.state == "wait"))
        self.assertIn("127.0.0.2", self.t.link.url())
        self.assertEqual(self.f.calls, [])

    def test_cable_words(self):
        for dev, want in (("", "none"), ("ABC\tunauthorized", "allow"), ("A\tdevice\nB\tdevice", "many"), ("emulator-5554\tdevice", "none")):
            f = FakeAdb(dev, running=True)
            a = f.adb()
            self.assertEqual(a.connect(5, "u"), want)
            a.close()
            self.assertNotIn(["kill-server"], f.calls)      # adb ya estaba en marcha: no se para

    def test_first_time_steps_and_goes_on_alone(self):
        self.f.devices = ""
        p = TU.Panel(self.t, self.w)
        p.show()
        with mock.patch.object(TU, "LOOK_AGAIN", 30):
            self.t.cable()
            self.assertTrue(until(lambda: self.t.why == "none"))
            self.assertIn("Número de compilación", p.info.text())
            self.assertFalse(p.qr.isVisible())
            self.f.devices = "ABC\tunauthorized"
            self.assertTrue(until(lambda: self.t.why == "allow"))
            self.f.devices = "ABC\tdevice"
            self.assertTrue(until(lambda: self.t.state == "wait" and not self.t.why))
            self.assertTrue(p.qr.isVisible())
            self.assertTrue(any("android.intent.action.VIEW" in c for c in self.f.calls))
            n = len(self.f.calls)
            self.idle(.3)
            self.assertEqual(len(self.f.calls), n)          # ya no sigue buscando
            self.t.close()
            self.assertEqual(self.t.state, "off")

    def test_garbage(self):
        c = self.join()
        for m in ({"t": "pen"}, {"t": "pen", "k": "down", "a": [["x", None]]}, {"t": "two", "k": "move", "a": [1e999, 0]}, {"t": "one", "a": 3}, {"t": "tap", "a": [{}]}):
            c.send(**m)
        c.pen("down", 5, -7)                                # fuera: se queda en el borde de PhootFlow
        c.pen("up", 5, -7)
        self.idle()
        self.assertEqual(self.t.state, "on")


class Picture(Base):
    def near(self, c):
        a = self.t.screen.grab()[..., :3].astype(int)
        return c.pic.shape == a.shape and np.abs(a - c.pic.astype(int)).mean() < 2.5

    def test_same_picture(self):
        c = self.join()
        self.assertTrue(until(lambda: self.near(c)))

    def test_only_what_changes(self):
        c = self.join()
        self.idle(.8)
        n, full = len(c.sizes), c.sizes[0]
        self.w.b.setText("Otro")
        self.assertTrue(until(lambda: len(c.sizes) > n))
        self.assertLess(c.sizes[n], full / 3)
        self.idle(.8)
        n = len(c.sizes)
        self.idle(.6)
        self.assertEqual(len(c.sizes), n)                   # quieta no manda nada

    def test_dialog_and_menu_in_picture_nothing_else(self):
        c = self.join()
        d = QDialog(self.w)
        d.resize(300, 200)
        d.size = d.width = None                             # como «Recortar el equipo», que llama `size` a otra cosa
        d.setStyleSheet("background: #00ff00")
        other = QWidget()                                   # otra ventana del programa que no va encima: no se manda
        other.setStyleSheet("background: #ff0000")
        other.resize(300, 200)
        other.show()
        d.show()
        green = lambda: ((c.pic[..., 1] > 240) & (c.pic[..., 0] < 20) & (c.pic[..., 2] < 20)).sum()  # noqa: E731
        self.assertTrue(until(lambda: green() > 300 * 200 * .9))
        self.assertEqual(((c.pic[..., 2] > 240) & (c.pic[..., 0] < 20) & (c.pic[..., 1] < 20)).sum(), 0)
        d.close()
        self.assertTrue(until(lambda: green() == 0))

    def test_fits_the_tablet(self):
        c = self.join(size=(600, 400))
        self.assertLessEqual(c.pic.shape[1], 600)
        self.assertLessEqual(c.pic.shape[0], 400)

    def test_window_takes_the_shape_and_returns(self):
        c = self.join(size=(800, 500))
        self.w.setMinimumSize(100, 100)
        was = self.w.geometry()
        c.send(t="fit")
        self.assertTrue(until(lambda: self.w.geometry() != was))
        self.assertAlmostEqual(self.w.width() / self.w.height(), 1.6, delta=.12)
        self.t.close()
        self.assertEqual(self.w.geometry(), was)

    def test_slow_link_lowers_quality(self):
        c = self.join(slow=.15)
        for i in range(12):
            self.w.b.setText(str(i))
            self.idle(.12)
        self.assertGreater(self.t.link.stream.level, 0)
        self.assertLessEqual(len(self.t.link.stream.way), TC.MOST)
        self.assertFalse(c.closed)

    def test_rects_cover_exactly(self):
        rng = np.random.default_rng(1)
        for _ in range(30):
            m = rng.random((11, 17)) < .4
            b = np.zeros(m.shape, int)
            for x, y, w, h in TC.rects(m):
                b[y:y + h, x:x + w] += 1
            self.assertTrue((b == m).all())


class Pen(Base):
    def test_pressure_tilt_and_place(self):
        c = self.join()
        x, y = self.n(self.w.pad)
        c.pen("down", x, y, .25, 30, -20)
        c.pen("move", x + .02, y, .8, 30, -20)
        c.pen("up", x + .02, y, 0)
        self.assertTrue(until(lambda: any(g[0] == QEvent.TabletRelease for g in self.w.pad.got)))
        g = self.w.pad.got
        self.assertEqual([a[0] for a in g], [QEvent.TabletPress, QEvent.TabletMove, QEvent.TabletRelease])
        self.assertAlmostEqual(g[0][2], .25, 3)
        self.assertAlmostEqual(g[1][2], .8, 3)
        self.assertEqual((g[0][3], g[0][4]), (30, QPointingDevice.PointerType.Pen))
        self.assertLess((g[0][1] - QPointF(self.w.pad.rect().center())).manhattanLength(), 2)

    def test_eraser(self):
        c = self.join()
        c.pen("down", *self.n(self.w.pad), b=33, e=1)
        self.assertTrue(until(lambda: self.w.pad.got))
        self.assertEqual(self.w.pad.got[0][4], QPointingDevice.PointerType.Eraser)

    def test_pressure_reaches_the_common_input(self):
        from draw.qt_input import TabletInput
        seen = []
        ti = TabletInput()
        self.w.pad.tabletEvent = lambda e: (seen.append(ti.pressure(e)), e.accept())
        c = self.join()
        x, y = self.n(self.w.pad)
        c.pen("down", x, y, .2)
        c.pen("move", x, y, .9)
        self.assertTrue(until(lambda: len(seen) > 1))
        self.assertLess(seen[0], seen[1] - .3)

    def test_mouse_when_not_wanted(self):
        c = self.join()
        x, y = self.n(self.w.old)
        c.pen("down", x, y)
        c.pen("move", x + .01, y)
        c.pen("up", x + .01, y)
        self.assertTrue(until(lambda: any(g[0] == "release" for g in self.w.old.got)))
        g = [a for a in self.w.old.got]
        self.assertEqual([a[0] for a in g], ["press", "move", "release"])
        self.assertEqual((g[0][2], g[1][3], g[2][3]), (Qt.LeftButton, Qt.LeftButton, Qt.NoButton))

    def test_barrel_is_right_button(self):
        c = self.join()
        c.pen("down", *self.n(self.w.old), b=2)
        c.pen("up", *self.n(self.w.old), b=0)
        self.assertTrue(until(lambda: ("menu",) in self.w.old.got))

    def test_buttons_and_lists(self):
        c = self.join()
        for k in ("down", "up"):
            c.pen(k, *self.n(self.w.b))
        self.assertTrue(until(lambda: self.w.clicks))
        for k in ("down", "up"):
            c.pen(k, *self.n(self.w.combo))
        self.assertTrue(until(lambda: QApplication.activePopupWidget() is not None))
        v = self.w.combo.view()
        self.idle(.6)
        r = v.visualRect(v.model().index(2, 0)).center()
        p, s = v.viewport().mapToGlobal(r), self.t.screen.rect
        for k in ("hover", "down", "up"):
            c.pen(k, (p.x() - s.x()) / (s.width() - 1), (p.y() - s.y()) / (s.height() - 1))
        self.assertTrue(until(lambda: self.w.combo.currentIndex() == 2))
        c.pen("down", *self.n(self.w.pad))                  # el primer trazo después de una lista no se pierde
        self.assertTrue(until(lambda: self.w.pad.got))

    def test_menu_that_blocks(self):
        """Un clic que abre un menú con `exec()` no atasca lo que llega después."""
        picked = []

        def menu():
            m = QMenu(self.w)
            m.addAction("Una", lambda: picked.append(1))
            m.exec(self.w.mapToGlobal(QPoint(300, 300)))
        self.w.b.clicked.connect(menu)
        c = self.join()
        c.pen("down", *self.n(self.w.b))
        c.pen("up", *self.n(self.w.b))
        import threading

        def pick():
            time.sleep(.5)
            m = QApplication.activePopupWidget()
            if m is not None:
                p, s = m.mapToGlobal(m.rect().center()), self.t.screen.rect
                for k in ("hover", "down", "up"):
                    c.pen(k, (p.x() - s.x()) / (s.width() - 1), (p.y() - s.y()) / (s.height() - 1))
        threading.Thread(target=pick, daemon=True).start()
        self.assertTrue(until(lambda: picked))

    def test_modal_blocks_what_is_behind(self):
        c = self.join()
        d = QDialog(self.w)
        d.setModal(True)
        d.resize(200, 100)
        d.show()
        self.idle()
        c.pen("down", *self.n(self.w.b))
        c.pen("up", *self.n(self.w.b))
        self.idle()
        self.assertEqual(self.w.clicks, [])

    def test_lost_in_the_middle_lifts(self):
        c = self.join()
        c.pen("down", *self.n(self.w.pad))
        self.assertTrue(until(lambda: self.w.pad.got))
        c.close()
        self.assertTrue(until(lambda: self.t.state == "lost"))
        self.assertEqual(self.w.pad.got[-1][0], QEvent.TabletRelease)

    def test_window_gone_in_the_middle(self):
        c = self.join()
        d = QDialog(self.w)
        d.setAttribute(Qt.WA_DeleteOnClose)
        d.resize(300, 200)
        d.show()
        self.idle()
        c.pen("down", *self.n(d))
        self.idle(.05)
        d.close()
        self.idle(.05)
        c.pen("move", .5, .5)
        c.pen("up", .5, .5)
        self.idle()
        self.assertEqual(self.t.state, "on")
        c.pen("down", *self.n(self.w.pad))
        self.assertTrue(until(lambda: self.w.pad.got))


    def test_does_not_restyle_the_app(self):
        """El modo de entrada automático rehace el estilo entero (segundos): con la tablet no se toca."""
        from input_auto import AutoInput
        a, said = AutoInput(), []
        a.detected.connect(said.append)
        app.installEventFilter(a)
        self.addCleanup(app.removeEventFilter, a)
        c = self.join()
        c.pen("down", *self.n(self.w.pad))
        c.pen("up", *self.n(self.w.pad))
        self.assertTrue(until(lambda: len(self.w.pad.got) > 1))
        self.idle()
        self.assertEqual((a.active, said), ("mouse", []))


class Fingers(Base):
    def test_tap(self):
        c = self.join()
        c.send(t="tap", a=self.n(self.w.b), b=1)
        self.assertTrue(until(lambda: self.w.clicks))

    def test_one_finger_scrolls_and_never_paints(self):
        c = self.join()
        c.send(t="one", k="move", a=self.n(self.w.list), d=[0, -.1])
        self.assertTrue(until(lambda: self.w.list.verticalScrollBar().value() > 0))
        c.send(t="one", k="move", a=self.n(self.w.old), d=[0, -.1])
        c.send(t="one", k="move", a=self.n(self.w.pad), d=[0, -.1])
        self.idle()
        self.assertEqual((self.w.old.got, self.w.pad.got), ([], []))

    def test_two_fingers_move_and_zoom(self):
        c = self.join()
        x, y = self.n(self.w.old)
        c.send(t="two", k="start", a=[x, y])
        for i in range(5):
            c.send(t="two", k="move", a=[x + .004 * (i + 1), y], z=1.0)
        c.send(t="two", k="move", a=[x + .02, y], z=1.4)
        c.send(t="two", k="end")
        self.assertTrue(until(lambda: any(g[0] == "release" for g in self.w.old.got) and ("wheel", 120) in self.w.old.got))
        press = [g for g in self.w.old.got if g[0] == "press"]
        self.assertTrue(press and all(g[2] == Qt.MiddleButton for g in press))
        self.assertEqual(len(press), sum(g[0] == "release" for g in self.w.old.got))

    def test_own_gesture_first(self):
        got = []
        self.w.old.tablet_gesture = lambda p, dx, dy, z: got.append((dx, z)) or True
        c = self.join()
        x, y = self.n(self.w.old)
        c.send(t="two", k="start", a=[x, y])
        c.send(t="two", k="move", a=[x + .01, y], z=1.1)
        self.assertTrue(until(lambda: got))
        self.assertAlmostEqual(got[0][0], 12, delta=1)
        self.assertEqual(self.w.old.got, [])


class Window(Base):
    def test_panel_words(self):
        p = TU.Panel(self.t, self.w)
        p.show()
        self.assertTrue(p.b1.isVisible() and p.b2.isVisible())
        self.t.cable()
        until(lambda: self.t.state == "wait")
        self.assertTrue(p.qr.isVisible())
        c = self.client()
        until(lambda: self.t.state == "ask")
        self.assertEqual(p.num.text(), self.t.ask[0])
        p.b1.click()
        self.assertTrue(until(lambda: self.t.state == "on"))
        c.send(t="test", kind="pen", p=True, tilt=True, hz=120)
        self.assertTrue(until(lambda: "Presión: sí" in p.pen.text()))
        p.b2.click()
        self.assertEqual(self.t.state, "off")

    def test_button(self):
        b = TU.Button(self.t, self.w)
        self.assertEqual(b.text(), "Tablet")
        b.open()
        self.assertTrue(b.panel.isVisible())
        self.assertIsNone(self.t.link)                      # abrir el panel no abre nada


if __name__ == "__main__":
    unittest.main()
