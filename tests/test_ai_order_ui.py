"""Ventana del encargo a la IA (ai_order_ui, ai_order_host, D-253) con el encargo simulado y un Shell mínimo. Sin red."""
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QEvent, QMimeData, QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget

import ai_attachments as AT
import ai_order as O
import ai_order_files as FF
import ai_order_files_ui as FU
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


def pump(fn=lambda: False, t=30.0):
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


def photo(folder, name, size=(300, 200)):
    from PIL import Image
    p = os.path.join(folder, name)
    Image.new("RGB", size, (40, 90, 160)).save(p)
    return p


def setUpModule():
    AT.FACES = lambda rgb: []           # sin caras: las fotos de prueba podrían salir


def tearDownModule():
    AT.FACES = None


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

    def test_the_card_comes_with_the_questions(self):
        """D-252: lo entendido se enseña antes del plan; corregirlo no borra lo que se está contestando."""
        o, v = self.make()
        o.update(facts=(O.Fact("size", "Medida", "A3 vertical", source="guess"), O.Fact("date", "Fecha", "", source="missing")))
        self.assertEqual(o.state.phase, O.ASKING)
        t = texts(v.conv.parts["facts"][0])
        self.assertIn("lo supongo yo", t)
        self.assertIn("falta", t)
        self.assertTrue(v.conv.parts["questions"][0].isVisibleTo(v))
        v.conv.q_free["hour"].setText("21:3")
        row = v.conv.findChildren(OU.Press, "aoFact")[0]
        row.clicked.emit()
        e = row.findChild(QLineEdit)
        e.setText("50 x 70")
        e.editingFinished.emit()
        self.assertEqual(o.state.facts[0].value, "50 x 70")
        self.assertEqual(v.conv.q_free["hour"].text(), "21:3")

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
        self.s.setValue("ai/mode", "autonomous")        # la bienvenida de pedírselo todo es la del modo IA (D-461)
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

    def test_the_engine_registers_at_start_and_stays_off(self):
        from ai_system import entry, order_service
        O.set_service(None)
        self.sh.remember_start = False
        with mock.patch.dict(os.environ):
            os.environ.pop(entry.TRIAL_ENV, None)
            SWH.install(self.sh)
            self.assertIsInstance(O._SERVICE["s"], order_service.Service)
            self.assertIsNone(O.service())                          # prueba apagada: la bienvenida de siempre
            SWH.show(self.sh)
            self.assertNotIsInstance(self.sh.welcome.search, OU.OrderBox)

    def test_what_it_warns_shows_in_grey_under_the_egress(self):
        """Lámina IAChat8 (D-354): `Draft.what` en gris con el icono de información, bajo «Aún no ha salido nada».
        Cambia mientras se escribe, no mueve «Encargar», no frena y, sin nada que avisar, no deja hueco."""
        from dataclasses import replace
        said = {"correo": "Hago el diseño. PhootFlow no envía correos: eso lo haces tú.",
                "vídeo": "Hago el diseño. El vídeo, aún no."}
        real = self.sv.draft

        def draft(text, files=(), tier=""):
            d = real(text, files, tier)
            what = next((v for k, v in said.items() if k in text), "")
            return replace(d, what=what) if d.can else d
        self.sv.draft = draft
        SWH.show(self.sh)
        scr = self.sh.welcome
        scr.search.setText("Hazme el cartel de Nochevieja")
        APP.processEvents()
        self.assertTrue(scr.ai_what.isHidden())
        h0 = scr.ai_note.sizeHint().height()
        go0 = scr.search.go.mapTo(self.sh, scr.search.go.rect().topLeft())
        scr.search.setText("Hazme el cartel de Nochevieja y mándalo por correo a los socios")
        APP.processEvents()
        self.assertFalse(scr.ai_what.isHidden())
        self.assertEqual(scr.ai_what_text.text(), said["correo"])
        self.assertTrue(scr.search.go.isEnabled())                      # informa, no frena
        self.assertEqual(scr.search.go.mapTo(self.sh, scr.search.go.rect().topLeft()), go0)   # «Encargar» no se mueve
        self.assertGreater(scr.ai_note.sizeHint().height(), h0)
        scr.search.setText("Hazme el cartel de Nochevieja y un vídeo para las historias")
        APP.processEvents()
        self.assertEqual(scr.ai_what_text.text(), said["vídeo"])        # cambia mientras se escribe
        scr.search.setText("Hazme el cartel de Nochevieja")
        APP.processEvents()
        self.assertTrue(scr.ai_what.isHidden())
        self.assertEqual(scr.ai_note.sizeHint().height(), h0)           # sin aviso, sin hueco
        self.assertIn("Aún no ha salido nada", texts(scr.ai_note))

    def test_order_from_the_welcome(self):
        SWH.show(self.sh)
        scr = self.sh.welcome
        self.assertIsInstance(scr.search, OU.OrderBox)
        self.assertFalse(scr.search.go.isEnabled())
        scr.search.setText(TEXT)
        scr.search.add([photo(self.tmp, "a.jpg")])
        self.assertTrue(pump(lambda: not scr.search.tray.reading))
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

    def test_level_only_for_this_order(self):
        """El botón está a la vista con el de siempre; lo elegido vale solo para este encargo."""
        self.sv.extra = True
        SWH.show(self.sh)
        scr, box = self.sh.welcome, self.sh.welcome.search
        self.assertIn("Económico", box.level_btn.text())
        self.assertTrue(box.level_btn.isVisibleTo(scr))
        box.setText(TEXT)
        box.choose_level()
        t = texts(box._levels)
        for x in ("Cuesta unas 20 veces más que Económico", "Anthropic guarda los datos 30 días", "En tu equipo · gratis",
                  "DeepSeek · solo pruebas", "Solo para este encargo"):
            self.assertIn(x, t)
        box._levels.rows["balanced"].clicked.emit()
        pump(t=0.02)
        SWH.refresh(self.sh)                                          # rehacerla no pierde lo elegido
        self.assertIn("Equilibrado", box.level_btn.text() if box is scr.search else scr.search.level_btn.text())
        scr.order()
        self.assertEqual(self.sv.list[0].level.id, "balanced")
        AOH.ctl(self.sh).another()
        self.assertIn("Económico", self.sh.welcome.search.level_btn.text())

    def test_a_level_that_cannot_is_said_not_changed(self):
        self.sv.extra = True
        SWH.show(self.sh)
        scr = self.sh.welcome
        scr.search.setText(TEXT)
        scr._level("deepseek:cheap")
        self.assertTrue(scr.search.go.isEnabled())
        scr.search.add([photo(self.tmp, "a.jpg")])
        self.assertTrue(pump(lambda: not scr.search.tray.reading))
        self.assertEqual(scr.search.level, "deepseek:cheap")
        self.assertFalse(scr.search.go.isEnabled())
        self.assertIn("No admite adjuntos", texts(scr))

    def test_engine_without_levels_is_as_before(self):
        class Old:
            attachments = True
            ready = staticmethod(lambda: True)
            draft = staticmethod(lambda text, files=(): O.Draft())
            orders = staticmethod(lambda: [])
        O.set_service(Old())
        SWH.show(self.sh)
        self.sh.welcome.search.setText(TEXT)
        self.assertFalse(self.sh.welcome.search.level_btn.isVisibleTo(self.sh.welcome))
        self.assertTrue(self.sh.welcome.search.go.isEnabled())

    def test_what_it_cost_and_try_another_level(self):
        c, o = self.start()
        self.finish(o)
        pump(t=0.05)
        conv = c.view.conv
        self.assertIn("Ha costado 0,021 US$ con Económico", texts(conv))
        button(conv, "Probar con otro nivel").click()
        t = texts(conv)
        self.assertIn("unas 20 veces el precio de Económico", t)
        self.assertIn("Se paga aparte", t)
        self.assertNotIn("cheap", conv.again_rows)                    # el que ya se ha usado no se ofrece
        self.assertEqual(len(self.sv.list), 1)                        # mirar no gasta
        with mock.patch.object(self.sv, "compare", side_effect=ValueError("Has llegado a tu tope.")):
            button(conv, "Probar con Equilibrado").click()
        self.assertIn("Has llegado a tu tope", texts(conv))
        conv.again_rows["best"].clicked.emit()
        self.assertIn("30 días", texts(conv))
        b = button(conv, "Probar con El mejor")
        b.click(), b.click()
        self.assertEqual([x.level.id for x in self.sv.list], ["cheap", "best"])
        n = self.sv.list[1]
        self.assertEqual((n.state.phase, n.state.compare_of, n.idea), (O.WORKING, o.state.id, "a"))
        self.assertEqual(o.state.phase, O.DONE)                       # el que ya tenía no se toca

    def compared(self, *levels, other=()):
        """El encargo terminado con Económico y repetido con otros niveles, en la comparación."""
        self.sv.other = set(other)
        c, o = self.start()
        self.finish(o)
        pump(t=0.05)
        for x in levels:
            if c.current != o.state.id:
                c.open(o.state.id)
            c.repeat(x)
        pump(t=0.05)
        self.assertTrue(c.view.comparing)
        return c, o, c.view.cmp

    def test_side_by_side_and_keep_one(self):
        c, o, v = self.compared("balanced", "best")
        eco, mid, best = self.sv.list
        while mid.tick():
            pass
        best.tick()
        pump(t=0.05)
        self.assertIsNone(c.pill)                                     # se están viendo: sin aviso
        cols = [v.cols[x.state.id] for x in self.sv.list]
        self.assertEqual([x.name.text() for x in cols], ["Económico", "Equilibrado", "El mejor"])
        self.assertEqual([x.state.text() for x in cols], ["Terminado", "Terminado", "Trabajando"])
        self.assertEqual(sorted(cols[2].buttons), ["stop"])
        self.assertIn("Entre los tres llevas", v.total.text())
        self.assertTrue(pump(lambda: not cols[1].view.img.isNull()))
        order = []
        for x in self.sv.list:
            x.send = (lambda k, _r=x.send, _i=x.level.id, **d: (order.append((_i, k)), _r(k, **d))[1])
        cols[1].buttons["keep"].click()
        pump(t=0.05)
        self.assertEqual(order[:2], [("best", "stop"), ("balanced", "keep")])   # primero deja de gastar
        self.assertEqual([x.state.phase for x in self.sv.list], [O.UNDONE, O.KEPT, O.UNDONE])
        self.assertFalse(c.view.comparing)
        self.assertEqual(c.current, mid.state.id)
        c.view.steps.cmp_btn.click()                                  # y los apartados se recuperan
        c.view.cmp.cols[eco.state.id].buttons["restore"].click()
        self.assertEqual(eco.state.phase, O.DONE)

    def test_if_it_cannot_be_kept_nothing_is_set_aside(self):
        c, o, v = self.compared("balanced")
        mid = self.sv.list[1]
        while mid.tick():
            pass
        pump(t=0.05)
        mid.send = lambda k, **d: mid.update(phase=O.PROBLEM, problem=O.Problem("other", "Se ha parado", "Disco lleno"))
        v.cols[mid.state.id].buttons["keep"].click()
        pump(t=0.05)
        self.assertEqual(o.state.phase, O.DONE)
        self.assertEqual(c.keeping, "")
        self.assertIn("Disco lleno", texts(v.cols[mid.state.id]))

    def test_it_asks_something_different(self):
        c, o, v = self.compared("best", other=("best",))
        n = self.sv.list[1]
        col = v.cols[n.state.id]
        self.assertIn("Te pregunta algo distinto", texts(col))
        self.assertNotIn("keep", col.buttons)
        col.buttons["answer"].click()                                 # sin contestar, no se inventa nada
        self.assertEqual(n.state.phase, O.ASKING)
        col.qs.q_btn[("tone", "part")].click()
        v.set_rows(c.view.rows())                                     # el reloj no borra lo contestado
        col.buttons["answer"].click()
        pump(t=0.05)
        self.assertEqual((n.state.phase, n.values["tone"]), (O.WORKING, "part"))
        self.assertIn("Trabajando", texts(col))

    def test_enlarge_retouch_and_come_back(self):
        c, o, v = self.compared("balanced")
        mid = self.sv.list[1]
        while mid.tick():
            pass
        pump(t=0.05)
        v.cols[mid.state.id].buttons["big"].click()
        self.assertEqual((c.current, c.view.mode, c.view.comparing), (mid.state.id, "max", False))
        c.view.steps.cmp_btn.click()
        self.assertTrue(c.view.comparing)
        got = []
        o.send = lambda k, **d: got.append((k, d))
        c.view.cmp.cols[o.state.id].buttons["hand"].click()
        self.assertEqual(got, [("editing", {"piece": "poster"})])
        c.another()
        rs = [r for r in self.sh.welcome.recents if r.kind == "order"]
        self.assertEqual(len(rs), 1)                                  # en «Continuar», una sola vez
        SWH.open_recent(self.sh, rs[0])
        self.assertTrue(c.view.comparing)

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


