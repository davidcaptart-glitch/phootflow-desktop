"""CINEMATICS dentro de PhootFlow (D-476, D-515): **apagado de fábrica**, con su propio interruptor. Este es el único sitio que lo enciende.

Encendido (QSettings `cinematics/encendido` o la variable `PHOOTFLOW_CINEMATICS`; se mira al arrancar; lo guardado, solo con el marco nuevo), es un módulo más de
3D Design. Apagado, el programa es el de siempre: ninguna lista lo nombra y nada de `cinematics/` se carga. El resto del programa no pregunta aquí:
pregunta a `video_shell`, la puerta de los módulos que aún llevan interruptor."""
from __future__ import annotations

import os

KEY, ENV_VAR = "cinematics/encendido", "PHOOTFLOW_CINEMATICS"
ENV, CODE = "cinematics", "PF-3D"
ENVS = (ENV,)
RAIL = [(ENV, "Cinematics", ENV, "Rodar tus piezas, figuras y escenas 3D: cámara, planos y movimiento")]
TABLES = (("shell_open", "DOC_EXT", {".pfcinema": ENV}), ("library.link", "DOC_EXT_ENV", {".pfcinema": ENV}), ("library.link", "SUBTYPE_ENV", {"model3d.film": ENV}),
          ("shell_bars", "NAMES", {ENV: "Cinematics"}), ("library.link", "ENV_NAME", {ENV: "Cinematics"}), ("shell_welcome", "MODULE_NAMES", {ENV: "Cinematics"}))
_on = False


def wanted(settings) -> bool:
    import shell_frame as SF
    v = os.environ.get(ENV_VAR, "").strip()
    return SF._bool(v) if v else SF._bool(settings.value(KEY)) and SF.wanted(settings)


def on() -> bool:
    return _on


def live() -> tuple:
    return ENVS if _on else ()


def start(settings) -> None:
    """Al crear la ventana, antes de montar la barra."""
    turn(wanted(settings))


def turn(yes: bool) -> None:
    global _on
    import video_shell as VS
    _on = bool(yes)
    VS.put(_on, ENVS, TABLES, ("CinematicsAdapter",))


def environments(base: dict) -> dict:
    """3D Design, con él al final."""
    return {**base, CODE: {**base[CODE], "modulos": (*base[CODE]["modulos"], ENV)}} if _on else base


def rail() -> list[tuple]:
    return list(RAIL) if _on else []


def palette(shell) -> list[tuple]:
    """Ctrl+K."""
    return [("play", "Ir a Cinematics", "modulo cinematics rodar camara plano pelicula animar 3d video", lambda: shell.switch(ENV))] if _on else []


def build(cfg: str):
    from cinematics.view import CinemaView
    return CinemaView(cfg)
