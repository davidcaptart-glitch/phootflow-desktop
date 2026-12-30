"""VIDEO y MOTION dentro de PhootFlow (D-479, D-503, D-509): **apagados de fábrica**. Este es el único sitio que los enciende, juntos.

Encendido (QSettings `video/encendido` o la variable `PHOOTFLOW_VIDEO`; se mira al arrancar), VIDEO es un módulo más en su propio entorno,
«Video»: sale en la barra, en las vistas divididas y en los atajos, y `shell.video` es su vista. Apagado, el programa es el de siempre: ninguna
lista lo nombra y nada de `video/` se carga.

CINEMATICS y ENGINEERING (`cinematics_shell`) son espacios de trabajo con su propio interruptor: `has("ws:cinematics")` dice si están encendidos; lo demás les llega
por el registro de espacios. MUSIC (`music`) también tiene el suyo, y entra en el programa por las mismas listas.

La licencia aún no lo conoce (`derechos.ENVIRONMENTS`): mientras, quien enciende el interruptor lo abre. Al ponerlo a la venta, se da de alta
allí y se quitan de aquí `has` en la puerta y `ENVIRONMENTS`."""
from __future__ import annotations

import os
import sys

import broadcast as BC
import cinematics_shell as CS
import music as MU
import podcast as PC

KEY, ENV_VAR = "video/encendido", "PHOOTFLOW_VIDEO"       # los mismos de `video.view` (aquí, sin cargarla)
ENV, CODE = "video", "PF-VID"
ENVS = (ENV, "motion")
ENVIRONMENTS = {CODE: {"nombre": "Video", "modulos": ENVS, "espacios": ()}}
RAIL = [(ENV, "Video", "video", "Montar un vídeo con tus fotos y vídeos: cortar, ordenar, textos, música y color"),
        ("motion", "Motion", "motion", "Animar textos, formas y fotos: cómo entran, qué hacen y cómo salen")]
# las listas de módulos del programa: (dónde, nombre)
LISTS = (("brand_icons", "MODULES"), ("shell_panes", "ENVS"), ("shell_panes", "CHOICES"), ("shell_open", "ENVS"), ("shell_shortcuts", "ENVS"),
         ("shell_wiring", "ENV_ORDER"), ("library.link", "ENVS"),
         ("history.live", "ENVS"), ("history_ui", "TRACKED"))
# y las tablas: (dónde, nombre, lo que se añade)
TABLES = (("shell_open", "DOC_EXT", {".pfvideo": ENV, ".pfmotion": "motion"}), ("library.link", "DOC_EXT_ENV", {".pfvideo": ENV, ".pfmotion": "motion"}), ("library.link", "SUBTYPE_ENV", {"video.project": ENV, "motion.project": "motion"}),
          ("shell_bars", "NAMES", {"motion": "Motion"}), ("library.link", "ENV_NAME", {ENV: "Video", "motion": "Motion"}), ("shell_welcome", "MODULE_NAMES", {ENV: "Video", "motion": "Motion"}))
_on = False


def wanted(settings) -> bool:
    v = os.environ.get(ENV_VAR, "").strip() or settings.value(KEY)
    return v if isinstance(v, bool) else str(v or "").strip().lower() in ("1", "true", "si", "sí", "yes", "on")


def on() -> bool:
    return _on


def has(target: str) -> bool:
    """¿Es algo con interruptor (los módulos VIDEO y MOTION, o los espacios de CINEMATICS), y está encendido?"""
    return target in live() or target in CS.live()


def live() -> tuple:
    """Los módulos con interruptor que están encendidos."""
    return (*(ENVS if _on else ()), *((MU.ENV,) if MU.on() else ()), *((PC.ENV,) if PC.on() else ()), *((BC.ENV,) if BC.on() else ()))


def asleep() -> tuple:
    """Los que están apagados: nada suyo se enseña."""
    return (*(() if _on else ENVS), *MU.asleep(), *PC.asleep(), *BC.asleep(), *(() if CS.on() else (CS.WAS, *CS.SPACES)))


