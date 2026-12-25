"""EDITS: qué hace cada acción del registro común (`actions/edits.py`), sus teclas y el historial para las recetas.

`attach(view)` (lo llama `EditsView.__init__`) enlaza las acciones (Ctrl+K del Shell, recetas de Academy, «Hazlo
por mí») e instala las teclas `via="shortcut"` del registro en la vista. La ayuda de atajos sale de `help_text()`.
"""
from __future__ import annotations

import json

from PySide6.QtCore import Qt

from actions import bind as AB
from actions import registry as R


class ViewHost:
    """La foto abierta en la ventana para las herramientas de `edits_ai_core` (sin ventana, su `Host`): la misma función,
    y después lo de siempre: un paso con nombre de Ctrl+Z, las capas y la imagen al día."""

    def __init__(self, view):
        self.v = view
        self._ctx = (None, None)

    def ctx(self):
        import edits_ai_core as C
        v = self.v
        if v.cur is None or v.doc is None:
            raise C.ToolError("No hay ninguna foto abierta en EDITS: abre una.")
        if v.base is None:
            raise C.ToolError("La foto aún se está abriendo en EDITS: prueba en un momento.")
        k = (v.cur.path, id(v.base), tuple(v.box))
        if self._ctx[0] != k:
            self._ctx = (k, C.Ctx(v.cur.path, v.base, v.box, v.cfg_dir, folder=v.folder))
        return self._ctx[1]

    def call(self, tool: str, **params) -> dict:
        import edits_ai_core as C
        v = self.v
        out = C.apply(tool, v.doc, self.ctx(), **params)
        if out.get("changed"):
            lay = out.get("layer") or (out.get("layers") or [{}])[-1]
            if any(l["id"] == lay.get("id") for l in v.doc["layers"]):
                v.layer_id = lay["id"]
            elif not any(l["id"] == v.layer_id for l in v.doc["layers"]):
                v.layer_id = v.doc["layers"][-1]["id"] if v.doc["layers"] else None
            v._adj_key = None
            v._adj_force = True
            v._commit(out["step"])
        return out


def host_of(view) -> ViewHost:
    if getattr(view, "_tools_host", None) is None:
        view._tools_host = ViewHost(view)
    return view._tools_host


def handlers(view) -> dict:
    import actions.edits as AE
    v = view
    c = v.canvas
    h = {
        "edits.file.new_canvas": v.new_canvas, "edits.file.export": v.export_current,
        "edits.file.export_selected": v.export_selected, "edits.file.place_image": v._pick_image,
        "edits.file.reset_photo": v.reset_photo,
        "edits.file.open_psd": lambda: __import__("edits_psd_ui").open_psd(v),
        "edits.file.save_psd": lambda: __import__("edits_psd_ui").save_psd(v),
        "edits.edit.undo": v.undo, "edits.edit.redo": v.redo,
        "edits.edit.transform": v.free_transform, "edits.edit.reset_transform": v.reset_transform,
        "edits.edit.fill": v.fill_selection, "edits.edit.delete": v._delete_key,
        "edits.edit.remove_click": v.remove_click,
        "edits.layer.place_vector": lambda: __import__("edits_smart_ui").pick_vector(v),
        "edits.layer.edit_in_vector": lambda: __import__("edits_smart_ui").edit_in_vector(v),
        "edits.layer.smart_update": lambda: __import__("edits_smart_ui").update_all(v),
        "edits.layer.save_preset": lambda: __import__("edits_smart_ui").save_layers(v),
        "edits.layer.apply_preset": lambda: __import__("edits_smart_ui").apply_saved(v),
        "edits.layer.apply_preset_photos": lambda: __import__("edits_smart_ui").apply_saved(v, others=True),
        "edits.edit.remove_background": v.remove_background,
        "edits.layer.duplicate": v.duplicate_layer, "edits.layer.group": v.group_layers, "edits.layer.ungroup": v.ungroup,
        "edits.layer.delete": v.delete_layer, "edits.layer.up": lambda: v.move_layer(1),
        "edits.layer.down": lambda: v.move_layer(-1), "edits.layer.clip": v.toggle_clip,
        "edits.layer.mask_from_selection": v.add_mask_from_selection, "edits.layer.mask_invert": v.invert_mask,
        "edits.layer.mask_delete": v.delete_mask, "edits.layer.paint": v.add_paint_layer,
        "edits.layer.enhance": v.add_enhance_layer, "edits.layer.double_exposure": v.double_exposure,
        "edits.layer.vectorize": v.convert_to_vector,
        "edits.select.all": v.select_all, "edits.select.none": v.deselect, "edits.select.invert": v.invert_selection,
        "edits.select.feather": v.feather_selection, "edits.select.subject": v.select_subject,
        "edits.filter.portrait_one_click": v.portrait_one_click, "edits.filter.auto_blemishes": v.auto_blemishes,
        "edits.color.swap": v.swatches.swap, "edits.color.reset": v.swatches.reset,
        "edits.brush.smaller": lambda: v._nudge_size(1 / 1.2), "edits.brush.larger": lambda: v._nudge_size(1.2),
        "edits.view.before": v.toggle_before, "edits.view.split": v.next_split,
        "edits.view.fit": lambda: c.set_zoom(None), "edits.view.actual": lambda: c.set_zoom(1.0),
        "edits.view.zoom_in": lambda: v._zoom_step(1), "edits.view.zoom_out": lambda: v._zoom_step(-1),
        "edits.view.zoom_toggle": lambda: c.toggle_zoom(
            c.cursor if c.cursor is not None and c.img_rect.contains(c.cursor) else None),
        "edits.help.shortcuts": v._show_shortcuts,
    }
    for k, _n in AE.NEW_LAYERS:
        h["edits.layer.new." + k] = lambda k=k: v.add_layer(k)
    for k, _n, _keys, _kw in AE.TOOLS:
        h["edits.tool." + k] = lambda k=k: v.set_tool(k)
    for a in AE.CALLS:                                    # herramientas con parámetros para retocar con llamadas
        h[a.id] = lambda _id=a.id, **p: host_of(v).call(_id, **p)
    return h


