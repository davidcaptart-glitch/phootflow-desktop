"""Enlace del historial por acciones con las vistas vivas (sin Qt propio).

Cada entorno ya da a `actions.bind` un `RecipeHistory` (`bind(env, …, history=)`: Graphics, Studio, Edits, Vector,
Fashion; Flow en cuanto lo tenga) cuyo `token()` es (identidad del documento…, estado JSON). Un `Tracker` por entorno
lee de ahí el estado y lo apunta en el `HistoryStore`; para volver a un estado lo devuelve con `rollback(token)`
(un paso más del historial del módulo, que el tracker no vuelve a apuntar).

Cuándo se apunta una acción:
- sola, tras cada acción del registro lanzada por teclas, Ctrl+K o recetas (`actions.bind.add_listener`), con el
  nombre de la acción; las de deshacer/rehacer del módulo mueven el cursor en lugar de apuntar (`seek`);
- `note(env, nombre, clave)` desde el commit de cada módulo (lo que se hace con el ratón): lo enganchan los
  adaptadores de H2;
- `sync(env)` = lo mismo sin nombre («Editar»), para llamarlo al autoguardar o con un temporizador.

Ctrl+Z / Ctrl+Y que ya no tienen nada en la pila en memoria del módulo (p. ej. tras reabrir) siguen con
`undo(env)` / `redo(env)` (CO-32, CO-35).
"""
from __future__ import annotations

import concurrent.futures
import contextlib
import json
import os

from history import store as HS

_TRACKERS: dict[str, "Tracker"] = {}
_STORE: list = []
UNDO_SUFFIX = (".undo",)
REDO_SUFFIX = (".redo",)


def _default_key(env: str, hist, tok) -> tuple[str, str, str]:
    """(clave persistente, ruta o '', nombre) del documento abierto."""
    view = getattr(hist, "view", None)
    if callable(getattr(hist, "file_key", None)):
        k = hist.file_key()
        if k:
            return k, "", ""
    if env == "vector" and view is not None:
        doc = getattr(view, "doc", None) or {}
        path = getattr(view, "path", "") or ""
        if path:
            return "", path, os.path.basename(path)
        return f"vector:{doc.get('id') or id(doc)}", "", doc.get("name", "")
    if env in ("studio", "edits") and tok and isinstance(tok[0], str):
        copy_n = tok[1] if env == "studio" and len(tok) > 2 else 0
        return f"{env}:{os.path.normcase(os.path.abspath(tok[0]))}#{copy_n or 0}", "", os.path.basename(tok[0])
    ident = "|".join(str(x) for x in tok[:-1])
    return f"{env}:{ident}", "", ""


