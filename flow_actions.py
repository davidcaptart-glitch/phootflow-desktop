"""FLOW: qué hace cada acción del registro común (`actions/flow.py`) y el historial para las recetas.

`attach(view)` (al final de `FlowView.__init__`) enlaza las acciones (Ctrl+K del Shell, recetas de Academy,
«Hazlo por mí»). Las teclas las sigue poniendo la ventana (`via="host"`).
"""
from __future__ import annotations

import json

from actions import bind as AB
from actions import registry as R

# las que funcionan sin documento abierto
_NO_DOC = {"flow.file.new_print", "flow.file.new_album", "flow.file.quote", "flow.file.template", "flow.file.open", "flow.file.home"}


def _delete(v) -> None:
    c = v.canvas
    if not c.sel:
        return
    import flow_model as FM
    FM.remove_elements(v.doc, c.sel)
    c.sel = []
    v.commit("Borrar")
    c.update()
    v.refresh_props()


def _added(v, fn) -> None:
    """Un diálogo de flow_extras que añade algo: el cambio ya pasa por `commit`."""
    fn(v)
    v.canvas.update()


def handlers(view) -> dict:
    import actions.flow as AF
    import flow_extras as FX
    v = view
    h = {
        "flow.file.new_print": v.new_print_document,
        "flow.file.new_album": lambda: __import__("flow_albums_ui").new_album(v),
        "flow.file.quote": lambda: __import__("flow_albums_ui").quote_dialog(v),
        "flow.file.template": lambda: __import__("flow_story_ui").new_from_template(v),
        "flow.file.open": v.open_file_dialog, "flow.file.home": v.go_home,
        "flow.file.save": v.save_now, "flow.file.versions": v.versions_menu,
        "flow.file.export": v.export_dialog, "flow.file.preflight": lambda: v.preflight_dialog("pdf", False),
        "flow.file.epub": lambda: FX.export_epub(v),
        "flow.file.present": v.present, "flow.file.present_here": lambda: v.present(True),
        "flow.edit.undo": v.undo, "flow.edit.redo": v.redo, "flow.edit.duplicate": v.duplicate_sel,
        "flow.edit.delete": lambda: _delete(v), "flow.edit.group": v.group_sel, "flow.edit.ungroup": v.ungroup_sel,
        "flow.page.add": v.add_page, "flow.page.duplicate": lambda: v.add_page(True),
        "flow.page.delete": v.delete_page, "flow.page.up": lambda: v.move_page(-1),
        "flow.page.down": lambda: v.move_page(1), "flow.page.masters": v.edit_masters,
        "flow.page.layout": v.layout_dialog, "flow.page.to_graphics": v.send_to_graphics,
        "flow.add.frame": v.add_frame, "flow.add.page_number": v.add_page_number,
        "flow.add.story_frame": v.add_story_frame, "flow.add.text_file": v.place_text_file,
        "flow.add.table": lambda: _added(v, FX.table_dialog), "flow.add.toc": lambda: _added(v, FX.toc_dialog),
        "flow.add.video": lambda: FX.video_dialog(v),
        "flow.add.vectorize": lambda: __import__("flow_vectorize").convert(v),
        "flow.text.link": v.link_selected, "flow.text.unlink": v.unlink_selected,
        "flow.text.autoflow": v.autoflow_selected, "flow.text.edit_story": v.edit_story,
        "flow.text.styles": v.styles_dialog, "flow.text.notes": lambda: FX.notes_dialog(v),
        "flow.text.update_toc": lambda: _added(v, FX.update_toc),
        "flow.object.distribute_h": lambda: v.distribute("h"), "flow.object.distribute_v": lambda: v.distribute("v"),
        "flow.object.front": lambda: v.order("front"), "flow.object.back": lambda: v.order("back"),
        "flow.object.connect": v.connect_selected, "flow.object.update_link": v.update_link,
        "flow.object.embed": v.embed,
        "flow.design.auto_layout": v.auto_layout, "flow.design.suggest": lambda: FX.suggest_dialog(v),
        "flow.design.timeline": lambda: _added(v, FX.timeline_dialog), "flow.design.brand": v.brand_dialog,
        "flow.design.brand_check": v.check_brand,
        "flow.design.merge": v.merge_dialog, "flow.design.fonts": lambda: FX.fonts_report(v),
        "flow.view.fit": lambda: v.canvas.fit(),
    }
    for k, _n in AF.TEXTS:
        h["flow.add." + k] = lambda k=k: v.add_text(k)
    for k, _n in AF.SHAPES:
        h["flow.add." + k] = lambda k=k: v.add_shape(k)
    for k, _n in AF.ALIGN:
        h["flow.object.align_" + k] = lambda k=k: v.align(k)
    # sin documento abierto lo dicen en el inicio de Flow (Ctrl+K o una receta desde allí)
    import actions.registry as AR

    def need_doc(aid, fn):
        def run():
            if v.doc:
                return fn()
            if hasattr(v, "no_doc"):                   # dice qué falta en vez de no hacer nada
                a = AR.get(aid)
                v.no_doc(a.name if a else "")
        return run
    out = {aid: (fn if aid in _NO_DOC else need_doc(aid, fn)) for aid, fn in h.items()}
    import flow_ai
    out.update(flow_ai.handlers(v))          # las de la IA, con parámetros: sin documento lo dicen ellas
    return out


