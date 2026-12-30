"""STUDIO: qué hace cada acción del registro común (`actions/studio.py`), sus teclas y el historial para las recetas.

`attach(view)` (lo llama `StudioView.__init__`) enlaza las acciones (Ctrl+K del Shell, recetas de Academy, «Hazlo
por mí») e instala las teclas `via="shortcut"` del registro en la vista.
"""
from __future__ import annotations

import copy
import json
from collections import OrderedDict

from PySide6.QtCore import Qt

from actions import bind as AB
from actions import registry as R


class ViewHost:
    """Las fotos abiertas en la ventana, para las herramientas de `studio_ai_core` (`Tools`; sin ventana usan
    `studio_ai_core.Host`). La foto a la vista cambia como al mover un deslizador; las demás, su archivo de ajustes y su
    propio Ctrl+Z, y quedan en `batches` para que el punto de control del entorno también las deshaga."""
    MAX_BATCHES = 200

    def __init__(self, view):
        self.v = view
        self.batches: list = []        # (número, {(ruta, copia): ajustes de antes}) de las que no están a la vista
        self.count = 0
        self._ctx: OrderedDict = OrderedDict()
        self._lins: OrderedDict = OrderedDict()
        self._first: dict = {}

    @property
    def cfg_dir(self) -> str:
        return self.v.cfg_dir

    @property
    def folder(self) -> str:
        return self.v.folder

    def items(self) -> list:
        return self.v.items

    def active(self):
        return self.v.cur

    def _lin(self, path: str, s):
        import studio_ai_core as SAC
        import studio_engine as SE
        v = self.v
        if path in v._proxy:
            try:
                return v._proxy_lin(path, s)
            except KeyError:           # la ventana lo soltó entretanto (guarda pocos)
                pass
        k = (path, SE.source(s))
        if k not in self._lins:
            self._lins[k] = SAC.load_proxy(*k)
            while len(self._lins) > 2:
                self._lins.popitem(last=False)
        return self._lins[k]

    def ctx(self, it):
        import studio_ai_core as SAC
        c = self._ctx.pop(it.path, None) or SAC.Ctx(it.path, lin_of=lambda s, p=it.path: self._lin(p, s))
        self._ctx[it.path] = c
        while len(self._ctx) > 6:
            self._ctx.popitem(last=False)
        return c

    def settings(self, it) -> dict:
        import studio_ai_core as SAC
        import studio_engine as SE
        v = self.v
        if it is v.cur:
            if it.path not in v._proxy:
                v._load_proxy(it.path, SE.source(it.settings))      # aún «Cargando…»: con ella llega la exposición automática
            if it.path not in v._proxy:
                raise SAC.ToolError(f"No se pudo abrir «{SAC.photo_id(it)}».")
            return it.settings
        if it.settings is not None:
            return it.settings
        k = (it.path, it.copy)
        if k not in self._first:                   # sin abrir nunca: con los que la abriría la ventana
            self._first[k] = SAC.initial(self.ctx(it), v.events_lookup(it.path))
        return self._first[k]

    def write(self, changes: list, label: str) -> None:
        import studio_ai_core as SAC
        import studio_engine as SE
        v, other = self.v, {}
        for it, new in changes:
            if it is v.cur and v.crop_mode and any(new.get(k) != it.settings.get(k) for k in
                                                   ("crop", "crop_ratio", *SAC.GEOMETRY)):
                raise SAC.ToolError("Hay un recorte abierto en Studio: ciérralo antes (Intro lo aplica).")
        for it, new in changes:
            if it is v.cur:
                show(v, new, label)
                continue
            old = copy.deepcopy(self.settings(it))
            other[(it.path, it.copy)] = old
            it.history = (it.history + [old])[-100:]
            it.redo.clear()
            it.settings = new
            SE.save(v.folder, it.path, new, it.copy)
        if other:
            self.count += 1
            self.batches = (self.batches + [(self.count, other)])[-self.MAX_BATCHES:]
        v.film.viewport().update()

    # ---- punto de control de las que no están a la vista
    def mark(self) -> int:
        return self.batches[-1][0] if self.batches else 0

    def can_go_back(self, mark: int) -> bool:
        return mark == self.mark() or mark == 0 and self.batches[0][0] == 1 or any(n == mark for n, _o in self.batches)

    def go_back(self, mark: int) -> None:
        """Las demás fotos, como estaban en `mark` (un paso más en el Ctrl+Z de cada una)."""
        import studio_engine as SE
        back: dict = {}
        while self.batches and self.batches[-1][0] > mark:
            back.update(self.batches.pop()[1])     # la más antigua, la última: es la que vale
        for it in self.v.items:
            old = back.get((it.path, it.copy))
            if old is None or old == it.settings:
                continue
            if it is self.v.cur:                   # ahora está a la vista
                show(self.v, copy.deepcopy(old), "Deshacer la receta")
                continue
            it.history = (it.history + [copy.deepcopy(it.settings)])[-100:]
            it.settings = copy.deepcopy(old)
            SE.save(self.v.folder, it.path, it.settings, it.copy)
        self.v.film.viewport().update()


def show(view, settings: dict, label: str) -> None:
    """La foto a la vista pasa a esos ajustes: un paso con nombre de Ctrl+Z, los controles y la imagen al día."""
    view._push_history(label)
    view.cur.settings = settings
    view._load_controls()
    view.request(draft=False)
    view._save_timer.start(300)


def host_of(view) -> ViewHost:
    if getattr(view, "_tools_host", None) is None:
        view._tools_host = ViewHost(view)
    return view._tools_host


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
    import studio_ai_core as SAC
    h.update(SAC.handlers(host_of(v)))      # herramientas con parámetros para revelar con llamadas
    return h


class RecipeHistory:
    """Historial de Studio para `actions.bind` (recetas de Academy): token, rollback y describe.

    El token es la foto (o copia virtual) abierta, sus ajustes como JSON y hasta dónde han llegado los cambios en las
    demás (`ViewHost.mark`). `rollback` los devuelve como **un paso más** del historial (Ctrl+Z lo rehace)."""

    def __init__(self, view):
        self.view = view

    def token(self):
        it = self.view.cur
        if it is None or it.settings is None:
            return None
        return (it.path, it.copy, json.dumps(it.settings, sort_keys=True, separators=(",", ":"), default=str),
                host_of(self.view).mark())

    @staticmethod
    def hist_state(token):
        """Lo que guarda el historial por acciones: los ajustes de la foto abierta."""
        return token[2]

    def rollback(self, token) -> bool:
        v = self.view
        it = v.cur
        if not token or it is None or token[:2] != (it.path, it.copy):
            return False
        host = host_of(v)
        if not host.can_go_back(token[3]):
            return False
        host.go_back(token[3])
        if token[2] != self.token()[2]:
            show(v, json.loads(token[2]), "Deshacer la receta")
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