class Files(unittest.TestCase):
    """Adjuntos (D-254): fichas en la bienvenida, en el campo de abajo y en la conversación."""
    setUp, start = InShell.setUp, InShell.start

    def tray(self, *entries, text="", faces=None):
        t = FU.Tray(self.tmp, first=lambda: 1)
        self.addCleanup(t.deleteLater)
        t.set_text(text)
        t.show()
        t.add(entries)
        self.assertTrue(pump(lambda: not t.reading, 10))
        return t

    def test_proposes_the_use_until_the_person_chooses(self):
        t = self.tray(photo(self.tmp, "a.jpg"))
        self.assertEqual(t.atts()[0].use, "reference")
        t.set_text("Un cartel con esta foto de fondo")
        self.assertEqual(t.atts()[0].use, "design")
        t.set_text("Un cartel parecido a esta foto")
        self.assertEqual(t.atts()[0].use, "reference")
        sig = t.atts()[0].sig
        QTest.mouseClick(t.cards["adj1"].uses["design"], Qt.LeftButton)
        self.assertTrue(pump(lambda: t.atts()[0].use == "design"))
        a = t.atts()[0]
        self.assertEqual((a.payload["use"], a.sig), ("design", AT.payload_sig(a.payload)))
        self.assertNotEqual(a.sig, sig)
        t.set_text("Un cartel parecido a esta foto")
        self.assertEqual(t.atts()[0].use, "design")                     # lo elegido manda

    def test_this_photo_is_only_one(self):
        t = self.tray(photo(self.tmp, "a.jpg"), photo(self.tmp, "b.jpg", (90, 90)), text="con esta foto de fondo")
        self.assertEqual([x.use for x in t.atts()], ["design", "reference"])
        t.set_text("un álbum con estas fotos")
        self.assertEqual([x.use for x in t.atts()], ["design", "design"])

    def test_card_says_what_happens(self):
        doc = os.path.join(self.tmp, "textos.txt")
        with open(doc, "w", encoding="utf-8") as fh:
            fh.write("Sala Aurora, 31 de diciembre")
        bad = os.path.join(self.tmp, "rota.png")
        with open(bad, "wb") as fh:
            fh.write(b"no es una imagen")
        with mock.patch.object(AT, "FACES", lambda rgb: [[10, 10, 50, 50]]):
            t = self.tray(photo(self.tmp, "cara.jpg"), doc, bad)
        c = t.cards
        self.assertIn("Sale una cara: la foto no sale", texts(c["adj1"]))
        self.assertFalse(c["adj1"].file.can_send)
        self.assertIn("Sale el texto", texts(c["adj2"]))
        self.assertIn("No se ha podido leer", texts(c["adj3"]))
        self.assertEqual(c["adj3"].uses, {})

    def test_the_engine_can_only_keep_more(self):
        t = self.tray(photo(self.tmp, "a.jpg"))
        t.set_said([O.File("adj1", can_send=False, why="De momento no mando fotos.")])
        self.assertIn("De momento no mando fotos.", texts(t))
        with mock.patch.object(AT, "FACES", lambda rgb: [[1, 1, 9, 9]]):
            t = self.tray(photo(self.tmp, "b.jpg"))
        t.set_said([O.File("adj1", can_send=True)])
        self.assertFalse(t.cards["adj1"].file.can_send)

    def test_reference_only_never_goes_inside(self):
        from references import model as RM
        b = RM.Board.open(None, self.tmp)
        it = b.add_file(photo(self.tmp, "ref.jpg"))
        b.save()
        t = self.tray(f"ref:{b.project}::{it['id']}", os.path.join(self.tmp, "ref.jpg"), text="con esta foto de fondo")
        for a in t.atts():
            self.assertEqual((a.use, FF.fixed(a)), ("reference", True))
            self.assertEqual(FF.with_use(a, "design").use, "reference")
        self.assertEqual(t.cards["adj1"].uses, {})

    def test_private_in_library_stays(self):
        from library import catalog as C
        p = photo(self.tmp, "privada.jpg")
        cat = C.Catalog.for_cfg(self.tmp, with_adapters=False)
        cat.add_asset(p)
        cat.close()
        with mock.patch.object(C.Catalog, "privacy", lambda s, a: {"blocked": True, "reasons": ["Es privada."]}):
            a = self.tray(p).atts()[0]
        self.assertEqual((a.source, a.can_send, a.payload), ("library", False, None))
        d = FU.LibraryPicker(self.tmp)
        self.addCleanup(d.deleteLater)
        self.assertEqual(d.grid.count(), 1)
        d.grid.item(0).setSelected(True)
        self.assertEqual(d.chosen(), ["library:" + C.asset_id(p)])
        d.done(0)

    def test_paste_and_drop(self):
        img = QImage(40, 30, QImage.Format_RGB32)
        img.fill(Qt.red)
        md = QMimeData()
        md.setImageData(img)
        self.assertTrue(FU.from_mime(md, True)[0].startswith(b"\x89PNG"))
        md.setText("texto de Word")
        self.assertEqual(FU.from_mime(md, True), [])                    # con texto se pega el texto
        SWH.show(self.sh)
        box = self.sh.welcome.search
        md = QMimeData()
        md.setImageData(img)
        with mock.patch.object(OU.QApplication, "clipboard", lambda: mock.Mock(mimeData=lambda: md)):
            QTest.keyClick(box.edit, Qt.Key_V, Qt.ControlModifier)
        self.assertTrue(pump(lambda: box.tray.items and not box.tray.reading, 10))
        self.assertEqual((box.text(), box.tray.atts()[0].source), ("", "paste"))

    def test_order_waits_until_read(self):
        SWH.show(self.sh)
        scr = self.sh.welcome
        go = threading.Event()
        real = FF.read
        with mock.patch.object(FF, "read", lambda *a: (go.wait(5), real(*a))[1]):
            scr.search.setText(TEXT)
            scr.search.add([photo(self.tmp, "a.jpg")])
            scr.search.returnPressed.emit()
            self.assertEqual(self.sv.list, [])
            self.assertTrue(pump(lambda: "Leyendo" in texts(scr.search.tray)))
            go.set()
            self.assertTrue(pump(lambda: self.sv.list, 10))
        self.assertEqual([f.id for f in self.sv.list[0].state.files], ["adj1"])

    def test_no_photos_carries_no_copy(self):
        SWH.show(self.sh)
        scr = self.sh.welcome
        scr.search.setText(TEXT)
        scr.search.add([photo(self.tmp, "a.jpg")])
        self.assertTrue(pump(lambda: not scr.search.tray.reading, 10))
        scr.ai_nophoto.setChecked(True)
        self.assertIn("Sin fotos", texts(scr.search.tray))
        scr.order()
        a = self.sv.list[0].atts["adj1"]
        self.assertEqual((a.can_send, a.payload), (False, None))
        self.assertTrue(a.local_path)                                   # sigue sirviendo en el equipo

    def test_add_change_and_remove_halfway(self):
        c, o = self.start()
        o.send("answer"), o.send("choose", idea="a")
        conv = c.view.conv
        got = []
        conv.cmd.connect(lambda k, d: got.append((k, d)))
        self.assertTrue(conv.add_files([photo(self.tmp, "logo.png")]))
        conv.say.setText("Pon este logo abajo")
        conv._say()                                                     # aún leyendo: sale al acabar
        self.assertTrue(pump(lambda: o.state.files, 10))
        self.assertEqual((conv.say.text(), conv.tray.items), ("", []))
        f = o.state.files[0]
        self.assertEqual((f.id, f.use, o.state.phase), ("adj1", "design", O.WORKING))
        pump(t=0.1)
        card = conv.findChild(FU.FileCard)
        QTest.mouseClick(card.uses["reference"], Qt.LeftButton)
        self.assertTrue(pump(lambda: o.state.files[0].use == "reference"))
        pump(t=0.1)
        card = [x for x in conv.findChildren(FU.FileCard) if x.isVisibleTo(conv)][0]
        QTest.mouseClick(card.x, Qt.LeftButton)
        self.assertTrue(pump(lambda: o.state.files[0].removed))
        self.assertIn("Quitado", texts(conv))
        self.assertIn("ya no lo uso", texts(conv).lower())
        self.assertEqual(conv._next_file(), 2)                          # el número no se reutiliza
        conv.add_files([photo(self.tmp, "otra.png")])                   # solo el adjunto, sin escribir
        self.assertTrue(pump(lambda: not conv.tray.reading, 10))
        conv._say()
        self.assertTrue(pump(lambda: len(o.state.files) == 2))
        self.assertEqual(O.from_dict(o.state.to_dict()).files, o.state.files)

    def test_engine_without_attachments_gets_paths(self):
        self.sv.attachments = False
        SWH.show(self.sh)
        scr = self.sh.welcome
        p = photo(self.tmp, "a.jpg")
        scr.search.setText(TEXT)
        scr.search.add([p])
        self.assertTrue(pump(lambda: not scr.search.tray.reading, 10))
        self.assertEqual(scr.search.tray.cards["adj1"].uses, {})        # no promete nada que el motor no haga
        with mock.patch.object(self.sv, "start", wraps=self.sv.start) as st:
            scr.order()
        self.assertEqual(st.call_args[0][1], [p])
        self.assertTrue(AOH.ctl(self.sh).view.conv.add_btn.isHidden())
        self.assertFalse(AOH.ctl(self.sh).view.acceptDrops())


if __name__ == "__main__":
    unittest.main()
