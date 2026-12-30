"""CINEMATICS y ENGINEERING dentro de PhootFlow (D-476, D-515, D-542): dos espacios de trabajo de 3D Design, **apagados de fábrica**, con un solo interruptor.
Este es el único sitio que los enciende.

Encendido (QSettings `cinematics/encendido` o la variable `PHOOTFLOW_CINEMATICS`; se mira al arrancar; lo guardado, solo con el marco nuevo), se dan de alta en
el registro de espacios y salen donde los demás: «Espacios», la barra de 3D Design, Ctrl+K y los recientes. Apagado, el programa es el de siempre: ninguna lista
los nombra y nada de `cinematics/` ni de `engineering/` se carga.

El catálogo de licencias no los conoce: se abren como cualquier espacio en desarrollo (`workspaces.registry.reserved`). Los .pfcinema de cuando era un módulo se
abren igual (`cinematics.home` dice en cuál de los dos)."""
from __future__ import annotations

import os

KEY, ENV_VAR = "cinematics/encendido", "PHOOTFLOW_CINEMATICS"
CODE = "PF-3D"
IDS = ("cinematics", "engineering")
SPACES = tuple("ws:" + i for i in IDS)
WAS = "cinematics"                     # como se llamaba cuando era un módulo: en LIBRARY, las guías y los atajos guardados
LISTS = (("history.live", "ENVS"), ("history_ui", "TRACKED"))
TABLES = (("library.link", "DOC_EXT_ENV", {".pfcinema": SPACES[0]}), ("library.link", "SUBTYPE_ENV", {"model3d.film": SPACES[0]}),
          ("library.link", "ENV_NAME", {SPACES[0]: "Cinematics", SPACES[1]: "Engineering", WAS: "Cinematics"}))
_on = False


def wanted(settings) -> bool:
    import shell_frame as SF
    v = os.environ.get(ENV_VAR, "").strip()
    return SF._bool(v) if v else SF._bool(settings.value(KEY)) and SF.wanted(settings)


def on() -> bool:
    return _on


def live() -> tuple:
    return SPACES if _on else ()


def start(settings) -> None:
    """Al crear la ventana, antes de montar la barra."""
    turn(wanted(settings))


def turn(yes: bool) -> None:
    global _on
    import video_shell as VS
    from workspaces import registry as R
    _on = bool(yes)
    if _on:
        from cinematics.workspace import CINEMATICS
        from engineering.workspace import ENGINEERING
        R.load_builtin()
        R.register(CINEMATICS)
        R.register(ENGINEERING)
    else:
        for i in IDS:
            R.unregister(i)
    VS.put(_on, SPACES, TABLES, ("CinematicsAdapter",), LISTS)


def environments(base: dict) -> dict:
    """3D Design, con los dos espacios al final. Solo lo que se ve: la tabla de `derechos` no se toca."""
    return {**base, CODE: {**base[CODE], "espacios": (*base[CODE]["espacios"], *IDS)}} if _on else base
