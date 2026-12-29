"""EVENTS en el marco nuevo (D-493, trozo 6): nada de lo de hoy se pierde, cada tarea pulsa lo de siempre y al apagar todo vuelve a su sitio."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QLabel, QMenu, QWidget  # noqa: E402

import events_frame as EF  # noqa: E402
import events_layout as EVL  # noqa: E402
import events_pick as P  # noqa: E402
import fold_panel as FP  # noqa: E402
import tests.pick_session as PS  # noqa: E402
from tests.shell_frame_case import FrameCase, pump  # noqa: E402

# los botones de la barra de siempre (escondida) → su tarea
BAR = {"ev_ok": "approve", "ev_no": "discard", "ev_crop": "crop", "ev_level": "level", "ev_bw": "bw", "ev_ai": "ai", "ev_presets": "presets", "ev_pick": "pick"}


def tree(m) -> dict:
    out = {}
    for w in m._ev_root.parentWidget().findChildren(QWidget):
        p = w.parentWidget()
        if w.objectName().startswith("qt_scrollarea_"):
            continue                                       # las barras de desplazamiento las pone y las quita Qt al medir
        if p is m.ev_histo.parentWidget() and isinstance(w, QLabel) and w.objectName() == "evNone" or w.objectName() in ("evUse", "evNone"):
            continue                                       # «También está en» se rehace con cada repaso
        lay = FP.find_layout(w)
        out[w] = (p, lay.indexOf(w) if lay is not None else -1, w.isHidden(), w.minimumWidth(), w.maximumHeight())
    return out


def settle(m) -> None:
    """Termina de colocar lo que está escondido y nunca se ha visto: Qt lo mide la primera vez que hace falta, con marco o sin él."""
    for w in m.findChildren(QWidget):
        w.ensurePolished()
        if w.layout() is not None:
            w.layout().activate()
    pump()


def wait_page(v, page: str) -> bool:
    return until(lambda: v.page == page)


def until(ok, ms: int = 20000) -> bool:
    """Espera a que pase algo, no un rato fijo: con el equipo cargado, lo mismo tarda más."""
    end = time.monotonic() + ms / 1000
    while not ok():
        if time.monotonic() > end:
            return False
        QTest.qWait(20)
    return True


class Events(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.m = cls.sh.events
        cls.dir = os.path.join(tempfile.mkdtemp(), "Torneo")
        os.makedirs(cls.dir)
        PS.open_in(cls.m, cls.dir, 24)
        pump(20)

    def setUp(self):
        super().setUp()
        for k in ("open", "pin", "part"):
            self.sh.s.remove("marco/events/" + k)
        EVL.set_mode(self.m, "loupe")
        self.m.set_filter("all")
        self.m.grid.setCurrentRow(1)
        pump()

    def tearDown(self):
        self.sh.tabs.view_buttons["one"].click()
        self.sh.menus.input.set_mode("auto", emit=True)
        pump()

    def deck(self) -> EF.EventsDeck:
        self.on()
        pump()
        return self.m.mc

    def shown(self, d) -> set:
        return {k for k, b in d.bt.items() if b.isVisible()}

    def test_icons_with_their_name(self):
        """D-512: cada tarea lleva su dibujo y su nombre; lo que se resume junto al dibujo se dice entero en la ayuda y al lector de pantalla."""
        import shell_buttons as B
        d = self.deck()
        self.assertEqual(set(d.icons), set(d.bt))
        for k, b in d.bt.items():
            shots = [B.task_icon(b.icon_name, 26, b.color(), st).toImage() for st in ("", "on", "off")]
            self.assertFalse(any(shots[i] == shots[j] for i, j in ((0, 1), (0, 2), (1, 2))), k)
        b = d.bt["review"]
        self.assertRegex(b.value(), r"^faltan \d+$")
        self.assertEqual(b._small(b.value()), b.value().split()[1])
        self.assertIn(b.value(), b.accessibleName())
        self.assertTrue(b.toolTip().startswith(b.value() + "\n"))
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            pump()
            for part, _w, _t in d.parts:
                d.choose(part)
                pump()
                lines = [x for x in d.bar.findChildren(QWidget, options=Qt.FindDirectChildrenOnly) if x.isVisible() and x not in d.bt.values()]
                self.assertEqual({id(x) for x in lines}, {id(x) for x in d.lines}, (mode, part))                    # ni una raya de la parte de antes
                self.assertGreaterEqual(d.bar.width() if mode != "pen" else 9999, d.lay.sizeHint().width())   # la barra, a la medida de lo que lleva
                for k, b in d.bt.items():
                    if b.isVisible():
                        i, room = B.ICONS[b._mode], b.width()
                        self.assertGreaterEqual(room, B.QFontMetricsF(b._fonts()[0]).horizontalAdvance(b.word()) + 8, (mode, k))      # el nombre, entero
                        self.assertGreaterEqual(b.height(), {"touch": 44, "pen": 36}.get(mode, 34))
                        self.assertGreater(room, i["icon"])

    def test_a_figure_that_comes_makes_its_room(self):
        """Sin cifra no queda hueco junto al dibujo; al llegar, la barra le hace sitio."""
        d = self.deck()
        d.choose("adjust")
        pump()
        b = d.bt["bw"]
        self.assertEqual(b._small(b.value()), "")
        thin, bar = b.width(), d.bar.width()
        with mock.patch.object(EF.EventsDeck, "value", lambda self, k: "Alto contraste" if k == "bw" else ""):
            d.sync()
            pump()
            self.assertGreaterEqual(b.width(), b.sizeHint().width())
        d.sync()
        pump()
        self.assertEqual((b.width(), d.bar.width()), (thin, bar))

    # ------------------------------------------------------------ mando a mando
    def test_every_control_is_still_there(self):
        m = self.m
        ctx = m.ev_ok.parentWidget()
        bar = {b for b in ctx.findChildren(QAbstractButton)} - {m.ev_fold.pin_btn, m.ev_fold.fold_btn}
        self.assertEqual(bar, {*m.ev_mode_btn.values(), *(getattr(m, n) for n in BAR)})            # si alguien añade uno, que diga adónde va
        right = m.ev_histo.parentWidget()
        keep = [w for w in right.findChildren(QWidget, options=Qt.FindDirectChildrenOnly) if w.objectName() not in ("evLbl", "evLine", "evNone", "evUse")]
        d = self.deck()
        for w in (*keep, m.p_ev, m.p_look, m.p_lut, m.p_ang, m.refs):
            self.assertTrue(d.panel.isAncestorOf(w), w)
        self.assertTrue(d.strip.isAncestorOf(m.grid) and d.strip.isAncestorOf(m.people_bar) and d.note.isAncestorOf(m.banner))
        self.assertTrue(set(m.ev_mode_btn) | set(BAR.values()) <= set(d.bt))
        self.assertEqual(set(d._fills["fmt"][2]), {m.p_fmt.itemText(i) for i in range(m.p_fmt.count())})
        self.assertEqual(set(d._fills["bw"][2]), {m.p_bw.itemText(i) for i in range(m.p_bw.count())})
        menu = QMenu()
        d.fill_more(menu)
        words = [a.text() for a in menu.actions()]
        for x in ("Qué fotos se ven", "Favorita", "Antes y después", "Referencias", "Copiar la edición", "Pegar la edición", "Pegarla a varias", "Retocar en Studio", "Retocar en Edits",
                  "Convertir la foto en vector", "¿Cómo editar", "Procesar todo", "Volver a analizar"):
            self.assertTrue(any(w.startswith(x) for w in words), (x, words))
        parts = [t for _k, _w, ts in d.parts for t in ts]
        self.assertEqual(len(parts), len(set(parts)))
        self.assertEqual(set(parts) | {*EF.START, *EF.BUSY, "more"}, set(d.bt))

    def test_off_leaves_everything_in_its_place(self):
        m = self.m
        settle(m)
        before, area, uses = tree(m), m.preview._area(), m.ev_uses
        d = self.deck()
        for k in ("photo", "crop", "level", "bw", "ai", "refs", "grid", "compare", "loupe"):
            d.press(k)
            pump()
        self.f.set_on(False)
        pump(10)
        after = tree(m)
        self.assertEqual(set(before), set(after))
        name = lambda w: (type(w).__name__, w.objectName())      # noqa: E731
        self.assertEqual([], [(name(w), before[w], after[w]) for w in before if before[w] != after[w] and w is not m.ev_toast])
        self.assertIsNone(m.mc)
        self.assertEqual((m.preview._area().x(), area.x()), (10, 10))
        self.assertIs(m.ev_uses, uses)
        self.assertFalse(any(s.mc or s.on_drag for s in m.ev_sliders.values()))
        self.assertEqual(m._ev_page.layout().contentsMargins().top(), 0)

    # ------------------------------------------------------------ tareas
    def test_the_selector_and_the_decision(self):
        d, m = self.deck(), self.m
        self.assertEqual(self.shown(d), {"loupe", "grid", "compare", "review", "approve", "discard", "more"})
        self.assertEqual(d.bt["loupe"].value(), "2 de 24")
        ph = m.cur
        ph.keep, ph.reviewed, ph.reason = True, False, ""
        d.sync()
        self.assertFalse(d.bt["approve"].is_on() or d.bt["discard"].is_on())              # sin decidir, ninguno lleno (D-499)
        d.bt["discard"].click()
        self.assertEqual((ph.keep, d.bt["discard"].is_on(), d.bt["approve"].is_on(), d.bt["discard"].value()), (False, True, False, "a mano"))
        d.bt["approve"].click()
        self.assertEqual((ph.keep, d.bt["discard"].is_on(), d.bt["approve"].is_on()), (True, False, True))
        self.f._sync_bottom()
        self.assertTrue(self.f.b_undo.isVisible() and self.f.b_undo.isEnabled())
        self.f.b_undo.click()
        self.assertFalse(ph.keep)
        d.picks["adjust"].click()
        pump()
        self.assertEqual(self.shown(d), {"photo", "crop", "level", "bw", "ai", "presets", "more"})
        d.picks["deliver"].click()
        pump()
        self.assertEqual(self.shown(d), {"pick", "adelanto", "export", "drive", "out", "more"})
        with mock.patch.object(EVL, "export_session") as ex:
            d.bt["export"].click()
        ex.assert_called_once()

    def test_panels_change_the_photo_and_undo(self):
        d, m = self.deck(), self.m
        d.bt["bw"].click()
        self.assertEqual((d.at, d.part), ("bw", "adjust"))
        t = m.p_bw.itemText(2)
        d._fills["bw"][2][t].click()
        self.assertEqual((m.p_bw.currentText(), d.bt["bw"].value()), (t, t))
        EVL.do(m, "undo")
        self.assertEqual(m.p_bw.currentIndex(), 0)
        d.press("level")
        n = len(m._ev_undo)
        m.p_ang.setValue(1.5)
        m.p_ang.setValue(2.0)
        d.sync()
        self.assertEqual((len(m._ev_undo) - n, d.bt["level"].value()), (1, "2,0°"))
        EVL.do(m, "undo")
        self.assertEqual(m.p_ang.value(), 0)
        EVL.do(m, "crop")                                                   # el menú circular abre el mismo panel
        self.assertEqual(d.at, "crop")
        for k in EF.PAGES:
            d.open(k)
            pump()
            if k != "refs":
                self.assertLessEqual(d.pages[k].widget().minimumSizeHint().width(), d.pages[k].viewport().width(), k)

    def test_what_nobody_reviewed_is_said(self):
        d, m = self.deck(), self.m
        ph = m.cur
        ph.reviewed, ph.keep = False, True
        d.sync()
        EVL.refresh(m)
        self.assertEqual(m.ev_state.text(), "Sin revisar · se entregará")
        ph.keep = False
        EVL.refresh(m)
        self.assertEqual(m.ev_state.text(), "Sin revisar · se descartará")
        d.press("approve")
        EVL.refresh(m)
        self.assertEqual((m.ev_state.text(), ph.keep, ph.reviewed), ("Aprobada", True, True))

    def test_the_strip_grows_with_the_faces(self):
        d, m = self.deck(), self.m
        pb = m.people_bar
        pb.hide()                                                     # otra prueba pudo dejarla a la vista
        QTest.qWait(400)
        self.assertTrue(until(lambda: not d.soon.isActive()))
        low = m.ev_strip.height()
        pb.show()
        self.assertTrue(until(lambda: m.ev_strip.height() - low >= pb.scroll.height() > 0 and not d.soon.isActive()))
        full = m.ev_strip.height()
        self.assertGreaterEqual(full - low, pb.scroll.height())
        self.assertGreaterEqual(pb.height(), pb.scroll.height())
        self.assertGreater(m.grid.height(), 60)                       # y las fotos siguen enteras
        pb.b_fold.setChecked(False)
        self.assertTrue(until(lambda: m.ev_strip.height() < full - 40))
        pb.b_fold.setChecked(True)
        pb.hide()
        self.assertTrue(until(lambda: m.ev_strip.height() == low and not d.soon.isActive()), (m.ev_strip.height(), low))
        QTest.qWait(400)
        self.assertLessEqual(d.strip.geometry().bottom(), self.f.low_right.y())
        self.assertFalse(d.soon.isActive())                           # y se queda quieta: no se recoloca sin parar

    def test_the_faces_are_not_cut_without_the_frame(self):
        """Fallo de antes, con el marco apagado: las caras aparecían estando ya en la Lupa y la tira no crecía."""
        self.f.set_on(False)
        self.sh.switch("events")
        m = self.m
        pb = m.people_bar
        pb.hide()
        QTest.qWait(150)
        low = m.ev_strip.height()
        pb.show()
        QTest.qWait(200)
        full = m.ev_strip.height()
        self.assertGreaterEqual(full - low, pb.scroll.height())
        self.assertGreaterEqual(pb.height(), pb.scroll.height())
        pb.b_fold.setChecked(False)
        QTest.qWait(200)
        self.assertLess(m.ev_strip.height(), full - 40)
        pb.b_fold.setChecked(True)
        pb.hide()
        QTest.qWait(200)
        self.assertEqual(m.ev_strip.height(), low)

    def test_empty_screens_say_what_to_do(self):
        d, m = self.deck(), self.m
        d.sync()
        self.assertFalse(d.blank.isVisible())
        d.press("compare")
        d.sync()
        self.assertTrue(d.blank.isVisible() and d.blank.text.text() and not d.blank.go.isVisible())
        m.grid.setCurrentRow(m.grid.currentRow() + 1)
        d.sync()
        self.assertFalse(d.blank.isVisible())
        d.press("grid")
        pump(12)
        room = m.grid.viewport().width()
        self.assertLess(room % (m.ev_cell.width() + 4), 40)                   # sin franja a la derecha
        self.f.set_on(False)
        pump()
        self.assertIsNone(m.ev_cell)

    def test_the_keys_of_the_review(self):
        d, m = self.deck(), self.m
        d.press("approve")
        m.grid.setFocus()
        for k, now in ((Qt.Key_R, False), (Qt.Key_A, True), (Qt.Key_X, False), (Qt.Key_P, True)):
            QTest.keyClick(m.grid, k)
            self.assertEqual(m.cur.keep, now, k)
        QTest.keyClick(m.grid, Qt.Key_B)
        self.assertTrue(d._bw())
        QTest.keyClick(m.grid, Qt.Key_B)
        QTest.keyClick(m.grid, Qt.Key_C)
        self.assertEqual((d.at, d.part), ("crop", "adjust"))
        QTest.keyClick(m.grid, Qt.Key_Backslash)
        self.assertEqual(m.preview.cmp.mode, "full")
        QTest.keyClick(m.grid, Qt.Key_Backslash)
        prop = mock.Mock(folder=m.src.text().strip())
        with mock.patch.object(m, "propagator", return_value=(prop, {}, {})):
            QTest.keyClick(m.grid, Qt.Key_V, Qt.ControlModifier)
            prop.apply.assert_not_called()                                 # nada copiado
            m._edit_clip = (prop.folder, {"desc": "Luz", "src": "a"})
            QTest.keyClick(m.grid, Qt.Key_V, Qt.ControlModifier)
        prop.apply.assert_called_once()
        m._edit_clip = None
        self.f.set_on(False)
        pump()
        keep = m.cur.keep
        QTest.keyClick(m.grid, Qt.Key_R)
        self.assertEqual(m.cur.keep, keep)                                 # apagado, las de siempre

    def test_before_and_during_the_analysis(self):
        d, m = self.deck(), self.m
        photos, m.photos = m.photos, []
        try:
            d.sync()
            pump()
            self.assertEqual(self.shown(d), {"analyze", "auto", "more"})
            self.assertFalse(d.sel.isVisible() or d.panel.isVisible() or d.strip.isVisible())
            m.photos = photos
            with mock.patch.object(EF.EventsDeck, "working", return_value=True):
                d.sync()
                pump()
                self.assertEqual(self.shown(d), {"progress", "cancel", "more"})
        finally:
            m.photos = photos

    def test_modes_and_full_pages(self):
        d, m = self.deck(), self.m
        self.assertTrue(d.strip.isVisible() and m.grid.isVisible())
        d.press("grid")
        pump()
        self.assertTrue(m.grid.isVisible() and d.filters.isVisible() and not d.strip.isVisible())
        top = m.grid.mapTo(self.f.root, QPoint(0, 0)).y()
        self.assertGreaterEqual(top, self.f.left.geometry().bottom())
        self.assertLessEqual(top + m.grid.height(), d.bar.y())
        d.f_btn["drop"].click()
        self.assertEqual(m.filter, "drop")
        d.f_btn["all"].click()
        d.press("loupe")
        d.press("presets")
        pump(12)
        self.assertFalse(d.bar.isVisible() or m.marco_flota)
        m.presets_page.back()
        d.sync()
        pump(12)
        self.assertTrue(d.bar.isVisible() and m.marco_flota)

    def test_the_steps_of_pick_go_to_the_bar(self):
        d, m = self.deck(), self.m
        d.choose("deliver")
        d.press("pick")
        pump(12)
        d.sync()
        words = [x.word() for _b, x in d.step_of]
        self.assertTrue(any(w.startswith("Proponer") for w in words) and "Cancelar" in words, words)
        self.assertTrue(d.steps.isVisible() and not d.bar.isVisible() and not any(b.isVisible() for b, _x in d.step_of))
        self.assertFalse(any(d.steps.geometry().intersects(g.geometry()) for g in (self.f.low_left, self.f.low_right)))
        main, shown = next((b, x) for b, x in d.step_of if x.word().startswith("Proponer"))
        for on in (False, True):                          # apagado, sin el color: en naranja parecía que se podía pulsar
            main.setEnabled(on)
            d.sync()
            pump(4)
            self.assertEqual((shown.isEnabled(), shown.is_on()), (on, on))
        next(x for _b, x in d.step_of if x.word() == "Cancelar").click()
        d.sync()
        pump(12)
        self.assertTrue(d.bar.isVisible() and not d.steps.isVisible())

    def test_the_steps_of_adelanto_go_to_the_bar(self):
        d, m = self.deck(), self.m
        d.choose("deliver")
        d.press("adelanto")
        self.assertTrue(wait_page(m.pick_view, "grid"))
        for page, words in (("grid", {"Salir", "Elegir", "Entregar"}), ("accept", {"Elegir", "Entregar", "Editar y guardar"})):
            m.pick_view.go(page)
            d.sync()
            pump(12)
            self.assertTrue(words <= {x.word() for _b, x in d.step_of}, (page, [x.word() for _b, x in d.step_of]))
            by = {x.word(): x for _b, x in d.step_of}
            here, go = ("Elegir", "Entregar") if page == "grid" else ("Entregar", "Editar y guardar")
            self.assertEqual(([w for w, x in by.items() if x.here], [w for w, x in by.items() if x.is_on()]), ([here], [go]))
            self.assertEqual([], [b.text() for b in m.pick_view.findChildren(QAbstractButton, options=Qt.FindDirectChildrenOnly) if b.isVisible()])   # ni uno del paso de antes
        m.pick_view.close_view()
        d.sync()
        pump(12)
        self.assertTrue(d.bar.isVisible())

    def test_adelanto_inside(self):
        """Las fotos al centro en las dos pantallas, un solo panel a la derecha y nada debajo de los grupos; al apagar, la de siempre."""
        import shell_inside as IN
        d, m = self.deck(), self.m
        for size in ((1366, 768), (1500, 900)):
            self.sh.resize(*size)
            d.choose("deliver")
            d.press("adelanto")
            v = m.pick_view
            self.assertTrue(wait_page(v, "grid"))
            for page in ("grid", "accept"):
                v.go(page)
                d.sync()
                QTest.qWait(120)
                root = self.f.root
                at = lambda w: w.rect().translated(w.mapTo(root, QPoint(0, 0)))  # noqa: E731,B023
                side, = [s for s in v.stack.currentWidget().findChildren(IN.Side)]
                self.assertEqual(len(v.pics), len(v.pick.sel))
                self.assertGreater(v.wall.width(), 2 * side.width())
                for g in (self.f.left, self.f.right, self.f.low_left, self.f.low_right, d.steps):
                    for w in (side, v.wall):
                        self.assertFalse(at(w).intersects(g.geometry()), (size, page, g.accessibleName()))
                self.assertFalse(at(side).intersects(at(v.wall)))
                self.assertTrue(all(p.pm is None or abs(p.width() / p.height() - p.ratio()) < .05 for p in v.pics.values()))    # enteras
                if size[0] == 1500:                                    # todas a la vista
                    self.assertEqual(v.wall.verticalScrollBar().maximum(), 0)
            v.pics[v.pick.sel[2]].clicked.emit()                       # desde «Entregar», tocar una vuelve a elegirla
            self.assertEqual((v.page, v.cur), ("grid", v.pick.sel[2]))
            v.close_view()
            pump()
        d.press("adelanto")
        self.assertTrue(wait_page(v, "grid"))
        self.f.set_on(False)
        pump(12)
        self.assertFalse(v.findChildren(IN.Side) and v.stack.currentWidget().findChildren(IN.Side))
        self.assertTrue(v.h1.isVisible() and v.seg_n.b["24"].isChecked() and not v.property("inTone"))
        v.close_view()

    def test_pick_inside(self):
        """«Entrégame» con las mismas piezas: cada página se abre, con su panel, y lo que decían las teclas también está en botones."""
        import shell_inside as IN
        d, m = self.deck(), self.m
        d.choose("deliver")
        d.press("pick")
        v = m.pick_view
        v._set_n(8)
        v.propose()
        for page in ("grid", "swap", "faces", "accept", "ask"):
            if page == "swap":
                v.show_swap(v.pick.sel[1])
            elif page == "faces":
                v.show_faces(v.pick.sel[0])
            else:
                v.go(page)
            d.sync()
            pump(12)
            self.assertEqual(len(v.stack.currentWidget().findChildren(IN.Side)), 1, page)
            self.assertTrue(d.steps.isVisible() and not v.h1.isVisible(), page)
        v.go("grid")
        k = v.cur
        v.this_b[1].click()
        self.assertEqual(v.pick.hand.get(k), "in")
        v.this_b[2].click()
        self.assertNotIn(k, v.pick.sel)
        v.close_view()
        P.save_draft(v.wd, None)                                 # sin propuesta a medias para las demás

    def test_session_slider_stays_alone(self):
        d, m = self.deck(), self.m
        tr = m.ev_sliders["contrast"].track
        c = tr.rect().center()
        QTest.mousePress(tr, Qt.LeftButton, Qt.NoModifier, c)
        QTest.mouseMove(tr, c + QPoint(20, 0))
        self.assertTrue(d.solo and not d.bar.isVisible())
        QTest.mouseRelease(tr, Qt.LeftButton, Qt.NoModifier, c + QPoint(20, 0))
        pump()
        self.assertTrue(not d.solo and d.bar.isVisible())
        self.assertNotEqual(m.session_adj["contrast"], 0)
        m.ev_sliders["contrast"].set_value(0, emit=True)

    # ------------------------------------------------------------ sitios
    def test_nothing_overlaps(self):
        d, f = self.deck(), self.f
        for w, h, mode in ((1366, 740, "mouse"), (1366, 740, "touch"), (1500, 900, "pen")):
            self.sh.resize(w, h)
            self.sh.menus.input.set_mode(mode, emit=True)
            pump(10)
            gs = [g for g in (f.left, f.right, f.low_left, f.low_right, d.bar, d.sel, d.panel, d.strip) if g.isVisible()]
            for i, a in enumerate(gs):
                for b in gs[i + 1:]:
                    self.assertFalse(a.geometry().intersects(b.geometry()), (mode, a.accessibleName(), b.accessibleName()))

    def test_tab_and_split(self):
        d = self.deck()
        self.f.tuck(True)
        pump()
        self.assertFalse(d.bar.isVisible() or d.sel.isVisible() or d.strip.isVisible() or d.panel.isVisible())
        self.f.tuck(False)
        self.sh.tabs.view_buttons["split"].click()
        pump(12)
        self.assertTrue(d.bar.isVisible() and self.m.isAncestorOf(d.bar))

    def test_everything_done_to_a_photo_is_undone(self):
        """Ctrl+Z devuelve la foto como estaba, también si seguía sin revisar; un regulador que se arrastra es un paso."""
        self.deck()
        m, ph = self.m, self.m.cur
        was = EVL._decided(ph)
        look = m.p_look.itemText(2)
        for change in (lambda: m.set_keep(not ph.keep), lambda: m.set_fav(not ph.fav), lambda: m.p_look.setCurrentText(look),
                       lambda: [m.p_ev.setValue(x / 10) for x in (3, 6, 9)], lambda: m.p_ang.setValue(2.0), lambda: m.p_enh.toggle()):
            m._ev_undo.clear()
            change()
            pump()
            self.assertNotEqual(EVL._decided(ph), was)
            self.assertEqual(len(m._ev_undo), 1)
            EVL.do(m, "undo")
            pump()
            self.assertEqual(EVL._decided(ph), was)

    def test_the_last_sessions_at_the_start(self):
        """Sin carpeta: las últimas sesiones que siguen en su sitio, y se abren aquí aunque la última vez fuera en Studio."""
        import shell_frame_tasks as FT
        from shell_welcome import Recent
        d = self.deck()
        c = self.sh.recent_works
        rows = [Recent(n, "Studio", "studio", 1.0, n, kind=k, target="studio", missing=x) for n, k, x in (("Boda", "session", False), ("Cartel", "doc", False), ("Ida", "session", True))]
        with mock.patch.object(c, "all", rows), mock.patch.object(c, "open") as go, mock.patch.object(c, "refresh"):
            w = FT.Blank(None, "events", lambda: None)
            self.addCleanup(w.deleteLater)
            w.resize(1000, 600)
            w.say(d.fc, "Elige", "La carpeta", "Abrir", works=True)
            self.assertEqual([x.text() for x in w.cards], ["Boda"])
            w.cards[0].click()
            self.assertEqual((go.call_args[0][0].name, go.call_args[0][0].target), ("Boda", "events"))
            w.say(d.fc, "Analiza", "La sesión", "Analizar")
            self.assertEqual((w.cards, w.last.isHidden()), ([], True))

    def test_a_filter_with_nothing_says_so(self):
        """Un filtro sin fotos no deja la rejilla ni la tira en negro: lo dice y lleva a «Todas»."""
        d, m = self.deck(), self.m
        was = [p.fav for p in m.photos]
        self.addCleanup(lambda: [setattr(p, "fav", x) for p, x in zip(m.photos, was)])
        for p in m.photos:
            p.fav = False
        for mode, w in (("grid", d.none), ("loupe", d.none_strip)):
            d.press(mode)
            pump()
            m.seg_btn["fav"].click()
            pump()
            self.assertTrue(w.isVisible(), mode)
            (w.go if mode == "grid" else w).click()
            pump()
            self.assertEqual((m.filter, w.isVisible(), m.seg_btn["all"].isChecked()), ("all", False, True))


if __name__ == "__main__":
    unittest.main()
