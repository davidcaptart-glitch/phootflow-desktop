"""Registro común de acciones (sin Qt).

Una acción es algo que PhootFlow sabe hacer y que tiene nombre: «Agrupar», «Pluma», «Exportar», «Acercar».
Aquí solo se **describe** (id estable, entorno, nombre en español, teclas por defecto, qué toca y cómo se
deshace). Qué función la ejecuta lo pone la vista viva al enlazarla (`actions.bind`), así que registrar una
acción no carga Qt ni la vista.

Lo usan: los atajos de cada entorno (las teclas salen de aquí, no de listas sueltas), la ayuda de atajos, la
paleta Ctrl+K del Shell y, más adelante, los perfiles de teclado y las recetas de ACADEMY
(`docs/academy_arquitectura.md` §4.1). Un id publicado no se cambia: las recetas y los perfiles lo guardan.

Para la IA (`docs/ai_system/19_AI_TOOL_ACTION_ENGINE.md` §3), campos opcionales: `ai` (lista de permitidas, por
defecto no), `ai_doc`, `result`, `cost`, `external`, `approval` (solo endurece) y `limits`; `params` sigue el esquema
común de `actions.params`, el mismo de las recetas. `risk_approval`/`approval_level` = el nivel por el riesgo.
`rules` = reglas fijas que la acción declara: las de CONFIRM (`CONFIRM_RULES`, las mismas que `approval.FIXED_RULES`:
compartir, enviar, fabricar, borrar, coste, sale del equipo) siempre se preguntan con un clic; las de «nunca»
(`NEVER_RULES`: licencia, pagos, claves, privacidad, originales, código, permisos) nunca son herramienta de la IA.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import derechos as D

SHELL = "shell"                       # acciones de la ventana, en cualquier entorno (Ctrl+K, Ctrl+Tab…)
KINDS = ("command", "tool", "toggle", "panel", "navigate", "nudge", "gesture")
EFFECTS = ("none", "view", "document", "disk", "destructive")
UNDO = ("none", "history", "snapshot")
COSTS = ("local", "provider")         # provider = llama a un modelo externo (el coste lo da el Model Registry)
APPROVALS = ("", "confirm")           # "" = el que sale del riesgo; "confirm" = endurecerlo (nunca relajar)
CONFIRM_RULES = ("share", "send", "manufacture", "delete", "cost", "external")   # = approval.FIXED_RULES
NEVER_RULES = ("license", "payment", "secrets", "privacy", "originals", "code", "permissions")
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
    params: dict = field(default_factory=dict, compare=False, hash=False)   # esquema de actions.params
    # Para la IA (19_AI_TOOL_ACTION_ENGINE.md §3; todos opcionales: sin ellos la acción es la de siempre)
    ai: bool = False           # herramienta para la IA: lista de permitidas (D-164); por defecto no
    ai_doc: str = ""           # una o dos frases para el modelo; sin ella, name + keywords
    result: dict = field(default_factory=dict, compare=False, hash=False)   # qué devuelve ({clave: descripción})
    cost: str = "local"        # local / provider
    external: bool = False     # sale del equipo: compartir, enviar, publicar, llamar a un proveedor con archivos
    approval: str = ""         # "" o "confirm" (endurece el nivel que sale del riesgo; nunca lo baja)
    limits: dict = field(default_factory=dict, compare=False, hash=False)   # {max_files, max_mb…}: enteros > 0
    rules: tuple = ()          # reglas fijas (CONFIRM_RULES siempre con clic; NEVER_RULES nunca para la IA)

    @property
    def bindable(self) -> bool:
        """Tiene teclas que se instalan (los gestos y las de solo ayuda no)."""
        return self.kind != "gesture" and bool(self.keys)

    @property
    def risk_approval(self) -> str:
        """El nivel que sale del riesgo (tabla §5 del Tool Engine): «execute» o «confirm». Lo que se ve sin
        cambiar nada no pregunta; un cambio del documento que se deshace con el historial, tampoco; todo lo demás
        que cambia algo (disco, sin deshacer, destructivo, sale del equipo o llama a un proveedor), sí. El Approval
        Engine lo combina luego con la política, el modo y lo aprobado en la tarea."""
        if self.external or self.cost == "provider" or self.effect in ("disk", "destructive") or self.fixed_rules:
            return "confirm"
        if self.effect == "document" and self.undo != "history":
            return "confirm"
        return "execute"

    @property
    def fixed_rules(self) -> tuple:
        """Las reglas de CONFIRM que tocan: las declaradas y las que se deducen (sale del equipo, coste del
        proveedor, no se deshace = borrar)."""
        r = {x for x in self.rules if x in CONFIRM_RULES}
        if self.external:
            r.add("external")
        if self.cost == "provider":
            r.add("cost")
        if self.effect == "destructive":
            r.add("delete")
        return tuple(x for x in CONFIRM_RULES if x in r)

    @property
    def never(self) -> bool:
        """Nunca puede ser herramienta de la IA (licencias, pagos, claves, privacidad, originales, código…)."""
        return any(x in NEVER_RULES for x in self.rules)

    @property
    def approval_level(self) -> str:
        """El de la acción: el del riesgo, endurecido con `approval`."""
        return "confirm" if self.approval == "confirm" else self.risk_approval


_REGISTRY: dict[str, Action] = {}
_loaded = False


def _env_ok(env: str) -> bool:
    import video_shell
    if video_shell.has(env):
        return True
    return env == SHELL or env in D.APP_ENVIRONMENTS or (env.startswith("ws:") and len(env) > 3)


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


def undeclared_rules(a: Action) -> list[str]:
    """Lo que una herramienta de la IA (`ai=True`) tiene que declarar y no declara: hacia lo seguro, nada se deduce
    en silencio. Destructiva → «delete»; sale del equipo → «external»; proveedor de pago → «cost»; escribe en el
    disco → alguna regla o `approval="confirm"` (crear un archivo nuevo no es ninguna regla fija, pero se dice)."""
    out = []
    if a.effect == "destructive" and "delete" not in a.rules:
        out.append("delete")
    if a.external and "external" not in a.rules:
        out.append("external")
    if a.cost == "provider" and "cost" not in a.rules:
        out.append("cost")
    if a.effect == "disk" and not a.rules and a.approval != "confirm":
        out.append("disco: alguna regla o approval=\"confirm\"")
    return out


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
    from actions import params as P
    bad = P.spec_problems(a.params)
    if bad:
        raise ValueError(f"{a.id}: params: " + "; ".join(bad))
    if a.cost not in COSTS:
        raise ValueError(f"{a.id}: cost={a.cost!r} no es uno de {COSTS}")
    if a.approval not in APPROVALS:
        raise ValueError(f"{a.id}: approval={a.approval!r} no es uno de {APPROVALS} (solo se endurece)")
    if not isinstance(a.ai, bool) or not isinstance(a.external, bool):
        raise ValueError(f"{a.id}: ai y external son sí o no")
    if not isinstance(a.ai_doc, str) or len(a.ai_doc) > 400:
        raise ValueError(f"{a.id}: ai_doc es texto de como mucho 400 caracteres")
    if not isinstance(a.result, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in a.result.items()):
        raise ValueError(f"{a.id}: result es {{clave: descripción}}")
    if not isinstance(a.limits, dict) or not all(isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool)
                                                  and v > 0 for k, v in a.limits.items()):
        raise ValueError(f"{a.id}: limits es {{nombre: entero > 0}}")
    if not isinstance(a.rules, tuple) or any(x not in CONFIRM_RULES + NEVER_RULES for x in a.rules):
        raise ValueError(f"{a.id}: rules es una tupla de {CONFIRM_RULES + NEVER_RULES}")
    if a.ai and a.never:
        raise ValueError(f"{a.id}: una acción de «nunca» ({', '.join(a.rules)}) no puede ser herramienta de la IA")
    if a.ai:
        missing = undeclared_rules(a)
        if missing:
            raise ValueError(f"{a.id}: herramienta de la IA sin declarar sus reglas: {', '.join(missing)}")
    if a.ai and a.kind == "gesture":
        raise ValueError(f"{a.id}: un gesto del ratón no puede ser herramienta de la IA")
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
    from actions import ai, edits, events, fashion, flow, forms, graphics, library, print3d, references, render, sculpt, settings, shell, shell_links, shortcuts, studio, vector, works  # noqa: F401,E501
    _loaded = True
    optional()


def optional() -> None:
    """Las de VIDEO, MOTION, MUSIC, PODCAST, CINEMATICS y ENGINEERING, solo si están encendidos (`video_shell`): apagado no salen ni en Ctrl+K, ni en Atajos, ni en Academy."""
    if not _loaded:
        return
    import video_shell
    from actions import cinematics, motion, music, podcast, video
    for a in (*video.ACTIONS, *motion.ACTIONS, *music.ACTIONS, *podcast.ACTIONS, *cinematics.ACTIONS, *cinematics.ENGINEERING):
        if video_shell.has(a.env) and (a.id != "cinematics.file.to_video" or video_shell.has("video")):
            register(a)
        else:
            _REGISTRY.pop(a.id, None)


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
