"""El mando de la mesa desde la ventana (Qt, sin pantalla propia): abre su proceso, manda órdenes y cuenta cómo va.

    d = Desk(cfg); d.start(plato); d.send(scene="…"); d.record(carpeta); d.stop(); d.close()

Las cámaras se abren al llamar a `start` y se sueltan con `close`."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading

from PySide6.QtCore import QObject, QTimer, Signal

import broadcast.board as B
import broadcast.finish as FI

FLAG = "--broadcast-mesa"


def command(job: str) -> tuple[list[str], str]:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if getattr(sys, "frozen", False):
        return [sys.executable, FLAG, job], os.path.dirname(sys.executable)
    return [sys.executable, "-m", "broadcast.desk_child", job], root


class Desk(QObject):
    changed = Signal()                               # `state` es nuevo
    said = Signal(dict)                              # un aviso: {kind, text}
    stopped = Signal(str)                            # la grabación ha acabado; la carpeta
    died = Signal(str)                               # la mesa se ha cerrado sola: por qué

    def __init__(self, cfg: str, parent=None):
        super().__init__(parent)
        self.cfg, self.proc, self.state = cfg, None, {}
        self.board = self.out = None
        self.dir, self.heard, self.was = "", 0, ""
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self._look)

    @property
    def on(self) -> bool:
        return self.proc is not None

    @property
    def recording(self) -> bool:
        return self.state.get("state") in ("starting", "recording", "stopping")

    def start(self, plato: dict) -> None:
        import temporales
        if self.proc is not None:
            return self.send(plato=plato)
        self.dir = temporales.carpeta("pf_mesa_")
        table, orders = B.paths(self.dir)
        self.board, self.out = B.Board(table, True), B.Orders(orders, True)
        job = os.path.join(self.dir, "job.json")
        with open(job, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "plato": plato}, f, ensure_ascii=False)
        cmd, cwd = command(job)
        with open(os.path.join(self.dir, "salida.txt"), "ab") as log:
            self.proc = subprocess.Popen(cmd, cwd=cwd, env=dict(os.environ, PYTHONUTF8="1"), stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.state, self.heard, self.was = {}, 0, ""
        self.timer.start()

    def send(self, **kw) -> None:
        if self.proc is not None:
            self.out.send(**kw)

    def record(self, folder: str, name: str) -> None:
        FI.note(self.cfg, folder)
        self.send(rec=folder, name=name)

    def stop(self) -> None:
        self.send(stop=True)

    def _look(self) -> None:
        d = self.board.read()
        gone = self.proc.poll() is not None
        if d and d != self.state:
            self.state = d
            for n in d.get("notes", ()):
                if n["n"] > self.heard:
                    self.heard = n["n"]
                    if n["kind"] == "done":
                        self.stopped.emit(d["folder"])
                        if n["text"]:
                            self.said.emit(dict(n, kind="warn"))
                    else:
                        self.said.emit(n)
            self.changed.emit()
        if gone and self.proc is not None:
            why = (d or {}).get("error") or "La mesa se ha cerrado. Lo grabado hasta ahí está guardado."
            folder = self.state.get("folder") if self.recording else ""
            self._drop()
            self.state = {}
            self.died.emit(why)
            if folder:
                self.stopped.emit(folder)
            self.changed.emit()

    def picture(self, slot: int, seen: int = 0):
        return self.board.picture(slot, seen) if self.board is not None else (0, None)

    def _drop(self) -> None:
        import temporales
        self.timer.stop()
        self.proc = None
        for x in (self.board, self.out):
            if x is not None:
                x.close()
        self.board = self.out = None
        temporales.quitar(self.dir)

    def close(self) -> None:
        """Suelta cámaras y micrófonos; si se estaba grabando, antes lo guarda."""
        p = self.proc
        if p is None:
            return
        rec, folder = self.recording, self.state.get("folder")
        self.send(quit=True)
        try:
            p.wait(20 if rec else 4)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(5)
        self._drop()
        self.state = {}
        self.changed.emit()
        if rec and folder:
            self.stopped.emit(folder)


class Finish(QObject):
    """`finish.finish` en su hilo."""
    went = Signal(float)
    done = Signal(object, str)                       # la ficha o None, y por qué no

    def __init__(self, folder: str, parent=None):
        super().__init__(parent)
        self.folder = folder
        self.thread = threading.Thread(target=self._run, name="guardar", daemon=True)

    def start(self) -> "Finish":
        self.thread.start()
        return self

    def _run(self) -> None:
        got, why = None, ""
        try:
            got = FI.finish(self.folder, self._went)
        except Exception as e:  # noqa: BLE001 - se dice en la ventana; los AVI siguen ahí
            why = str(e)
        try:
            self.done.emit(got, why)
        except RuntimeError:                         # la ventana ya no está
            pass

    def _went(self, k: float) -> None:
        try:
            self.went.emit(k)
        except RuntimeError:
            pass
