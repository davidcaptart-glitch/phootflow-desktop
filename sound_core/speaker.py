"""El altavoz del equipo, sin que la ventana espere nunca (Qt, en un hilo propio).

Muy de vez en cuando Windows deja a quien pide el sonido esperando para siempre. Aquí se espera en un hilo: si en `PATIENCE` segundos no responde se prueba otra
vez, y si tampoco, `state` pasa a «off» y `why` lo dice. Mientras, `free()` es 0 y todo contesta al momento.

    sp = Speaker(ms)      ms = la reserva: lo que aguanta sin que nadie le dé más
    sp.state              «opening» · «on» · «off» (no hay, no responde o se ha desconectado; `why`, para la persona)
    sp.free(), sp.write(muestras int16 × 2 o bytes), sp.played()      en muestras; `free` da −1 si está en «off»
    sp.stop()             calla y suelta el aparato; tampoco espera

Para quien ya está en su propio hilo (MUSIC): `sp.wait(gone)` espera a que se abra; `SoundError` si no puede, y False si `gone()`."""
from __future__ import annotations

import atexit
import threading
import time
import weakref

from sound_core import RATE
from sound_core.files import SoundError

PATIENCE = 15.0
TRIES = 2
NONE = "No hay ningún altavoz ni auriculares conectados."
BUSY = "El altavoz no responde. Puede que otro programa lo tenga cogido."
STUCK = "El sonido del equipo no responde. Cierra otros programas que suenen y vuelve a darle a reproducir."
LOST = "Se ha desconectado el altavoz."
_alive: weakref.WeakSet = weakref.WeakSet()


# ------------------------------------------------------------------ la primera vez
class _First:
    """El arranque del sonido de Qt, una sola vez y en su hilo: si dos hilos lo tocan a la vez por primera vez, se esperan el uno al otro."""

    def __init__(self):
        self.done, self.lock, self.when = threading.Event(), threading.Lock(), 0.0

    def start(self) -> None:
        with self.lock:
            if self.done.is_set() or (self.when and time.monotonic() - self.when < PATIENCE):
                return
            self.when = time.monotonic()
        threading.Thread(target=self._touch, daemon=True, name="sonido-arranque").start()

    def _touch(self) -> None:
        from PySide6.QtMultimedia import QMediaDevices
        QMediaDevices.audioOutputs()
        self.done.set()


FIRST = _First()


def ready() -> None:
    """Pone en marcha el sonido de Qt sin esperar. En la ventana, cuanto antes; repetirlo no cuesta."""
    FIRST.start()


def wait_ready(seconds: float = PATIENCE) -> bool:
    """Espera a que haya arrancado. Antes de usar el sonido de Qt desde cualquier hilo; en la ventana, con pocos segundos."""
    FIRST.start()
    return FIRST.done.wait(seconds)


