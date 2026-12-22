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
import threading
import time

from history import store as HS

_TRACKERS: dict[str, "Tracker"] = {}
_STORE: list = []
UNDO_SUFFIX = (".undo",)
REDO_SUFFIX = (".redo",)
THUMB_EVERY = 0.5      # s entre dos miniaturas tomadas al apuntar (la de la acción actual se completa al leer)


def _state(h, tok):
    """El estado del token como lo guarda el historial: `hist.hist_state(token)` si el adaptador lo da (Graphics:
    su paso no es JSON), si no el JSON del token."""
    f = getattr(h, "hist_state", None)
    return f(tok) if callable(f) else tok[-1]


def _main_thread() -> bool:
    return threading.current_thread() is threading.main_thread()


def _later(fn) -> None:
    """`fn` cuando la ventana termine lo que está haciendo (la vista ya pinta el cambio); sin Qt, ahora."""
    import sys
    qc = sys.modules.get("PySide6.QtCore")
    if qc is not None and qc.QCoreApplication.instance() is not None and _main_thread():
        qc.QTimer.singleShot(0, fn)
    else:
        fn()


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
        if callable(getattr(hist, "branch_tag", None)):
            copy_n = 0          # las copias virtuales son ramas del historial de la foto (`branch_tag`)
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
        self._thumb_t = 0.0
        self._tags: dict = {}       # rama de etiqueta en la que trabaja cada documento (`_branch_for`)
        self._docs: set = set()     # documentos ya vistos al empezar un paso (Vector) o al guardar (Events)

    @property
    def hist(self):
        if self._hist is not None:
            return self._hist
        from actions import bind as AB
        return AB.history(self.env)

    def current(self, before: bool = False):
        """(id del historial, token) del documento abierto, o (None, None). La primera vez que se ve un documento se
        abre en el historial con su estado; con `before` (un cambio del módulo que aún no se había visto), con el de
        antes del cambio si el adaptador lo da (`hist.hist_before()`), para que ese cambio sea su primera acción."""
        h = self.hist
        tok = h.token() if h is not None else None
        if not tok:
            return None, None
        key, path, name = self.key_fn(self.env, h, tok)
        raster = self.raster or (self.env == "vector" and '"type":"raster"' in str(tok[-1]).replace(" ", ""))
        fid = self.store.file_for(key=key, path=path, module=self.env, name=name, raster=raster)
        tag = self._branch_for(fid, h)
        if (fid, tag) not in self._opened:
            self._opened.add((fid, tag))
            state = None
            f = getattr(h, "hist_before", None)
            if before and callable(f):
                try:
                    state = f()
                except Exception:  # noqa: BLE001
                    state = None
            self.store.open(fid, _state(h, tok) if state is None else state, module=self.env)
        return fid, tok

    def _branch_for(self, fid: str, h) -> str:
        """Con `hist.branch_tag()` → (etiqueta, nombre) o None (Studio: la copia virtual abierta), el documento
        trabaja en la rama de esa etiqueta (la principal si None). Solo se cambia de rama cuando cambia la
        etiqueta: elegir otra rama en la tira no se deshace solo. Devuelve la etiqueta ('' = principal)."""
        f = getattr(h, "branch_tag", None)
        if not callable(f):
            return ""
        try:
            bt = f()
        except Exception:  # noqa: BLE001
            return ""
        tag = bt[0] if bt else ""
        if self._tags.get(fid) == tag:
            return tag
        if fid not in self._tags and not tag and not self.store.is_tagged(self.store.file(fid)["active"]):
            self._tags[fid] = tag      # la foto, en la rama que se dejó elegida (no en la de una copia)
            return tag
        self._wait()                   # lo pendiente se apunta en la rama donde se hizo
        bid = self.store.tagged_branch(fid, bt[0], bt[1] if len(bt) > 1 else "") if bt else \
            self.store.main_branch(fid)["id"]
        if self.store.file(fid)["active"] != bid:
            self.store.checkout(fid, bid)
        self._tags[fid] = tag
        return tag

    def _wait(self) -> None:
        for f in list(self._pending):
            try:
                f.result()
            except Exception:  # noqa: BLE001
                pass
        self._pending = []

    def note(self, label: str = "", action_id: str = "", key: str = "", hint: str = "", merge: bool = False,
             state=None):
        """Apunta lo que acaba de hacer el módulo. `hint` «undo»/«redo»: el módulo deshizo o rehízo con su pila.
        `merge` + `key`: funde con la acción anterior de la misma clave (arrastrar, teclear: `store.record`).
        `state`: el estado que queda, si el documento aún no lo muestra (el deshacer de `flow_history` avisa antes
        de que la vista lo ponga)."""
        if self._applying:
            return None
        fid, tok = self.current(before=not hint)
        if fid is None:
            return None
        recipe = self._recipe
        if state is None:
            state = _state(self.hist, tok)

        def work():
            if hint in ("undo", "redo") or not label:
                moved = self.store.seek(fid, state)
                if moved or hint:
                    return None
            return self.store.record(fid, state, label=self._detail(fid, state, label, action_id), module=self.env,
                                     action_id=action_id, key=key, recipe=recipe, merge=merge)
        out = self._run(work)
        if not hint and time.monotonic() - self._thumb_t >= THUMB_EVERY:
            self._thumb_t = time.monotonic()
            h = HS.sha(HS.canon(state))
            _later(lambda: self._thumb_for(fid, h))
        return out

    def _detail(self, fid: str, state, label: str, action_id: str) -> str:
        """Una acción del registro con el nombre de lo que cambió, si el módulo sabe decirlo (Events:
        «Descartar «b.jpg»» en vez de «Descartar la foto», `change_label`); si no, su nombre."""
        fn = getattr(self.hist, "change_label", None)
        if not action_id or fn is None:
            return label
        try:
            cur = self.store.active(fid)["cursor"]
            return fn(self.store.state(cur) if cur is not None else None, state) or label
        except Exception:  # noqa: BLE001
            return label

    def _run(self, work):
        if self._pool is None:
            return work()
        self._pending = [f for f in self._pending if not f.done()] + [self._pool.submit(work)]
        return None

    def _thumb_for(self, fid: str, h: str) -> None:
        """Miniatura de la acción actual si sigue siendo la del estado `h` (cuando la vista ya lo muestra)."""
        png = self._thumb()
        if not png:
            return

        def work():
            try:
                cur = self.store.active(fid)["cursor"]
                if cur is not None and self.store.action(cur)["state_sha"] == h:
                    self.store.set_thumb(cur, png)
            except Exception:  # noqa: BLE001
                pass
        self._run(work)

    def _thumb(self) -> bytes | None:
        """Miniatura PNG del documento ahora (`hist.thumbnail()`, en el hilo de la ventana), o None."""
        f = getattr(self.hist, "thumbnail", None)
        if not callable(f) or not _main_thread():
            return None
        try:
            png = f()
        except Exception:  # noqa: BLE001 — sin miniatura, la acción se apunta igual
            return None
        self._thumb_t = time.monotonic()
        return png or None

    def fill_thumb(self) -> None:
        """La acción actual sin miniatura (tomada con prisa o tras volver a ella) la recibe ahora, si el documento
        está en ese estado. Para «Comparar con ahora»."""
        if not _main_thread() or not callable(getattr(self.hist, "thumbnail", None)):
            return
        try:
            fid, tok = self.current()
            if fid is None:
                return
            cur = self.store.active(fid)["cursor"]
            if cur is None:
                return
            a = self.store.action(cur)
            if a["thumb"] or a["state_sha"] != HS.sha(HS.canon(_state(self.hist, tok))):
                return
            png = self._thumb()
            if png:
                self.store.set_thumb(cur, png)
        except Exception:  # noqa: BLE001
            pass

    def flush(self) -> None:
        """Espera a que lo pendiente quede apuntado (antes de deshacer, rehacer o leer la línea de tiempo) y, en el
        hilo de la ventana, completa la miniatura de la acción actual."""
        self._wait()
        self.fill_thumb()

    def sync(self):
        return self.note()

    def _apply(self, state) -> bool:
        """Pone el documento en `state`. Con `hist.hist_restore(state)` (todos los módulos con historial) el
        módulo vacía su pila en memoria: tras saltar por el historial, Ctrl+Z sigue por el historial. Si no, con
        `rollback` (un paso más de su pila)."""
        h = self.hist
        tok = h.token() if h is not None else None
        if not tok or state is None:
            return False
        self._applying = True
        try:
            f = getattr(h, "hist_restore", None)
            if callable(f):
                return bool(f(state))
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


