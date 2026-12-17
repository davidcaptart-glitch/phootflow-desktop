"""Modo de entrada automático: lápiz, dedo y ratón con eventos sintéticos (sin tableta ni pantalla táctil)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import (QEventPoint, QInputDevice, QMouseEvent, QPointingDevice, QTabletEvent,  # noqa: E402
                           QTouchEvent)
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import input_auto as IA  # noqa: E402
import shell_bars as SB  # noqa: E402

CAP = QInputDevice.Capability
TOUCH = QPointingDevice("pantalla", 11, QInputDevice.DeviceType.TouchScreen, QPointingDevice.PointerType.Finger,
                        CAP.Position, 10, 0)
PEN = QPointingDevice("lápiz", 12, QInputDevice.DeviceType.Stylus, QPointingDevice.PointerType.Pen,
                      CAP.Position | CAP.Pressure, 1, 2)
MOUSE = QPointingDevice.primaryPointingDevice()


class TestAutoInput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])
        cls.w = QWidget()

    def setUp(self):
        self.a = IA.AutoInput("mouse")
        self.got = []
        self.a.detected.connect(self.got.append)
        self.t = 1000

    def _ts(self, e):
        self.t += 7
        e.setTimestamp(self.t)
        return e

    def send(self, e):
        self.a.eventFilter(self.w, self._ts(e))
        self.qa.processEvents()

    def mouse(self, kind, x, y=10.0, dev=None, buttons=Qt.NoButton):
        p = QPointF(x, y)
        btn = Qt.LeftButton if kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease) else Qt.NoButton
        return QMouseEvent(kind, p, p, p, btn, buttons, Qt.NoModifier, dev or MOUSE)

    def tablet(self, kind, x=50.0):
        p = QPointF(x, 50)
        return QTabletEvent(kind, PEN, p, p, 0.5 if kind != QEvent.TabletRelease else 0.0, 0, 0, 0, 0, 0,
                            Qt.NoModifier, Qt.LeftButton, Qt.LeftButton if kind != QEvent.TabletRelease else Qt.NoButton)

    def touch(self, kind, x=60.0):
        st = {QEvent.TouchBegin: QEventPoint.State.Pressed, QEvent.TouchEnd: QEventPoint.State.Released}.get(
            kind, QEventPoint.State.Updated)
        pt = QEventPoint(1, st, QPointF(x, 60), QPointF(x, 60))
        return QTouchEvent(kind, TOUCH, Qt.NoModifier, [pt])

    def test_pen_then_mouse_with_hysteresis(self):
        self.send(self.tablet(QEvent.TabletMove))           # el lápiz cerca, sin tocar
        self.assertEqual((self.a.active, self.got), ("pen", ["pen"]))
        self.send(self.mouse(QEvent.MouseMove, 100))
        self.send(self.mouse(QEvent.MouseMove, 104))        # un roce: 4 px
        self.assertEqual(self.a.active, "pen")
        self.send(self.mouse(QEvent.MouseMove, 120))        # 20 px de verdad
        self.assertEqual((self.a.active, self.got), ("mouse", ["pen", "mouse"]))

    def test_touch_and_synthesized_mouse(self):
        self.send(self.touch(QEvent.TouchBegin))
        self.send(self.touch(QEvent.TouchEnd))
        self.assertEqual(self.a.active, "touch")
        # el ratón que se fabrica desde el dedo no cuenta, por mucho que se mueva
        for x in range(0, 200, 20):
            self.send(self.mouse(QEvent.MouseMove, x, dev=TOUCH))
        self.assertEqual(self.a.active, "touch")
        self.assertEqual(self.got, ["touch"])

    def test_change_waits_for_release(self):
        self.send(self.mouse(QEvent.MouseButtonPress, 10, buttons=Qt.LeftButton))   # arrastrando con el ratón
        self.send(self.tablet(QEvent.TabletMove))
        self.assertEqual((self.a.active, self.a.pending), ("mouse", "pen"))
        self.send(self.mouse(QEvent.MouseButtonRelease, 10))
        self.assertEqual((self.a.active, self.got), ("pen", ["pen"]))
        # a mitad de un trazo con el lápiz, el dedo espera a que se levante
        self.send(self.tablet(QEvent.TabletPress))
        self.send(self.touch(QEvent.TouchBegin))
        self.assertEqual(self.a.active, "pen")
        self.send(self.tablet(QEvent.TabletRelease))
        self.assertEqual(self.a.active, "pen")              # el dedo sigue apoyado
        self.send(self.touch(QEvent.TouchEnd))
        self.assertEqual(self.a.active, "touch")

    def test_disabled_does_nothing(self):
        self.a.enabled = False
        self.send(self.tablet(QEvent.TabletMove))
        self.assertEqual((self.a.active, self.got), ("mouse", []))

    def test_same_event_twice_counts_once(self):
        self.send(self.tablet(QEvent.TabletMove))
        e = self._ts(self.mouse(QEvent.MouseMove, 0))
        self.a.eventFilter(self.w, e)
        e2 = self._ts(self.mouse(QEvent.MouseMove, 8))
        for _ in range(3):                                   # sube de hijo a padre: el filtro lo ve tres veces
            self.a.eventFilter(self.w, e2)
        self.assertEqual(self.a.active, "pen")


class TestInputModeBar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])

    def test_auto_default_and_active(self):
        m = SB.InputMode()
        got = []
        m.changed.connect(got.append)
        self.assertEqual((m.mode, m.auto_btn.isChecked(), m.active), ("auto", True, "mouse"))
        m.set_active("touch")
        self.assertTrue(m.buttons["touch"].isChecked())
        self.assertEqual(m.mode, "auto")
        m.buttons["pen"].click()                             # fijar un modo apaga la A
        self.assertEqual((m.mode, m.auto_btn.isChecked(), got), ("pen", False, ["pen"]))
        m.set_active("touch")                                # fijo: lo detectado no cambia nada
        self.assertTrue(m.buttons["pen"].isChecked())
        m.auto_btn.click()
        self.assertEqual((m.mode, got[-1]), ("auto", "auto"))

    def test_old_setting_still_works(self):
        self.assertEqual(SB.InputMode("touch").mode, "touch")
        self.assertEqual(SB.InputMode("raro").mode, "auto")


class TestShellWiring(unittest.TestCase):
    """set_input_mode y lo detectado, con un Shell mínimo (los mismos atributos que usa shell_wiring)."""

    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])

    def test_detected_only_in_auto(self):
        import tempfile
        from PySide6.QtCore import QSettings
        import shell_wiring as SW

        class Shell(QWidget):
            pass
        sh = Shell()
        sh.s = QSettings(os.path.join(tempfile.mkdtemp(), "s.ini"), QSettings.IniFormat)
        sh._base_qss = ""
        sh.menus = SB.MenuStrip("auto")
        sh.input_auto = IA.AutoInput("mouse", sh)
        sh.s.setValue("input_mode", "auto")
        SW._detected(sh, "touch")
        self.assertEqual(self.qa.property("inputMode"), "touch")
        self.assertTrue(sh.menus.input.buttons["touch"].isChecked())
        SW.set_input_mode(sh, "pen")                        # fijo: lo detectado ya no manda
        self.assertFalse(sh.input_auto.enabled)
        SW._detected(sh, "mouse")
        self.assertEqual(self.qa.property("inputMode"), "pen")
        sh.input_auto.active = "mouse"
        SW.set_input_mode(sh, "auto")                       # vuelve a lo detectado
        self.assertTrue(sh.input_auto.enabled)
        self.assertEqual(self.qa.property("inputMode"), "mouse")


if __name__ == "__main__":
    unittest.main()