class RecipeHistory:
    """Historial de Flow para `actions.bind` (recetas de Academy): token, rollback y describe.

    El token es el documento abierto como JSON, sin `shares` (lo compartido en Drive tampoco lo deshace Ctrl+Z).
    `rollback` lo devuelve como **un paso más** del historial (Ctrl+Z lo rehace)."""

    def __init__(self, view):
        self.view = view

    @staticmethod
    def _dump(doc: dict) -> str:
        return json.dumps({k: x for k, x in doc.items() if k != "shares"}, sort_keys=True, separators=(",", ":"),
                          default=str)

    def token(self):
        d = self.view.doc
        if not d:
            return None
        return d.get("id"), self._dump(d)

    def rollback(self, token) -> bool:
        v = self.view
        if not token or not v.doc or token[0] != v.doc.get("id"):
            return False
        if token == self.token():
            return True
        v._restore(json.loads(token[1]))
        v.commit("Deshacer la receta")
        v.canvas.update()
        return True

    def describe(self) -> str:
        d = self.view.doc
        return f"el documento «{d.get('name', '')}»" if d else "el documento abierto"

    # historial por acciones (`history.live`)
    def hist_before(self):
        """El documento antes del último paso de la pila (el primero que ve el historial), o None."""
        h = self.view.hist
        if not h or not h.undo_stack:
            return None
        doc = json.loads(h.undo_stack[-1][1])
        return {k: x for k, x in doc.items() if k != "shares"}

    @staticmethod
    def state_of_doc(doc: dict) -> dict:
        """El estado del historial para un documento (sin `shares`, como el token)."""
        return {k: x for k, x in doc.items() if k != "shares"}

    def hist_restore(self, state) -> bool:
        """Volver a `state` (Volver aquí, ramas, Ctrl+Z tras reabrir): el documento queda así y la pila en memoria
        empieza de nuevo, para que Ctrl+Z siga por el historial. Lo compartido no cambia."""
        import flow_history as FH
        v = self.view
        if not v.doc or not isinstance(state, dict) or state.get("id") != v.doc.get("id"):
            return False
        saved = v.hist.saved if v.hist else None
        v._restore(json.loads(json.dumps(state)))
        v.hist = FH.History(v.doc)
        if saved is not None:
            v.hist.saved = saved
        v._update_state()
        v.canvas.update()
        return True

    def thumbnail(self):
        import flow_render as FR
        from history import thumbs as HT
        v = self.view
        if not v.doc or not v.doc.get("pages"):
            return None
        return HT.png(FR.thumbnail(v.doc, min(v.page, len(v.doc["pages"]) - 1), v.cache, HT.SIDE))


def _prepare(view) -> None:
    """Antes de una acción lanzada desde fuera: con un documento abierto, el editor a la vista."""
    if view.doc and view.stack.currentWidget() is not view.editor:
        view.stack.setCurrentWidget(view.editor)


def attach(view) -> None:
    """Enlaza las acciones con la vista (las teclas ya las pone la ventana)."""
    R.load_builtin()
    AB.bind("flow", handlers(view), prepare=lambda: _prepare(view), history=RecipeHistory(view))
