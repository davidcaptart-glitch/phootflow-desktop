"""Tocar la canción (Qt, sin ventana). Un hilo propio va llenando la reserva del altavoz: la ventana puede estar ocupada sin que se corte.

La reserva es de 400 ms (`tools/medir_sonido_music.py`). Un cambio se prepara en otro hilo mientras sigue sonando lo de antes, y entra cuando está listo:
se oye alrededor de medio segundo después. No vale para tocar en directo: eso
irá en un proceso aparte. La hora (`position`) es la de lo que ya ha salido, no la de lo que se ha preparado."""
from __future__ import annotations

import sys
import threading
import time

import numpy as np
from PySide6.QtCore import QThread, Signal

import music.mix as X
import music.model as M
import qt_threads as QTH
from sound_core import RATE

RESERVE_MS = 400
BLOCK = RATE // 20
AHEAD = 1 * RATE                    # lo que se calcula antes de empezar a sonar
SWAP = RATE * 3 // 20               # cuánto más adelante se prepara un cambio
TURN = 0.0005                       # s: mientras suena, cada cuánto se reparten el turno los hilos de Python (de fábrica, 5 ms: demasiado)
EDGE_OUT, EDGE_IN = 144, 48         # muestras: al dar la vuelta un bucle, sin chasquido


