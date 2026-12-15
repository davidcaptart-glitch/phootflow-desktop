"""Cola de trabajos de AI CORE (sin Qt).

Un `JobQueue` ejecuta funciones `fn(job)` en hilos propios (por defecto uno: los modelos no se pisan la memoria)
y nunca bloquea a quien encola. Cada trabajo lleva su estado, progreso, mensaje, avisos y un `threading.Event`
de cancelación que la función consulta con `job.check()`. Quien quiera enterarse de los cambios pasa
`on_update(job)`; la interfaz lo traduce a señales Qt.
"""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

QUEUED, RUNNING, DONE, FAILED, CANCELLED = "queued", "running", "done", "failed", "cancelled"
FINAL = (DONE, FAILED, CANCELLED)


class Cancelled(Exception):
    """La función del trabajo la lanza (vía `job.check()`) al ver la cancelación."""


def new_id(prefix: str = "job") -> str:
    return f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


class Job:
    def __init__(self, kind: str, job_id: str | None = None, on_update: Callable | None = None):
        self.id = job_id or new_id(kind)
        self.kind = kind
        self.status = QUEUED
        self.progress = 0.0
        self.message = ""
        self.warnings: list[str] = []
        self.error: str | None = None
        self.result = None
        self.created = time.time()
        self.started = self.finished = 0.0
        self.data: dict = {}          # lo que el servicio quiera guardar (perfil, rutas…)
        self._cancel = threading.Event()
        self._done = threading.Event()
        self._listeners: list[Callable] = [on_update] if on_update else []

    # --- para la función del trabajo
    def report(self, progress: float | None = None, message: str | None = None) -> None:
        if progress is not None:
            self.progress = max(0.0, min(1.0, float(progress)))
        if message is not None:
            self.message = message
        self._emit()

    def warn(self, text: str) -> None:
        if text not in self.warnings:
            self.warnings.append(text)

    def check(self) -> None:
        if self._cancel.is_set():
            raise Cancelled()

    @property
    def cancel_event(self) -> threading.Event:
        return self._cancel

    # --- para quien lo encola
    def cancel(self) -> None:
        self._cancel.set()
        if self.status == QUEUED:
            self._finish(CANCELLED)

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def listen(self, fn: Callable) -> None:
        self._listeners.append(fn)

    @property
    def is_final(self) -> bool:
        return self.status in FINAL

    def _emit(self) -> None:
        for fn in list(self._listeners):
            try:
                fn(self)
            except Exception:  # un oyente roto no tumba el trabajo
                traceback.print_exc()

    def _finish(self, status: str, error: str | None = None) -> None:
        if self.is_final:
            return
        self.status = status
        self.error = error
        self.finished = time.time()
        if status == DONE:
            self.progress = 1.0
        self._emit()
        self._done.set()


class JobQueue:
    def __init__(self, workers: int = 1, name: str = "ai"):
        self._pool = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix=f"{name}-job")
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def submit(self, job: Job, fn: Callable[[Job], object], on_final: Callable[[Job], None] | None = None) -> Job:
        with self._lock:
            self._jobs[job.id] = job

        def run():
            if job.is_final:  # cancelado antes de empezar
                return
            job.status = RUNNING
            job.started = time.time()
            job._emit()
            try:
                job.result = fn(job)
                job.check()
                status, err = DONE, None
            except Cancelled:
                status, err = CANCELLED, None
            except Exception as e:  # el error queda en el trabajo, no en el hilo
                status, err = FAILED, f"{type(e).__name__}: {e}"
                job.data["traceback"] = traceback.format_exc(limit=6)
            if on_final:
                job.status, job.error = status, err  # on_final ve el estado (para guardarlo) antes de avisar
                try:
                    on_final(job)
                except Exception:
                    traceback.print_exc()
                job.status = RUNNING
            job._finish(status, err)

        self._pool.submit(run)
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def jobs(self) -> list[Job]:
        with self._lock:
            return list(self._jobs.values())

    def shutdown(self, cancel: bool = True) -> None:
        if cancel:
            for j in self.jobs():
                j.cancel()
        self._pool.shutdown(wait=False, cancel_futures=True)
