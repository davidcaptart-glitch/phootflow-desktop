"""Teclas del perfil de atajos en vigor (sin Qt). `actions.bind.keys_for` pregunta aquí antes de usar las de
por defecto del registro; los perfiles los gestiona `academy.shortcuts` (Academy E1).

`set_active({id: (teclas…)})` pone el perfil (un id con `()` = sin tecla); `None` vuelve a las de por defecto.
Si nadie lo ha puesto, la primera consulta lee el perfil activo de `%APPDATA%\\PhootFlow\\academy\\atajos`.
"""
from __future__ import annotations

import os

_ACTIVE: dict | None = None
_LOADED = False


def default_cfg() -> str:
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "PhootFlow")


def set_active(bindings: dict | None) -> None:
    global _ACTIVE, _LOADED
    _ACTIVE = {k: tuple(v) for k, v in (bindings or {}).items()}
    _LOADED = True


def active() -> dict:
    if not _LOADED:
        try:
            from academy import shortcuts as SC
            SC.activate(default_cfg())
        except Exception:  # noqa: BLE001  (un perfil dañado no deja a nadie sin teclas)
            set_active(None)
    return _ACTIVE or {}


def override(action_id: str) -> tuple | None:
    """Las teclas del perfil para esa acción, o None si el perfil no la cambia."""
    return active().get(action_id)
