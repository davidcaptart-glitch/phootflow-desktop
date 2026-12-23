"""Versión gratuita en las ventanas (D-274): lo que ven los módulos antes de exportar. Las cuentas son de
`free_export`; aquí solo se enseña, igual en todos:

    if not FEU.ask(self, "graphics"): return              # una vez por módulo y sesión: qué sale limitado y qué lo quita
    if FEU.deny(self, "graphics", FE.PRINT, "El PDF de imprenta"): return     # dice el motivo y no sigue
    if FEU.deny_path(self, "vector", ruta): return        # por la extensión («Exportar en SVG…»)
    FEU.tag(acción, "vector", FE.PRINT, "DXF")             # la entrada de menú se ve, con su motivo

En «completo» ninguna dice nada ni cambia nada. Sin insistir: el aviso de `ask` sale una vez por módulo hasta cerrar
PhootFlow."""
from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

import free_export as FE

SUFFIX = "  · no en la versión gratuita"
_told: set = set()
# Sustituibles en pruebas: fn(título, texto, botones) -> índice del botón o -1
ask_fn = None


def _show(parent, title, text, buttons) -> int:
    if ask_fn is not None:
        return ask_fn(title, text, buttons)
    m = QMessageBox(parent)
    m.setWindowTitle(title)
    m.setText(text)
    bs = [m.addButton(b, QMessageBox.AcceptRole if i == 0 else QMessageBox.ActionRole) for i, b in enumerate(buttons)]
    if len(buttons) > 1 or buttons[0] != "Entendido":
        m.addButton("Cancelar", QMessageBox.RejectRole)
    m.exec()
    return bs.index(m.clickedButton()) if m.clickedButton() in bs else -1


def ask(parent, env: str) -> bool:
    """Antes de exportar: la primera vez en la sesión dice qué sale limitado. True = seguir."""
    text = FE.notice(env)
    if not text or env in _told:
        return True
    if _show(parent, "Versión gratuita", text, ["Exportar"]) != 0:
        return False
    _told.add(env)
    return True


def deny(parent, env: str, kind: str, what: str = "") -> bool:
    """True (y lo dice) si esta salida no está en la versión gratuita."""
    why = FE.blocked(env, kind, what)
    if why:
        _show(parent, "Versión gratuita", why, ["Entendido"])
    return bool(why)


def deny_path(parent, env: str, path: str) -> bool:
    why = FE.blocked_path(env, path)
    if why:
        _show(parent, "Versión gratuita", why, ["Entendido"])
    return bool(why)


def _report(text: str) -> None:
    """`free_export.on_error`: desde cualquier hilo, el aviso en la ventana (en el hilo de la interfaz)."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is not None:
        QTimer.singleShot(0, app, lambda: _show(None, "Versión gratuita", text, ["Entendido"]))


FE.on_error = _report


def tag(action, env: str, kind: str, what: str = "") -> str:
    """Una entrada de menú o un botón de imprenta o taller: se sigue viendo, con «no en la versión gratuita» y el
    motivo en la ayuda. Devuelve el motivo ("" si se puede)."""
    why = FE.blocked(env, kind, what)
    if why and action is not None:
        t = action.text()
        if SUFFIX not in t:
            head, tab, keys = t.partition("\t")          # antes de las teclas
            action.setText(head + SUFFIX + tab + keys)
        for f in ("setToolTip", "setStatusTip"):
            if hasattr(action, f):
                getattr(action, f)(why)
    return why
