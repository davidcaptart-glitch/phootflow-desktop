"""BROADCAST, un módulo propio para grabar en directo (D-556). Tanda 1: grabar en el plató, **sin emitir nada a internet**. Apagado de fábrica.

    plato      «Mi plató»: cámaras, micrófonos, escenas, rótulos y quién cambia; se guarda y vuelve solo (sin Qt)
    mix        la imagen: escenas, carteles y rótulos, sin salir de NV12 (sin Qt)
    sound      los micrófonos a la vez, su nivel y la mezcla en vivo (sin Qt)
    director   quién habla ahora y qué cámara toca (sin Qt)
    battery    la batería del equipo y sus avisos: una vez cada uno, y nunca una cifra inventada (sin Qt)
    sources    cámaras y micrófonos: los de verdad (se abren solo al pedirlo) y los simulados
    track      un archivo de vídeo que se está grabando (AVI: si se corta la luz, se lee lo grabado)
    desk       la mesa: un reloj, todo a la vez; `desk_child` es su proceso y `link` el mando desde la ventana
    finish     al terminar o tras un corte: de AVI a MP4 sin recodificar (`mp4`) y la ficha de la grabación
    montar     «Llevar a Montar»: un proyecto de VIDEO con los cambios puestos
    view       la pantalla; `module` = la vista del módulo y `broadcast_frame` (en la raíz) = su sitio en el marco

**La mesa es otro proceso**: que la ventana se atasque no estropea lo que se graba. Todos los archivos tienen el mismo número de imágenes y de muestras
desde el mismo instante: no hay nada que poner a la vez después."""
from __future__ import annotations

import os

KEY, ENV_VAR = "broadcast/encendido", "PHOOTFLOW_BROADCAST"


def wanted(settings) -> bool:
    v = os.environ.get(ENV_VAR, "").strip() or settings.value(KEY)
    return v if isinstance(v, bool) else str(v or "").strip().lower() in ("1", "true", "si", "sí", "yes", "on")


# **Dónde sale, en un solo sitio.** "PF-VID" = en el entorno Video, junto a Motion; "PF-CAST" = un entorno propio del menú. Lo decide David.
WHERE = "PF-VID"
ENV, CODES = "broadcast", {"PF-VID": "Video", "PF-CAST": "Broadcast"}
RAIL = [(ENV, "Broadcast", ENV, "Grabar en directo con tu webcam o con varias cámaras")]
TABLES = (("shell_bars", "NAMES", {ENV: "Broadcast"}), ("library.link", "ENV_NAME", {ENV: "Broadcast"}), ("shell_welcome", "MODULE_NAMES", {ENV: "Broadcast"}))
_on = False


def on() -> bool:
    return _on


def turn(yes: bool) -> None:
    """Enciende o apaga BROADCAST en el resto del programa. Lo llama `video_shell.start`, por donde entran todos los módulos con interruptor."""
    import video_shell as VS
    global _on
    _on = bool(yes)
    VS.put(_on, (ENV,), TABLES, ())


def asleep() -> tuple:
    return () if _on else (ENV,)


def environments(d: dict) -> dict:
    """El entorno donde sale, con él dentro; si no está (Video apagado), solo con él."""
    e = d.get(WHERE) or {"nombre": CODES[WHERE], "modulos": (), "espacios": ()}
    return {**d, WHERE: {**e, "modulos": (*e["modulos"], ENV)}}


class CastError(RuntimeError):
    """Por qué no se puede, dicho para la persona."""
