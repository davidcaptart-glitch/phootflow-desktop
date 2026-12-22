"""Las herramientas de diseño de GRAPHICS en la ventana (D-249, D-250, D-251).

La lógica está en `graphics_ai_core` (funciones puras sobre el diseño, sin ventana); aquí la ventana solo las llama
sobre `GraphicsView.d` con su contexto (`view_ctx`) y luego hace lo suyo: ir a la página tocada, repintar, elegir lo
cambiado y un paso de Ctrl+Z (`commit`; el historial por acciones lo apunta una vez, con el nombre de la acción en
curso). La IA en segundo plano llama a las mismas funciones sobre el documento del encargo, sin pasar por aquí.
"""
from __future__ import annotations

import graphics_ai_core as C
import graphics_engine as G
from graphics_ai_core import ToolError, find, el_info, doc_info, issues  # noqa: F401 — lo usan las pruebas

_INTERNAL = ("select", "all_pages", "resized")


def view_ctx(view) -> C.Ctx:
    """El contexto de la ventana: su marca, su caché de imágenes, Subidos, lo elegido en el lienzo."""
    try:
        links = list(view._upload_links())
    except Exception:  # noqa: BLE001
        links = []
    try:
        sel = [e["id"] for e in view.selected()]
    except Exception:  # noqa: BLE001
        sel = []
    return C.Ctx(cfg_dir=view.cfg_dir, brand=getattr(view, "brand", None) or {}, cache=view.canvas.cache,
                 uploads_dir=view.uploads_dir(), links=links, selection=sel)


def _doc(view) -> dict:
    d = getattr(view, "d", None)
    if not d:
        raise ToolError("No hay ningún diseño abierto en Graphics: crea uno con graphics.doc.new.")
    return d


def run(view, tool: str, **params) -> dict:
    """Una herramienta en la ventana: la función de `graphics_ai_core` y lo de la ventana."""
    d = _doc(view)
    ctx = view_ctx(view)
    if tool == "graphics.page.go":                          # ir de página es de la ventana (lienzo y miniaturas)
        page = C._page(d, params["page"])
        view.goto_page(page, recenter=False)
        return {"page": page}
    try:
        out = C.apply(tool, d, ctx, **params)
    except BaseException:
        if tool not in C.READ:
            view.rebuild()                                  # `apply` dejó el diseño como estaba: repintarlo así
        raise
    if tool in C.READ:
        return out
    page = out.get("page", d.get("page", 0))
    if tool == "graphics.page.add":
        view.canvas.set_page()
    elif page != d.get("page", 0):
        view.goto_page(page, recenter=False)
    if out.get("resized"):
        view.size_lbl.setText(G.size_label(d))
        view.top_size.setText("· " + G.size_label(d))
        view.canvas.set_page()
    if out.get("all_pages"):
        view.canvas.resetCachedContent()
    view.rebuild(select=out.get("select"))
    if tool != "graphics.el.select":
        view.commit()
        view.refresh_pages()
    return {k: v for k, v in out.items() if k not in _INTERNAL}


def new(view, **params) -> dict:
    """graphics.doc.new en la ventana: el diseño nuevo de `graphics_ai_core.new_design`, abierto (el de antes se
    guarda como siempre y no cambia)."""
    d = C.new_design(view_ctx(view), **params)
    view.load_design(d)
    return {"document": doc_info(view.d, -1, view.uploads_dir())}


def handlers(view) -> dict:
    """id de acción → función con los parámetros de su esquema (`actions.bind.call` los pasa con nombre). Entran en
    `GraphicsView.action_handlers`, con las demás acciones de Graphics."""
    out = {tid: (lambda tid=tid, **p: run(view, tid, **p)) for tid in C.TOOLS}
    out["graphics.doc.new"] = lambda **p: new(view, **p)
    return out