def _env_of(fh) -> str:
    """El entorno cuya vista usa este `flow_history.History` (Flow, Fashion o Render), o ""."""
    from actions import bind as AB
    for env in _TRACKERS:
        h = AB.history(env)
        if h is not None and getattr(getattr(h, "view", None), "hist", None) is fh:
            return env
    return ""


def _on_flow_history(fh, what: str, label: str, key: str, merged: bool) -> None:
    """Flow, Fashion y Render: cada paso de su `flow_history.History` (ratón, teclas de la ventana, menús)."""
    env = _env_of(fh)
    if not env:
        return
    tr = _TRACKERS[env]
    if what == "commit":
        note(env, label=label, key=key, merge=merged or bool(key))
    elif what in ("undo", "redo"):
        from actions import bind as AB
        if AB.running(env):     # la acción del registro lo apunta al terminar
            return
        h = tr.hist
        try:
            doc = json.loads(fh.cur)
            f = getattr(h, "state_of_doc", None)
            state = f(doc) if callable(f) else doc
        except (TypeError, ValueError):
            state = None
        if state is not None:
            tr.note(hint=what, state=state)
    elif what == "undo_empty":
        tr.undo()
    elif what == "redo_empty":
        tr.redo()


def _on_vector_history(vh, what: str, label: str, key: str, merged: bool) -> None:
    """Vector: cada paso de su `vector_history.History` (ratón, teclas y menús de la ventana)."""
    from actions import bind as AB
    tr = _TRACKERS.get("vector")
    h = AB.history("vector")
    view = getattr(h, "view", None)
    if tr is None or view is None or getattr(view, "history", None) is not vh:
        return
    if what == "begin":         # antes del primer cambio de un documento que el historial aún no ha visto
        doc = getattr(view, "doc", None)
        if doc is not None and id(doc) not in tr._docs:
            tr._docs.add(id(doc))
            tr.current()
    elif what == "commit":
        note("vector", label=label, key=key, merge=merged or bool(key))
    elif what in ("undo", "redo"):
        note("vector", hint=what)
    elif what == "undo_empty":
        tr.undo()
    elif what == "redo_empty":
        tr.redo()


