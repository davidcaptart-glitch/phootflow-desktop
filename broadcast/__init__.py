"""BROADCAST, la parte de Video para grabar en directo (D-556). Tanda 1: grabar en el plató, **sin emitir nada a internet**. Apagado de fábrica.

    plato      «Mi plató»: cámaras, micrófonos, escenas, rótulos y quién cambia; se guarda y vuelve solo (sin Qt)
    mix        la imagen: escenas, carteles y rótulos, sin salir de NV12 (sin Qt)
    sound      los micrófonos a la vez, su nivel y la mezcla en vivo (sin Qt)
    director   quién habla ahora y qué cámara toca (sin Qt)
    sources    cámaras y micrófonos: los de verdad (se abren solo al pedirlo) y los simulados
    track      un archivo de vídeo que se está grabando (AVI: si se corta la luz, se lee lo grabado)
    desk       la mesa: un reloj, todo a la vez; `desk_child` es su proceso y `link` el mando desde la ventana
    finish     al terminar o tras un corte: de AVI a MP4 sin recodificar (`mp4`) y la ficha de la grabación
    montar     «Llevar a Montar»: un proyecto de VIDEO con los cambios puestos
    view, in_video   la pantalla y su enganche en VIDEO

**La mesa es otro proceso**: que la ventana se atasque no estropea lo que se graba. Todos los archivos tienen el mismo número de imágenes y de muestras
desde el mismo instante: no hay nada que poner a la vez después."""
from __future__ import annotations

import os

KEY, ENV_VAR = "broadcast/encendido", "PHOOTFLOW_BROADCAST"


def wanted(settings) -> bool:
    v = os.environ.get(ENV_VAR, "").strip() or settings.value(KEY)
    return v if isinstance(v, bool) else str(v or "").strip().lower() in ("1", "true", "si", "sí", "yes", "on")


class CastError(RuntimeError):
    """Por qué no se puede, dicho para la persona."""
