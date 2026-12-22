"""Modo de trabajo con la IA (sin Qt; aprobado por David: selector en la barra de menús, `docs/ai_system/`
19_AI_CONVERSATION_INTERFACE y 19_AI_API_CONTRACTS §7.1).

- manual: trabajas tú; la IA no interviene y no hay asistente.
- hybrid: trabajas tú con tu asistente a mano (la mascota y su nube solo existen aquí). Por defecto (D-172).
- autonomous: dices qué quieres y la IA lo hace; manda el AI Control Center (la mascota, solo un indicador pequeño).

Se guarda por equipo en QSettings `ai/mode`. De momento solo cambia lo que se ve: el motor de tareas aún no existe."""
from __future__ import annotations

KEY = "ai/mode"
MANUAL, HYBRID, AUTONOMOUS = "manual", "hybrid", "autonomous"
DEFAULT = HYBRID

# (clave, nombre en la interfaz, qué hace)
MODES = ((MANUAL, "Manual", "Trabajas tú. La IA no interviene."),
         (HYBRID, "Híbrido", "Trabajas tú, con tu asistente a mano: pregunta, sugiere y hace lo que le pidas."),
         (AUTONOMOUS, "IA", "Dices qué quieres y la IA lo hace; tú supervisas y apruebas."))
NAMES = {k: n for k, n, _ in MODES}
KEYS = tuple(k for k, _n, _d in MODES)


def clean(mode) -> str:
    """Un modo válido: lo desconocido o vacío vuelve al de por defecto."""
    m = str(mode or "").strip().lower()
    return m if m in KEYS else DEFAULT


def get(settings) -> str:
    """El modo guardado en `settings` (QSettings o cualquier objeto con value/setValue)."""
    try:
        return clean(settings.value(KEY, DEFAULT))
    except Exception:
        return DEFAULT


def put(settings, mode: str) -> str:
    """Guarda el modo (limpio) y lo devuelve."""
    m = clean(mode)
    try:
        settings.setValue(KEY, m)
    except Exception:
        pass
    return m


def shows_assistant(mode: str) -> bool:
    """La mascota y su nube: solo en Híbrido."""
    return clean(mode) == HYBRID


def shows_indicator(mode: str) -> bool:
    """En IA, la mascota solo como indicador pequeño junto al título de la tarea (aprobado por David)."""
    return clean(mode) == AUTONOMOUS


def next_mode(mode: str) -> str:
    """El siguiente en el orden Manual → Híbrido → IA → Manual (para la tecla de cambiar de modo)."""
    i = KEYS.index(clean(mode))
    return KEYS[(i + 1) % len(KEYS)]
