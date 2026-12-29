"""VECTOR: qué hace cada acción del registro común (`actions/vector.py`) y el historial para las recetas.

Enganche de la ventana (lo pone la sesión de diseño, una línea al final de `VectorView.__init__`):

    import vector_actions as VA; VA.attach(self)

Con eso Vector sale en Ctrl+K del Shell, las recetas de Academy pueden lanzar sus acciones («Hazlo por mí») y
«Deshacer la receta» vuelve atrás con `RecipeHistory`. No instala teclas: las sigue poniendo `_shortcuts` (por eso
las acciones van con `via="host"`); `AB.install_shortcuts(view, "vector")` servirá cuando pasen a `shortcut`.
"""
from __future__ import annotations

import copy
import json

from actions import bind as AB
from actions import registry as R

_NOT_UNDONE = ("view",)  # claves del documento que no pasan por el historial


def handlers(view) -> dict:
    c = view.canvas
    import vector_effects as VFX
    import vector_effects_ui as VFU
    import vector_offset_ui as VOFU
    import vector_pdf_ui as VPU
    import vector_symbols_ui as VSU
    import vector_textpath_ui as VTU
    import vector_technical_ui as VTEU
    import actions.vector as AV
    h = {
        "vector.file.new": view.new_document, "vector.file.save": view.save,
        "vector.file.save_as": view.save_as, "vector.file.import": view.import_dialog,
        "vector.file.export": view.export_dialog, "vector.file.export_pdf": lambda: VPU.export_dialog(view),
        "vector.file.vectorize": view.convert_to_vector,
        "vector.edit.undo": view.undo, "vector.edit.redo": view.redo,
        "vector.edit.copy": c.copy_selection, "vector.edit.cut": lambda: c.copy_selection(cut=True),
        "vector.edit.paste": c.paste, "vector.edit.paste_in_place": lambda: c.paste(in_place=True),
        "vector.edit.duplicate": c.duplicate, "vector.edit.delete": c.delete_selection,
        "vector.edit.select_all": c.select_all,
        "vector.object.group": c.group, "vector.object.ungroup": c.ungroup,
        "vector.arrange.forward": lambda: c.reorder("forward"), "vector.arrange.backward": lambda: c.reorder("backward"),
        "vector.arrange.front": lambda: c.reorder("front"), "vector.arrange.back": lambda: c.reorder("back"),
        "vector.object.to_path": view.canvas_convert, "vector.object.compound": c.make_compound,
        "vector.object.release_compound": c.release_compound, "vector.object.simplify": view.simplify,
        "vector.object.expand_stroke": lambda: VOFU.expand(view),
        "vector.object.offset_path": lambda: VOFU.offset_dialog(view),
        "vector.object.symbol_create": lambda: VSU.create(view),
        "vector.tech.new_layer": lambda: VTEU.new_layer(view),
        "vector.tech.make": lambda: VTEU.make_technical(view),
        "vector.tech.make_normal": lambda: VTEU.make_normal(view),
        "vector.tech.contours": lambda: __import__("vector_technical_contours_ui").toggle(view),
        "vector.tech.to_forms": lambda: __import__("vector_technical_contours_ui").to_forms(view),
        "vector.file.open_pdf": view.open_pdf_dialog,
        "vector.file.open_dxf": lambda: __import__("vector_technical_dxf_ui").open_dxf(view),
        "vector.file.save_dxf": lambda: __import__("vector_technical_dxf_ui").save_dialog(view),
        "vector.tech.construction": lambda: view.canvas.tech_tools().toggle_construction(),
        "vector.object.symbol_detach": lambda: VSU.detach(view),
        "vector.text.on_path": lambda: VTU.place(view),
        "vector.text.on_path_options": lambda: VTU.options_dialog(view),
        "vector.text.release_path": lambda: VTU.release(view),
        "vector.style.swap": view.swap_fill_stroke, "vector.style.default": view.default_colors,
        "vector.view.zoom_in": lambda: c.set_zoom(c.zoom * 1.25),
        "vector.view.zoom_out": lambda: c.set_zoom(c.zoom / 1.25),
        "vector.view.fit": c.fit_all, "vector.view.fit_artboard": lambda: c.fit_artboard(),
        "vector.view.actual": lambda: c.set_zoom(1.0),
        "vector.view.rotate_left": lambda: c.rotate_view(-15), "vector.view.rotate_right": lambda: c.rotate_view(15),
        "vector.view.rotate_reset": lambda: c.set_rotation(0),
    }
    for k in VFX.TYPES:
        h["vector.fx." + k] = lambda k=k: VFU.add(view, k)
    h["vector.fx.clear"] = lambda: VFU.clear(view)
    import vector_width_ui as VWU
    for k, _n in AV.WIDTH:
        h["vector.stroke.width_" + k] = lambda k=k: VWU.apply(view, k)
    for k, _n in AV.ALIGN:
        h["vector.align." + k] = lambda k=k: c.align(k)
    for k, _n in AV.BOOL:
        h["vector.bool." + k] = lambda k=k: c.boolean(k)
    for k, _n, _keys in AV.VIEW:
        h["vector.view." + k] = lambda k=k: view.toggle_view(k)
    h["vector.view.grid_iso"] = view.toggle_iso_grid
    h["vector.view.grid_options"] = view.grid_dialog
    for k, _n, _keys in AV.PERSONAS:
        h["vector.persona." + k] = lambda k=k: view.set_persona(k)
    for k, _n, _keys, _kw in AV.TOOLS:
        h["vector.tool." + k] = lambda k=k: c.set_tool(k)
    import vector_pattern_ui as VPTU
    import vector_warp_ui as VWPU
    import vector_weave_ui as VWVU
    h.update(VPTU.handlers(view))
    h.update(VWPU.handlers(view))
    h.update(VWVU.handlers(view))
    import vector_hooks as VHK
    h.update(VHK.layer_handlers(view))   # capa y máscara, EPS/PS/DXF
    return h


