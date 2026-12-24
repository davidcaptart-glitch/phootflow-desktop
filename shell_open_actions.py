"""Enlace de las acciones `shell.open_in.*`, `shell.send.*` y `shell.back` (`actions/shell_links.py`) con el Shell.

«Lo que tienes a la vista» = `shell_open.current_ref(shell)`: el archivo elegido en Library, la foto de Events, Studio
o Edits, el diseño de Graphics o el documento de Vector, Flow o Fashion. Sin nada, solo se cambia de módulo.
`attach(shell)` una vez al instalar el Shell (`shell_wiring.install`).
"""
from __future__ import annotations

import weakref

import actions.shell_links as SL
from actions import bind as AB
from actions import registry as R
import shell_open as SO


def handlers(get_shell) -> dict:
    def on(fn):
        def run():
            sh = get_shell()
            if sh is not None:
                fn(sh)
        return run

    def open_in(dest, volver=False):
        def go(sh):
            ref = SO.current_ref(sh)
            if ref:
                SO.open_in(sh, dest, ref, volver=volver)
            elif dest == SO.LIBRARY:
                SO.open_in(sh, dest, None)
            else:
                sh.switch(dest)
        return go

    def back(sh):
        """Como el botón de la banda: un retoque para EVENTS (Studio o Edits desde la revisión) se aprueba y se
        guarda para la exportación antes de volver; si no, solo se vuelve."""
        made = getattr(sh, "made", None)
        view = made(sh.env) if callable(made) else getattr(sh, sh.env, None)
        if view is not None and getattr(view, "_events_cb", None) and hasattr(view, "_finish_events"):
            return view._finish_events(True)
        return SO.go_back(sh)

    h = {f"shell.open_in.{k}": on(open_in(k)) for k, _n in SL.ENVS}
    h.update({f"shell.send.{k}": on(open_in(k, True)) for k, _n in SL.SEND})
    h["shell.back"] = on(back)
    h["shell.share"] = on(lambda sh: __import__("module_share_ui").share_current(sh))     # C6, D-256
    return h


def attach(shell) -> None:
    AB.bind(R.SHELL, handlers(weakref.ref(shell)))
