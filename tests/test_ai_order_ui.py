"""Ventana del encargo a la IA (ai_order_ui, ai_order_host, D-253) con el encargo simulado y un Shell mínimo. Sin red."""
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget

import ai_order as O
import ai_order_host as AOH
import ai_order_ui as OU
import entitlements as EN
import shell_bars as SB
import shell_welcome as W
import shell_welcome_host as SWH
import shell_welcome_ui as WU
from tests.ai_order_demo import paint

APP = QApplication.instance() or QApplication([])
TEXT = "Hazme el cartel de la fiesta"


def pump(fn=lambda: False, t=3.0):
    end = time.time() + t
    while time.time() < end:
        APP.processEvents()
        APP.sendPostedEvents(None, QEvent.DeferredDelete)
        if fn():
            return True
        time.sleep(0.005)
    return fn()


def button(w, text):
    pump(t=0.02)
    for b in w.findChildren(QPushButton):
        if b.text().strip().startswith(text) and b.isVisibleTo(w):
            return b
    raise AssertionError(f"no está el botón «{text}»")


def texts(w):
    pump(t=0.02)
    return " | ".join(x.text() for x in w.findChildren(QLabel) if x.isVisibleTo(w))


class Window(unittest.TestCase):
    def make(self, files=("C:/x/sala-aurora.jpg",)):
        o = O.Simulator(TEXT, files, True, paint)
        v = OU.OrderView(o)
        o.listen(v.set_state)
        v.resize(1360, 780)
        v.show()
        self.addCleanup(v.deleteLater)
        return o, v

    def test_walks_the_five_boards(self):
        o, v = self.make()
        self.assertTrue(v.work.view.isHidden())                       # aún no hay nada que ver
        self.assertTrue(v.steps.stop_btn.isHidden())
        c = v.conv
        c.q_btn[("where", "venue")].click()
        c.q_free["price"].setText("25 €")
        c.q_free["price"].textEdited.emit("25 €")
        button(c, "Seguir").click()
        self.assertEqual((o.values["where"], o.values["price"]), ("venue", "25 €"))
        self.assertIn("lo supongo yo", texts(c.parts["facts"][0]))
        c.pick("b")
        self.assertEqual(v.work.piece, "idea-b")
        self.assertTrue(v.work.view.ghost)
        self.assertTrue(v.work.hand.isHidden())                       # una idea no se retoca
        button(c, "Hacer esta").click()
        self.assertEqual(o.state.phase, O.WORKING)
        self.assertFalse(v.steps.stop_btn.isHidden())
        o.tick()
        self.assertIn("Tu foto sale a Anthropic", texts(c.parts["photo"][0]))
        button(c.parts["photo"][0], "Sin fotos").click()
        self.assertFalse(o.photos)
        v.steps.stop_btn.click()
        self.assertEqual(o.state.phase, O.STOPPED)
        button(c, "Seguir desde ahí").click()
        while o.tick():
            pass
        self.assertIn("Para la imprenta", texts(c.parts["delivery"][0]))
        button(c, "Me lo quedo").click()
        self.assertEqual(o.state.phase, O.KEPT)
        self.assertIn("¿Te preparo también", texts(c.parts["suggestion"][0]))

    def test_preview_comes_from_a_thread_and_never_mixes_pieces(self):
        o, v = self.make()
        who = []
        real = o.preview
        o.preview = lambda p, s: (who.append(threading.current_thread()), real(p, s))[1]
        o.send("answer")
        self.assertTrue(pump(lambda: not v.work.view.img.isNull()))
        self.assertNotIn(threading.main_thread(), who)
        old = v.work.view.img
        v.work.set_image(("otra", 0, 512), QImage(10, 10, QImage.Format_RGB32))
        self.assertIs(v.work.view.img, old)
        o.preview = lambda p, s: 1 / 0                                # sin vista se sigue igual
        o.send("choose", idea="a")
        pump(t=0.2)
        self.assertIn("Cartel Nochevieja", v.work.title.text())

    def test_what_you_type_survives_changes(self):
        o, v = self.make()
        e = v.conv.q_free["hour"]
        e.setText("21:3")
        o.update(spend=O.Spend("≈ 0,02 €", "1 €", "5 €", .2))
        self.assertIs(v.conv.q_free["hour"], e)
        self.assertEqual(e.text(), "21:3")

    def test_correct_a_fact(self):
        o, v = self.make()
        o.send("answer")
        rows = v.conv.findChildren(OU.Press, "aoFact")
        rows[3].clicked.emit()
        e = rows[3].findChild(QLineEdit)
        e.setText("A3")
        e.editingFinished.emit()
        self.assertEqual(next(f for f in o.state.facts if f.key == "size").value, "A3")

    def test_engine_text_is_never_html(self):
        o, v = self.make()
        o.update(log=(O.Msg("ai", "<img src='http://x/y.png'><b>hola</b>"),))
        for w in v.conv.parts["log"][0].findChildren(QLabel):
            self.assertEqual(w.textFormat(), Qt.PlainText)

    def test_modes(self):
        _o, v = self.make()
        v.work.b_max.click()
        self.assertTrue(v.conv.isHidden())
        self.assertFalse(v.work.now.isHidden())                       # lo que sale y lo gastado siguen a la vista
        self.assertIn("Anthropic", v.work.now_eg.text())
        v.s_conv.clicked.emit()
        self.assertFalse(v.conv.isHidden())
        v.work.b_fold.click()
        self.assertTrue(v.work.isHidden())
        v.s_work.clicked.emit()
        self.assertFalse(v.work.isHidden())

    def test_problem_actions(self):
        o, v = self.make()
        o.send("answer"), o.send("choose", idea="a")
        o.fail("offline")
        button(v.conv.parts["problem"][0], "Seguir desde ahí").click()
        self.assertEqual(o.state.phase, O.WORKING)
        o.fail("cap")
        with mock.patch("settings_link.open_settings") as op:
            button(v.conv.parts["problem"][0], "Subir el tope").click()
        op.assert_called_once()


