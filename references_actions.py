"""Enlace de las acciones `references.*` (`actions/references.py`) con el panel de Referencias a la vista.

`attach()` una vez (lo hace el primer `ReferencesPanel` al crearse): no necesita el Shell. Cada acción busca el
panel del módulo que se está viendo (`current()`: el de la ventana activa cuya vista está visible; si no, el último
creado), lo despliega si está plegado (`refs_fold` de su vista, de `references_hook`) y hace lo suyo. Sin panel, no
hace nada.
"""
from __future__ import annotations

import weakref

import actions.references  # noqa: F401  (registra las acciones)
from actions import bind as AB
from actions import registry as R

_PANELS: list = []          # referencias débiles a los paneles creados, en orden
_attached = False


def track(panel) -> None:
    _PANELS.append(weakref.ref(panel))
    attach()


def _alive() -> list:
    out = []
    for r in list(_PANELS):
        p = r()
        if p is None:
            _PANELS.remove(r)
            continue
        try:
            p.objectName()
        except RuntimeError:          # el objeto de Qt ya no existe
            _PANELS.remove(r)
            continue
        out.append(p)
    return out


def host_of(panel):
    """La vista del módulo que tiene este panel (la que tiene `.refs is panel`), o None."""
    w = panel.parentWidget()
    while w is not None:
        if getattr(w, "refs", None) is panel:
            return w
        w = w.parentWidget()
    return None


def current():
    panels = _alive()
    if not panels:
        return None

    def score(p):
        host = host_of(p) or p
        win = p.window()
        return (bool(win.isActiveWindow()), bool(host.isVisible()), bool(p.isVisible()))
    best = max(reversed(panels), key=score)          # ante empate, el último creado
    return best


def reveal(panel) -> None:
    host = host_of(panel)
    fold = getattr(host, "refs_fold", None) if host is not None else None
    if fold is not None and hasattr(fold, "set_open"):
        fold.set_open(True)
    else:
        panel.show()


def handlers() -> dict:
    def on(fn, show=True):
        def run():
            p = current()
            if p is None:
                return
            if show:
                reveal(p)
            fn(p)
        return run
    return {
        "references.open": on(lambda p: None),
        "references.add_file": on(lambda p: p.add_from_files()),
        "references.paste": on(lambda p: p.paste()),
        "references.from_url": on(lambda p: p.add_from_url()),
        "references.from_others": on(lambda p: p.add_from_others()),
        "references.note": on(lambda p: p.add_note()),
        "references.color": on(lambda p: p.add_color()),
        "references.view_list": on(lambda p: p.set_view("list")),
        "references.view_board": on(lambda p: p.set_view("board")),
        "references.float": on(lambda p: p.open_float(p.current), show=False),
        "references.calco": on(lambda p: p.request_calco(p.current), show=False),
        "references.similar": on(lambda p: p.show_similar(p.current)),
    }


def attach() -> None:
    global _attached
    if _attached:
        return
    AB.bind(R.SHELL, handlers())
    _attached = True
