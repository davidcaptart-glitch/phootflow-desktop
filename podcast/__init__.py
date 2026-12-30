"""PODCAST, un módulo propio (D-556, D-558): una charla con varias cámaras y micrófonos. El motor es el de VIDEO, sin copiarlo: `video.podcast` (poner a la vez,
quién habla, planos, silencios), `video.podcast_ui` (sus paneles) y `video.room` (el lienzo, la línea de tiempo y el sonido).

    store      sus trabajos (.pfpodcast); los que se hicieron dentro de VIDEO se abren igual, y allí no se tocan
    montar     «Llevar a Montar»: la charla como montaje de VIDEO, y lo que se retoque allí se respeta
    view       la vista: la de VIDEO con las tareas de la charla; `podcast_frame` (en la raíz) = su sitio en el marco

Se enciende con VIDEO, o por su cuenta con su interruptor."""
from __future__ import annotations

import os

KEY, ENV_VAR = "podcast/encendido", "PHOOTFLOW_PODCAST"

# **Dónde sale, en un solo sitio** (como `broadcast.WHERE`). "PF-VID" = en el entorno Video, junto a Motion; "PF-POD" = un entorno propio del menú. Lo decide David.
WHERE = "PF-VID"
ENV, CODES, EXT = "podcast", {"PF-VID": "Video", "PF-POD": "Podcast"}, ".pfpodcast"
RAIL = [(ENV, "Podcast", ENV, "Montar una charla con varias cámaras y micrófonos")]
TABLES = (("shell_open", "DOC_EXT", {EXT: ENV}), ("library.link", "DOC_EXT_ENV", {EXT: ENV}), ("library.link", "SUBTYPE_ENV", {"podcast.project": ENV}),
          ("shell_bars", "NAMES", {ENV: "Podcast"}), ("library.link", "ENV_NAME", {ENV: "Podcast"}), ("shell_welcome", "MODULE_NAMES", {ENV: "Podcast"}))
_on = False


def wanted(settings) -> bool:
    v = os.environ.get(ENV_VAR, "").strip() or settings.value(KEY)
    if v in (None, ""):                                          # sin decir nada, lo que diga VIDEO: de ahí viene
        import video_shell as VS
        return VS.wanted(settings)
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "si", "sí", "yes", "on")


def on() -> bool:
    return _on


def turn(yes: bool) -> None:
    """Enciende o apaga PODCAST en el resto del programa. Lo llama `video_shell.start`, por donde entran todos los módulos con interruptor."""
    import video_shell as VS
    global _on
    _on = bool(yes)
    VS.put(_on, (ENV,), TABLES, ("PodcastAdapter",))


def asleep() -> tuple:
    return () if _on else (ENV,)


def environments(d: dict) -> dict:
    """El entorno donde sale, con él dentro; si no está (Video apagado), solo con él."""
    e = d.get(WHERE) or {"nombre": CODES[WHERE], "modulos": (), "espacios": ()}
    return {**d, WHERE: {**e, "modulos": (*e["modulos"], ENV)}}