def environments(base: dict) -> dict:
    """Los entornos del programa, con lo que esté encendido."""
    d = {**base, **(ENVIRONMENTS if _on else {}), **(MU.ENVIRONMENTS if MU.on() else {})}
    d = PC.environments(d) if PC.on() else d
    return CS.environments(BC.environments(d) if BC.on() else d)


def start(settings) -> None:
    """Al crear la ventana, antes de montar la barra."""
    turn(wanted(settings))
    MU.turn(MU.wanted(settings))
    PC.turn(PC.wanted(settings))
    BC.turn(BC.wanted(settings))
    CS.start(settings)


def turn(yes: bool) -> None:
    global _on
    _on = bool(yes)
    put(_on, ENVS, TABLES, ("VideoAdapter", "MotionAdapter"))


def put(yes: bool, envs: tuple, tables: tuple, adapters: tuple, lists: tuple = LISTS) -> None:
    """Mete unos módulos en las listas y tablas del programa, o los saca."""
    import importlib
    for mod, name in lists:
        if not yes and mod not in sys.modules:
            continue
        m = importlib.import_module(mod)
        old = getattr(m, name)
        new, mine = tuple(x for x in old if x not in envs), envs
        if yes:                                                   # «library», si está, sigue la última
            new = new[:-1] + (*mine, new[-1]) if new[-1] == "library" else (*new, *mine)
        if new != old:
            setattr(m, name, new)
    for mod, name, rows in tables:
        if yes or mod in sys.modules:
            d = getattr(importlib.import_module(mod), name)
            d.update(rows) if yes else [d.pop(k, None) for k in rows]
    if yes or "library.modules" in sys.modules:
        LM = importlib.import_module("library.modules")
        mine = tuple(getattr(LM, a) for a in adapters)
        LM.MODULE_ADAPTERS = tuple(c for c in LM.MODULE_ADAPTERS if c not in mine) + (mine if yes else ())
    if "actions.registry" in sys.modules:
        sys.modules["actions.registry"].optional()


def rail() -> list[tuple]:
    return [*(RAIL if _on else ()), *(MU.RAIL if MU.on() else ()), *(PC.RAIL if PC.on() else ()), *(BC.RAIL if BC.on() else ())]


def palette(shell) -> list[tuple]:
    """Ctrl+K."""
    out = [("play", "Ir a Music", "modulo compose cancion musica componer piano bateria acordes", lambda: shell.switch(MU.ENV))] if MU.on() else []
    if PC.on():
        out.append(("play", "Ir a Podcast", "modulo podcast charla entrevista camaras microfonos silencios planos", lambda: shell.switch(PC.ENV)))
    if BC.on():
        out.append(("play", "Ir a Broadcast", "modulo directo grabar webcam camaras plato multipantalla emitir streaming", lambda: shell.switch(BC.ENV)))
    if not _on:
        return out
    return [*out, ("play", "Ir a Video", "modulo video montar cortar pelicula clip musica reel editor", lambda: shell.switch(ENV)),
            ("play", "Ir a Motion", "modulo motion animar animacion rotulo titulo logo movimiento", lambda: shell.switch("motion")),
            ("play", "Hacer un vídeo con esta sesión…", "video montar sesion fotos reel resumen", lambda: from_session(shell))]


def from_session(shell) -> bool:
    """La sesión abierta en Events, a VIDEO: se eligen las fotos y los vídeos y sale montado. Sin sesión, solo entra en VIDEO."""
    folder = shell.events.src.text().strip()
    if not shell.switch(ENV):
        return False
    if folder and os.path.isdir(folder):
        shell.video.make_from_session(folder)
    return True


def build(cfg: str, stack, env: str = ENV):
    if env == ENV:
        from video.view import VideoView as View
    elif env == PC.ENV:
        from podcast.view import PodcastView as View
    elif env == BC.ENV:
        from broadcast.module import BroadcastView as View
    elif env == MU.ENV:
        from music.view import ComposeView as View
    else:
        from motion.view import MotionView as View
    v = View(cfg)
    stack.addWidget(v)
    return v


def title(view) -> str:
    """El nombre de lo que tiene abierto; nada mientras está vacío y sin nombre."""
    if hasattr(view, "cast"):
        return view.title()
    return view.doc["name"] if view.has() or view.doc["name"] != view.new_project()["name"] else ""