class Speaker:
    """El altavoz del equipo. En las pruebas, uno simulado con lo mismo: `size`, `free`, `write`, `quiet`."""

    def __init__(self, ms: int = RESERVE_MS):
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
        dev = QMediaDevices.defaultAudioOutput()
        f = QAudioFormat()
        f.setSampleRate(RATE)
        f.setChannelCount(2)
        f.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if dev.isNull():
            raise M.MusicError("No hay ningún altavoz ni auriculares conectados.")
        self.sink = QAudioSink(dev, f)
        self.sink.setBufferSize(RATE * ms // 1000 * 4)
        self.out = self.sink.start()
        if self.out is None or self._bad():
            raise M.MusicError("El altavoz no responde. Puede que otro programa lo tenga cogido.")
        self.size = self.sink.bufferSize() // 4

    def free(self) -> int:
        """Muestras que caben; −1 = se ha desconectado."""
        return -1 if self._bad() else self.sink.bytesFree() // 4

    def _bad(self) -> bool:
        """Por el nombre: según la versión de Qt, `error()` es de `QAudio` o de `QtAudio`, y comparados dan distinto."""
        return self.sink.error().name not in ("NoError", "UnderrunError")

    def write(self, x: np.ndarray) -> int:
        return self.out.write(x.tobytes()) // 4

    def quiet(self) -> None:
        self.sink.setVolume(0.0)
        time.sleep(0.012)                   # baja antes de cortar: sin chasquido
        self.sink.reset()


class Player(QThread):
    playing = Signal(bool)
    failed = Signal(str)

    def __init__(self, parent=None, pcm=None, speaker=Speaker):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        self.pcm, self.speaker = pcm, speaker
        self.cond, self.over = threading.Condition(), False
        self.job = None                     # (número, doc, desde, bucle)
        self.turn = 0
        self.doc: dict | None = None
        self.click = False
        self.on = False
        self.cuts = 0                       # veces que el altavoz se ha quedado sin nada
        self.mixer = None                   # el que está sonando
        self._clock = (0, 0, 0.0)           # muestras enviadas, las que faltan por salir y cuándo se miró
        self._path = (0, None)              # desde dónde y qué bucle
        self._at = 0                        # dónde está la línea cuando no suena

    # ------------------------------------------------------------- mandos (desde la ventana)
    def play(self, doc: dict, start: int = 0, loop: tuple[int, int] | None = None) -> None:
        """Desde la muestra `start`; `loop` = (de, a) en muestras, se repite."""
        if loop and loop[1] - loop[0] < EDGE_OUT + EDGE_IN:
            loop = None
        if loop and start >= loop[1]:
            start = loop[0]
        if not self.isRunning():
            from sound_core.read_qt import ready
            if self.speaker is Speaker:
                ready()
            self.start(QThread.Priority.TimeCriticalPriority)
        with self.cond:
            self.turn += 1
            self.doc, self.job, self._at, self.on = doc, (self.turn, start, loop), start, True
            self.cond.notify()
        self.playing.emit(True)

    def set_doc(self, doc: dict) -> None:
        """La canción ha cambiado: sigue sonando, ya con el cambio."""
        with self.cond:
            self.doc = doc

    def stop(self) -> None:
        self._at = self.position()
        with self.cond:
            was, self.on, self.job = self.on, False, None
            self.turn += 1
            self.cond.notify()
        if was:
            self.playing.emit(False)

    def seek(self, start: int) -> None:
        if self.on:
            self.play(self.doc, start, self._path[1])
        else:
            self._at = max(0, start)

    def position(self) -> int:
        """La muestra que se está oyendo."""
        if not self.on or self.job is not None:
            return self._at
        sent, held, when = self._clock
        return where(max(0, min(sent, sent - held + int((time.perf_counter() - when) * RATE))), *self._path)

    def levels(self) -> dict:
        """Lo que marca cada pista ahora mismo (`Mixer.levels`)."""
        return self.mixer.levels(self.position()) if self.on and self.mixer else {}

    def finish(self) -> None:
        with self.cond:
            self.over = True
            self.turn += 1
            self.cond.notify()
        self.wait()

    # ------------------------------------------------------------- el hilo
    def run(self) -> None:
        while True:
            with self.cond:
                while self.job is None and not self.over:
                    self.cond.wait()
                if self.over:
                    return
                turn, start, loop = self.job
            sp, was = None, sys.getswitchinterval()
            sys.setswitchinterval(min(was, TURN))
            try:
                sp = self._sound(turn, start, loop)
            except M.MusicError as e:
                self._end(turn, str(e))
            except Exception as e:  # noqa: BLE001 - un fallo aquí para la música, no el programa
                import errores
                errores.report(e, accion="music.tocar")
                self._end(turn, "No se ha podido tocar la canción.")
            finally:
                sys.setswitchinterval(was)
                if sp:
                    sp.quiet()

    def _end(self, turn: int, why: str = "") -> None:
        with self.cond:
            if turn != self.turn:
                return
            self._at, self.on, self.job = 0 if not why else self._at if self.job else self._path[0], False, None
        if why:
            self.failed.emit(why)
        self.playing.emit(False)

    def _sound(self, turn: int, start: int, loop):
        doc = self.doc
        gone = lambda: self.turn != turn                                  # noqa: E731
        X.fill(self.pcm, doc, gone, False)
        if gone():
            return None
        mixer = self.mixer = X.Mixer(doc, self.pcm)
        if not mixer.prepare(start, start + AHEAD, gone):
            return None
        mixer.read(start, BLOCK)                                          # lo primero, ya hecho antes de abrir el altavoz
        helper, coming = self._help(mixer, start, gone), None
        sp = self.speaker()
        try:
            total, sent, silent = mixer.total(), 0, 0
            with self.cond:
                if turn != self.turn:
                    return sp
                self._path, self._clock, self.job = (start, loop), (0, 0, time.perf_counter()), None
            while not gone():
                free = sp.free()
                if free < 0:
                    raise M.MusicError("El altavoz se ha desconectado.")
                self._clock = (sent, sp.size - free, time.perf_counter())
                if silent and free >= sp.size:
                    self._end(turn)
                    return sp
                if coming is None and self.doc is not doc:
                    doc = self.doc
                    coming = Coming(doc, self.pcm, sent + SWAP, (start, loop), gone)
                if coming and coming.ready.is_set() and sent >= coming.at:
                    if coming.failed:
                        raise coming.failed
                    mixer = self.mixer = coming.mixer
                    total, coming = coming.total, None
                    helper = self._help(mixer, where(sent, start, loop), gone, helper)
                if silent or free < min(BLOCK, sp.size // 4):
                    time.sleep(0.003)
                    continue
                n = min(BLOCK, free)
                x = piece(mixer, sent, n, start, loop, self.click)
                self.cuts += sent > 0 and sp.free() >= sp.size            # justo antes de escribir: si está vacío, se ha oído el corte
                sent += sp.write(np.rint(np.clip(x, -1, 1) * 32767).astype(np.int16))
                if not loop and start + sent >= total:
                    silent = 1
            return sp
        except BaseException:
            sp.quiet()
            raise

    def _help(self, mixer, a: int, gone, before=None):
        """Otro hilo va calculando las notas que vienen, para que el del altavoz no espere nunca."""
        if before:
            before.set()
        off = threading.Event()
        left = lambda: gone() or off.is_set()                             # noqa: E731
        threading.Thread(target=lambda: mixer.prepare(a, 1 << 60, left) and mixer.prepare(0, a, left), daemon=True).start()
        return off


class Coming(threading.Thread):
    """La canción cambiada, preparándose: sus notas y lo primero que va a sonar desde la muestra `at` (contada desde que se pulsó tocar)."""

    def __init__(self, doc: dict, pcm, at: int, path, gone):
        super().__init__(daemon=True)
        self.doc, self.pcm, self.at, self.path, self.gone = doc, pcm, at, path, gone
        self.total = 0
        self.mixer, self.failed, self.ready = None, None, threading.Event()
        self.start()

    def run(self) -> None:
        try:
            X.fill(self.pcm, self.doc, self.gone, False)
            self.mixer, a = X.Mixer(self.doc, self.pcm), where(self.at, *self.path)
            self.mixer.prepare(a, a + AHEAD, self.gone)
            self.total = self.mixer.total()
            self.mixer.read(a, BLOCK)                                     # con sala hay que calcular su segundo y medio de antes: aquí no corta nada
        except Exception as e:  # noqa: BLE001 - lo dice el hilo que suena
            self.failed = e
        self.ready.set()


def where(v: int, start: int, loop) -> int:
    """La muestra de la canción que toca tras `v` muestras sonando."""
    p = start + v
    return p if not loop or p < loop[1] else loop[0] + (p - loop[0]) % (loop[1] - loop[0])


def piece(mixer, v: int, n: int, start: int, loop, click: bool) -> np.ndarray:
    """`n` muestras seguidas de lo que se oye, dando las vueltas que haga falta."""
    out, done = np.zeros((n, 2), np.float32), 0
    while done < n:
        p = where(v + done, start, loop)
        m = min(n - done, loop[1] - p) if loop else n - done
        x = mixer.read(p, m).astype(np.float32)
        if click:
            x = x + X.clicks(mixer.doc, p, m)
        if loop:
            k = np.arange(p, p + m, dtype=np.float32)
            g = np.minimum(1, (loop[1] - k) / EDGE_OUT)
            if start + v + done >= loop[1]:
                g = g * np.minimum(1, (k - loop[0]) / EDGE_IN)
            x = x * g[:, None]
        out[done:done + m] = x
        done += m
    return out
