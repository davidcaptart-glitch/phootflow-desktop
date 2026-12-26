"""Lo de Qt se destruye en el hilo principal aunque la basura la haga un hilo de trabajo (`qt_gc`)."""
import gc
import threading
import time
import unittest
import weakref

import tests._qt_env as QE
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QPushButton, QWidget

import qt_gc

app = QE.app()


class Host(QObject):
    end = Signal(object)

    def __init__(self):
        super().__init__()
        self.end.connect(lambda job: job.finish())


class Ventana(QWidget):
    """Como las de verdad: se tiene a sí misma dentro, así que solo se va cuando pasa el recolector."""
    where: list = []

    def __init__(self):
        super().__init__()
        self.me, self.b = self, QPushButton("x", self)

    def __del__(self):
        Ventana.where.append(threading.current_thread() is threading.main_thread())


def turn(ms=50, until=lambda: False):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end and not until():
        app.processEvents()
        time.sleep(.002)


class Basura(unittest.TestCase):
    def setUp(self):
        self.assertTrue(qt_gc.install())
        self.assertTrue(qt_gc.install())
        Ventana.where = []

    def test_windows_die_in_the_main_thread(self):
        stop = threading.Event()

        def litter():
            while not stop.is_set():
                xs = [[] for _ in range(200)]
                for x in xs:
                    x.append(x)
                time.sleep(0)
        t = threading.Thread(target=litter, daemon=True)
        t.start()
        try:
            for _k in range(25):
                w = Ventana()
                w.show()
                w.close()
                del w
                turn(20)
            gc.collect()
        finally:
            stop.set()
            t.join(5)
        self.assertGreaterEqual(len(Ventana.where), 24)
        self.assertTrue(all(Ventana.where))

    def test_garbage_does_not_pile_up(self):
        class Lump:
            pass
        x = Lump()
        x.me, ref = x, weakref.ref(x)
        del x
        junk = [[] for _ in range(1000)]
        for j in junk:
            j.append(j)
        del junk, j
        turn(3000, lambda: ref() is None)
        self.assertIsNone(ref())

    def test_the_last_one_to_hold_a_window_is_not_the_thread(self):
        """La ventana se cierra con el trabajo a medias: lo suelta el principal."""
        go, h, w = threading.Event(), Host(), Ventana()
        w.me = None
        qt_gc.spawn(h, "end", qt_gc.Job(lambda w=w: go.wait(5) and w and None, lambda *_: None), "prueba")
        del w
        h.deleteLater()
        app.sendPostedEvents(None, 52)                                                     # DeferredDelete
        del h
        go.set()
        turn(4000, lambda: bool(Ventana.where))
        self.assertEqual(Ventana.where, [True])

    def test_result_and_error(self):
        h, got = Host(), []
        for f in (lambda: 7, lambda: 1 / 0):
            qt_gc.spawn(h, "end", qt_gc.Job(f, lambda r, e: got.append((r, type(e).__name__, threading.current_thread() is threading.main_thread()))), "prueba")
            turn(3000, lambda n=len(got): len(got) > n)
        self.assertEqual(got, [(7, "NoneType", True), (None, "ZeroDivisionError", True)])


if __name__ == "__main__":
    unittest.main()
