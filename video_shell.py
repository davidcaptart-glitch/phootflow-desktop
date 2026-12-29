"""VIDEO y MOTION dentro de PhootFlow (D-479, D-503, D-509): **apagados de fábrica**. Este es el único sitio que los enciende, juntos.

Encendido (QSettings `video/encendido` o la variable `PHOOTFLOW_VIDEO`; se mira al arrancar), VIDEO es un módulo más en su propio entorno,
«Video»: sale en la barra, en las vistas divididas y en los atajos, y `shell.video` es su vista. Apagado, el programa es el de siempre: ninguna
lista lo nombra y nada de `video/` se carga.

La licencia aún no lo conoce (`derechos.ENVIRONMENTS`): mientras, quien enciende el interruptor lo abre. Al ponerlo a la venta, se da de alta
allí y se quitan de aquí `has` en la puerta y `ENVIRONMENTS`."""
from __future__ import annotations

import os
import sys

KEY, ENV_VAR = "video/encendido", "PHOOTFLOW_VIDEO"       # los mismos de `video.view` (aquí, sin cargarla)
ENV, CODE = "video", "PF-VID"
ENVS = (ENV, "motion")
ENVIRONMENTS = {CODE: {"nombre": "Video", "modulos": ENVS, "espacios": ()}}
RAIL = [(ENV, "Video", "video", "Montar un vídeo con tus fotos y vídeos: cortar, ordenar, textos, música y color"),
        ("motion", "Motion", "motion", "Animar textos, formas y fotos: cómo entran, qué hacen y cómo salen")]
ONLY = {"history.live": (ENV,), "history_ui": (ENV,)}         # MOTION aún no lleva historial de abajo
# las listas de módulos del programa: (dónde, nombre)
LISTS = (("brand_icons", "MODULES"), ("shell_panes", "ENVS"), ("shell_panes", "CHOICES"), ("shell_open", "ENVS"), ("shell_shortcuts", "ENVS"),
         ("shell_wiring", "ENV_ORDER"), ("library.link", "ENVS"),
         ("history.live", "ENVS"), ("history_ui", "TRACKED"))
# y las tablas: (dónde, nombre, lo que se añade)
TABLES = (("shell_open", "DOC_EXT", {".pfvideo": ENV, ".pfmotion": "motion"}), ("library.link", "DOC_EXT_ENV", {".pfvideo": ENV, ".pfmotion": "motion"}), ("library.link", "SUBTYPE_ENV", {"video.project": ENV}),
          ("shell_bars", "NAMES", {"motion": "Motion"}), ("library.link", "ENV_NAME", {ENV: "Video", "motion": "Motion"}), ("shell_welcome", "MODULE_NAMES", {ENV: "Video", "motion": "Motion"}))
_on = False


def wanted(settings) -> bool:
    v = os.environ.get(ENV_VAR, "").strip() or settings.value(KEY)
    return v if isinstance(v, bool) else str(v or "").strip().lower() in ("1", "true", "si", "sí", "yes", "on")


def on() -> bool:
    return _on


def has(target: str) -> bool:
    """¿Es VIDEO o MOTION, y están encendidos?"""
    return _on and target in ENVS


def start(settings) -> None:
    """Al crear la ventana, antes de montar la barra."""
    turn(wanted(settings))


def turn(yes: bool) -> None:
    global _on
    import importlib
    _on = bool(yes)
    for mod, name in LISTS:
        if not yes and mod not in sys.modules:
            continue
        m = importlib.import_module(mod)
        old = getattr(m, name)
        new, mine = tuple(x for x in old if x not in ENVS), ONLY.get(mod, ENVS)
        if yes:                                                   # «library», si está, sigue la última
            new = new[:-1] + (*mine, new[-1]) if new[-1] == "library" else (*new, *mine)
        if new != old:
            setattr(m, name, new)
    for mod, name, rows in TABLES:
        if yes or mod in sys.modules:
            d = getattr(importlib.import_module(mod), name)
            d.update(rows) if yes else [d.pop(k, None) for k in rows]
    if yes or "library.modules" in sys.modules:
        LM = importlib.import_module("library.modules")
        LM.MODULE_ADAPTERS = tuple(c for c in LM.MODULE_ADAPTERS if c is not LM.VideoAdapter) + ((LM.VideoAdapter,) if yes else ())
    if "actions.registry" in sys.modules:
        sys.modules["actions.registry"].optional()


def rail() -> list[tuple]:
    return list(RAIL) if _on else []


def palette(shell) -> list[tuple]:
    """Ctrl+K."""
    if not _on:
        return []
    return [("play", "Ir a Video", "modulo video montar cortar pelicula clip musica reel editor", lambda: shell.switch(ENV)),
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
    else:
        from motion.view import MotionView as View
    v = View(cfg)
    stack.addWidget(v)
    return v


def title(view) -> str:
    """El nombre del vídeo abierto; nada mientras está vacío y sin nombre."""
    return view.doc["name"] if view.has() or view.doc["name"] != view.M.new_project()["name"] else ""
