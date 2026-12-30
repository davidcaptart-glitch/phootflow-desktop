"""El proceso que suena al tocar en directo. Aparte del programa: así una ventana ocupada no lo corta (cifras en `tools/medir_sonido_music.py`).

Recibe por la entrada una orden por línea (JSON) y contesta igual ({"open": 1} = el sonido del equipo ha arrancado):
    {"instrument": "piano"} · {"on": nota, "vel": fuerza} · {"off": nota} · {"quiet": 1} · {"volume": 0…2}      ← {"ready": …} · {"error": …} · {"heard": nota, "ms": …, "cuts": cortes}
Si el programa se cierra, la entrada se acaba y este también. No guarda ni manda nada a ningún sitio."""
from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import gc
import json
import sys
import threading
import time
from collections import deque

import numpy as np

import music.mix as X
import music.synth as Y
from sound_core import RATE

RESERVE_MS, BLOCK = 40, 240
HELD = 1 << 60
FIRST, REST = range(48, 85), [*range(47, 27, -1), *range(85, 101)]        # las teclas que se preparan antes de decir que está listo, y las demás
MAX_VOICES = 48


def say(**kw) -> None:
    try:
        sys.stdout.write(json.dumps(kw) + "\n")
        sys.stdout.flush()
    except (OSError, ValueError):
        pass


class Hands:
    """Las teclas pulsadas y lo que suena de ellas. Sin altavoz ni Qt."""

    def __init__(self):
        self.key, self.volume, self.now = "piano", 1.0, 0
        self.voices: list[list] = []                # [principio, cuánto se mantiene, instrumento, sonido, fuerza, nota]

    def on(self, pitch: int, vel: int) -> bool:
        """False = esa nota aún no está calculada."""
        if not Y.ready(self.key, pitch):
            return False
        self.off(pitch)
        self.voices.append([self.now, HELD, Y.instrument(self.key), Y.tone(self.key, pitch), (vel / 127) ** 1.5, pitch])
        if len(self.voices) > MAX_VOICES:
            self.voices.pop(0)
        return True

    def off(self, pitch: int | None = None) -> None:
        for v in self.voices:
            if v[1] == HELD and pitch in (None, v[5]):
                v[1] = self.now - v[0]

    def read(self, n: int) -> np.ndarray:
        out = np.zeros((n, 2), np.float32)
        self.voices = [v for v in self.voices if X.sound(out, self.now, *v[:5])]
        self.now += n
        return out * np.float32(self.volume * X.HEADROOM)


class Cook(threading.Thread):
    """Calcula las notas del instrumento elegido, primero las del centro, sin parar lo que suena."""

    def __init__(self):
        super().__init__(daemon=True)
        self.cond, self.key, self.asked = threading.Condition(), None, deque()

    def want(self, key: str) -> None:
        with self.cond:
            self.key = key
            self.cond.notify()

    def ask(self, key: str, pitch: int) -> None:
        with self.cond:
            self.asked.append((key, pitch))
            self.cond.notify()

    def run(self) -> None:
        while True:
            with self.cond:
                while self.key is None and not self.asked:
                    self.cond.wait()
                key, self.key = self.key, None
            if key is not None:
                hit = Y.instrument(key).way == "hit"
                for i, p in enumerate([*(Y.KIT if hit else FIRST), *(() if hit else REST)]):
                    if self.key is not None:                                  # ha cambiado de instrumento
                        break
                    if i == len(Y.KIT if hit else FIRST):
                        say(ready=key)
                    self._asked()
                    Y.tone(key, p)
                else:
                    if hit:
                        say(ready=key)
            self._asked()

    def _asked(self) -> None:
        while self.asked:
            Y.tone(*self.asked.popleft())


class Near:
    """El altavoz común, llenado desde aquí mismo: `sound_core.speaker.Speaker` va en otro hilo, y con 40 ms de reserva cada espera cuenta."""

    def __init__(self, mute: bool = False):
        from sound_core.speaker import _Sink
        self.dev = _Sink(RESERVE_MS)
        self.size = self.dev.size
        if mute:
            self.dev.sink.setVolume(0.0)

    def free(self) -> int:
        """Muestras que caben; −1 = se ha desconectado."""
        return self.dev.free() if self.dev.fine() else -1

    def write(self, x: np.ndarray) -> int:
        return self.dev.write(x.tobytes())


def loop(speaker, orders: deque, over: threading.Event, cook) -> None:
    """Llena la reserva del altavoz y atiende las órdenes entre bloque y bloque (5 ms)."""
    hands, waiting, late, cuts, sent = Hands(), {}, [], 0, 0
    from sound_core.levels import limit
    while not over.is_set():
        free = speaker.free()
        if free < 0:
            say(error="El altavoz se ha desconectado.")
            return
        fresh = []
        while orders:
            d, came = orders.popleft()
            if "instrument" in d:
                hands.off()
                hands.key = d["instrument"] if d["instrument"] in Y.INSTRUMENTS else "piano"
                waiting.clear()
                cook.want(hands.key)
            elif "on" in d:
                if hands.on(d["on"], d.get("vel", 100)):
                    fresh.append((d["on"], came))
                else:
                    waiting[d["on"]] = (d.get("vel", 100), came)
                    cook.ask(hands.key, d["on"])
            elif "off" in d:
                waiting.pop(d["off"], None)
                hands.off(d["off"])
            elif "quiet" in d:
                waiting.clear()
                hands.off()
            elif "volume" in d:
                hands.volume = min(2.0, max(0.0, float(d["volume"])))
        for p, (vel, came) in list(waiting.items()):
            if hands.on(p, vel):
                del waiting[p]
                fresh.append((p, came))
        if free < BLOCK:
            time.sleep(0.001)
            late.extend(fresh)
            continue
        x = limit(hands.read(BLOCK) * 32768)
        cuts += sent > 0 and speaker.free() >= speaker.size        # justo antes de escribir
        sent += speaker.write(x)
        for p, came in late + fresh:
            say(heard=p, ms=round((time.perf_counter() - came + (speaker.size - free) / RATE) * 1000, 1), cuts=cuts)
        late.clear()


def main() -> int:
    from PySide6.QtCore import QCoreApplication, QThread

    from sound_core.files import SoundError
    from sound_core.speaker import wait_ready
    app = QCoreApplication([])
    if wait_ready():                            # si no arranca, no se dice nada: `live.Live` cierra este proceso y prueba otra vez
        say(open=1)
    orders, over, cook = deque(), threading.Event(), Cook()
    cook.start()
    mute = "--mudo" in sys.argv

    class Sound(QThread):
        def run(self):
            sp = None
            try:
                sp = Near(mute)
                loop(sp, orders, over, cook)
            except SoundError as e:
                say(error=str(e))
            except Exception as e:  # noqa: BLE001 - el otro lado lo dice
                import traceback
                traceback.print_exc()
                say(error=f"No se ha podido tocar ({type(e).__name__}).")
            finally:
                if sp:
                    sp.dev.close()
                over.set()

    def listen():
        for line in sys.stdin:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                orders.append((d, time.perf_counter()))
        over.set()
    threading.Thread(target=listen, daemon=True).start()
    gc.collect()
    gc.freeze()                                 # lo ya cargado no se vuelve a repasar mientras suena
    s = Sound()
    s.start(QThread.Priority.TimeCriticalPriority)
    s.wait()
    del app
    sys.stdout.flush()
    os._exit(0)                                 # el hilo que lee la entrada puede seguir esperando una línea


if __name__ == "__main__":
    sys.exit(main())
