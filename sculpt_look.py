"""Los colores de SCULPT que cambian con el aspecto del programa. De noche, los de siempre."""
from __future__ import annotations

import theme as T
from render_icons import STRONG, dress, veil  # noqa: F401 - los de los demás módulos 3D


def rails(name: str = "") -> str:
    """El carril de los reguladores: de noche, el mismo color que en la hoja de estilo del programa."""
    return f"{name}QSlider::groove:horizontal, {name}QSlider::sub-page:horizontal {{ background: {T.either('#3c3c3c', 'EDGE_HOVER')}; }}\n"


def swatch(w, color: str) -> None:
    """Una muestra con un color del usuario: ese no cambia con el tema; su borde, sí."""
    w.setProperty("ownColors", True)
    w.setProperty("scColor", color)
    w.setStyleSheet(f"background: {color}; border: 1px solid {T.EDGE_HOVER}; border-radius: 8px;")


T.redo["scColor"] = lambda w: swatch(w, w.property("scColor"))