class Tracker:
    """El historial de un entorno. `hist`: su RecipeHistory (por defecto, el de `actions.bind.history(env)`);
    `key_fn(env, hist, token)` → (clave, ruta, nombre) si la de por defecto no vale."""

    def __init__(self, store: HS.HistoryStore, env: str, hist=None, key_fn=None, raster: bool = False,
                 background: bool = False):
        self.store = store
        # en segundo plano: apuntar un documento grande (600 KB) cuesta 30–70 ms; un solo hilo conserva el orden
        self._pool = concurrent.futures.ThreadPoolExecutor(1, "historial") if background else None
        self._pending: list = []
        self.env = env
        self._hist = hist
        self.key_fn = key_fn or _default_key
        self.raster = raster
        self._applying = False
        self._recipe = ""
        self._opened: set = set()

    @property
    def hist(self):
        if self._hist is not None:
            return self._hist
        from actions import bind as AB
        return AB.history(self.env)

    def current(self):
        """(id del historial, token) del documento abierto, o (None, None)."""
        h = self.hist
        tok = h.token() if h is not None else None
        if not tok:
            return None, None
        key, path, name = self.key_fn(self.env, h, tok)
        raster = self.raster or (self.env == "vector" and '"type":"raster"' in str(tok[-1]).replace(" ", ""))
        fid = self.store.file_for(key=key, path=path, module=self.env, name=name, raster=raster)
        if fid not in self._opened:
            self._opened.add(fid)
            self.store.open(fid, tok[-1], module=self.env)
        return fid, tok

    def note(self, label: str = "", action_id: str = "", key: str = "", hint: str = ""):
        """Apunta lo que acaba de hacer el módulo. `hint` «undo»/«redo»: el módulo deshizo o rehízo con su pila."""
        if self._applying:
            return None
        fid, tok = self.current()
        if fid is None:
            return None
        recipe = self._recipe

        def work():
            if hint in ("undo", "redo") or not label:
                moved = self.store.seek(fid, tok[-1])
                if moved or hint:
                    return None
            return self.store.record(fid, tok[-1], label=label, module=self.env, action_id=action_id, key=key,
                                     recipe=recipe)
        if self._pool is None:
            return work()
        self._pending = [f for f in self._pending if not f.done()] + [self._pool.submit(work)]
        return None

    def flush(self) -> None:
        """Espera a que lo pendiente quede apuntado (antes de deshacer, rehacer o leer la línea de tiempo)."""
        for f in list(self._pending):
            try:
                f.result()
            except Exception:  # noqa: BLE001 — un fallo al apuntar no rompe la vista
                pass
        self._pending = []

    def sync(self):
        return self.note()

    def _apply(self, state) -> bool:
        h = self.hist
        tok = h.token() if h is not None else None
        if not tok or state is None:
            return False
        self._applying = True
        try:
            return bool(h.rollback(tuple(tok[:-1]) + (json.dumps(state, sort_keys=True, separators=(",", ":"),
                                                                  ensure_ascii=False, default=str),)))
        finally:
            self._applying = False

    def undo(self) -> bool:
        self.flush()
        fid, _ = self.current()
        return fid is not None and self._apply(self.store.undo(fid))

    def redo(self) -> bool:
        self.flush()
        fid, _ = self.current()
        return fid is not None and self._apply(self.store.redo(fid))

    def goto(self, aid: int) -> bool:
        """«Volver aquí» desde la línea de tiempo."""
        self.flush()
        fid, _ = self.current()
        if fid is None:
            return False
        _new, st = self.store.restore(fid, aid)
        return self._apply(st)

    def checkout(self, bid: str) -> bool:
        self.flush()
        fid, _ = self.current()
        return fid is not None and self._apply(self.store.checkout(fid, bid))

    def saved(self):
        """Ctrl+S del módulo: marca pequeña en la acción actual."""
        self.sync()
        self.flush()
        fid, _ = self.current()
        return self.store.mark_saved(fid) if fid else None

    @contextlib.contextmanager
    def recipe(self, recipe_id: str):
        """Lo que pasa dentro sale como un bloque de la receta (Academy)."""
        old, self._recipe = self._recipe, recipe_id
        try:
            yield
        finally:
            self._recipe = old


def _on_action(action_id: str, phase: str = "after") -> None:
    from actions import registry as R
    a = R.get(action_id)
    if a is None:
        return
    tr = _TRACKERS.get(a.env)
    if tr is None:
        return
    if phase == "before":       # el estado de partida, si es la primera vez que se ve este documento
        tr.current()
        return
    hint = "undo" if action_id.endswith(UNDO_SUFFIX) else "redo" if action_id.endswith(REDO_SUFFIX) else ""
    if hint:
        tr.note(hint=hint)
    else:
        tr.note(label=a.name, action_id=action_id)


def install(store: HS.HistoryStore, envs=("graphics", "studio", "edits", "vector", "fashion", "flow"),
            background: bool = True) -> dict:
    """Crea un Tracker por entorno y escucha las acciones del registro. Idempotente. Devuelve los trackers.
    `background`: apuntar en un hilo (la vista nunca espera; `Tracker.flush` antes de leer)."""
    from actions import bind as AB
    _STORE[:] = [store]
    for env in envs:
        if env not in _TRACKERS or _TRACKERS[env].store is not store:
            _TRACKERS[env] = Tracker(store, env, background=background)
    AB.add_listener(_on_action)
    return dict(_TRACKERS)


def uninstall() -> None:
    from actions import bind as AB
    AB.remove_listener(_on_action)
    _TRACKERS.clear()
    _STORE.clear()


def tracker(env: str) -> Tracker | None:
    return _TRACKERS.get(env)


def note(env: str, label: str = "", action_id: str = "", key: str = "", hint: str = ""):
    """Para los commits de cada módulo (adaptadores de H2): apunta la acción si el historial está instalado."""
    tr = _TRACKERS.get(env)
    return tr.note(label, action_id, key, hint) if tr else None


def undo(env: str) -> bool:
    tr = _TRACKERS.get(env)
    return bool(tr and tr.undo())


def redo(env: str) -> bool:
    tr = _TRACKERS.get(env)
    return bool(tr and tr.redo())
