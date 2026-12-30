"""Tocar en directo desde la ventana (Qt, sin pantalla propia): manda las teclas al proceso que suena (`live_child`) y apunta lo tocado.

    live = Live(); live.start("piano"); live.on(60); live.off(60); live.stop()

El proceso se abre al llamar a `start` y se cierra con `stop`, o solo si el programa se cierra. En el programa instalado hace falta que `arranque.py`
atienda `FLAG`; mientras no lo haga, `start` lo dice y no abre nada."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading

from PySide6.QtCore import QObject, QTimer, Signal

FLAG = "--music-tocar"
READY_IN_EXE = False                    # pasa a True cuando `arranque.py` lo atienda
PATIENCE = 15.0                         # segundos para que arranque; muy de vez en cuando Windows deja el sonido esperando para siempre


def command() -> list[str]:
    return [sys.executable, FLAG] if getattr(sys, "frozen", False) else [sys.executable, "-m", "music.live_child"]


class Live(QObject):
    ready = Signal(str)                 # ese instrumento ya se puede tocar
    failed = Signal(str)
    heard = Signal(int, float)          # la nota y cuánto tarda en salir, en ms

    def __init__(self, parent=None, extra=()):
        super().__init__(parent)
        self.extra, self.proc = list(extra), None
        self.alive = None                                   # el proceso que ya ha contestado
        self.key, self.tries = "piano", 0
        self.orders: queue.SimpleQueue = queue.SimpleQueue()
        self.wait = QTimer(self, singleShot=True)
        self.wait.timeout.connect(self._late)
        self.cuts = 0                                       # veces que el altavoz se ha quedado sin nada
        self.down: dict[int, tuple[int, int]] = {}          # nota → (muestra al pulsarla, fuerza)
        self.presses: list[tuple] = []                      # lo tocado: (al pulsar, al soltar, nota, fuerza)

    def start(self, instrument: str = "piano") -> bool:
        self.key = instrument
        if self.proc is None or self.proc.poll() is not None:
            self.tries = 0
            if not self._open():
                return False
        self.send(instrument=instrument)
        return True

    def _open(self) -> bool:
        if getattr(sys, "frozen", False) and not READY_IN_EXE:
            self.failed.emit("Tocar en directo aún no está en esta versión.")
            return False
        try:
            self.proc = subprocess.Popen(command() + self.extra, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                         bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            self.proc = None
            self.failed.emit("No se ha podido abrir el sonido para tocar.")
            return False
        self.orders = queue.SimpleQueue()
        threading.Thread(target=self._listen, args=(self.proc, self.orders), daemon=True).start()
        threading.Thread(target=self._write, args=(self.proc, self.orders), daemon=True).start()
        self.wait.start(int(PATIENCE * 1000))
        return True

    def _late(self) -> None:
        """No ha contestado a tiempo: se cierra y se prueba una vez más."""
        p = self.proc
        if p is None or self.alive is p or p.poll() is not None:
            return
        self.proc = None                                    # así `_listen` no lo cuenta como un cierre inesperado
        p.kill()                                            # sin esperarlo: atascado en Windows puede tardar en irse
        self.tries += 1
        if self.tries > 1:
            self.failed.emit("El sonido del equipo no responde. Cierra otros programas que suenen y vuelve a encenderlo.")
        elif self._open():
            self.send(instrument=self.key)

    def send(self, **kw) -> None:
        """Nunca espera: si el proceso no lee, quien se queda esperando es `_write`, no la ventana."""
        if self.proc is not None:
            self.orders.put(kw)

    @staticmethod
    def _write(p, orders) -> None:
        try:
            while (kw := orders.get()) is not None:
                p.stdin.write(json.dumps(kw) + "\n")
                p.stdin.flush()
        except (OSError, ValueError):
            pass                                            # se ha cerrado: lo dice `_listen`
        try:
            p.stdin.close()                                 # la entrada se acaba: el proceso se cierra solo
        except OSError:
            pass

    def on(self, pitch: int, vel: int = 100, at: int | None = None) -> None:
        """`at` = la muestra de la canción que se está oyendo: con ella, lo tocado queda apuntado."""
        self.send(on=int(pitch), vel=int(vel))
        if at is not None:
            self._up(pitch, at)
            self.down[pitch] = (at, vel)

    def off(self, pitch: int, at: int | None = None) -> None:
        self.send(off=int(pitch))
        if at is not None:
            self._up(pitch, at)

    def _up(self, pitch: int, at: int) -> None:
        was = self.down.pop(pitch, None)
        if was:
            self.presses.append((was[0], max(at, was[0]), pitch, was[1]))

    def take(self, at: int) -> list[tuple]:
        """Lo tocado hasta ahora (`ops.played` lo hace notas), y se empieza de cero."""
        for p in list(self.down):
            self._up(p, at)
        got, self.presses = self.presses, []
        return got

    def quiet(self) -> None:
        self.send(quiet=1)

    def stop(self) -> None:
        p, self.proc = self.proc, None
        self.wait.stop()
        if p is None:
            return
        self.orders.put(None)
        if self.alive is not p:                             # aún no había arrancado: no hay nada que esperar
            p.kill()
            return
        try:
            p.wait(2)
        except subprocess.TimeoutExpired:
            p.kill()

    def _listen(self, p, orders) -> None:
        said = False
        for line in p.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if "open" in d:
                self.alive = p
            elif "ready" in d:
                self.ready.emit(d["ready"])
            elif "error" in d:
                said = True
                self.failed.emit(d["error"])
            elif "heard" in d:
                self.cuts = d["cuts"]
                self.heard.emit(d["heard"], d["ms"])
        p.stdout.close()
        orders.put(None)                                    # y el que escribe acaba también
        if p is self.proc and not said:                     # no lo hemos cerrado nosotros
            self.failed.emit("El sonido para tocar se ha cerrado. Vuelve a encenderlo.")