def _state(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k not in _NOT_UNDONE}


class RecipeHistory:
    """Historial de Vector para `actions.bind` (recetas de Academy): token, rollback y describe.

    El token es el documento abierto (sin la vista) como JSON: igual = no cambió nada. `rollback` lo devuelve como
    **un paso más** del historial (Ctrl+Z lo rehace). Los píxeles de las capas de pintura (raster) viven en
    teselas fuera del documento y no vuelven con el rollback: los cambia su propio Ctrl+Z."""

    def __init__(self, view):
        self.view = view

    def token(self):
        doc = self.view.doc
        if doc is None:
            return None
        return (id(doc), json.dumps(_state(doc), sort_keys=True, separators=(",", ":")))

    def rollback(self, token) -> bool:
        doc = self.view.doc
        if not token or doc is None or token[0] != id(doc):
            return False
        if token == self.token():
            return True
        old = json.loads(token[1])
        c = self.view.canvas

        def fn(tx):
            for k in [k for k in doc if k not in old and k not in _NOT_UNDONE]:
                tx.unset(doc, k)
            for k, v in old.items():
                if doc.get(k) != v:
                    tx.set(doc, k, copy.deepcopy(v))
        c.do("Deshacer la receta", fn)
        c.set_selection([])
        return True

    def describe(self) -> str:
        doc = self.view.doc or {}
        return f"el documento «{doc.get('name') or 'sin nombre'}»"

    # ---- historial por acciones (history.live; el «antes» del primer paso lo da el aviso «begin»)
    def hist_restore(self, state) -> bool:
        """Volver a `state` (Volver aquí, ramas, Ctrl+Z tras reabrir): el documento queda así y la pila en memoria
        empieza de nuevo, para que Ctrl+Z siga por el historial. Los píxeles raster no vuelven (como el rollback)."""
        v = self.view
        doc = v.doc
        if doc is None or not isinstance(state, dict) or state.get("id") != doc.get("id"):
            return False
        tok = self.token()
        if not tok or not self.rollback((tok[0], json.dumps(state, sort_keys=True, separators=(",", ":")))):
            return False
        h = v.history
        h.undo_stack.clear()
        h.redo_stack.clear()
        h.dirty = True
        h._changed()
        return True

    def thumbnail(self):
        """El lienzo tal como se ve."""
        from history import thumbs as HT
        c = self.view.canvas
        if self.view.doc is None or not c.isVisible() or c.width() < 8:
            return None
        return HT.png(c.grab())


def attach(view) -> None:
    """Enlaza las acciones de Vector con esta ventana (Ctrl+K, recetas). `prepare` no hace falta: Vector es una
    sola vista."""
    R.load_builtin()
    AB.bind("vector", handlers(view), history=RecipeHistory(view))