def _on_review(photos, work_dir: str, phase: str) -> None:
    """Events: cada vez que se guarda la revisión (`engine.save_review`), las marcas de las fotos. «before»: la
    primera vez que se ve la sesión, se abre con las marcas que aún están en el disco."""
    from actions import bind as AB
    tr = _TRACKERS.get("events")
    h = AB.history("events")
    if tr is None or h is None or tr._applying or not callable(getattr(h, "marks_on_disk", None)):
        return
    tok = h.token()
    if not tok:
        return
    if phase == "before":
        if tok[0] not in tr._docs:
            tr._docs.add(tok[0])
            h._before = h.marks_on_disk(work_dir)
            try:
                tr.current(before=True)
            finally:
                h._before = None
        return
    new = [list(x) for x in tok[-1]]
    old = None
    if not AB.running("events"):            # una acción del registro se apunta con su nombre al terminar
        tr.flush()
        fid, _ = tr.current()
        try:
            cur = tr.store.active(fid)["cursor"]
            old = tr.store.state(cur) if cur is not None else None
        except Exception:  # noqa: BLE001
            old = None
    note("events", label=h.change_label(old, new))


def install(store: HS.HistoryStore, envs=("graphics", "studio", "edits", "vector", "fashion", "flow", "events", "render"),
            background: bool = True) -> dict:
    """Crea un Tracker por entorno y escucha las acciones del registro. Idempotente. Devuelve los trackers.
    `background`: apuntar en un hilo (la vista nunca espera; `Tracker.flush` antes de leer)."""
    from actions import bind as AB
    _STORE[:] = [store]
    for env in envs:
        if env not in _TRACKERS or _TRACKERS[env].store is not store:
            _TRACKERS[env] = Tracker(store, env, background=background)
    AB.add_listener(_on_action)
    import flow_history as FH
    FH.add_listener(_on_flow_history)
    import vector_history as VH
    VH.add_listener(_on_vector_history)
    import engine as E
    E.on_review_saved(_on_review)
    return dict(_TRACKERS)


def uninstall() -> None:
    from actions import bind as AB
    import flow_history as FH
    AB.remove_listener(_on_action)
    FH.remove_listener(_on_flow_history)
    import vector_history as VH
    VH.remove_listener(_on_vector_history)
    import engine as E
    E.on_review_saved(_on_review, add=False)
    _TRACKERS.clear()
    _STORE.clear()


