"""Trabajos largos de la ventana de PRODUCT STUDIO (Qt): en otro hilo, con progreso y «Parar», y la carpeta movida."""
from __future__ import annotations

import collections
import threading
import time

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMessageBox, QProgressBar, QProgressDialog, QWidget

import product.model as PM
import workspaces.view_kit as VK
from textos import claro

TITLE = "PRODUCT STUDIO"


class WorkBar(QWidget):
    """La barra de lo que va en segundo plano, con «Parar» (la misma de «Hacer todas»). Solo se ve mientras trabaja."""

    def __init__(self):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.bar = QProgressBar()
        self.b_stop = VK.button("Parar", "ghost")
        self.b_stop.clicked.connect(self._stop)
        h.addWidget(self.bar, 1)
        h.addWidget(self.b_stop)
        self._fn = None
        self.hide()

    def start(self, text: str, total: int, stop) -> None:
        self._fn = stop
        self.b_stop.setEnabled(True)
        self.say(text, 0, total)
        self.show()

    def say(self, text: str, n: int, total: int) -> None:
        self.bar.setMaximum(total)
        self.bar.setValue(n)
        self.bar.setFormat(f"{text} {n} de {total}")

    def _stop(self) -> None:
        self.b_stop.setEnabled(False)
        self.bar.setFormat("Parando: acaba la que está…")
        if self._fn:
            self._fn()

    def finish(self) -> None:
        self.hide()


class WorkMixin:
    """Necesita `doc` y `_change_folder`."""
    _busy = False
    _bg = None

    def work(self, text: str, jobs, fn) -> list[tuple]:
        """Hace `fn(trabajo)` con cada uno en otro hilo: la ventana sigue viva y, si tarda, dice por cuál va y se puede
        parar. Devuelve [(trabajo, resultado, error)] de los hechos; uno que falla no para los demás."""
        jobs = list(jobs)
        if self._busy or not jobs:
            return []
        self._busy, out = True, []
        parent = self if isinstance(self, QWidget) else None
        dlg = QProgressDialog(text, "Parar" if len(jobs) > 1 else "", 0, len(jobs) if len(jobs) > 1 else 0, parent)
        if len(jobs) == 1:
            dlg.setCancelButton(None)
        dlg.setWindowTitle(TITLE)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setAutoReset(False)
        dlg.setAutoClose(False)
        dlg.setMinimumDuration(10 ** 8)         # se enseña aquí, si tarda
        start = time.monotonic()
        try:
            for i, job in enumerate(jobs):
                if dlg.wasCanceled():
                    break
                if len(jobs) > 1:
                    dlg.setLabelText(f"{text}\n{i + 1} de {len(jobs)}")
                    dlg.setValue(i)
                box = []

                def run(job=job, box=box):
                    try:
                        box.append((job, fn(job), ""))
                    except Exception as e:  # noqa: BLE001 - se dice al acabar
                        box.append((job, None, claro(e)))
                t = threading.Thread(target=run, daemon=True)
                t.start()
                while t.is_alive():
                    if not dlg.isVisible() and not dlg.wasCanceled() and time.monotonic() - start > 0.5:
                        dlg.show()
                    # hasta que se ve el aviso no se atienden clics: nada cambia a mitad
                    QApplication.processEvents(QEventLoop.AllEvents if dlg.isVisible()
                                               else QEventLoop.ExcludeUserInputEvents)
                    t.join(0.01)
                out += box
        finally:
            self._busy = False
            dlg.close()
            dlg.deleteLater()
        return out

    # ------------------------------------------------------------------ en segundo plano
    def background(self, page, text: str, jobs, fn, step, done) -> bool:
        """`fn(trabajo)` con cada uno mientras sigues trabajando; `step(trabajo, resultado)` y `done(hechos, errores, parado)`
        en el hilo de la ventana. `page` = quien enseña la barra y «Parar» (`WorkBar`). Uno a la vez."""
        jobs = list(jobs)
        if not jobs or self.running():
            return False
        self._bg = {"q": collections.deque(), "stop": threading.Event(), "n": 0, "errors": [], "total": len(jobs),
                    "bar": page, "text": text, "step": step, "done": done, "jobs": 0}
        bg = self._bg

        def run():
            for job in jobs:
                if bg["stop"].is_set():
                    break
                try:
                    bg["q"].append((job, fn(job), ""))
                except Exception as e:  # noqa: BLE001 - se dice al acabar
                    bg["q"].append((job, None, claro(e)))
        bg["thread"] = threading.Thread(target=run, daemon=True)
        page.start(text, len(jobs), bg["stop"].set)
        self._bg_timer = QTimer(interval=100, timeout=self._drain)
        bg["thread"].start()
        self._bg_timer.start()
        return True

    def running(self) -> bool:
        return self._bg is not None

    def _drain(self) -> None:
        bg = self._bg
        if bg is None:
            return
        over = not bg["thread"].is_alive()          # antes de vaciar: así no se queda ninguno
        while bg["q"]:
            job, res, err = bg["q"].popleft()
            bg["jobs"] += 1
            if err:
                bg["errors"].append((job, err))
            else:
                bg["step"](job, res)
                bg["n"] += 1
            bg["bar"].say(bg["text"], bg["jobs"], bg["total"])
        if over:
            self._bg = None
            self._bg_timer.stop()
            bg["bar"].finish()
            bg["done"](bg["n"], bg["errors"], bg["jobs"] < bg["total"])

    def stop_background(self) -> None:
        """Al cerrar: acaba el que está, se apunta, y los demás quedan para otro día."""
        if self._bg is not None:
            self._bg["stop"].set()
            self._bg["thread"].join(60)
            self._bg["done"] = lambda *_a: None
            self._drain()

    def free(self) -> bool:
        """Mientras trabaja no se cambia de proyecto: lo que falta iría a parar al otro."""
        if self.running():
            QMessageBox.information(self if isinstance(self, QWidget) else None, TITLE, f"{self._bg['text']} Espera a que "
                                    "acabe, o pulsa «Parar».")
            return False
        return True

    def say_errors(self, title: str, errors: list[str]) -> None:
        if errors:
            QMessageBox.warning(self if isinstance(self, QWidget) else None, TITLE, f"{title}\n\n" + "\n".join(f"· {x}" for x in errors[:8]) +
                                (f"\n· Y {len(errors) - 8} más." if len(errors) > 8 else ""))

    def folder_ok(self) -> bool:
        """Con la carpeta movida no se guarda nada: se haría otra en el sitio de antes. Se pregunta dónde está."""
        if not PM.lost_folder(self.doc):
            return True
        QMessageBox.information(self if isinstance(self, QWidget) else None, TITLE, f"No encuentro la carpeta de fotos del proyecto:\n{self.doc['folder']}\n\n"
                                "Si la has movido, dime ahora dónde está.")
        self._change_folder()
        return not PM.lost_folder(self.doc)
