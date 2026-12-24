"""Enganche común del panel de Referencias (`references_ui.ReferencesPanel`) en la distribución de cada módulo.

`attach(vista, layout, módulo, carpeta=…, open_attr="open_folder")` pone el panel al final de `layout` (a la derecha
del lienzo), plegado con `fold_panel.Fold(módulo, "refs", …, "Referencias", "right")` y con «Fijar ‹» en su cabecera.
Ancho de la maqueta RefPanel: 300 px en Lista, 400 en Tablero. Si la vista tiene `open_attr` (abrir carpeta o
documento), al abrir otro se cambia el tablero (`set_project`) con `carpeta(vista)`. Deja `vista.refs` y
`vista.refs_fold`. Lo que pase con el color o el calco lo conecta cada módulo.
"""
from __future__ import annotations

import os

WIDTH = {"list": 300, "board": 400}


def _width(panel) -> None:
    panel.setFixedWidth(WIDTH.get(panel.board.data.get("view") or "list", 300))


def attach(view, layout, module: str, folder=None, open_attr: str = "open_folder"):
    import fold_panel as FP
    import references_ui as RU
    folder = folder or (lambda v: getattr(v, "folder", "") or None)
    cfg = getattr(view, "cfg_dir", "") or ""
    panel = RU.ReferencesPanel(cfg, _ok(folder(view)), module=module)
    layout.addWidget(panel)
    panel.setProperty("assistantAvoid", True)     # = assistant_ui.AVOID: la mascota no lo tapa
    fold = FP.Fold(module, "refs", panel, "Referencias", side="right", default_open=False)
    panel.head_slot.addWidget(fold.header())
    view.refs, view.refs_fold, view.refs_folder = panel, fold, folder
    _width(panel)
    set_view = panel.set_view

    def _set_view(v):
        set_view(v)
        _width(panel)
    panel.set_view = _set_view
    orig = getattr(view, open_attr, None)
    if callable(orig):
        def _open(*a, **k):
            r = orig(*a, **k)
            sync(view, folder)
            return r
        setattr(view, open_attr, _open)
    return panel


def session_folder(view, shell=None):
    """Carpeta del tablero para los módulos sin carpeta propia: la de la vista (`folder`) o la sesión del Shell."""
    def get(v):
        own = getattr(v, "folder", "") or ""
        return own or getattr(shell, "folder", "") or None
    return get


def sync_all(shell) -> None:
    """Al cambiar de sesión en el Shell, cada módulo con panel de Referencias pasa a su tablero."""
    for env in ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "render", "forms", "sculpt"):
        made = getattr(shell, "made", None)      # las vistas que aún no se han creado se ponen al día al crearse
        v = made(env) if callable(made) else getattr(shell, env, None)
        if v is not None and getattr(v, "refs", None) is not None:
            try:
                sync(v, getattr(v, "refs_folder", None))
            except Exception:
                pass


def _ok(path):
    return path if path and os.path.isdir(path) else None


def sync(view, folder=None) -> None:
    """Pone en el panel el tablero de la carpeta abierta (sin carpeta: «Mis referencias»)."""
    p = getattr(view, "refs", None)
    if p is None:
        return
    folder = folder or (lambda v: getattr(v, "folder", "") or None)
    new = _ok(folder(view))
    if os.path.normcase(os.path.abspath(new) if new else "") != os.path.normcase(getattr(p.board, "project", "") or ""):
        p.set_project(new)