class Shell(QWidget):
    """Lo que la bienvenida y los encargos usan del Shell."""
    remember_start = True

    def __init__(self, ini):
        super().__init__()
        self.s = QSettings(ini, QSettings.IniFormat)
        self.s.setValue(W.STYLE_KEY, "search")
        self.tabs = SB.SessionTabs()
        self.stack = QStackedWidget()
        v = QVBoxLayout(self)
        v.addWidget(self.tabs)
        v.addWidget(self.stack)
        self.module = QWidget()
        self.stack.addWidget(self.module)
        self.folder, self.opened, self.let = "", [], True

    def _entitlements(self):
        return EN.Entitlements(None)

    def open_in(self, dest, ref, *a, **k):
        self.opened.append((dest, ref))
        if self.let:
            self.stack.setCurrentWidget(self.module)
        return self.let

    def open_folder(self, *a, **k):
        pass


class InShell(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = mock.patch.object(SWH, "_cfg", lambda _s: self.tmp)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(O.set_service, None)
        self.sv = O.SimService(painter=paint)
        O.set_service(self.sv)
        self.sh = Shell(os.path.join(self.tmp, "a.ini"))
        self.sh.resize(1300, 860)
        self.sh.show()
        self.addCleanup(self.sh.deleteLater)

    def start(self):
        SWH.show(self.sh)
        scr = self.sh.welcome
        scr.search.setText(TEXT)
        scr.search.returnPressed.emit()
        c = AOH.ctl(self.sh)
        self.assertTrue(c.shown())
        return c, c.orders[c.current]

    def finish(self, o):
        o.send("answer"), o.send("choose", idea="a")
        while o.tick():
            pass

    def test_order_from_the_welcome(self):
        SWH.show(self.sh)
        scr = self.sh.welcome
        self.assertIsInstance(scr.search, OU.OrderBox)
        self.assertFalse(scr.search.go.isEnabled())
        scr.search.setText(TEXT)
        scr.search.add([os.path.join(self.tmp, "a.jpg")])
        self.assertIn("1 foto", texts(scr.ai_note))
        self.assertFalse(scr.ai_nophoto.isHidden())
        scr.ai_nophoto.setChecked(True)
        self.assertNotIn("1 foto", texts(scr.ai_note))
        SWH.refresh(self.sh)                                          # rehacerla no pierde lo escrito
        self.assertEqual((scr.search.text(), len(scr.search.files), scr.ai_photos), (TEXT, 1, False))
        scr.search.go.click()
        o = self.sv.list[0]
        self.assertFalse(o.photos)
        self.assertIn("Cartel Nochevieja", self.sh.tabs.tabs["welcome"].name.text())
        AOH.ctl(self.sh).another()
        self.assertEqual(scr.search.text(), "")

    def test_what_it_cannot_do(self):
        SWH.show(self.sh)
        scr = self.sh.welcome
        got = []
        scr.act.connect(lambda k, d: got.append(k))
        with mock.patch.object(SWH, "intent"):
            scr.search.setText("edita las fotos de la boda")
            self.assertFalse(scr.search.go.isEnabled())
            self.assertIn("aún no sé hacerlo", texts(scr))
            scr.search.returnPressed.emit()
        self.assertNotIn("order", got)
        self.assertEqual(self.sv.list, [])

    def test_without_ai_the_welcome_is_todays(self):
        def picture(service, mode):
            O.set_service(service)
            self.sh.s.setValue("ai/mode", mode)
            w = WU.WelcomeScreen()
            w.resize(1300, 860)
            w.set_data(EN.Entitlements(None), "", SWH._recents(self.sh), [], [], [], "search", False, SWH._ai(self.sh))
            w.search.setText("un cartel")
            w.grab()
            self.assertIs(type(w.search), QLineEdit)
            self.assertFalse([x for x in w.findChildren(QWidget) if x.objectName().startswith("ao")])
            return w.grab().toImage()

        class Off(O.SimService):
            def draft(self, *a):
                raise AssertionError("no se le pregunta nada")

        base = picture(None, "hybrid")
        self.assertEqual(picture(Off(on=False), "hybrid"), base)      # sin clave o prueba apagada
        self.assertEqual(picture(Off(on=True), "manual"), base)       # en Manual
        self.assertIsNone(getattr(self.sh, "ai_orders", None))

    def test_returns_alone_only_when_idle(self):
        c, o = self.start()
        self.sh.stack.setCurrentWidget(self.sh.module)
        with mock.patch.object(AOH, "idle", return_value=True):
            o.send("answer")                                          # espera una idea: siempre solo el aviso
            pump(t=0.05)
            self.assertFalse(c.shown())
            self.assertIn("te hace una pregunta", c.pill.text.text())
            o.send("choose", idea="a")
            pump(t=0.05)
            self.assertIsNone(c.pill)
            while o.tick():
                pass
            pump(t=0.05)
        self.assertTrue(c.shown())

    def test_busy_only_notice(self):
        c, o = self.start()
        self.sh.stack.setCurrentWidget(self.sh.module)
        with mock.patch.object(AOH, "idle", return_value=False):
            self.finish(o)
            pump(t=0.05)
        self.assertFalse(c.shown())
        self.assertIn("ha terminado", c.pill.text.text())
        c.pill.act.click()
        self.assertTrue(c.shown())
        self.assertIsNone(c.pill)

    def test_notice_never_widens_the_row(self):
        tabs = self.sh.tabs
        for k in ("graphics", "vector", "flow"):
            tabs.show_module(k, "Un documento con un nombre bastante largo")
        pump(t=0.02)
        before = tabs.minimumSizeHint().width()
        tabs.set_notice(OU.NoticePill("La IA te hace una pregunta", "Contestar", True))
        pump(t=0.02)
        self.assertLess(tabs.minimumSizeHint().width() - before, 260)
        self.assertLess(tabs.minimumSizeHint().width(), 1340)
        self.assertTrue(tabs.tabs["flow"].name.text().endswith("largo"))
        tabs.set_notice(None)
        self.assertEqual(tabs._notice_box.count(), 0)

    def test_changes_from_another_thread(self):
        c, o = self.start()
        t = threading.Thread(target=self.finish, args=(o,))
        t.start()
        t.join()
        self.assertTrue(pump(lambda: c.view.conv.st.phase == O.DONE))

    def test_waits_in_continue(self):
        c, o = self.start()
        self.finish(o)
        pump(t=0.05)
        c.another()
        r = self.sh.welcome.recents[0]
        self.assertEqual((r.kind, r.sub), ("order", "Por validar"))
        self.assertTrue(SWH.open_recent(self.sh, r))
        self.assertTrue(c.shown())
        o.send("keep")
        pump(t=0.05)
        SWH.show(self.sh)                                             # guardado: la bienvenida, sin él
        self.assertFalse(c.shown())
        self.assertFalse([r for r in self.sh.welcome.recents if r.kind == "order"])

    def test_retouch_by_hand_and_back(self):
        c, o = self.start()
        self.finish(o)
        pump(t=0.05)
        sent = []
        real = o.send
        o.send = lambda k, **d: (sent.append(k), real(k, **d))[1]
        c.view.work.hand.click()
        pump(t=0.05)
        self.assertEqual(self.sh.opened, [])                          # hasta que el motor lo deja guardado, no
        p = o.state.pieces[0]
        o.update(pieces=(O.replace(p, path="C:/d/cartel.json", open_ready=True),))
        pump(t=0.05)
        self.assertEqual(self.sh.opened, [("graphics", "C:/d/cartel.json")])
        SWH.show(self.sh)
        self.assertTrue(c.shown())
        self.assertEqual(sent, ["editing", "edited"])

    def test_detached_window(self):
        c, o = self.start()
        self.finish(o)
        pump(t=0.05)
        work = c.view.work
        c.view.work.b_out.click()
        self.assertIs(c.win.work, work)
        self.assertIsNot(work.window(), self.sh)
        self.assertFalse(c.win.testAttribute(Qt.WA_QuitOnClose))
        c.win.close()
        self.assertIsNone(c.win)
        self.assertIs(work.window(), self.sh)
        self.assertEqual(c.view.mode, "both")
        c.detach()
        c.view.s_work.clicked.emit()                                  # traerlo desde la principal
        self.assertIsNone(c.win)
        c.detach()
        c.another()                                                   # irse a otro encargo no deja la ventana suelta
        self.assertIsNone(c.win)

    def test_idle_rules(self):
        base = dict(applicationState=lambda: Qt.ApplicationActive, mouseButtons=lambda: Qt.NoButton)
        with mock.patch.multiple(AOH.QGuiApplication, **base), mock.patch.object(AOH, "seconds_idle", return_value=60), \
                mock.patch.object(self.sh, "isActiveWindow", return_value=True):
            with mock.patch.object(AOH.QApplication, "focusWidget", return_value=None):
                self.assertTrue(AOH.idle(self.sh))
                with mock.patch.object(AOH, "seconds_idle", return_value=3):
                    self.assertFalse(AOH.idle(self.sh))
                with mock.patch.object(AOH.QGuiApplication, "applicationState", lambda: Qt.ApplicationInactive):
                    self.assertFalse(AOH.idle(self.sh))
                with mock.patch.object(AOH.QApplication, "activeModalWidget", return_value=self.sh):
                    self.assertFalse(AOH.idle(self.sh))
                self.sh.events = mock.Mock()
                self.sh.events.worker.isRunning.return_value = True
                self.assertFalse(AOH.idle(self.sh))
                del self.sh.events
            with mock.patch.object(AOH.QApplication, "focusWidget", return_value=QLineEdit()):
                self.assertFalse(AOH.idle(self.sh))

    def test_enter_and_shift_enter(self):
        b = OU.OrderBox()
        got = []
        b.returnPressed.connect(lambda: got.append(1))
        QTest.keyClick(b.edit, Qt.Key_Return, Qt.ShiftModifier)
        self.assertEqual((got, b.text()), ([], "\n"))
        QTest.keyClick(b.edit, Qt.Key_Return)
        self.assertEqual(got, [1])


if __name__ == "__main__":
    unittest.main()
