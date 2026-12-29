"""EVENTS: qué hace cada acción del registro común (`actions/events.py`) y sus teclas.

`attach(main)` (lo llama `Main.__init__`) enlaza las acciones (Ctrl+K del Shell, recetas de Academy, «Hazlo por
mí») e instala las teclas `via="shortcut"` del registro en la ventana, con el contexto de los QShortcut de antes.
Events no tiene historial de deshacer: las recetas que lo toquen son asistidas (`academy.recipe`, se pregunta cada
paso), pero `RecipeHistory` deja que «Deshacer la receta» devuelva lo que marcó (conservar, descartar, favorita).
"""
from __future__ import annotations

import json

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices

from actions import bind as AB
from actions import registry as R


def handlers(main) -> dict:
    m = main

    def toggle_keep():
        if m.cur:
            m.set_keep(not m.cur.keep)

    def fav():
        if m.cur:
            m.set_fav(not m.cur.fav)

    def presets():
        import events_layout as EVL
        EVL.open_presets(m)

    def pick_exact():
        import events_pick_ui as EPK
        EPK.open_pick(m)

    def adelanto():
        import events_layout as EVL
        EVL.open_adelanto(m)

    def split():
        m.preview.cmp.next_split()
        m.set_compare(m.preview.cmp.mode)

    def zoom():
        p = m.preview
        if p.pm is not None:
            p.zoom.toggle(None, p._area(), p.pm.size())

    return {
        "events.session.analyze": lambda: m.start_analyze(False),
        "events.session.review": m.open_review,
        "events.session.export": m.start_export,
        "events.session.pick_exact": pick_exact,
        "events.session.adelanto": adelanto,
        "events.session.process_all": lambda: m.start_analyze(True),
        "events.session.setup": lambda: m.open_setup(),
        "events.session.settings": m.open_settings,
        "events.session.save": m.save_now,
        "events.session.open_output": lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(m.out_dir())),
        "events.session.restore_zip": m.restore_session,
        "events.photo.keep": lambda: m.set_keep(True),
        "events.photo.reject": lambda: m.set_keep(False),
        "events.photo.toggle_keep": toggle_keep,
        "events.photo.fav": fav,
        "events.photo.vectorize": m.convert_to_vector,
        "events.look.bw": m.c_bw.toggle,
        "events.look.presets": presets,
        "events.look.import_lut": m.import_luts,
        "events.look.learn_style": m.learn_style,
        "events.view.split": split,
        "events.view.zoom_toggle": zoom,
        "events.app.check_update": lambda: m.check_update(True),
    }


class RecipeHistory:
    """Historial de Events para las recetas de Academy (`actions.bind`): lo que una receta puede cambiar aquí son
    las marcas de cada foto (conservar, motivo del descarte, favorita). El token es la carpeta de la sesión + esas
    marcas; `rollback` las devuelve y guarda la revisión. Events no tiene Ctrl+Z: no es «un paso más»."""

    def __init__(self, main):
        self.main = main

    def _out(self) -> str:
        try:
            return self.main.out_dir() or ""
        except Exception:  # noqa: BLE001
            return ""

    def token(self):
        m = self.main
        if not getattr(m, "photos", None):
            return None
        return self._out(), tuple((p.path, bool(p.keep), p.reason or "", bool(p.fav)) for p in m.photos)

    def rollback(self, token) -> bool:
        m = self.main
        if not token or token[0] != self._out():
            return False
        marks = {path: (keep, reason, fav) for path, keep, reason, fav in token[1]}
        if set(marks) != {p.path for p in m.photos}:
            return False                                   # ya es otra sesión u otras fotos
        if token == self.token():
            return True
        for p in m.photos:
            p.keep, p.reason, p.fav = marks[p.path]
        for fn in ("refresh_counts", "apply_filter", "save_review"):
            if callable(getattr(m, fn, None)):
                getattr(m, fn)()
        if callable(getattr(m, "on_select", None)) and getattr(m, "grid", None) is not None:
            m.on_select(m.grid.currentRow())
            m.grid.viewport().update()
        return True

    def describe(self) -> str:
        out = self._out()
        import os
        return f"la sesión «{os.path.basename(out.rstrip(os.sep)) or out}»" if out else "la sesión abierta"

    # ---- historial por acciones (history.live, con los avisos de `engine.save_review`)
    _before = None      # las marcas de antes del primer cambio visto (las de la revisión guardada)

    def hist_before(self):
        return self._before

    def marks_on_disk(self, work_dir: str):
        """Las marcas de la revisión que aún está en el disco (antes de guardar la nueva), con la forma del estado;
        las fotos que no salen allí, como están ahora. None sin revisión guardada."""
        import os
        try:
            with open(os.path.join(work_dir, "revision.json"), encoding="utf-8") as f:
                rows = json.load(f)
        except (OSError, ValueError):
            return None
        out = []
        for p in self.main.photos:
            r = rows.get(os.path.basename(p.path)) or {}
            out.append([p.path, bool(r.get("keep", p.keep)), r.get("reason", p.reason) or "",
                        bool(r.get("fav", p.fav))])
        return out

    def hist_restore(self, state) -> bool:
        """Volver a `state` (Volver aquí, ramas, deshacer desde el historial): las marcas de cada foto."""
        tok = self.token()
        if not tok or not isinstance(state, list):
            return False
        return self.rollback((tok[0], tuple(tuple(x) for x in state)))

    @staticmethod
    def change_label(old, new) -> str:
        """El nombre del cambio de marcas entre dos estados: «Descartar «a.jpg»», «Conservar 3 fotos»…"""
        import os
        if not old or not new:
            return ""
        before = {x[0]: x for x in old}
        kinds: dict[str, list] = {}
        for path, keep, reason, fav in new:
            o = before.get(path)
            if o is None:
                continue
            if bool(o[1]) != bool(keep):
                kinds.setdefault("Conservar" if keep else "Descartar", []).append(path)
            elif (o[2] or "") != (reason or ""):
                kinds.setdefault("Cambiar el motivo de", []).append(path)
            if bool(o[3]) != bool(fav):
                kinds.setdefault("Marcar como favorita" if fav else "Quitar la favorita de", []).append(path)
        if len(kinds) != 1:
            return "Cambiar las marcas" if kinds else ""
        verb, paths = next(iter(kinds.items()))
        return f"{verb} «{os.path.basename(paths[0])}»" if len(paths) == 1 else f"{verb} {len(paths)} fotos"


def attach(main) -> list:
    """Enlaza las acciones con la ventana de Events e instala sus teclas (contexto de ventana, como los QShortcut
    de antes). Devuelve los QShortcut creados."""
    R.load_builtin()
    AB.bind("events", handlers(main), history=RecipeHistory(main))
    return AB.install_shortcuts(main, "events", context=Qt.WindowShortcut)
