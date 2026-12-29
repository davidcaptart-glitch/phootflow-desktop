"""Ver el montaje en marcha (Qt, sin ventana): la imagen se pinta en un hilo y el sonido lleva el reloj.

`Player.show(t)` pide la imagen de `t`; si llegan varias antes de acabar una, solo cuenta la última. Al reproducir, la hora sale
de lo que el altavoz ya ha tocado; sin altavoz, del reloj del equipo. El sonido de cada archivo lo prepara `Sounds` la primera vez."""
from __future__ import annotations

import os
import threading
from fractions import Fraction as F

import cv2
from PySide6.QtCore import QElapsedTimer, QObject, QThread, QTimer, Signal
from PySide6.QtGui import QImage

import qt_threads as QTH
import video.light as L
import video.model as M
import video.paint as P
import video.sound as S


def to_qimage(a) -> QImage:
    a = cv2.cvtColor(a, cv2.COLOR_BGR2BGRA)
    return QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 4, QImage.Format.Format_RGB32).copy()


class Renderer(QThread):
    """Pinta lo último que se le pide. `job` = (doc, t, ancho, alto, etiqueta); el doc no se cambia nunca en su sitio."""
    ready = Signal(object, QImage)

    def __init__(self, parent=None, cfg: str = ""):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        self.cfg = cfg
        self.cond, self.jobs, self.over = threading.Condition(), {}, False

    def ask(self, doc: dict, t: F, w: int, h: int, tag="view", light: bool = False) -> None:
        with self.cond:
            self.jobs[tag] = (doc, t, w, h, tag, light)
            self.cond.notify()

    def finish(self) -> None:
        with self.cond:
            self.over = True
            self.cond.notify()
        self.wait()

    def run(self) -> None:
        painter = P.Painter(cfg=self.cfg)
        try:
            while True:
                with self.cond:
                    while not self.jobs and not self.over:
                        self.cond.wait()
                    if self.over:
                        return
                    doc, t, w, h, tag, painter.light = self.jobs.pop("view" if "view" in self.jobs else next(iter(self.jobs)))
                try:
                    im = to_qimage(painter.frame(doc, t, w, h))
                except Exception:  # noqa: BLE001 - una imagen que falla no para la vista
                    import errores
                    import sys
                    errores.report(sys.exc_info()[1], accion="video.vista")
                    continue
                self.ready.emit((tag, t, doc), im)
        finally:
            painter.close()


class Sounds(QThread):
    """Prepara el sonido de los archivos, uno detrás de otro, sin parar la ventana."""
    changed = Signal()
    woken = False

    def __init__(self, cfg: str, parent=None):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        self.cfg, self.cond, self.todo, self.over = cfg, threading.Condition(), [], False
        self.done: set = set()
        self.failed: dict = {}
        self.peaks: dict = {}                        # ruta → onda, para la línea de tiempo

    def want(self, doc: dict) -> None:
        if not self.woken and S.needed(doc):
            from video import sound_qt as SQ
            SQ.ready()
            self.woken = True
        with self.cond:
            for m in S.needed(doc):
                p = m["path"]
                if p not in self.done and p not in self.failed and p not in self.todo and os.path.isfile(p):
                    self.todo.append(p)
            self.cond.notify()

    def busy(self) -> bool:
        return bool(self.todo)

    def finish(self) -> None:
        with self.cond:
            self.over = True
            self.cond.notify()
        self.wait()

    def run(self) -> None:
        from video import sound_qt as SQ
        while True:
            with self.cond:
                while not self.todo and not self.over:
                    self.cond.wait()
                if self.over:
                    return
                p = self.todo[0]
            try:
                self.peaks[p] = S.peaks(SQ.decode(p, self.cfg, cancelled=lambda: self.over))
                self.done.add(p)
            except SQ.Cancelled:
                return
            except Exception as e:  # noqa: BLE001 - se dice en la ventana; el resto sigue
                self.failed[p] = str(e)
            with self.cond:
                self.todo.remove(p)
            self.changed.emit()