def help_rows() -> list[tuple[str, str]]:
    """(qué hace, teclas) de Edits y del Shell, en el orden del registro."""
    R.load_builtin()
    return AB.help_rows(("edits", "shell"))


def help_text() -> str:
    return "\n".join(f"{k}  ·  {name}" for name, k in help_rows())


class RecipeHistory:
    """Historial de Edits para `actions.bind` (recetas de Academy): token, rollback y describe.

    El token es la foto abierta y su documento de capas como JSON. `rollback` lo devuelve como **un paso más** del
    historial (Ctrl+Z lo rehace). Los PNG de las capas (pintura, imágenes) viven aparte y no vuelven."""

    def __init__(self, view):
        self.view = view

    def token(self):
        v = self.view
        if v.doc is None or v.cur is None:
            return None
        return (v.cur.path, json.dumps(v.doc, sort_keys=True, separators=(",", ":"), default=str))

    def rollback(self, token) -> bool:
        v = self.view
        if not token or v.doc is None or v.cur is None or token[0] != v.cur.path:
            return False
        if token == self.token():
            return True
        v.doc = json.loads(token[1])
        if not any(L.get("id") == v.layer_id for L in v.doc.get("layers", [])):
            v.layer_id = v.doc["layers"][-1]["id"] if v.doc.get("layers") else None
        v._adj_force = True
        v._commit("Deshacer la receta")
        return True

    def describe(self) -> str:
        import os
        v = self.view
        return f"la foto «{os.path.basename(v.cur.path)}»" if v.cur is not None else "la foto abierta"

    # ---- historial por acciones (history.live)
    def hist_before(self):
        """El documento antes del último paso de la pila (el primero que ve el historial), o None."""
        v = self.view
        if v.doc is None or not v.hist or v.hpos < 1:
            return None
        return json.loads(json.dumps(v.hist[v.hpos - 1][1], default=str))

    def hist_restore(self, state) -> bool:
        """Volver a `state` (Volver aquí, ramas, Ctrl+Z tras reabrir): el documento queda así y la pila en memoria
        empieza de nuevo, para que Ctrl+Z siga por el historial."""
        import edits_engine as EE
        v = self.view
        if v.doc is None or v.cur is None or not isinstance(state, dict) or "layers" not in state:
            return False
        v.doc = json.loads(json.dumps(state))
        if not any(L.get("id") == v.layer_id for L in v.doc.get("layers", [])):
            v.layer_id = v.doc["layers"][-1]["id"] if v.doc.get("layers") else None
        v.hist = [("Historial", EE.snapshot(v.doc))]
        v.hpos = 0
        v._adj_force = True
        v._after_change()
        return True

    def thumbnail(self):
        """La foto compuesta tal como se ve, solo si ya muestra lo último pedido (si no, la completa
        `_on_rendered` con `HL.fill_thumb`)."""
        from history import thumbs as HT
        v = self.view
        pm = getattr(v.canvas, "pm", None)
        if v.doc is None or pm is None or pm.isNull() or v._shown < v._req:
            return None
        return HT.png(pm)


def attach(view) -> list:
    """Enlaza las acciones con la vista e instala sus teclas (contexto de ventana, como los QShortcut de antes).
    Devuelve los QShortcut creados."""
    R.load_builtin()
    AB.bind("edits", handlers(view), history=RecipeHistory(view))
    return AB.install_shortcuts(view, "edits", context=Qt.WindowShortcut)
