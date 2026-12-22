"""PhootFlow en directo: la pantalla del evento, con el motor de verdad, la cámara simulada y pantallas de mentira."""
import tests._qt_env  # noqa: F401
import json
import os
import subprocess
import sys
import textwrap
import unittest
from unittest import mock

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest

from live import wall as W
from live import wall_view as WV
from tests.test_live_view import Base, app, spin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def items(*keys, **version):
    return [{"key": k, "path": "", "version": version.get(k, "1")} for k in keys]


class Order(unittest.TestCase):
    def test_goes_round_and_new_ones_jump_ahead_once(self):
        pl = W.Playlist()
        self.assertEqual(pl.next(), "")
        pl.update(items("a", "b", "c"))
        self.assertEqual([pl.next() for _ in range(4)], ["a", "b", "c", "a"])   # las de partida no son nuevas
        pl.update(items("a", "b", "c", "n"))
        self.assertEqual([pl.next() for _ in range(5)], ["n", "b", "c", "n", "a"])
        pl.update(items("a", "c", "n"))                                         # quitada
        pl.update(items("a", "b", "c", "n"))                                    # y vuelta a poner: no salta delante
        self.assertEqual([pl.next() for _ in range(4)], ["c", "n", "b", "a"])

    def test_waiting_their_turn(self):
        pl = W.Playlist()
        pl.update(items("a", "b"), ahead=False)
        pl.next()
        pl.update(items("n", "a", "b"), ahead=False)                            # tomada antes, pero llega después
        self.assertEqual([pl.next() for _ in range(3)], ["b", "n", "a"])

    def test_removing_those_already_seen_keeps_the_place(self):
        pl = W.Playlist()
        pl.update(items(*"abcde"))
        [pl.next() for _ in range(3)]
        pl.update(items("c", "d", "e"))
        self.assertEqual(pl.next(), "d")

    def test_bad_options_are_the_default_ones(self):
        self.assertEqual(W.clean({"which": "todo", "every": True, "logo": "sí", "effect": W.CUT, "x": 1}),
                         dict(W.DEFAULTS, effect=W.CUT))
        self.assertEqual(W.clean([1]), W.DEFAULTS)


class Heavy(unittest.TestCase):
    def test_edits_engine_is_never_loaded_for_the_first_time_in_a_thread(self):
        """Cargado por primera vez en un hilo, el proceso se cerraba solo a veces."""
        code = textwrap.dedent("""
            import tests._qt_env, sys, threading, tempfile
            class Guard:
                def find_spec(self, name, path=None, target=None):
                    if name == "edits_engine" and threading.current_thread() is not threading.main_thread():
                        print("CARGADO EN UN HILO", flush=True)
            sys.meta_path.insert(0, Guard())
            if sys.argv[1] == "ventana":
                import live.view
            elif sys.argv[1] == "entrega":
                import live.deliver
            else:
                from live import session as L
                s = L.LiveSession(tempfile.mkdtemp(), workers=1, poll=.05)
                s.open(); s.start()
                threading.Thread(target=lambda: __import__("edits_engine")).start()
                s.close()
            print("LISTO", "edits_engine" in sys.modules, flush=True)
        """)
        for how in ("ventana", "entrega", "motor"):
            r = subprocess.run([sys.executable, "-c", code, how], cwd=ROOT, capture_output=True, text=True, timeout=180)
            self.assertIn("LISTO True", r.stdout, how + r.stderr[-800:])
            self.assertNotIn("EN UN HILO", r.stdout, how)


