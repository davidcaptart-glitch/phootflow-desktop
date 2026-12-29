"""Hilos de trabajo (QThread) que no se destruyen en marcha al salir de PhootFlow.

Un QThread que sigue trabajando cuando Qt lo destruye tumba el proceso («QThread: Destroyed while thread is still
running», 0xC0000409) y deja a medias lo que escribía. `finish_on_quit(hilo, parar)`: al salir (`aboutToQuit`, cuando
se cierra la última ventana) se le pide parar si sabe (`parar`, p. ej. el «cancelar» que ya tiene entre dos pasos) y
se espera a que acabe; lo que estaba escribiendo termina entero. Cuando el hilo acaba solo, se olvida.
`stop_at_exit(hilo)`: para los que viven con su pantalla y tienen `finish()` (parar y esperar). Se para también si el programa
sale sin cerrar la ventana ni pasar por `aboutToQuit` (`--selftest`, un `sys.exit`)."""
from __future__ import annotations

import atexit
import weakref

from PySide6.QtCore import QCoreApplication, QThread


_LIVE: weakref.WeakSet = weakref.WeakSet()


def stop_at_exit(thread: QThread) -> None:
    _LIVE.add(thread)


def _end_all() -> None:
    for t in list(_LIVE):
        try:
            if t.isRunning():
                t.finish()
        except RuntimeError:             # Qt ya lo había borrado
            pass


atexit.register(_end_all)                # va al revés: antes que la salida de PySide6, ya importado, que destruye la aplicación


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
