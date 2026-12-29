"""El enganche del selector de entornos con la licencia (sin tocar `shell_frame`): `pick(shell, code, done)`.

Lo llama el selector antes de cambiar de entorno (una línea en `shell_frame.Frame._pick_env`):

    import entorno_gratuito_ui as EGU
    if not EGU.pick(self.shell, code, lambda: self.set_environment(code)):
        self.set_environment(code)

`pick` devuelve False si no tiene nada que hacer (sin la regla, lo pagado o el gratuito de ahora: el selector sigue
como siempre). Si hay que cambiar el entorno gratuito, pregunta; con el sí pide el cambio al servidor en un hilo
(`license.choose_environment`), relee los derechos (`shell.refresh_rights`) y llama a `done`. Con un «no» del
servidor o sin conexión lo dice y no cambia nada. Devuelve True cuando se ocupa él.
"""
from __future__ import annotations

import threading

import entorno_gratuito as EG


def _ent(shell):
    try:
        return shell._entitlements()
    except Exception:  # noqa: BLE001
        return None


def _ask(shell, text: str) -> bool:                  # se sustituye en las pruebas
    from PySide6.QtWidgets import QMessageBox
    return QMessageBox.question(shell, "PhootFlow", text) == QMessageBox.Yes


def _info(shell, text: str) -> None:                 # se sustituye en las pruebas
    from PySide6.QtWidgets import QMessageBox
    QMessageBox.information(shell, "PhootFlow", text)


def _choose(code: str, keep: bool):                  # se sustituye en las pruebas
    import license as LIC
    return LIC.choose_environment(code, keep)


def pick(shell, code: str, done=None, wait: bool = False) -> bool:
    c = EG.decide(_ent(shell), code)
    if c.kind == EG.VIEW:
        return False
    if c.kind == EG.NO:
        _info(shell, c.text)
        return False                                  # se ve el entorno igualmente, con sus módulos cerrados
    if not _ask(shell, c.text):
        return True
    from PySide6.QtCore import QObject, Signal

    class _Relay(QObject):
        finished = Signal(object)

    relay = _Relay()
    shell._entorno_relay = relay                      # que viva hasta que acabe

    def ended(r):
        shell._entorno_relay = None
        if isinstance(r, Exception):
            return _info(shell, str(r) or "No se ha podido cambiar el entorno.")
        if hasattr(shell, "refresh_rights"):
            shell.refresh_rights()
        if done is not None:
            done()

    relay.finished.connect(ended)

    def run():
        try:
            r = _choose(code, c.keep)
        except Exception as e:  # noqa: BLE001 — ErrorLicencia trae la frase; lo demás, una genérica
            r = e
        relay.finished.emit(r)

    if wait:
        run()
    else:
        threading.Thread(target=run, daemon=True).start()
    return True