class Copies(QThread):
    """Hace las copias ligeras, de una en una. Mientras se reproduce o se saca un vídeo (`hold`) espera."""
    changed = Signal()

    def __init__(self, cfg: str, parent=None):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        self.cfg, self.cond, self.todo, self.over, self.held = cfg, threading.Condition(), [], False, False
        self.failed: set = set()

    def want(self, doc: dict) -> None:
        with self.cond:
            self.todo = [m for m in doc["media"].values() if L.worth(m) and m["path"] not in self.failed and M.media_state(m) == "ok"
                         and not L.ready(self.cfg, m)]
            self.cond.notify()

    def hold(self, on: bool) -> None:
        with self.cond:
            self.held = on
            self.cond.notify()

    def _wait(self) -> bool:
        """Espera si toca; True = dejarlo."""
        with self.cond:
            while self.held and not self.over:
                self.cond.wait()
            return self.over

    def finish(self) -> None:
        with self.cond:
            self.over = True
            self.cond.notify()
        self.wait()

    def run(self) -> None:
        self.setPriority(QThread.Priority.LowPriority)
        while True:
            with self.cond:
                while not self.todo and not self.over:
                    self.cond.wait()
                if self.over:
                    return
                m = self.todo[0]
            try:
                if not L.make(self.cfg, m, self._wait):
                    return
            except Exception:  # noqa: BLE001 - sin copia se ve el original, más despacio
                self.failed.add(m["path"])
            with self.cond:
                self.todo = [x for x in self.todo if x["path"] != m["path"]]
            self.changed.emit()


class Player(QObject):
    """La hora del vídeo y ponerlo en marcha."""
    moved = Signal(object)
    state = Signal(bool)

    def __init__(self, cfg: str, get_doc, parent=None):
        super().__init__(parent)
        self.cfg, self.get_doc = cfg, get_doc
        self.t, self.playing = F(0), False
        self.sink = self.out = None
        self.mix = S.Mixer.cached(cfg)
        self.clock, self.tick = QElapsedTimer(), QTimer(self)
        self.tick.setInterval(8)
        self.tick.timeout.connect(self._step)
        self.a0 = self.sent = 0

    def seek(self, t) -> None:
        doc = self.get_doc()
        last = max(F(0), M.duration(doc) - M.frame_dur(doc))
        t = min(max(F(0), F(M.frame_at(doc, t)) * M.frame_dur(doc)), last)
        was = self.playing
        if was:
            self._halt()
        self.t = t
        self.moved.emit(t)
        if was:
            self._go()

    def toggle(self) -> None:
        self.stop() if self.playing else self.play()

    def play(self) -> None:
        doc = self.get_doc()
        if self.playing or not M.frames(doc):
            return
        if self.t >= M.duration(doc) - M.frame_dur(doc):
            self.t = F(0)
        self._go()
        self.state.emit(True)

    def stop(self) -> None:
        if self.playing:
            self._halt()
            self.state.emit(False)

    def refresh_sound(self) -> None:
        """Ha llegado el sonido de otro archivo, o ha cambiado el montaje."""
        self.mix = S.Mixer.cached(self.cfg)

    # ------------------------------------------------------------- por dentro
    def _go(self) -> None:
        from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices
        self.playing, self.a0, self.sent, self.start = True, S.at(self.t), 0, self.t
        self.sink = None
        dev = QMediaDevices.defaultAudioOutput()
        fmt = QAudioFormat()
        fmt.setSampleRate(S.RATE)
        fmt.setChannelCount(2)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not dev.isNull() and dev.isFormatSupported(fmt) and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            self.sink = QAudioSink(dev, fmt, self)
            self.sink.setBufferSize(S.RATE * 4 // 5)            # 0,2 s
            self.out = self.sink.start()
            if self.out is None or self.sink.error() != QAudio.Error.NoError:
                self.sink = None
        self.clock.start()
        self.tick.start()
        self._feed()

    def _halt(self) -> None:
        self.playing = False
        self.tick.stop()
        if self.sink is not None:
            self.sink.stop()
            self.sink.deleteLater()
            self.sink = self.out = None

    def _feed(self) -> None:
        if self.sink is None:
            return
        n = self.sink.bytesFree() // 4
        if n >= 480:
            b = self.mix.render(self.get_doc(), self.a0 + self.sent, n).tobytes()
            self.sent += self.out.write(b) // 4

    def _step(self) -> None:
        self._feed()
        doc = self.get_doc()
        if self.sink is not None:
            k = max(0, self.sent - (self.sink.bufferSize() - self.sink.bytesFree()) // 4)
            t = self.start + F(k, S.RATE)
        else:
            t = self.start + F(self.clock.elapsed(), 1000)
        end = M.duration(doc)
        if t >= end:
            self.stop()
            self.t = max(F(0), end - M.frame_dur(doc))
            self.moved.emit(self.t)
            return
        t = F(M.frame_at(doc, t)) * M.frame_dur(doc)
        if t != self.t:
            self.t = t
            self.moved.emit(t)
