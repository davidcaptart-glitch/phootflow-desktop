"""ACADEMY: piezas pequeñas de interfaz que comparten el editor y el ejecutor (estilo de docs/estilo_comun.md)."""
from __future__ import annotations

from PySide6.QtWidgets import QWidget


def token_palette(w: QWidget) -> None:
    """Colores de `theme` para un cuadro de texto de varias líneas (QPlainTextEdit, QTextBrowser): `theme.QSS` aún
    no trae regla para ellos (pedida a la sesión del estilo común). Solo tokens, sin QSS propio."""
    import theme as T
    from PySide6.QtGui import QColor, QPalette
    pal = w.palette()
    for role, tok in ((QPalette.Base, T.SURFACE_2), (QPalette.Text, T.TEXT), (QPalette.PlaceholderText, T.FAINT)):
        pal.setColor(role, QColor(tok))
    w.setPalette(pal)
