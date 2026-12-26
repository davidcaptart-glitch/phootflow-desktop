"""Lo lento de Impresión 3D en un solo hilo, de uno en uno: la ventana no espera nunca (Qt, sin widgets).

    run = Runner(self); run.go("look:taza", lambda: C.look(…), done, "Revisando la taza")

- Lo pedido dos veces con la misma clave: manda lo último (lo que iba se para). `first=True` pasa delante de lo que espera.
- `done(resultado)` llega en el hilo principal; si ha fallado, `fail(error)`. Lo cancelado no llama a nadie.
- `changed(texto, avance)`: lo que se está haciendo; texto vacío = nada.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

import qt_gc as GCQ

from sculpt import progress as SP


class Runner(QObject):
    changed = Signal(str, float)
    failed = Signal(str, object)
    _end = Signal(object, object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        GCQ.install()                                         # lo de Qt nunca se destruye en este hilo
        self._lock = threading.Condition()
        self._wait: list[dict] = []
        self._now: dict | None = None
        self._thread: threading.Thread | None = None
        self._off = False
        self._told = 0.0
        self._end.connect(self._finish)

    def go(self, key: str, fn, done=None, text: str = "", fail=None, first: bool = False) -> None:
        job = {"key": key, "fn": fn, "done": done, "fail": fail, "text": text, "off": False}
        with self._lock:
            self._drop(lambda k: k == key)
            self._wait.insert(0 if first else len(self._wait), job)
            if self._thread is None and not self._off:
                self._thread = threading.Thread(target=self._loop, daemon=True, name="print3d")
                self._thread.start()
            self._lock.notify()

    def _drop(self, which) -> None:
        self._wait = [j for j in self._wait if not which(j["key"])]
        if self._now is not None and which(self._now["key"]):
            self._now["off"] = True

    def cancel(self, prefix: str = "") -> None:
        """Para lo que empiece por eso; sin nada, todo."""
        with self._lock:
            self._drop(lambda k: k.startswith(prefix))

    def busy(self, prefix: str = "") -> bool:
        with self._lock:
            jobs = self._wait + ([self._now] if self._now and not self._now["off"] else [])
            return any(j["key"].startswith(prefix) for j in jobs)

    def stop(self) -> None:
        with self._lock:
            self._off = True
            self._drop(lambda k: True)
            self._lock.notify()
        if self._thread is not None:
            self._thread.join(20)

    def _loop(self) -> None:
        while True:
            with self._lock:
                while not self._wait and not self._off:
                    self._lock.wait()
                if self._off:
                    return
                job = self._now = self._wait.pop(0)
            self._say(job["text"], 0.0)

            def watch(v, _name, job=job):
                if job["off"]:
                    raise SP.Cancelled
                if abs(v - self._told) > 0.01:
                    self._told = v
                    self._say(job["text"], v)
            got = err = None
            try:
                with SP.watching(watch):
                    got = job["fn"]()
            except Exception as e:  # noqa: BLE001 — se enseña en la ventana
                err = e
            with self._lock:
                self._now = None
                last = not self._wait
            if last:
                self._say("", 1.0)
            try:
                self._end.emit(job, got, err)
            except RuntimeError:
                return                                         # la ventana ya no está

    def _say(self, text: str, v: float) -> None:
        try:
            self.changed.emit(text, float(v))
        except RuntimeError:
            pass

    def _finish(self, job, got, err) -> None:
        if job["off"] or self._off or isinstance(err, SP.Cancelled):
            return
        if err is None:
            if job["done"]:
                job["done"](got)
        elif job["fail"]:
            job["fail"](err)
        else:
            self.failed.emit(job["key"], err)
