"""Repaso de «En directo» como usuario nuevo: que quepa en un portátil, que las teclas respondan y que nada se pierda al
interrumpirlo (sin fotos reales ni red)."""
import tests._qt_env  # noqa: F401
import errno
import os
import threading
import unittest
from unittest import mock

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QProgressDialog, QWidget

from assistant_ui import AVOID
from live import closing as K
from live import deliver as DL
from live import session as L
from live import store as ST
from live import watch as W
from tests import live_camera as C
from tests import test_live_session as TS
from tests import test_live_view as TV
from tests.test_live_view import app, spin

W_SPACE, H_SPACE = 1290, 580        # lo que le queda a un espacio con la ventana a 1366 × 728


class Laptop(TV.Base):
    def test_it_does_not_make_the_window_bigger_than_a_laptop(self):
        m = self.v.minimumSizeHint()
        self.assertLessEqual(m.width(), W_SPACE - 20)
        self.assertLessEqual(m.height(), H_SPACE)

    def test_every_order_is_in_sight_and_the_strip_is_not_covered(self):
        now = self.begin()
        self.arrive()
        self.v.resize(W_SPACE, H_SPACE)
        spin(60)
        for b in (now.b_keep, now.b_out, now.b_fav, now.b_edit):
            self.assertGreaterEqual(b.height(), 44)                         # se toca con el dedo
            self.assertEqual(b.visibleRegion().boundingRect().size(), b.size(), b.text())
        for page in (now, self.v.review, self.v.wall):
            self.assertTrue(any(w.property(AVOID) for w in page.findChildren(QWidget)))


class Keys(TV.Base):
    def test_they_answer_wherever_the_focus_is(self):
        self.begin()
        self.arrive()
        for page in ("now", "review"):
            self.v.frame.go(page)
            self.v.activateWindow()
            self.v.frame.nav.setFocus()                                     # recién pulsada la sección
            app.processEvents()
            p = self.v.frame.page(page)
            p.refresh()
            p.swapped = 0.0
            was = self.v.s.photos[p.key].fav
            QTest.keyClick(self.v.frame.nav, Qt.Key_F)
            self.assertNotEqual(self.v.s.photos[p.key].fav, was, page)


class FolderGone(TV.Base):
    """Se saca el disco con el evento abierto."""

    def unplug(self):
        self.away = self.folder + "_fuera"
        self.v.s.stop()                                     # con los hilos parados, sin carreras
        self.v.s.store._lock_f.close()                      # Windows no deja mover una carpeta con algo abierto
        for _ in range(100):                                # la ventana puede estar leyendo una para pintarla
            try:
                os.rename(self.folder, self.away)
                break
            except PermissionError:
                spin(100)
        self.assertFalse(os.path.isdir(self.folder))

    def test_nothing_is_created_in_its_place_and_the_choice_is_not_taken_as_done(self):
        now = self.begin()
        self.arrive()
        self.unplug()
        self.assertFalse(now.decide(keep=True))
        self.assertIn("No se ha podido guardar", now.said.text())
        self.assertFalse(any(r["reviewed"] for r in self.v.s.listing()))
        self.v.stop_event()                                 # ni falla ni se queda a medias
        self.assertIsNone(self.v.s)
        self.assertEqual(self.v.title.text(), "")
        self.assertIn("no se ha podido guardar del todo", self.v._warn.call_args[0][0])
        self.assertFalse(os.path.exists(self.folder))
        os.rename(self.away, self.folder)
        self.assertTrue(self.v._open(self.folder, "", "", {}, True))
        self.assertEqual(len(self.v.s.photos), 1)

    def test_closing_the_program_does_not_stop_to_ask(self):
        self.begin()
        self.arrive()
        self.unplug()
        self.v.shutdown()
        self.assertIsNone(self.v.s)
        self.v._warn.assert_not_called()
        os.rename(self.away, self.folder)


class SlowEnd(TV.Base):
    """Cerrar el programa a mitad de una entrega: hay que esperar a las fotos a medias, pero no con la ventana colgada."""

    def test_the_window_goes_on_and_says_what_it_waits_for(self):
        self.begin()
        end, beats, told = threading.Event(), [], []

        class Job:
            cancel = False

            def wait(self, ms=-1):
                return end.wait(None if ms < 0 else ms / 1000)

        def beat():
            beats.append(1)
            told.extend(w.labelText() for w in app.topLevelWidgets() if isinstance(w, QProgressDialog) and w.isVisible())
        t = QTimer(interval=30)
        t.timeout.connect(beat)
        t.start()
        QTimer.singleShot(900, end.set)
        job = self.v.delivery = Job()
        self.v.stop_event()
        t.stop()
        self.assertTrue(job.cancel)
        self.assertGreater(len(beats), 5)
        self.assertIn("a medias", told[0])
        self.assertIsNone(self.v.s)
        self.assertFalse([w for w in app.topLevelWidgets() if isinstance(w, QProgressDialog) and w.isVisible()])


class Cut(TS.Base):
    def ready(self, n=3):
        s = self.session()
        for _ in range(n):
            self.cam.take(jpg_file=False)
        self.run_all(s)
        return s

    def test_a_photo_cut_short_and_finished_later_stops_being_damaged(self):
        s = self.session(give_up=3)
        a = self.cam.shoot()
        p, _ = self.cam.paths(a)
        C.write(p, a["raw"], stop_at=.6)
        self.look(s, 4)
        self.assertTrue(any(n["kind"] == W.DAMAGED for n in s.notices))
        C.write(p, a["raw"])
        self.run_all(s)
        self.assertEqual([r["state"] for r in s.rec.values()], [L.DONE])
        self.assertFalse(any(n["kind"] == W.DAMAGED for n in s.notices))

    def test_dead_just_after_accepting_the_delivery_is_still_to_do(self):
        s = self.ready()
        K.accept(K.plan(s))                                 # y aquí se va la luz: `DL.start` no llega a llamarse
        self.assertEqual((s.closed(), DL.state(s), DL.left(s)), (True, DL.PENDING, 3))

    def test_a_full_disk_when_accepting_leaves_the_event_open(self):
        s = self.ready()
        p = K.plan(s)
        with mock.patch.object(ST.Store, "flush", side_effect=OSError(errno.ENOSPC, "No queda sitio")):
            with self.assertRaises(OSError):
                K.accept(p)
        self.assertFalse(s.closed())
        self.assertEqual((DL.state(s), s.store.section("closed")), ("", {}))
        K.accept(K.plan(s))
        self.assertTrue(s.closed())

    def test_the_folder_is_let_go_even_if_the_last_save_fails(self):
        s = self.ready(1)
        s.store.put("meta", "x", 1)
        with mock.patch.object(ST.Store, "flush", side_effect=OSError(errno.ENOSPC, "No queda sitio")):
            with self.assertRaises(OSError):
                s.store.close()
        other = ST.Store(s.wd).open()                       # si siguiera cogida: InUse
        other.close()


if __name__ == "__main__":
    unittest.main()
