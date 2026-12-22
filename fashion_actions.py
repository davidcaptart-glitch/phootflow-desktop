"""FASHION: qué hace cada acción del registro común (`actions/fashion.py`) y el historial para las recetas.

`attach(view)` (al final de `FashionView.__init__`) enlaza las acciones (Ctrl+K del Shell, recetas de Academy,
«Hazlo por mí»). Las teclas las sigue poniendo la ventana (`via="host"`).
"""
from __future__ import annotations

import json

from actions import bind as AB
from actions import registry as R


def handlers(view) -> dict:
    import actions.fashion as AF
    import fashion_design as DZ
    v = view
    h = {
        "fashion.file.new": v.new_project, "fashion.file.open": v.open_projects,
        "fashion.file.duplicate": v.duplicate_project, "fashion.file.save_version": v.save_version,
        "fashion.file.versions": v.open_versions, "fashion.file.save_image": v.save_image,
        "fashion.file.techpack": v.export_techpack, "fashion.file.send_dtf": v.send_to_dtf,
        "fashion.file.to_mobile": v.export_mobile, "fashion.file.from_mobile": v.import_mobile,
        "fashion.window.collections": lambda: __import__("fashion_collection_ui").show(v),
        "fashion.file.export_glb": v.export_glb, "fashion.file.turntable": v.export_turntable,
        "fashion.edit.undo": v.undo, "fashion.edit.redo": v.redo,
        "fashion.garment.variant": v.variant, "fashion.garment.rename": v.rename_garment,
        "fashion.garment.remove": v.remove_garment,
        "fashion.art.image": v.add_image, "fashion.art.vectorize": v.add_vectorized, "fashion.art.text": v.add_text,
        "fashion.art.jersey": v.add_jersey, "fashion.art.to_garments": v.art_to_garments,
        "fashion.art.shape": lambda: v.add_vector("shape"), "fashion.art.stripes": lambda: v.add_vector("stripes"),
        "fashion.art.pattern": lambda: v.add_vector("pattern"),
        "fashion.art.trim": lambda: v.add_trim(DZ.TRIM_MOTIFS[0][0]),
    }
    for aid, op in (("up", "up"), ("down", "down"), ("duplicate", "dup"), ("lock", "lock"), ("delete", "delete"),
                    ("to_back", "back"), ("to_twin", "twin"), ("trim", "trim"), ("update", "update")):
        h["fashion.layer." + aid] = lambda op=op: v._layer_op(op)
    for k, _n in AF.VIEWS:
        h["fashion.view." + k] = lambda k=k: v.set_view_mode(k)
    return h


class RecipeHistory:
    """Historial de Fashion para `actions.bind` (recetas de Academy): token, rollback y describe.

    El token es el proyecto abierto como JSON. `rollback` lo devuelve como **un paso más** del historial
    (Ctrl+Z lo rehace)."""

    def __init__(self, view):
        self.view = view

    def token(self):
        d = self.view.doc
        if d is None:
            return None
        return d.get("id"), json.dumps(d, sort_keys=True, separators=(",", ":"), default=str)

    def rollback(self, token) -> bool:
        v = self.view
        if not token or v.doc is None or token[0] != v.doc.get("id"):
            return False
        if token == self.token():
            return True
        v._restore(json.loads(token[1]))
        v.commit("Deshacer la receta", what="all")
        return True

    def describe(self) -> str:
        d = self.view.doc
        return f"el proyecto «{d.get('name', '')}»" if d is not None else "el proyecto abierto"

    # historial por acciones (`history.live`)
    def hist_before(self):
        """El documento antes del último paso de la pila (el primero que ve el historial), o None."""
        h = self.view.hist
        if not h or not h.undo_stack:
            return None
        doc = json.loads(h.undo_stack[-1][1])
        return {k: x for k, x in doc.items() if k != "shares"}

    def hist_restore(self, state) -> bool:
        """Volver a `state` (Volver aquí, ramas, Ctrl+Z tras reabrir): el proyecto queda así y la pila en memoria
        empieza de nuevo, para que Ctrl+Z siga por el historial."""
        v = self.view
        if v.doc is None or not isinstance(state, dict) or state.get("id") != v.doc.get("id"):
            return False
        old = v.hist
        v._restore(json.loads(json.dumps(state)))
        if old is not None:
            v.hist = type(old)(v.doc)
            v.hist.saved = old.saved
        v._fill_history()
        return True

    def thumbnail(self):
        """La vista de la prenda tal como se ve (el visor 3D; en «Patrón», el patrón)."""
        from history import thumbs as HT
        v = self.view
        if v.doc is None:
            return None
        try:
            if getattr(v, "view_mode", "") == "2d":
                return HT.png(v.canvas.grab())
            gl = v.viewer
            if not gl.isVisible() or gl.width() < 8:
                return None
            return HT.png(gl.grab_image(HT.SIDE / max(gl.width(), gl.height())))
        except Exception:  # noqa: BLE001
            return None


def attach(view) -> None:
    """Enlaza las acciones con la vista (las teclas ya las pone la ventana)."""
    R.load_builtin()
    AB.bind("fashion", handlers(view), history=RecipeHistory(view))
