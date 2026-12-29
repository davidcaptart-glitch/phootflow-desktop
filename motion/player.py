"""El reloj de MOTION y las fotos que se leen aparte (Qt, sin ventana). Pintar es tan corto que lo hace la propia vista; una foto, no."""
from __future__ import annotations

import os
from fractions import Fraction as F

from PySide6.QtCore import QElapsedTimer, QObject, Qt, QThread, QTimer, Signal

import motion.model as M
import qt_threads as QTH


class Player(QObject):
    moved, state = Signal(object), Signal(bool)

    def __init__(self, doc, parent=None, model=M):
        """`model` = de quién son los tiempos (CINEMATICS trae el suyo)."""
        super().__init__(parent)
        self.M = model
        self.doc, self.t, self.playing = doc, F(0), False
        self._from, self._till = F(0), F(0)
        self.clock, self.timer = QElapsedTimer(), QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)

    def last(self) -> F:
        """El instante de la última imagen."""
        return max(F(0), self.M.duration(self.doc()) - self.M.frame_dur(self.doc()))

    def seek(self, t) -> None:
        self.t = min(max(F(0), self.M.snap(self.doc(), t)), self.last())
        if self.playing:
            self._from = self.t
            self.clock.restart()
        self.moved.emit(self.t)

    def play(self, start=None, till=None) -> None:
        """Desde donde está (o desde `start`) hasta el final, o hasta `till`."""
        self.stop()
        end = self.last()
        self.seek(start if start is not None else 0 if self.t >= end else self.t)
        self._from, self._till, self.playing = self.t, end if till is None else min(end, self.M.snap(self.doc(), till)), True
        self.clock.start()
        self.timer.start(max(4, int(500 * self.M.frame_dur(self.doc()))))
        self.state.emit(True)

    def toggle(self) -> None:
        self.stop() if self.playing else self.play()

    def stop(self) -> None:
        if self.playing:
            self.playing = False
            self.timer.stop()
            self.state.emit(False)

    def _tick(self) -> None:
        one = self.M.frame_dur(self.doc())
        t = min(self._till, self._from + (F(self.clock.elapsed(), 1000) // one) * one)
        if t != self.t:
            self.t = t
            self.moved.emit(t)
        if t >= self._till:
            self.stop()


class Work(QThread):
    """Un encargo aparte (leer un dibujo). `out` = lo que da, o `error` = por qué no, dicho para la persona."""
    def __init__(self, fn, parent=None):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        self.fn, self.out, self.error = fn, None, ""

    def run(self) -> None:
        try:
            self.out = self.fn()
        except M.VideoError as e:
            self.error = str(e)
        except Exception as e:  # noqa: BLE001 - un dibujo raro no cierra el programa
            import errores
            errores.report(e, accion="motion.traer")
            self.error = "No se ha podido leer. Ábrelo en su módulo para ver qué le pasa."


class Photos(QThread):
    """Lee fotos para el pintor, una detrás de otra. `read` = [(ruta, ancho/alto o None si no se puede)]."""
    def __init__(self, cache, paths, parent=None):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        self.cache, self.paths, self.read, self.over = cache, list(paths), [], False

    def run(self) -> None:
        for p in self.paths:
            if self.over:
                return
            a = None
            try:
                a = self.cache._base_rgb(p, self.cache.BASE_MIN) if os.path.isfile(p) else None
            except Exception as e:  # noqa: BLE001 - una foto dañada se dice y las demás entran
                import errores
                errores.report(e, accion="motion.foto")
            self.read.append((p, a.shape[1] / a.shape[0] if a is not None else None))
