"""STUDIO: qué hace cada acción del registro común (`actions/studio.py`), sus teclas y el historial para las recetas.

`attach(view)` (lo llama `StudioView.__init__`) enlaza las acciones (Ctrl+K del Shell, recetas de Academy, «Hazlo
por mí») e instala las teclas `via="shortcut"` del registro en la vista.
"""
from __future__ import annotations

import copy
import json

from PySide6.QtCore import Qt

from actions import bind as AB
from actions import registry as R


def handlers(view) -> dict:
    import actions.studio as AS
    v = view

    def zoom():
        c = v.canvas
        if c.pm is not None:
            c.zoom.toggle(None, c._area(), c.pm.size())

    def mask_toggle():
        v.b_mon.toggle()
        v._toggle_mask_on()

    h = {
        "studio.file.export": v.export_dialog, "studio.file.vectorize": v.convert_to_vector,
        "studio.edit.undo": v.undo, "studio.edit.redo": v.redo,
        "studio.edit.copy_settings": v.copy_settings, "studio.edit.paste_settings": v.paste_settings,
        "studio.edit.sync_selected": v.sync_selected,
        "studio.photo.reset": v.reset, "studio.photo.auto": v.auto,
        "studio.photo.virtual_copy": v.new_virtual_copy, "studio.photo.snapshot": v.take_snapshot,
        "studio.photo.merge_hdr": lambda: v.merge_photos("hdr"),
        "studio.photo.merge_pano": lambda: v.merge_photos("pano"),
        "studio.rate.pick": lambda: v.set_flag(1), "studio.rate.reject": lambda: v.set_flag(-1),
        "studio.rate.unflag": lambda: v.set_flag(0),
        "studio.develop.crop": lambda: v.b_crop.toggle(),
        "studio.develop.bw": lambda: v.set_bw_mode(not v.bw_cb.isChecked()),
        "studio.develop.splash": lambda: v.set_splash(not v.splash_cb.isChecked()),
        "studio.develop.straighten_auto": v._auto_straighten,
        "studio.mask.show": lambda: v.b_mshow.toggle(), "studio.mask.toggle": mask_toggle,
        "studio.view.before": v.toggle_before, "studio.view.split": v.next_split, "studio.view.zoom_toggle": zoom,
        "studio.view.survey": v.toggle_survey,
        "studio.view.softproof": lambda: v.b_proof.click(),   # lo mismo que el botón «Prueba» (sin perfil: el menú)
    }
    for n in range(6):
        h[f"studio.rate.stars_{n}"] = lambda n=n: v.set_rating(n)
    for k, _n in AS.UPRIGHT:
        h["studio.geometry." + k] = lambda k=k: v.upright(k)
    return h


class RecipeHistory:
    """Historial de Studio para `actions.bind` (recetas de Academy): token, rollback y describe.

    El token es la foto (o copia virtual) abierta y sus ajustes como JSON. `rollback` los devuelve como **un paso
    más** del historial (Ctrl+Z lo rehace)."""

    def __init__(self, view):
        self.view = view

    def token(self):
        it = self.view.cur
        if it is None or it.settings is None:
            return None
        return (it.path, it.copy, json.dumps(it.settings, sort_keys=True, separators=(",", ":"), default=str))

    def rollback(self, token) -> bool:
        v = self.view
        it = v.cur
        if not token or it is None or token[:2] != (it.path, it.copy):
            return False
        if token == self.token():
            return True
        v._push_history("Deshacer la receta")
        it.settings = copy.deepcopy(json.loads(token[2]))
        v._load_controls()
        v.request(draft=False)
        v._save_timer.start(300)
        return True

    def describe(self) -> str:
        it = self.view.cur
        return f"la foto «{it.name}»" if it is not None else "la foto abierta"

    # ---- historial por acciones (history.live)
    def branch_tag(self):
        """Una copia virtual es una rama del historial de su foto («Copia n», desde donde estaba la foto al crearla);
        la foto, su rama de siempre."""
        it = self.view.cur
        n = getattr(it, "copy", 0) if it is not None else 0
        return (f"copy:{n}", f"Copia {n}") if n else None

    def hist_before(self):
        """Los ajustes antes del último paso de la pila (el primero que ve el historial), o None."""
        it = self.view.cur
        if it is None or it.settings is None or not it.history:
            return None
        return json.loads(json.dumps(it.history[-1], default=str))

    def hist_restore(self, state) -> bool:
        """Volver a `state` (Volver aquí, ramas, Ctrl+Z tras reabrir): la foto queda con esos ajustes y la pila en
        memoria empieza de nuevo, para que Ctrl+Z siga por el historial."""
        v = self.view
        it = v.cur
        if it is None or it.settings is None or not isinstance(state, dict):
            return False
        it.settings = copy.deepcopy(state)
        it.history, it.redo = [], []
        v._load_controls()
        v.request(draft=False)
        v._save_timer.start(300)
        return True

    def thumbnail(self):
        """La foto revelada tal como se ve, solo si ya muestra lo último pedido (si no, la completa `_on_rendered`
        con `HL.fill_thumb`)."""
        from history import thumbs as HT
        v = self.view
        pm = getattr(v.canvas, "pm", None)
        if v.cur is None or pm is None or pm.isNull() or getattr(v, "_shown_n", -1) < v._req:
            return None
        return HT.png(pm)


def attach(view) -> list:
    """Enlaza las acciones con la vista e instala sus teclas (contexto de ventana, como los QShortcut de antes).
    Devuelve los QShortcut creados."""
    R.load_builtin()
    AB.bind("studio", handlers(view), history=RecipeHistory(view))
    return AB.install_shortcuts(view, "studio", context=Qt.WindowShortcut)
