"""BROADCAST, un espacio de trabajo de Video para grabar en directo (D-556, D-558). Tanda 1: grabar en el plató, **sin emitir nada a internet**. Apagado de fábrica.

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
    view       la pantalla; `module` = la vista entera, `space` + `workspace` = el espacio y su ficha, y `broadcast_frame` (en la raíz) = sus tareas en el marco

**La mesa es otro proceso**: que la ventana se atasque no estropea lo que se graba. Todos los archivos tienen el mismo número de imágenes y de muestras
desde el mismo instante: no hay nada que poner a la vez después."""
from __future__ import annotations

import os

KEY, ENV_VAR = "broadcast/encendido", "PHOOTFLOW_BROADCAST"


def wanted(settings) -> bool:
    v = os.environ.get(ENV_VAR, "").strip() or settings.value(KEY)
    return v if isinstance(v, bool) else str(v or "").strip().lower() in ("1", "true", "si", "sí", "yes", "on")


# **Dónde sale, en un solo sitio** (D-558): un espacio de trabajo del entorno Video.
WHERE, ENV, SPACE = "PF-VID", "broadcast", "ws:broadcast"
GLYPH = '<circle cx="24" cy="24" r="3"/><path d="M15.500 32.500a12 12 0 0 1 0-17M32.500 15.500a12 12 0 0 1 0 17M10 38a20 20 0 0 1 0-28M38 10a20 20 0 0 1 0 28"/>'
TABLES = (("library.link", "ENV_NAME", {SPACE: "Broadcast"}), ("brand_icons", "SPACE_BASE", {ENV: "video"}), ("brand_icons", "_SPACE_GLYPH", {ENV: GLYPH}))
_on = False


def on() -> bool:
    return _on


def live() -> tuple:
    return (SPACE,) if _on else ()


def asleep() -> tuple:
    return () if _on else (SPACE,)


def turn(yes: bool) -> None:
    """Enciende o apaga BROADCAST en el resto del programa. Lo llama `video_shell.start`, por donde entra todo lo que tiene interruptor."""
    import video_shell as VS
    from workspaces import registry as R
    global _on
    _on = bool(yes)
    if _on:
        from broadcast.workspace import BROADCAST
        import brand_icons as BI
        BI.SPACE_GRADIENT[ENV], BI.SPACE_ACCENT[ENV] = BI.GRADIENT["video"], BI.ACCENT["video"]
        R.load_builtin()
        R.register(BROADCAST)
    else:
        R.unregister(ENV)
        import brand_icons as BI
        BI.SPACE_GRADIENT.pop(ENV, None), BI.SPACE_ACCENT.pop(ENV, None)
    VS.put(_on, (SPACE,), TABLES, (), ())


def environments(d: dict) -> dict:
    """El entorno Video, con este espacio al final; con Video apagado, solo con él. Solo lo que se ve: `derechos` no se toca."""
    e = d.get(WHERE) or {"nombre": "Video", "modulos": (), "espacios": ()}
    return {**d, WHERE: {**e, "espacios": (*e["espacios"], ENV)}}


class CastError(RuntimeError):
    """Por qué no se puede, dicho para la persona."""
