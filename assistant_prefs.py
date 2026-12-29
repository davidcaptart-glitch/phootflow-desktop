"""Preferencias del asistente (sin Qt; Ajustes › Asistente, QSettings `ai/*`). La mascota y cuándo aparece viven en
`mascots` (`ai/mascot`, `ai/assistant`); aquí el tono, la animación, el sonido y los frenos de las sugerencias.

Frenos de las sugerencias proactivas (D-171 B: encendidas por defecto): como mucho una cada `suggest_every` minutos
(10 por defecto y como mínimo), nunca durante un trazo o un arrastre (`can_suggest`), y cada una se puede silenciar con
«No sugerir esto» (`mute`), que se deshace en Ajustes (`unmute_all`)."""
from __future__ import annotations

import json
import time

TONE_KEY, MOTION_KEY, SOUND_KEY = "ai/tone", "ai/motion", "ai/sound"
EVERY_KEY, MUTED_KEY = "ai/suggest_every", "ai/muted"
TONES = (("friendly", "Cercano"), ("neutral", "Neutro"), ("brief", "Breve"))
MOTIONS = (("system", "Como Windows"), ("full", "Completa"), ("reduced", "Reducida"))
SIZE_KEY = "ai/size"
SIZES = (("small", "Pequeña"), ("normal", "Normal"), ("large", "Grande"))
SIZE_FACTOR = {"small": 0.75, "normal": 1.0, "large": 1.3}
DEFAULT_TONE, DEFAULT_MOTION = "friendly", "system"
EVERY_MIN, EVERY_MAX, DEFAULT_EVERY = 10, 120, 10


def _get(settings, key, default):
    try:
        v = settings.value(key, default)
    except Exception:
        return default
    return default if v is None else v


def _choice(settings, key, items, default) -> str:
    v = str(_get(settings, key, default) or "").strip().lower()
    return v if v in {k for k, _n in items} else default


def tone(settings) -> str:
    return _choice(settings, TONE_KEY, TONES, DEFAULT_TONE)


def set_tone(settings, v: str) -> str:
    v = v if v in {k for k, _n in TONES} else DEFAULT_TONE
    settings.setValue(TONE_KEY, v)
    return v


def motion(settings) -> str:
    return _choice(settings, MOTION_KEY, MOTIONS, DEFAULT_MOTION)


def set_motion(settings, v: str) -> str:
    v = v if v in {k for k, _n in MOTIONS} else DEFAULT_MOTION
    settings.setValue(MOTION_KEY, v)
    return v


def size(settings) -> str:
    return _choice(settings, SIZE_KEY, SIZES, "normal")


def set_size(settings, v: str) -> str:
    v = v if v in SIZE_FACTOR else "normal"
    settings.setValue(SIZE_KEY, v)
    return v


def size_factor(settings) -> float:
    return SIZE_FACTOR[size(settings)]


def reduced(settings, system_reduced: bool = False) -> bool:
    """¿Solo el primer fotograma de cada pose y sin transiciones?"""
    m = motion(settings)
    return m == "reduced" or (m == "system" and bool(system_reduced))


def sound(settings) -> bool:
    """Sonido del asistente: apagado por defecto."""
    v = _get(settings, SOUND_KEY, False)
    return v is True or str(v).lower() in ("true", "1")


def set_sound(settings, on: bool) -> bool:
    settings.setValue(SOUND_KEY, bool(on))
    return bool(on)


def every(settings) -> int:
    """Minutos entre dos sugerencias (nunca menos de `EVERY_MIN`)."""
    try:
        v = int(float(_get(settings, EVERY_KEY, DEFAULT_EVERY)))
    except Exception:
        v = DEFAULT_EVERY
    return max(EVERY_MIN, min(EVERY_MAX, v))


def set_every(settings, minutes: int) -> int:
    v = max(EVERY_MIN, min(EVERY_MAX, int(minutes)))
    settings.setValue(EVERY_KEY, v)
    return v


def muted(settings) -> list[str]:
    """Las clases de sugerencia silenciadas con «No sugerir esto»."""
    v = _get(settings, MUTED_KEY, "[]")
    try:
        lst = json.loads(v) if isinstance(v, str) else list(v or [])
    except Exception:
        lst = []
    return sorted({str(x) for x in lst if str(x).strip()})


def mute(settings, kind: str) -> list[str]:
    lst = sorted(set(muted(settings)) | {str(kind)})
    settings.setValue(MUTED_KEY, json.dumps(lst))
    return lst


def unmute_all(settings) -> None:
    settings.setValue(MUTED_KEY, "[]")


def can_suggest(settings, kind: str, last_ts: float, busy: bool, now: float | None = None) -> bool:
    """¿Puede salir ya una sugerencia de `kind`? Proactivo, no silenciada, no durante un trazo o arrastre (`busy`) y
    con `every` minutos desde la anterior (`last_ts`, 0 = ninguna)."""
    import mascots as MS
    if MS.behavior(settings) != MS.PROACTIVE or busy or kind in muted(settings):
        return False
    now = time.time() if now is None else now
    return not last_ts or now - last_ts >= every(settings) * 60
