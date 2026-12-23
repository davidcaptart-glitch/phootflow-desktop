"""El proceso lector visto desde la ventana (sin Qt). `call` espera, así que va en un hilo; `cancel` lo mata ya."""
from __future__ import annotations

import os
import subprocess
import sys
import threading

from visor import worker as W
from visor.files import Unreadable

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECONDS = 180.0


class Cancelled(Exception):
    pass


def command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--visor-lector"]
    return [sys.executable, os.path.join(ROOT, "phootflow_visor.py"), "--visor-lector"]


class Client:
    def __init__(self, mb: int = 4000):
        self.mb = mb
        self._p: subprocess.Popen | None = None
        self._job = None
        self._lock = threading.Lock()                  # lanzar y matar
        self.busy = False
        self.closed = False

    def start(self) -> subprocess.Popen:
        """Lo lanza si no está; no espera a que esté listo."""
        with self._lock:
            if self.closed:
                raise Cancelled
            if self._p is None or self._p.poll() is not None:
                self._drop()
                self._p = subprocess.Popen(command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if os.name == "nt":
                    from forms.engine import _job_object       # muere con la ventana y con techo de memoria
                    self._job = _job_object(int(self._p._handle), self.mb)
            return self._p

    def _drop(self) -> None:
        p, job, self._p, self._job = self._p, self._job, None, None
        if job:
            k, h = job
            k.TerminateJobObject(h, 1)
            k.CloseHandle(h)
        if p is not None:
            if p.poll() is None:
                p.kill()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                pass
            for f in (p.stdin, p.stdout):
                try:
                    f.close()
                except OSError:                        # lo que quedaba por mandar ya no va a ningún sitio
                    pass

    def cancel(self) -> None:
        """Si está con algo, lo deja: quien esperaba recibe `Cancelled`."""
        with self._lock:
            if self.busy:
                self.busy = False
                self._drop()

    def close(self) -> None:
        with self._lock:
            self.closed, self.busy = True, False
            self._drop()

    def call(self, job: str, seconds: float = SECONDS, **args):
        p = self.start()
        late = threading.Event()

        def stop():
            late.set()
            p.kill()
        timer = threading.Timer(seconds, stop)
        timer.daemon = True
        self.busy = True
        timer.start()
        try:
            W.send(p.stdin, (job, args))
            ok, value = W.receive(p.stdout)
        except (OSError, EOFError, ValueError):
            if late.is_set():
                raise Unreadable("slow") from None
            if not self.busy:                          # lo hemos matado nosotros
                raise Cancelled from None
            raise Unreadable("crashed") from None
        finally:
            timer.cancel()
            self.busy = False
        if ok != "ok":
            raise Unreadable(*value)
        return value
