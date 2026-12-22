"""Hilos de trabajo (QThread) que no se destruyen en marcha al salir de PhootFlow.

Un QThread que sigue trabajando cuando Qt lo destruye tumba el proceso («QThread: Destroyed while thread is still
running», 0xC0000409) y deja a medias lo que escribía. `finish_on_quit(hilo, parar)`: al salir (`aboutToQuit`, cuando
se cierra la última ventana) se le pide parar si sabe (`parar`, p. ej. el «cancelar» que ya tiene entre dos pasos) y
se espera a que acabe; lo que estaba escribiendo termina entero. Cuando el hilo acaba solo, se olvida."""
from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QThread


def finish_on_quit(thread: QThread, stop=None) -> None:
    app = QCoreApplication.instance()
    if app is None:
        return

    def end() -> None:
        if thread.isRunning():
            if stop is not None:
                try:
                    stop()
                except Exception:  # noqa: BLE001 — parar es una ayuda: se espera igual
                    pass
            thread.wait()

    def forget() -> None:
        try:
            app.aboutToQuit.disconnect(end)
        except (RuntimeError, TypeError):
            pass

    app.aboutToQuit.connect(end)
    thread.finished.connect(forget)
