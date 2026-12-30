"""PODCAST, un espacio de trabajo del entorno Video (D-556, D-558): una charla con varias cámaras y micrófonos. El motor es el de VIDEO, sin copiarlo: `video.podcast` (poner a la vez,
quién habla, planos, silencios), `video.podcast_ui` (sus paneles) y `video.room` (el lienzo, la línea de tiempo y el sonido).

    store      sus trabajos (.pfpodcast); los que se hicieron dentro de VIDEO se abren igual, y allí no se tocan
    montar     «Llevar a Montar»: la charla como montaje de VIDEO, y lo que se retoque allí se respeta
    view       la vista: la de VIDEO con las tareas de la charla; `podcast_frame` (en la raíz) = su sitio en el marco
    workspace  su ficha; `space`, la página que presta la vista al marco de los espacios

Se enciende con VIDEO, o por su cuenta con su interruptor."""
from __future__ import annotations

import os

KEY, ENV_VAR = "podcast/encendido", "PHOOTFLOW_PODCAST"

# **Dónde sale, en un solo sitio** (D-558, como `broadcast.WHERE`): un espacio de trabajo del entorno Video.
WHERE, ENV, SPACE, EXT = "PF-VID", "podcast", "ws:podcast", ".pfpodcast"
GLYPH = '<rect x="18.500" y="8" width="11" height="19" rx="5.500"/><path d="M12.500 22.500a11.500 11.500 0 0 0 23 0M24 34v6M17.500 40h13"/>'
TABLES = (("library.link", "DOC_EXT_ENV", {EXT: SPACE}), ("library.link", "SUBTYPE_ENV", {"podcast.project": SPACE}), ("library.link", "ENV_NAME", {SPACE: "Podcast"}),
          ("brand_icons", "SPACE_BASE", {ENV: "video"}), ("brand_icons", "_SPACE_GLYPH", {ENV: GLYPH}))
LISTS = (("history.live", "ENVS"), ("history_ui", "TRACKED"))      # con su historial, como cuando iba en Video
_on = False


def wanted(settings) -> bool:
    v = os.environ.get(ENV_VAR, "").strip() or settings.value(KEY)
    if v in (None, ""):                                          # sin decir nada, lo que diga VIDEO: de ahí viene
        import video_shell as VS
        return VS.wanted(settings)
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "si", "sí", "yes", "on")


def on() -> bool:
    return _on


def live() -> tuple:
    return (SPACE,) if _on else ()


def asleep() -> tuple:
    return () if _on else (SPACE,)


def turn(yes: bool) -> None:
    """Enciende o apaga PODCAST en el resto del programa. Lo llama `video_shell.start`, por donde entra todo lo que tiene interruptor."""
    import brand_icons as BI
    import video_shell as VS
    from workspaces import registry as R
    global _on
    _on = bool(yes)
    if _on:
        from podcast.workspace import PODCAST
        BI.SPACE_GRADIENT[ENV], BI.SPACE_ACCENT[ENV] = BI.GRADIENT["video"], BI.ACCENT["video"]
        R.load_builtin()
        R.register(PODCAST)
    else:
        R.unregister(ENV)
        BI.SPACE_GRADIENT.pop(ENV, None), BI.SPACE_ACCENT.pop(ENV, None)
    VS.put(_on, (SPACE,), TABLES, ("PodcastAdapter",), LISTS)


def environments(d: dict) -> dict:
    """El entorno Video, con este espacio al final; con Video apagado, solo con él. Solo lo que se ve: `derechos` no se toca."""
    e = d.get(WHERE) or {"nombre": "Video", "modulos": (), "espacios": ()}
    return {**d, WHERE: {**e, "espacios": (*e["espacios"], ENV)}}