class Wall(Base):
    def setUp(self):
        self.geo = {"A@1440x860": QRect(0, 0, 1290, 770), "Sala@800x450": QRect(5000, 0, 800, 450)}
        p = mock.patch.object(WV, "displays", lambda: [
            {"id": k, "name": k, "geo": QRect(g), "dpr": 1.0, "screen": None} for k, g in self.geo.items()])
        p.start()
        self.addCleanup(p.stop)
        super().setUp()
        self.w = self.v.wall

    def go(self, n=3, keep=True, on=True):
        self.begin()
        self.arrive(n)
        self.k = sorted(self.v.s.photos)
        if keep:
            for k in self.k:
                self.v.s.decide(k, keep=True)
        self.w.sync()
        if on:
            self.assertTrue(self.w.turn_on())
            self.until(lambda: self.w.stage.cur or not keep)

    def seen(self):
        return self.w.stage.cur[0] if self.w.stage.cur else ""

    def grab(self):
        return self.w.win.grab().toImage()

    def black(self, img):
        return all(img.pixelColor(x, y).name() == "#000000" for x in range(0, img.width(), 23) for y in range(0, img.height(), 19))

    def test_only_what_was_kept_is_ever_shown(self):
        self.go(4, keep=False)
        self.assertEqual((self.seen(), self.black(self.grab())), ("", True))    # sin mirar: nada
        s = self.v.s
        s.decide(self.k[0], keep=False)
        s.decide(self.k[1], fav=True)
        s.proposals[self.k[2]] = "Ojos cerrados"
        self.w.sync()
        self.assertEqual(set(self.w.stage.pl.items), {self.k[1]})
        self.w.which[W.ALL].click()                                             # lo elige él
        self.assertEqual(set(self.w.stage.pl.items), {self.k[1], self.k[3]})    # ni descartada ni propuesta
        self.w.which[W.FAV].click()
        self.assertEqual(set(self.w.stage.pl.items), {self.k[1]})

    def test_nothing_but_photos_no_names_no_warnings_no_cursor(self):
        self.go()
        win = self.w.win
        self.assertEqual((win.cursor().shape(), win.children()), (Qt.BlankCursor, []))
        self.assertTrue(win.windowFlags() & Qt.FramelessWindowHint)
        self.assertEqual(win.geometry(), self.geo["Sala@800x450"])
        said = []
        real = QPainter.drawText
        with mock.patch.object(QPainter, "drawText", lambda *a: (said.append(a), real(*a))[1]):
            img = QImage(800, 450, QImage.Format_RGB32)
            p = QPainter(img)
            self.w.stage.paint(p, QRectF(0, 0, 800, 450), win.font())
            p.end()
        self.assertEqual(said, [])

    def test_it_does_not_take_the_focus_and_does_not_keep_the_app_open(self):
        self.go()                                                               # «offscreen» activa siempre lo nuevo: se mira que se pida
        self.assertTrue(self.w.win.testAttribute(Qt.WA_ShowWithoutActivating))
        self.assertFalse(self.w.win.testAttribute(Qt.WA_QuitOnClose))

    def test_removing_from_the_live_page_is_immediate_and_is_not_discarding(self):
        self.go(2)
        now, st = self.v.now, self.w.stage
        now.show_key(self.seen())
        out = self.seen()
        self.assertTrue(now.b_wall.isVisible())
        now.b_wall.click()
        self.assertNotEqual(self.seen(), out)                                   # antes de volver al bucle de eventos
        self.assertTrue(st.prev is None and (st.cur is None))
        self.assertTrue(self.black(self.grab()))
        self.assertTrue(self.v.s.photos[out].keep and self.v.s.photos[out].reviewed)
        self.assertEqual(now.b_wall.text(), "Volver a ponerla")
        self.until(lambda: self.seen() and self.seen() != out)
        self.assertIsNone(st.prev)                                              # sin fundido desde la quitada
        self.w.b_back.click()
        self.assertIn(out, st.pl.items)

    def test_removed_stays_removed_another_day_and_what_is_shown_starts_safe(self):
        self.go(2, on=False)
        self.w.toggle_photo(self.k[0])
        self.w.set("which", W.ALL)
        self.w.set("effect", W.CUT)
        self.v.stop_event()
        w = self.v = self.view()
        w.folder = self.folder
        w.new_event()
        w.pick_folder()
        w.start_event()
        self.assertEqual((w.s.wall_hidden(), w.wall.opts["which"]), ([self.k[0]], W.ALL))
        w.stop_event()
        with open(os.path.join(self.cfg, "directo", "pantalla.json"), encoding="utf-8") as f:
            self.assertNotIn("which", json.load(f))                             # otro evento empieza por «las que conservo»
        self.assertEqual(W.load(self.cfg, mock.Mock(store=mock.Mock(get=lambda *a: None)))["effect"], W.CUT)

    def test_discarding_and_undo_reach_the_room_at_once(self):
        self.go(1)
        self.v.now.show_key(self.k[0])
        self.v.now.decide(keep=False)
        self.assertEqual((self.seen(), self.black(self.grab())), ("", True))
        self.v.now.undo()
        self.until(lambda: self.seen() == self.k[0])

    def test_a_photo_being_read_when_removed_never_arrives(self):
        self.go(2)
        st = self.w.stage
        st.advance()
        coming = st._want[0]
        self.v.s.wall_hide(coming)
        self.w.sync()
        spin(400)
        self.assertNotEqual(self.seen(), coming)

    def test_unplugging_hides_it_and_plugging_it_back_brings_it_back(self):
        self.go()
        win, sala = self.w.win, self.geo.pop("Sala@800x450")
        self.w._screen_removed(mock.Mock(geometry=lambda: sala))
        self.assertFalse(win.isVisible())
        self.assertEqual(self.w.state, WV.LOST)
        self.arrive()                                                           # el directo sigue
        self.assertIn("desconectado", self.w.said.text())
        spin(700)
        self.assertIsNone(self.w.win)                                           # y no salta a la de trabajo
        self.geo["Sala@1920x1080"] = QRect(1290, 0, 1920, 1080)                 # la misma, con otra resolución
        self.w._screens()
        self.assertEqual((self.w.state, self.w.win.geometry()), (WV.ON, QRect(1290, 0, 1920, 1080)))

    def test_if_windows_moves_it_away_it_hides(self):
        self.go()
        win = self.w.win
        win.move(QPoint(100, 100))
        app.processEvents()
        self.assertFalse(win.isVisible())

    def test_the_screen_of_the_work_is_never_offered(self):
        self.geo.pop("Sala@800x450")
        self.go(1, on=False)
        self.assertFalse(self.w.turn_on() or self.w.b_on.isEnabled())
        self.v.frame.go("wall")
        self.assertTrue(self.w.no_screen.isVisible())

    def test_dragging_phootflow_onto_it_uncovers_the_work(self):
        self.go()
        self.v.move(4600, 0)                                                    # su centro cae en la sala
        self.w._screens()
        self.assertEqual((self.w.state, self.w.win), (WV.LOST, None))
        self.assertIn("PhootFlow está en esa pantalla", self.w.said.text())

    def test_escape_is_black_and_freeze_holds(self):
        self.go(3)
        st = self.w.stage
        QTest.keyClick(self.w.win, Qt.Key_Escape)
        self.assertTrue(st.black and self.black(self.grab()))
        self.w.b_black.click()
        self.until(lambda: not self.black(self.grab()))
        self.w.b_freeze.click()
        was, t = self.seen(), st.clock()
        st.clock = lambda: t + 60
        st.tick()
        spin(300)
        self.assertEqual(self.seen(), was)
        self.w.b_freeze.click()
        st.clock = lambda: t + 120
        st.tick()
        self.until(lambda: self.seen() != was)

    def test_back_from_black_the_photo_is_whole_at_once(self):
        """Aunque Esc llegue cuando la foto empezaba a fundirse, o la foto llegue estando en negro."""
        self.go(2)
        st, now = self.w.stage, self.w.stage.clock()
        st.clock = lambda: now                                                  # reloj parado: el fundido no avanza solo
        st.prev, st._fade_from = None, now
        self.assertTrue(self.black(self.grab()))                                # recién empezado, aún no se ve
        QTest.keyClick(self.w.win, Qt.Key_Escape)
        self.w.b_black.click()
        self.assertFalse(self.black(self.grab()))
        QTest.keyClick(self.w.win, Qt.Key_Escape)
        st.cur = None
        self.w.sync()
        self.until(lambda: st.cur)
        self.assertTrue(self.black(self.grab()))
        self.w.b_black.click()
        self.assertFalse(self.black(self.grab()))

    def test_folder_gone_keeps_the_photo_and_says_nothing(self):
        self.go(3)
        was = self.seen()
        with mock.patch.object(WV._Load, "run", lambda self: self.to.done.emit(self.token, QImage())):
            for _ in range(4):
                self.w.stage.advance()
                spin(120)
        self.assertEqual(self.seen(), was)
        self.assertFalse(self.black(self.grab()))

    def test_stopping_the_event_turns_it_off(self):
        self.go()
        win = self.w.win
        self.v.stop_event()
        self.assertFalse(win.isVisible())
        self.assertEqual((self.w.state, self.w.stage.cur), (WV.OFF, None))
        self.assertFalse(self.v.frame.nav.item(self.v.frame.keys().index("wall")).flags() & Qt.ItemIsEnabled)

    def test_event_name_first_only_if_asked(self):
        self.go(1, on=False)
        self.w.sw_title.click()
        self.w.turn_on()
        self.assertGreater(self.w.stage.title_until, self.w.stage.clock())
        self.assertEqual(self.w.stage.name, "Boda de prueba")
        self.until(lambda: self.w.stage.cur)
        self.assertGreaterEqual(self.w.stage.due, self.w.stage.title_until + self.w.opts["every"])     # la primera, su tiempo entero

    def test_new_kept_photo_comes_soon_and_effects_paint(self):
        self.go(2)
        st = self.w.stage
        self.arrive()
        new = (set(self.v.s.photos) - set(self.k)).pop()
        t = st.clock()
        self.v.s.decide(new, keep=True)
        self.w.sync()
        self.assertLessEqual(st.due, max(t, st.since + 3.01))
        for fx in (W.ZOOM, W.CUT, W.FADE):
            self.w.set("effect", fx)
            st.advance()
            self.until(lambda: st._want is None)
            spin(200)
            self.assertFalse(self.black(self.grab()), fx)

    def test_every_option_is_big_enough_to_touch(self):
        self.go(1)
        self.v.frame.go("wall")
        app.processEvents()
        for o in [*self.w.which.values(), *self.w.screens_group.buttons(), *self.w.chips.values(), self.w.b_on]:
            self.assertGreaterEqual(o.height(), 44)

    def test_without_a_brand_logo_the_switch_is_off(self):
        self.go(1, on=False)
        self.assertFalse(self.w.sw_logo.isEnabled() or self.w.sw_logo.isChecked())
        img = QImage(120, 40, QImage.Format_ARGB32)
        img.fill(QColor("#00FF00"))
        path = os.path.join(self.root, "logo.png")
        img.save(path)
        with mock.patch.object(WV, "brand_logo", lambda _c: {"path": path, "name": "Estudio", "light": False}):
            self.w.turn_on()
        self.assertTrue(self.w.sw_logo.isEnabled() and self.w.sw_logo.isChecked())
        g = self.grab()
        self.assertTrue(any(g.pixelColor(x, y).name() == "#00ff00" for x in range(0, 200) for y in range(380, 450)))


if __name__ == "__main__":
    unittest.main()
