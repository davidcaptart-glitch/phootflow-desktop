"""Registro común de acciones: qué sabe hacer cada entorno, con id estable, nombre y teclas.

`actions.registry` (sin Qt) describe; `actions.bind` (Qt) une cada id con la función de la vista viva e instala
sus teclas. Diseño en `docs/academy_arquitectura.md` §4.1.
"""
from actions.registry import (Action, SHELL, actions, conflicts, envs, get, load_builtin,  # noqa: F401
                              normalize_key, register, register_all)

__all__ = ["Action", "SHELL", "actions", "conflicts", "envs", "get", "load_builtin", "normalize_key", "register",
           "register_all"]
