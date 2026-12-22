"""Las herramientas de FLOW para la IA en la ventana.

La lógica está en `flow_ai_core` (funciones sobre el documento, sin ventana); aquí la ventana solo las llama sobre
`FlowView.doc` con su contexto (`view_ctx`) y luego hace lo suyo: ir a la página tocada, rehacer las miniaturas si
cambiaron las páginas, elegir lo cambiado y un paso de Ctrl+Z (`commit`). La IA en segundo plano llama a las mismas
funciones sobre el documento del encargo, sin pasar por aquí.
"""
from __future__ import annotations

import os

import flow_ai_core as C
from flow_ai_core import ToolError  # noqa: F401 — lo usan las pruebas

_INTERNAL = ("select", "pages_changed", "made")


def view_ctx(view) -> C.Ctx:
    """El contexto de la ventana: Subidos de Graphics, su caché de imágenes, lo elegido y la página activa."""
    import graphics_engine as G
    up = os.path.join(G.designs_dir(view.cfg_dir), "subidos")
    return C.Ctx(cfg_dir=view.cfg_dir, cache=view.cache, uploads_dir=up if os.path.isdir(up) else "",
                 selection=list(getattr(view.canvas, "sel", []) or []), page=int(view.page or 0),
                 path=getattr(view, "path", "") or "")


def _label(tool: str) -> str:
    from actions import registry as R
    try:
        return R.get(tool).name
    except Exception:  # noqa: BLE001
        return tool


def run(view, tool: str, **params) -> dict:
    """Una herramienta en la ventana: la función de `flow_ai_core` y lo de la ventana."""
    doc = view.doc
    if not doc:
        raise ToolError("No hay ningún documento de Flow abierto: crea uno con flow.doc.new.")
    if tool == "flow.signage.campaign" and view.hist and view.hist.dirty():
        view.save_now()                                     # el origen, como se ve: las medidas lo comparan
    ctx = view_ctx(view)
    try:
        out = C.apply(tool, doc, ctx, **params)
    except BaseException:
        if tool not in C.READ:
            view.canvas.update()                            # `apply` dejó el documento como estaba
        raise
    if tool in C.READ:
        return out
    if out.get("made"):                                     # documentos nuevos (medidas de una campaña)
        import flow_store as FS
        for d, path in out["made"]:
            FS.save(view.cfg_dir, d, path)
    page = int(out.get("page", view.page) or 0)
    pages = out.get("pages_changed") or tool in C.PAGES_CHANGE
    view.page = max(0, min(page, len(doc["pages"]) - 1))
    view.commit(_label(tool))
    if pages:
        view.refresh_pages()
    view.set_page(view.page)
    view.canvas.sel = [i for i in (out.get("select") or []) if i]
    view.canvas.update()
    view.refresh_props()
    if out.get("made"):
        view.save_now()
        try:
            import flow_panels_ui as FPU
            FPU.refresh_campaign(view)
        except Exception:  # noqa: BLE001
            pass
    return {k: v for k, v in out.items() if k not in _INTERNAL}


def _open(view, doc: dict) -> dict:
    """Abre en la ventana un documento nuevo; el de antes se guarda primero y no cambia."""
    import flow_store as FS
    if view.doc and view.hist and view.hist.dirty():
        view.save_now()
    view.load_doc(doc, FS.doc_path(view.cfg_dir, doc["id"]))
    view.save_now()
    return C.doc_info(view.doc, -1)


def new(view, **params) -> dict:
    """flow.doc.new en la ventana: el documento de `flow_ai_core.new_document`, abierto."""
    return {"document": _open(view, C.new_document(view_ctx(view), **params))}


def make(view, tool: str, **params) -> dict:
    """Las que dan un documento nuevo a partir del abierto (combinar datos): el abierto no cambia."""
    if not view.doc:
        raise ToolError("No hay ningún documento de Flow abierto: crea uno con flow.doc.new.")
    out = dict(C.NEW[tool](view.doc, view_ctx(view), **params))
    out["document"] = _open(view, out["document"])
    return out


def handlers(view) -> dict:
    """id de acción → función con los parámetros de su esquema (`actions.bind.call` los pasa con nombre). Entran en
    `flow_actions.handlers`, con las demás acciones de Flow."""
    out = {tid: (lambda tid=tid, **p: run(view, tid, **p)) for tid in C.TOOLS}
    out.update({tid: (lambda tid=tid, **p: make(view, tid, **p)) for tid in C.NEW})
    out["flow.doc.new"] = lambda **p: new(view, **p)
    return out
