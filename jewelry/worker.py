"""Lo lento de Joyería en un hilo, de uno en uno: la ventana no espera nunca (Qt, sin widgets).

    w = Worker(self); w.go("solid", lambda stop: …, done, "Calculando el peso")

Lo pedido otra vez con la misma clave sustituye a lo anterior: lo que iba recibe `stop` (un `Event`) y su resultado se tira. `done(resultado)` y
`fail(error)` llegan en el hilo principal. `tell(fn, …)` manda algo al hilo principal desde el trabajo, si aún vale.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

import qt_gc as GCQ


class Worker(QObject):
    changed = Signal(str)                            # qué se está haciendo; vacío = nada
    failed = Signal(object)
    _end = Signal(object, object)

    def __init__(self, parent=None, last=None):
        """`last` = lo que hay que soltar al parar, en el mismo hilo (el pintor de las fotos)."""
        super().__init__(parent)
        GCQ.install()                                # lo de Qt nunca se destruye en este hilo
        self.last = last
        self._cv = threading.Condition()
        self._wait: list[dict] = []
        self._now: dict | None = None
        self._thread: threading.Thread | None = None
        self._off = False
        self._end.connect(lambda job, fn: None if job["stop"].is_set() else fn())

    def go(self, key: str, fn, done=None, text: str = "", fail=None) -> None:
        job = {"key": key, "fn": fn, "done": done, "fail": fail, "text": text, "stop": threading.Event()}
        with self._cv:
            self._drop(key)
            self._wait.append(job)
            if self._thread is None and not self._off:
                self._thread = threading.Thread(target=self._loop, daemon=True, name="joyeria")
                self._thread.start()
            self._cv.notify()

    def _drop(self, key: str) -> None:
        for j in [*self._wait, *([self._now] if self._now else [])]:
            if not key or j["key"] == key:
                j["stop"].set()
        self._wait = [j for j in self._wait if not j["stop"].is_set()]

    def cancel(self, key: str = "") -> None:
        with self._cv:
            self._drop(key)

    def busy(self, key: str = "") -> bool:
        with self._cv:
            return any((not key or j["key"] == key) and not j["stop"].is_set() for j in [*self._wait, *([self._now] if self._now else [])])

    def tell(self, stop: threading.Event, fn, *a) -> None:
        self._post({"stop": stop}, lambda: fn(*a))

    def stop(self) -> None:
        with self._cv:
            self._off = True
            self._drop("")
            self._cv.notify()
        if self._thread is not None:
            self._thread.join(20)

    def _post(self, job: dict, fn) -> None:
        try:
            self._end.emit(job, fn)
        except RuntimeError:                         # la ventana ya no está
            pass

    def _say(self, text: str) -> None:
        try:
            self.changed.emit(text)
        except RuntimeError:
            pass

    def _loop(self) -> None:
        while True:
            with self._cv:
                while not self._wait and not self._off:
                    self._cv.wait()
                if self._off:
                    break
                job = self._now = self._wait.pop(0)
            self._say(job["text"])
            try:
                got = job["fn"](job["stop"])
                then = (lambda j=job, g=got: j["done"](g)) if job["done"] else None
            except Exception as e:  # noqa: BLE001 — se enseña en la ventana
                then = (lambda j=job, e=e: j["fail"](e)) if job["fail"] else (lambda e=e: self.failed.emit(e))
            with self._cv:
                self._now = None
                last = not self._wait
            if then:
                self._post(job, then)
            if last:
                self._say("")
        if self.last:
            self.last()