# ------------------------------------------------------------------ el aparato
class _Sink:
    """El de Qt. En las pruebas, uno simulado con lo mismo. Todo lo suyo pasa en el hilo que lo abre."""

    def __init__(self, ms: int):
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
        if not wait_ready():
            raise SoundError(STUCK)
        dev, f = QMediaDevices.defaultAudioOutput(), QAudioFormat()
        f.setSampleRate(RATE)
        f.setChannelCount(2)
        f.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if dev.isNull():
            raise SoundError(NONE)
        self.sink = QAudioSink(dev, f)
        self.sink.setBufferSize(RATE * ms // 1000 * 4)
        self.out = self.sink.start()
        if self.out is None or not self.fine():
            raise SoundError(BUSY)
        self.size = self.sink.bufferSize() // 4

    def fine(self) -> bool:
        """Por el nombre: según la versión de Qt el error es de `QAudio` o de `QtAudio`, y comparados dan distinto."""
        return self.sink.error().name in ("NoError", "UnderrunError")

    def free(self) -> int:
        return self.sink.bytesFree() // 4

    def write(self, b: bytes) -> int:
        return max(0, self.out.write(b)) // 4

    def close(self) -> None:
        self.sink.setVolume(0.0)
        time.sleep(.012)                                  # baja antes de cortar: sin chasquido
        self.sink.stop()


class Speaker:
    def __init__(self, ms: int = 200, make=_Sink):
        self.make, self.ms, self.size = make, ms, RATE * ms // 1000
        self.state, self.why = "opening", ""
        self.cond = threading.Condition()
        self.queue: list[bytes] = []
        self.sent = self._played = 0
        self.over, self.turn, self.tries, self.when = False, 0, 0, 0.0
        self._try()

    def _try(self) -> None:
        self.turn += 1
        self.tries += 1
        self.when = time.monotonic()
        self.thread = threading.Thread(target=self._run, args=(self.turn,), daemon=True, name="altavoz")
        _alive.add(self)
        self.thread.start()

    def _late(self) -> None:
        """Lo mira quien pregunta: así no hace falta otro reloj."""
        with self.cond:
            if self.state != "opening" or self.over or time.monotonic() - self.when < PATIENCE:
                return
            if self.tries >= TRIES:
                self.state, self.why = "off", STUCK
                self.turn += 1                            # si acaba abriéndose, ya nadie lo espera
            else:
                self._try()

    # ------------------------------------------------------------- desde quien lo usa
    def free(self) -> int:
        self._late()
        return -1 if self.state == "off" else 0 if self.state == "opening" else max(0, self.size - (self.sent - self._played))

    def write(self, x) -> int:
        b = x if isinstance(x, bytes) else x.tobytes()
        with self.cond:
            if self.state != "on" or self.over:
                return 0
            self.queue.append(b)
            self.sent += len(b) // 4
            self.cond.notify()
        return len(b) // 4

    def played(self) -> int:
        """Muestras que ya han salido."""
        return self._played

    def wait(self, gone=lambda: False) -> bool:
        while True:
            self._late()
            with self.cond:
                if self.state == "opening" and not self.over:
                    self.cond.wait(.05)
            if gone() or self.over:
                return False
            if self.state == "off":
                raise SoundError(self.why)
            if self.state == "on":
                return True

    def stop(self) -> None:
        with self.cond:
            self.over = True
            self.queue.clear()
            self.cond.notify_all()

    quiet = stop

    # ------------------------------------------------------------- el hilo
    def _run(self, turn: int) -> None:
        dev, why = None, ""
        try:
            dev = self.make(self.ms)
        except SoundError as e:
            why = str(e)
        except Exception as e:  # noqa: BLE001 - sin sonido se sigue; el programa no se cae
            import errores
            errores.report(e, accion="sonido.abrir")
            why = BUSY
        with self.cond:
            if turn != self.turn or self.over:            # ha llegado tarde, o ya no hace falta
                mine = False
            else:
                mine = dev is not None
                self.state, self.why = ("on", "") if mine else ("off", why)
                if mine:
                    self.size = dev.size
            self.cond.notify_all()
        if dev is None:
            return
        given, rest = 0, b""
        while mine and not self.over:
            with self.cond:
                if not self.queue and not rest:
                    self.cond.wait(.005)
                if self.queue:
                    rest += b"".join(self.queue)
                    self.queue.clear()
            if not dev.fine():
                with self.cond:
                    self.state, self.why = "off", LOST
                break
            room = dev.free()
            if rest and room:
                k = dev.write(rest[:room * 4])
                given, rest = given + k, rest[k * 4:]
                room -= k
            self._played = max(self._played, given - (dev.size - room))
            if rest:
                time.sleep(.004)
        dev.close()


@atexit.register
def _let_go() -> None:
    """Al cerrar el programa, el aparato se suelta antes que Qt. A uno atascado no se le espera."""
    every = [s for s in list(_alive) if s.thread.is_alive()]
    for s in every:
        s.stop()
    end = time.monotonic() + .5
    for s in every:
        if s.state == "on":
            s.thread.join(max(0, end - time.monotonic()))