def tracker(env: str) -> Tracker | None:
    return _TRACKERS.get(env)


def note(env: str, label: str = "", action_id: str = "", key: str = "", hint: str = "", merge: bool = False):
    """Para los commits de cada módulo (adaptadores de H2: lo hecho con el ratón, teclas y menús de la ventana):
    apunta la acción si el historial está instalado. Dentro de una acción del registro no hace nada: la apunta
    ella, con su nombre, al terminar."""
    tr = _TRACKERS.get(env)
    if tr is None:
        return None
    from actions import bind as AB
    if AB.running(env):
        return None
    return tr.note(label, action_id, key, hint, merge)


# ------------------------------------------------------------------ hitos que crea un módulo (instantáneas de Studio)
def _tagged(store, fid: str, tag: str) -> list[tuple[dict, list[str]]]:
    out = []
    for m in store.milestones(fid):
        if str(m.get("note") or "").startswith(tag + ":"):
            try:
                names = json.loads(m["note"][len(tag) + 1:])
            except ValueError:
                names = []
            out.append((m, [str(n) for n in names] if isinstance(names, list) else []))
    return out


def _put(store, fid: str, aid: int, tag: str, names: list[str]) -> None:
    if names:
        store.add_milestone(fid, " · ".join(names), aid, note=f"{tag}:{json.dumps(names, ensure_ascii=False)}")
    else:
        store.remove_milestone(aid)


def mark(env: str, name: str, tag: str) -> int | None:
    """Un hito con `name` en la acción actual del documento abierto (D-101: una instantánea de Studio es un hito).
    `tag` identifica de dónde viene, para quitarlo o renombrarlo después. Si ese nombre ya era un hito de `tag`
    en otra acción, se mueve aquí (la instantánea se actualizó). Varios en la misma acción se juntan («A · B»)."""
    tr = _TRACKERS.get(env)
    if tr is None:
        return None
    tr.note(f"Instantánea «{name}»")             # lo último, apuntado (si ya estaba, no se repite)
    tr.flush()
    fid, _ = tr.current()
    if fid is None:
        return None
    unmark(env, name, tag)
    aid = tr.store.active(fid)["cursor"]
    if aid is None:
        return None
    names = next((n for m, n in _tagged(tr.store, fid, tag) if m["action"] == aid), [])
    _put(tr.store, fid, aid, tag, names + [name])
    return aid


def unmark(env: str, name: str, tag: str) -> bool:
    """Quita el hito `name` que puso `tag` (se borró la instantánea)."""
    tr = _TRACKERS.get(env)
    fid = tr.current()[0] if tr is not None else None
    if fid is None:
        return False
    hit = False
    for m, names in _tagged(tr.store, fid, tag):
        if name in names:
            _put(tr.store, fid, m["action"], tag, [n for n in names if n != name])
            hit = True
    return hit


def rename_mark(env: str, old: str, new: str, tag: str) -> bool:
    tr = _TRACKERS.get(env)
    fid = tr.current()[0] if tr is not None else None
    if fid is None:
        return False
    hit = False
    for m, names in _tagged(tr.store, fid, tag):
        if old in names:
            _put(tr.store, fid, m["action"], tag, [new if n == old else n for n in names])
            hit = True
    return hit


def fill_thumb(env: str) -> None:
    """Lo llama el módulo cuando la vista ya muestra lo último (Studio y Edits componen en un hilo): la acción
    actual sin miniatura la recibe ahora."""
    tr = _TRACKERS.get(env)
    if tr is not None and not tr._applying:
        tr.fill_thumb()


def module_undo(env: str, did: bool) -> bool:
    """Lo llama el Ctrl+Z de cada módulo: `did` = su pila deshizo algo. Si no tenía nada (recién abierto, o tras
    saltar por el historial), sigue deshaciendo con el historial (CO-32). Devuelve si algo se deshizo."""
    if did:
        note(env, hint="undo")
        return True
    return undo(env)


def module_redo(env: str, did: bool) -> bool:
    """Igual para Ctrl+Y: lo deshecho sigue disponible tras reabrir (CO-35)."""
    if did:
        note(env, hint="redo")
        return True
    return redo(env)


def undo(env: str) -> bool:
    tr = _TRACKERS.get(env)
    return bool(tr and tr.undo())


def redo(env: str) -> bool:
    tr = _TRACKERS.get(env)
    return bool(tr and tr.redo())
