"""Los colores de SCULPT que cambian con el aspecto del programa. De noche, los de siempre."""
from __future__ import annotations

import theme as T
from render_icons import STRONG, dress, veil  # noqa: F401 - los de los demás módulos 3D

NIGHT = T.THEME["id"] == T.NIGHT


def rails(name: str = "") -> str:
    """El carril de los reguladores: de noche, el de la hoja de estilo del programa."""
    return "" if NIGHT else f"{name}QSlider::groove:horizontal, {name}QSlider::sub-page:horizontal {{ background: {T.EDGE_HOVER}; }}\n"
