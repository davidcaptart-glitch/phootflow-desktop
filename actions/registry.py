"""Registro común de acciones (sin Qt).

Una acción es algo que PhootFlow sabe hacer y que tiene nombre: «Agrupar», «Pluma», «Exportar», «Acercar».
Aquí solo se **describe** (id estable, entorno, nombre en español, teclas por defecto, qué toca y cómo se
deshace). Qué función la ejecuta lo pone la vista viva al enlazarla (`actions.bind`), así que registrar una
acción no carga Qt ni la vista.

Lo usan: los atajos de cada entorno (las teclas salen de aquí, no de listas sueltas), la ayuda de atajos, la
paleta Ctrl+K del Shell y, más adelante, los perfiles de teclado y las recetas de ACADEMY
(`docs/academy_arquitectura.md` §4.1). Un id publicado no se cambia: las recetas y los perfiles lo guardan.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import derechos as D

SHELL = "shell"                       # acciones de la ventana, en cualquier entorno (Ctrl+K, Ctrl+Tab…)
KINDS = ("command", "tool", "toggle", "panel", "navigate", "nudge", "gesture")
EFFECTS = ("none", "view", "document", "disk", "destructive")
UNDO = ("none", "history", "snapshot")
VIA = ("shortcut", "menu", "host")    # quién instala la tecla: QShortcut del registro, la acción del menú, o el
#                                       anfitrión (el Shell) que aún no pasa por `bind`
_ID = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")
_MODS = ("Ctrl", "Alt", "Shift", "Meta")


@dataclass(frozen=True)
class Action:
    id: str                    # «graphics.object.group»: estable, lo guardan perfiles y recetas
    env: str                   # «graphics», «vector»…, «ws:tattoo» o «shell»
    name: str                  # «Agrupar»: lo que se ve en la ayuda y en Ctrl+K
    kind: str = "command"      # command, tool, toggle, panel, navigate, nudge (mover con flechas), gesture (ratón)
    keys: tuple = ()           # teclas por defecto («Ctrl+G»,); en gestos, texto («Alt+arrastrar»)
    keywords: str = ""         # para buscar (Ctrl+K, ayuda, recetas)
    effect: str = "view"       # none, view, document, disk (escribe archivos), destructive (no se deshace)
    undo: str = "none"         # history: pasa por el historial del entorno; snapshot; none
    via: str = "shortcut"
    repeat: bool = False       # la tecla se repite si se deja pulsada (flechas)
    palette: bool = True       # sale en Ctrl+K
    grant: str | None = None   # derecho de función además del del entorno («ai.vectorization»…)
    icon: str = ""             # nombre de icons.icon; vacío = el del entorno
    params: dict = field(default_factory=dict, compare=False, hash=False)   # esquema declarativo (recetas)

    @property
    def bindable(self) -> bool:
        """Tiene teclas que se instalan (los gestos y las de solo ayuda no)."""
        return self.kind != "gesture" and bool(self.keys)


_REGISTRY: dict[str, Action] = {}
_loaded = False


def _env_ok(env: str) -> bool:
    return env == SHELL or env in D.ENVIRONMENTS or (env.startswith("ws:") and len(env) > 3)


def normalize_key(k: str) -> str:
    """«shift+ctrl+g» → «Ctrl+Shift+G»: para comparar teclas sin Qt (conflictos)."""
    parts = [p.strip() for p in k.split("+")]
    if k.endswith("++"):            # «Ctrl++»
        parts = [p for p in parts if p] + ["+"]
    parts = [p for p in parts if p]
    mods = sorted({p.capitalize() for p in parts[:-1] if p.capitalize() in _MODS}, key=_MODS.index)
    last = parts[-1] if parts else ""
    last = last.upper() if len(last) == 1 else last[:1].upper() + last[1:]
    return "+".join(mods + [last])


def register(a: Action) -> Action:
    if not _ID.match(a.id):
        raise ValueError(f"id de acción no válido: {a.id!r} (minúsculas con puntos: «graphics.object.group»)")
    if not a.id.startswith(a.env.replace("ws:", "") + ".") and a.env != SHELL:
        raise ValueError(f"{a.id}: el id debe empezar por su entorno «{a.env}»")
    if not _env_ok(a.env):
        raise ValueError(f"{a.id}: entorno desconocido {a.env!r}")
    for name, val, allowed in (("kind", a.kind, KINDS), ("effect", a.effect, EFFECTS), ("undo", a.undo, UNDO),
                               ("via", a.via, VIA)):
        if val not in allowed:
            raise ValueError(f"{a.id}: {name}={val!r} no es uno de {allowed}")
    if not a.name.strip():
        raise ValueError(f"{a.id}: sin nombre")
    if a.grant is not None and a.grant not in {g for g, _, _ in D.GRANTS}:
        raise ValueError(f"{a.id}: el derecho {a.grant!r} no está en el catálogo (derechos.GRANTS)")
    if not isinstance(a.keys, tuple):
        raise ValueError(f"{a.id}: keys debe ser una tupla")
    old = _REGISTRY.get(a.id)
    if old is not None and old != a:
        raise ValueError(f"acción repetida con otra definición: {a.id}")
    _REGISTRY[a.id] = a
    return a


def register_all(actions) -> None:
    for a in actions:
        register(a)


def load_builtin() -> None:
    """Las acciones de los entornos que ya están en el registro. Importes explícitos (no por nombre) para que
    PyInstaller los encuentre."""
    global _loaded
    if _loaded:
        return
    from actions import ai, edits, events, fashion, flow, graphics, library, references, settings, shell, shell_links, studio, vector  # noqa: F401,E501
    _loaded = True


def get(action_id: str) -> Action | None:
    load_builtin()
    return _REGISTRY.get(action_id)


def actions(env: str | None = None) -> list[Action]:
    """Todas, o las de un entorno, en el orden en que se registraron (el de la ayuda)."""
    load_builtin()
    return [a for a in _REGISTRY.values() if env is None or a.env == env]


def envs() -> list[str]:
    load_builtin()
    return list(dict.fromkeys(a.env for a in _REGISTRY.values()))


def conflicts(keymap: dict[str, tuple] | None = None) -> list[tuple[str, str, list[str]]]:
    """Teclas que harían dos cosas a la vez: (tecla, entorno, ids). Dentro de un entorno, y entre un entorno y
    las del Shell (que valen en todos). `keymap` (id → teclas) sustituye las teclas por defecto: así se
    comprobará un perfil de teclado."""
    load_builtin()
    by: dict[tuple[str, str], list[str]] = {}
    for a in _REGISTRY.values():
        if not a.bindable:
            continue
        keys = keymap.get(a.id, a.keys) if keymap else a.keys
        for k in keys:
            by.setdefault((a.env, normalize_key(k)), []).append(a.id)
    out = []
    for (env, k), ids in by.items():
        clash = list(dict.fromkeys(ids))
        if env != SHELL:
            clash += [i for i in by.get((SHELL, k), []) if i not in clash]
        if len(clash) > 1:
            out.append((k, env, clash))
    return out
