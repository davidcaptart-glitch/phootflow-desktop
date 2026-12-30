"""Une las acciones del registro con la vista viva (Qt): funciones, teclas, menús, ayuda y Ctrl+K.

Cada entorno llama a `bind(env, handlers, prepare)` con un dict id → función. Las teclas se instalan con
`install_shortcuts` (las `via="shortcut"`) o con `menu_action` (las `via="menu"`); en los dos casos salen de
`keys_for`, el único sitio donde mañana entrará un perfil de teclado.
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut

from actions import params as P
from actions import registry as R

_HANDLERS: dict[str, object] = {}
_PREPARE: dict[str, object] = {}
_HISTORY: dict[str, object] = {}
_LISTENERS: list = []
_RUNNING: list = []     # acciones del registro en curso (las más internas al final)

ENV_NAMES = {"events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics",
             "vector": "Vector", "flow": "Flow", "fashion": "Fashion", "render": "Render", "forms": "Forms", "sculpt": "Sculpt", "video": "Video", "music": "Compose", "ws:print3d": "Impresión 3D", "ws:cinematics": "Cinematics", "ws:engineering": "Engineering", R.SHELL: "PhootFlow"}


def keys_for(action_id: str) -> tuple:
    """Teclas en uso de una acción: las del perfil de atajos en vigor (`actions.keymap`, Academy E1) o, si no la
    cambia, las de por defecto del registro."""
    a = R.get(action_id)
    if a is None or a.kind == "gesture":
        return ()
    from actions import keymap as KM
    own = KM.override(action_id)
    return tuple(own) if own is not None else a.keys


def bind(env: str, handlers: dict, prepare=None, history=None) -> None:
    """`handlers`: id → función sin argumentos. Un id que no esté registrado, o de otro entorno, es un error de
    programación: falla en el acto. `prepare`: se llama antes de una acción lanzada desde fuera de la vista
    (Ctrl+K, recetas), p. ej. para mostrar el editor. `history`: el historial de la vista para las recetas
    (Academy D2), un objeto con:
      token() -> estado del documento abierto (comparable con ==) o None si no hay ninguno;
      rollback(token) -> bool: volver a ese estado como un paso más del historial (Ctrl+Z lo rehace); False si el
                         documento ya no es el mismo;
      describe() -> str: el nombre del documento, para avisar de qué se va a cambiar."""
    for aid, fn in handlers.items():
        a = R.get(aid)
        if a is None:
            raise KeyError(f"acción sin registrar: {aid}")
        if a.env != env:
            raise KeyError(f"{aid} es de «{a.env}», no de «{env}»")
        if not callable(fn):
            raise TypeError(f"{aid}: la función no se puede llamar")
        _HANDLERS[aid] = fn
    if prepare is not None:
        _PREPARE[env] = prepare
    if history is not None:
        for m in ("token", "rollback", "describe"):
            if not callable(getattr(history, m, None)):
                raise TypeError(f"historial de «{env}» sin {m}()")
        _HISTORY[env] = history


def add_listener(fn) -> None:
    """`fn(action_id, phase)` antes («before») y después («after») de cada acción lanzada por aquí (teclas, Ctrl+K,
    recetas): el historial por acciones (`history.live`) apunta así su nombre. Un fallo del oyente nunca para la
    acción."""
    if fn not in _LISTENERS:
        _LISTENERS.append(fn)


def remove_listener(fn) -> None:
    if fn in _LISTENERS:
        _LISTENERS.remove(fn)


def _done(action_id: str, phase: str = "after") -> None:
    for fn in list(_LISTENERS):
        try:
            fn(action_id, phase)
        except Exception:  # noqa: BLE001 — el historial nunca rompe una acción
            pass


def running(env: str | None = None) -> str:
    """La acción del registro en curso (de `env`, si se da), o "". Un módulo que apunta sus cambios en el historial
    la deja apuntar a ella, con su nombre."""
    for aid in reversed(_RUNNING):
        a = R.get(aid)
        if env is None or (a is not None and a.env == env):
            return aid
    return ""


def _exec(action_id: str, fn) -> None:
    _done(action_id, "before")
    _RUNNING.append(action_id)
    try:
        fn()
    finally:
        _RUNNING.pop()
    _done(action_id)


def _call(action_id: str) -> None:
    fn = _HANDLERS.get(action_id)
    if fn is not None:
        _exec(action_id, fn)


def history(env: str):
    """El adaptador de historial del entorno o None (sin él, una receta no puede deshacer lo que haga allí)."""
    return _HISTORY.get(env)


def handler(action_id: str):
    return _HANDLERS.get(action_id)


def missing(env: str) -> list[str]:
    """Acciones del entorno (no gestos ni del anfitrión) que nadie ha enlazado."""
    return [a.id for a in R.actions(env) if a.kind != "gesture" and a.via != "host" and a.id not in _HANDLERS]


@dataclass(frozen=True)
class Result:
    """Lo que devuelve `call`. `code`: «done», «unbound» (nadie la ha enlazado) o «invalid_params» (con
    `problems`). `value`: lo que devolvió la función de la vista (None casi siempre)."""
    ok: bool
    code: str
    value: object = None
    problems: tuple = ()


def call(action_id: str, params: dict | None = None, external: bool = True) -> Result:
    """Ejecuta una acción enlazada con parámetros y devuelve el resultado. Los parámetros se comprueban con el
    esquema común (`actions.params`) antes de tocar nada; una acción que no declara parámetros no los acepta.
    Los que faltan toman su `default` y la función de la vista los recibe con nombre (`fn(**params)`); sin
    parámetros se llama como siempre, `fn()`. Un error de la función sube tal cual (como en `run`)."""
    fn = _HANDLERS.get(action_id)
    if fn is None:
        return Result(False, "unbound")
    a = R.get(action_id)
    schema = (a.params if a is not None else None) or {}
    bad = P.check(schema, params or {})
    if bad:
        return Result(False, "invalid_params", problems=tuple(bad))
    args = P.fill(schema, params)
    if external and a is not None and a.env in _PREPARE:
        _PREPARE[a.env]()
    out = []
    _exec(action_id, (lambda: out.append(fn(**args))) if args else (lambda: out.append(fn())))
    return Result(True, "done", out[0] if out else None)


def run(action_id: str, external: bool = True) -> bool:
    """Ejecuta una acción enlazada sin parámetros. `external`: viene de fuera de la vista (Ctrl+K, receta) y se
    llama antes a su `prepare`. Devuelve False si no hay función (o si la acción exige parámetros)."""
    return call(action_id, None, external).ok


def install_shortcuts(widget, env: str, context=Qt.WidgetWithChildrenShortcut) -> list:
    """Un QShortcut por tecla de cada acción `via="shortcut"` del entorno que tenga función."""
    out = []
    for a in R.actions(env):
        fn = _HANDLERS.get(a.id)
        if a.via != "shortcut" or fn is None:
            continue
        for k in keys_for(a.id):
            s = QShortcut(QKeySequence(k), widget, lambda aid=a.id: _call(aid))
            s.setContext(context)
            s.setAutoRepeat(a.repeat)
            out.append(s)
    return out


def menu_action(qaction, action_id: str, owner=None, context=Qt.WidgetWithChildrenShortcut):
    """Pone a una acción de menú las teclas del registro (todas: «Rehacer» = Ctrl+Y y Ctrl+Mayús+Z). `owner`:
    el widget al que se añade para que la tecla funcione con el menú cerrado."""
    keys = keys_for(action_id)
    if keys:
        qaction.setShortcuts([QKeySequence(k) for k in keys])
        qaction.setShortcutContext(context)
        if owner is not None:
            owner.addAction(qaction)
    return qaction


def display_keys(keys) -> str:
    """Las teclas como se leen en español: Mayús, Supr, Retroceso."""
    rep = (("Shift", "Mayús"), ("Delete", "Supr"), ("Backspace", "Retroceso"), ("Escape", "Esc"))
    out = []
    for k in keys:
        for a, b in rep:
            k = k.replace(a, b)
        out.append(k)
    return " · ".join(out)


def help_rows(envs) -> list[tuple[str, str]]:
    """(qué hace, teclas) de los entornos pedidos, en el orden del registro, para la ayuda de atajos."""
    rows = [(a.name, a.keys if a.kind == "gesture" else keys_for(a.id)) for e in envs for a in R.actions(e)]
    return [(name, display_keys(keys)) for name, keys in rows if keys]     # los gestos, con su texto


_SOURCES: dict[str, object] = {}       # lo que la persona ha creado y cambia (sus atajos): se lee cada vez que se abre Ctrl+K


def set_palette_source(name: str, fn) -> None:
    """`fn()` → entradas de `palette_entries`, las primeras de su lista."""
    _SOURCES[name] = fn


def palette_entries(go=None, envs=None, pending=()) -> list[tuple]:
    """Entradas para `ui.CommandPalette`: (icono, «Graphics › Agrupar   Ctrl+G», palabras clave, función).
    `go(env)` cambia de entorno antes de ejecutar. `pending` = entornos cuya vista aún no existe (se crea al entrar,
    y entonces se enlazan sus acciones): salen igual, y `go` los crea antes de ejecutar."""
    out = [e for fn in _SOURCES.values() for e in fn()] if envs is None else []
    for a in R.actions():
        bound = a.id in _HANDLERS or (go is not None and a.env in pending)
        if not a.palette or a.kind == "gesture" or not bound or (envs and a.env not in envs):
            continue
        label = f"{ENV_NAMES.get(a.env, a.env)} › {a.name}"
        if keys_for(a.id):
            label += f"    {display_keys(keys_for(a.id)[:1])}"

        def fn(a=a):
            if go is not None and a.env != R.SHELL:
                go(a.env)
            run(a.id)
        out.append((a.icon or a.env, label, f"{a.env} {a.keywords} {a.id}", fn))
    return out
