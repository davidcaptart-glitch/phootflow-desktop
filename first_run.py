"""Bienvenida de la primera vez (sin Qt; aprobada por David: «Tres pasos», maqueta «Bienvenida la primera vez · A»).

1. Cómo quieres empezar: el estilo de la bienvenida (A tarjetas · B pestaña · C describe o suelta; `shell_welcome`).
2. Tu asistente: la mascota del modo Híbrido (`mascots`, Pula elegida) y el modo con el que empiezas (`ai_mode`).
3. Tus datos: el permiso de INSIGHTS (FI-13, `insights_consent`), cuatro permisos apagados y tres botones iguales.

Cada paso se puede saltar; saltar el 3 = todo apagado. Se enseña una vez (QSettings `first_run/done`). Si un día cambia
la finalidad de INSIGHTS, vuelve solo el paso 3."""
from __future__ import annotations

import insights_consent as IC

KEY = "first_run/done"
VERSION = "1"
STEPS = (("style", "Cómo empezar"), ("assistant", "Tu asistente"), ("insights", "Tus datos"))


def done(settings) -> bool:
    try:
        return str(settings.value(KEY, "") or "") >= VERSION
    except Exception:
        return False


def steps(settings, cfg_dir: str) -> list[str]:
    """Los pasos que tocan ahora (vacío = nada que enseñar)."""
    ask = IC.needs_asking(cfg_dir)
    if not done(settings):
        return ["style", "assistant"] + (["insights"] if ask else [])
    return ["insights"] if ask else []


def finish(settings, cfg_dir: str, answered: bool) -> None:
    """Fin de la bienvenida. Si no se contestó al permiso, queda todo apagado (y no se vuelve a preguntar)."""
    if not answered and IC.needs_asking(cfg_dir):
        IC.save(cfg_dir, IC.none(), "ventana")
    try:
        settings.setValue(KEY, VERSION)
    except Exception:
        pass
