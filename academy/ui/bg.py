"""Trabajo de red en segundo plano para la interfaz de Academy: la ventana no se congela esperando a YouTube."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal


class Background(QObject):
    """`run(tag, fn)`: ejecuta `fn()` en un hilo y emite `done(tag, resultado)` en el hilo de la interfaz
    (la señal cruza de hilo sola). Si `fn` falla, el resultado es la excepción."""
    done = Signal(object, object)

    def run(self, tag, fn) -> None:
        def work():
            try:
                res = fn()
            except Exception as e:  # noqa: BLE001 — se entrega a quien lo pidió
                res = e
            self.done.emit(tag, res)
        threading.Thread(target=work, daemon=True, name="academy-bg").start()
