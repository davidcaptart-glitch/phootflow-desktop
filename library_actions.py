"""Enlace de las acciones de LIBRARY (`actions/library.py`) con el Shell: Ctrl+K y recetas de Academy.

`attach(shell)` una vez al crear el Shell (también lo llama `LibraryScreen` al crearse, por si nadie lo hizo). Cada
acción enseña la pantalla de Library (`shell_wiring.show_library`; sin Shell, en su ventana) y hace lo suyo allí.
"""
from __future__ import annotations

import weakref

import actions.library  # noqa: F401  (registra las acciones)
from actions import bind as AB
from actions import registry as R


def screen(shell):
    """La pantalla de Library a la vista (la crea la primera vez) o None."""
    try:
        import shell_wiring as SW
        if SW.show_library(shell):
            return getattr(shell, "library_screen", None)
    except Exception:                          # noqa: BLE001  (sin Shell completo: en su ventana)
        pass
    import library_ui as LU
    win = LU.open_library(shell)
    return getattr(win, "screen", win)


def handlers(get_shell) -> dict:
    def on(fn):
        def run():
            sh = get_shell()
            if sh is None:                     # el Shell ya se cerró
                return
            scr = screen(sh)
            if scr is not None:
                fn(scr)
        return run
    def scan():
        sh = get_shell()
        if sh is not None:
            import scan_ui
            scan_ui.open_scan(sh)
    return {
        "library.scan": scan,
        "library.open": on(lambda s: None),
        "library.explore": on(lambda s: s.go("explore")),
        "library.pending": on(lambda s: s.go("pending")),
        "library.add_folder": on(lambda s: (s.go("explore"), s.add_folder())),
        "library.add_files": on(lambda s: (s.go("explore"), s.add_files())),
        "library.new_entity": on(lambda s: (s.go("entities"), s.new_entity())),
        "library.duplicates": on(lambda s: (s.go("explore"), s.find_dupes())),
        "library.refresh": on(lambda s: s.reload_workspaces()),
        "library.suggest": on(lambda s: (s.go("pending"), s.propose_neighbors())),
    }


def attach(shell) -> None:
    ref = weakref.ref(shell)
    AB.bind(R.SHELL, handlers(ref))
