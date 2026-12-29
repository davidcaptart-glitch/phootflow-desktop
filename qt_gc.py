"""Lo de Qt se destruye en el hilo principal, nunca en uno de trabajo.

Python recoge la basura en el hilo que esté creando objetos en ese momento, sea cual sea. Si ese hilo es uno de trabajo y en la basura hay una
ventana ya cerrada (con sus botones, lienzos y temporizadores), la destruye desde ahí y Windows tumba el programa (0xC0000005), a veces y sin
aviso. Dos piezas:

- `install()`: el recolector automático se apaga y un temporizador del hilo principal recoge con las mismas cuentas de siempre.
- `Job`: un trabajo para otro hilo. El hilo solo conoce la caja; lo que hay dentro (la función, la ventana, el resultado) se suelta en el
  principal, aunque la ventana se haya cerrado entretanto: soltar la última referencia también destruye.

Y una tercera, sin hilos: `widgets(lay)` en vez de `lay.itemAt(i).widget()`. Python guarda una ficha de cada `itemAt` mientras viva el `lay`,
pero Qt borra ese elemento al quitar o mover el botón, sin avisar. Si algo nuevo de Qt cae en esa misma memoria (un botón, un programa de la
tarjeta gráfica…), PySide encuentra la ficha vieja y el programa se cierra de golpe.
"""
from __future__ import annotations

import gc
import threading
import time
from collections import deque
from types import FunctionType

import shiboken6
from PySide6.QtCore import QCoreApplication, QObject, QThread, QTimer

EVERY = 200                                                    # ms entre miradas
_timer: QTimer | None = None
_next = 0.0
_left: deque = deque()                                         # cajas de trabajos cuya ventana ya no está


def tidy() -> int:
    """En el hilo principal: suelta lo que dejaron los hilos y recoge si toca. Devuelve la generación recogida, o -1."""
    while _left:
        _left.popleft().clear()
    global _next
    now, top = gc.get_count(), gc.get_threshold()
    for k in (2, 1, 0):
        if top[k] and now[k] > top[k] and (k < 2 or time.perf_counter() > _next):
            t = time.perf_counter()
            gc.collect(k)
            if k == 2:                                         # la completa mira todo lo que hay: como mucho, el 2 % del tiempo
                _next = time.perf_counter() + 50 * (time.perf_counter() - t)
            return k
    return -1


def widgets(lay) -> list:
    """Lo que hay en cada sitio de `lay` (None en los huecos y en los `lay` de dentro), sin dejar fichas que luego apunten a nada."""
    out = []
    mine = isinstance(type(lay).itemAt, FunctionType)           # un `lay` hecho en Python (`FlowLayout`) guarda él sus elementos: no se tocan
    for i in range(lay.count()):
        it = lay.itemAt(i)
        out.append(it.widget())
        if not mine and not isinstance(it, QObject) and not shiboken6.ownedByPython(it):      # un `lay` de dentro es él mismo; lo que hizo Python, suyo
            shiboken6.invalidate(it)
    return out


def install() -> bool:
    """Se puede llamar las veces que haga falta. Sin aplicación de Qt o fuera de su hilo no hace nada."""
    global _timer
    app = QCoreApplication.instance()
    if app is None or QThread.currentThread() is not app.thread():
        return False
    if _timer is not None:
        return True
    gc.disable()
    _timer = QTimer(app, interval=EVERY, timeout=tidy)
    _timer.start()
    return True


class Job:
    """`Job(work, done)`; en el hilo, `run()`; en el principal, `finish()`. `drop()` desde el hilo si ya no hay quien lo termine."""
    __slots__ = ("box",)

    def __init__(self, work, done):
        self.box = {"work": work, "done": done, "got": None, "err": None}

    def run(self) -> None:
        try:
            self.box["got"] = self.box["work"]()
        except Exception as e:  # noqa: BLE001 — se enseña
            self.box["err"] = e

    def finish(self) -> None:
        box, self.box = self.box, {}
        box["done"](box["got"], box["err"])

    def drop(self) -> None:
        _left.append(self.box)


def spawn(owner: QObject, signal: str, job: Job, name: str) -> None:
    """`job` en otro hilo; al acabar, `owner.<signal>.emit(job)`. El hilo no guarda a `owner`: lo lleva la caja."""
    job.box["owner"] = owner

    def go():
        job.run()
        try:
            getattr(job.box["owner"], signal).emit(job)
        except (RuntimeError, KeyError):                       # la ventana ya no está
            job.drop()
    threading.Thread(target=go, daemon=True, name=name).start()


__all__ = ["Job", "install", "spawn", "tidy", "widgets"]
